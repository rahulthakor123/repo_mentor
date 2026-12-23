from urllib.parse import urlparse

import httpx
import ollama

from repo_mentor.config import settings


def get_ollama_host() -> str:
    return (settings.ollama_host or "").strip().rstrip("/")


def ollama_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    api_key = (settings.ollama_api_key or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    host = get_ollama_host()
    if host:
        hostname = (urlparse(host).hostname or "").lower()
        if "ngrok" in hostname:
            headers["ngrok-skip-browser-warning"] = "1"
    return headers


def make_ollama_client(timeout: float = 120) -> ollama.Client:
    host = get_ollama_host()
    if not host:
        raise ConnectionError("OLLAMA_HOST is not configured.")
    headers = ollama_headers()
    kwargs = {"host": host, "timeout": timeout}
    if headers:
        kwargs["headers"] = headers
    return ollama.Client(**kwargs)


def model_matches(installed: str, wanted: str) -> bool:
    inst = installed.strip()
    want = wanted.strip()
    if not want:
        return True
    if inst == want:
        return True
    if ":" not in want and inst == f"{want}:latest":
        return True
    return False


def required_ollama_models() -> list[str]:
    models: list[str] = []
    if settings.embedding_provider.lower() == "ollama" and settings.ollama_embedding_model:
        models.append(settings.ollama_embedding_model)
    if settings.llm_provider.lower() == "ollama" and settings.ollama_llm_model:
        if settings.ollama_llm_model not in models:
            models.append(settings.ollama_llm_model)
    return models


def is_ollama_error(exc: Exception) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError, httpx.HTTPError)):
        return True
    if isinstance(exc, ollama.ResponseError):
        return True
    return False


def format_ollama_error(exc: Exception) -> str:
    if isinstance(exc, ollama.ResponseError):
        code = getattr(exc, "status_code", None)
        if code in (401, 403):
            return "Ollama rejected the request (check OLLAMA_API_KEY and proxy settings)."
        if code in (502, 503, 504):
            return (
                "The tunnel is reachable, but local Ollama is not responding. "
                "Start Ollama on the host machine and try again."
            )
        if code == 404:
            return f"Ollama returned 404 ({exc}). Check that the required models are pulled and OLLAMA_HOST is correct."
        return f"Ollama error ({code}): {exc}"
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "Timed out waiting for Ollama. The host machine may be busy or offline."
    if "not configured" in str(exc).lower():
        return (
            "OLLAMA_HOST is not set yet. Start Ollama and the tunnel on the host machine, "
            "then set OLLAMA_HOST in Railway variables."
        )
    return (
        "Could not reach the Ollama server. "
        "It may be offline right now — start Ollama and the tunnel, then click Refresh status."
    )


def check_ollama_status(timeout: float = 3.0) -> dict:
    host = get_ollama_host()
    if not host:
        return {
            "online": False,
            "models": [],
            "missing_models": required_ollama_models(),
            "error": "OLLAMA_HOST is not set.",
        }
    try:
        client = make_ollama_client(timeout=timeout)
        response = client.list()
        raw_models = getattr(response, "models", None) or []
        installed = []
        for item in raw_models:
            name = getattr(item, "model", None) or (item.get("model") if isinstance(item, dict) else None)
            if name:
                installed.append(name)
        missing = [
            want for want in required_ollama_models()
            if not any(model_matches(have, want) for have in installed)
        ]
        return {
            "online": True,
            "models": installed,
            "missing_models": missing,
            "error": "",
        }
    except Exception as exc:
        return {
            "online": False,
            "models": [],
            "missing_models": required_ollama_models(),
            "error": format_ollama_error(exc),
        }
