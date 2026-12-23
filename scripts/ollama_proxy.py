"""Minimal safe streaming reverse proxy for exposing local Ollama through a tunnel.

Only allows read/inference endpoints required by Repo Mentor:
  - GET  /health
  - GET  /api/tags
  - POST /api/chat
  - POST /api/embed
  - POST /api/embeddings

Blocks model-management endpoints (/api/pull, /api/delete, /api/create, /api/push, etc.).
When OLLAMA_API_KEY is set, every request except GET /health requires:
  Authorization: Bearer <OLLAMA_API_KEY>
"""

import hmac
import http.client
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ALLOWED_ROUTES = {
    ("GET", "/api/tags"),
    ("POST", "/api/chat"),
    ("POST", "/api/embed"),
    ("POST", "/api/embeddings"),
}
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB

UPSTREAM_URL = urlparse(os.environ.get("OLLAMA_UPSTREAM", "http://127.0.0.1:11434"))
PROXY_HOST = os.environ.get("PROXY_HOST", "127.0.0.1")
PROXY_PORT = int(os.environ.get("PROXY_PORT", "11435"))
API_KEY = os.environ.get("OLLAMA_API_KEY", "").strip()
UPSTREAM_TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "300"))


def is_allowed(method: str, path: str) -> bool:
    return (method.upper(), path) in ALLOWED_ROUTES


def is_authorized(auth_header: str | None, expected_key: str) -> bool:
    if not expected_key:
        return True
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    token = auth_header[7:].strip()
    return hmac.compare_digest(token, expected_key)


class OllamaProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _forward(self):
        path = urlparse(self.path).path
        if self.command == "GET" and path == "/health":
            self._send_json(200, {"ok": True})
            return

        if not is_authorized(self.headers.get("Authorization"), API_KEY):
            self._send_json(401, {"error": "Unauthorized"})
            return

        if not is_allowed(self.command, path):
            self._send_json(403, {"error": f"Endpoint {self.command} {path} is blocked by proxy"})
            return

        body = b""
        content_length = self.headers.get("Content-Length")
        if content_length:
            try:
                length = int(content_length)
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length"})
                return
            if length < 0 or length > MAX_BODY_BYTES:
                self._send_json(413, {"error": "Request body too large"})
                return
            body = self.rfile.read(length) if length else b""

        conn_cls = (
            http.client.HTTPSConnection
            if UPSTREAM_URL.scheme == "https"
            else http.client.HTTPConnection
        )
        host = UPSTREAM_URL.hostname or "127.0.0.1"
        port = UPSTREAM_URL.port or (443 if UPSTREAM_URL.scheme == "https" else 11434)
        conn = conn_cls(host, port, timeout=UPSTREAM_TIMEOUT)
        upstream_headers = {
            "Host": f"{host}:{port}",
            "Accept": self.headers.get("Accept", "*/*"),
        }
        if body:
            upstream_headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
            upstream_headers["Content-Length"] = str(len(body))

        try:
            conn.request(self.command, path, body=body or None, headers=upstream_headers)
            resp = conn.getresponse()
            content_type = resp.getheader("Content-Type", "application/json")
            upstream_len = resp.getheader("Content-Length")

            self.send_response(resp.status, resp.reason)
            self.send_header("Content-Type", content_type)
            if upstream_len is not None:
                self.send_header("Content-Length", upstream_len)
                self.end_headers()
                data = resp.read()
                if data:
                    self.wfile.write(data)
                self.wfile.flush()
            else:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    chunk = resp.read1(4096) if hasattr(resp, "read1") else resp.read(4096)
                    if not chunk:
                        break
                    self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            if not self.wfile.closed:
                try:
                    self._send_json(502, {"error": f"Local Ollama unreachable: {exc}"})
                except Exception:
                    pass
        finally:
            conn.close()

    def do_GET(self):
        self._forward()

    def do_POST(self):
        self._forward()

    def do_PUT(self):
        self._forward()

    def do_DELETE(self):
        self._forward()

    def log_message(self, format, *args):
        print(f"[ollama-proxy] {self.address_string()} - {format % args}", flush=True)


def main():
    mode = "API key required" if API_KEY else "NO API key set (set OLLAMA_API_KEY for security)"
    print(
        f"[ollama-proxy] Listening on http://{PROXY_HOST}:{PROXY_PORT} "
        f"-> {UPSTREAM_URL.geturl()} ({mode})",
        flush=True,
    )
    server = ThreadingHTTPServer((PROXY_HOST, PROXY_PORT), OllamaProxyHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[ollama-proxy] Stopping.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
