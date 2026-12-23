import importlib.util
from pathlib import Path

import pytest

from repo_mentor.config import settings
from repo_mentor.indexing.stores.numpy_store import NumpyStore
from repo_mentor.ingestion.cloner import clean_github_url, parse_github_url, repo_id_from_url
from repo_mentor.llm import ollama_client

PROXY_PATH = Path(__file__).resolve().parents[1] / "scripts" / "ollama_proxy.py"
_spec = importlib.util.spec_from_file_location("ollama_proxy", PROXY_PATH)
ollama_proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ollama_proxy)


def test_github_url_parsing_and_validation():
    assert parse_github_url("https://github.com/owner/my.repo.git") == (
        "owner",
        "my.repo",
        "https://github.com/owner/my.repo.git",
    )
    assert repo_id_from_url("https://github.com/owner/my.repo/tree/main?tab=readme") == "owner__my.repo"
    assert clean_github_url("git@github.com:pallets/flask.git") == "https://github.com/pallets/flask"
    assert clean_github_url("  https://github.com/pallets/flask/  ") == "https://github.com/pallets/flask"

    for bad in [
        "",
        "https://example.com/github.com/owner/repo",
        "https://evilgithub.com/owner/repo",
        "https://github.com/onlyowner",
        "https://github.com/../repo",
        "file:///etc/passwd",
    ]:
        with pytest.raises(ValueError):
            parse_github_url(bad)


def test_model_matches():
    assert ollama_client.model_matches("llama3.2:latest", "llama3.2")
    assert ollama_client.model_matches("llama3.2:3b", "llama3.2:3b")
    assert not ollama_client.model_matches("llama3.2:3b", "llama3.2")
    assert not ollama_client.model_matches("qwen2.5:3b", "llama3.2")


def test_ollama_headers(monkeypatch):
    monkeypatch.setattr(settings, "ollama_api_key", "secret123")
    monkeypatch.setattr(settings, "ollama_host", "https://demo.ngrok-free.app/")
    assert ollama_client.get_ollama_host() == "https://demo.ngrok-free.app"
    headers = ollama_client.ollama_headers()
    assert headers["Authorization"] == "Bearer secret123"
    assert headers["ngrok-skip-browser-warning"] == "1"


def test_numpy_store_rejects_empty_chunks():
    store = NumpyStore(embedder=None)
    with pytest.raises(ValueError, match="No readable source files"):
        store.add("empty__repo", [])


def test_ollama_proxy_allowlist_and_auth():
    assert ollama_proxy.is_allowed("GET", "/api/tags")
    assert ollama_proxy.is_allowed("POST", "/api/chat")
    assert ollama_proxy.is_allowed("POST", "/api/embed")
    assert ollama_proxy.is_allowed("POST", "/api/embeddings")
    assert not ollama_proxy.is_allowed("POST", "/api/pull")
    assert not ollama_proxy.is_allowed("DELETE", "/api/delete")
    assert not ollama_proxy.is_allowed("POST", "/api/create")
    assert not ollama_proxy.is_allowed("POST", "/api/push")

    assert ollama_proxy.is_authorized(None, "")
    assert not ollama_proxy.is_authorized(None, "tok")
    assert not ollama_proxy.is_authorized("Bearer wrong", "tok")
    assert ollama_proxy.is_authorized("Bearer tok", "tok")


def test_empty_ollama_host_allows_import_and_init(monkeypatch):
    from repo_mentor.indexing.embedder import OllamaEmbedder
    from repo_mentor.llm.ollama_provider import OllamaProvider

    monkeypatch.setattr(settings, "ollama_host", "")
    embedder = OllamaEmbedder()
    provider = OllamaProvider()
    status = ollama_client.check_ollama_status()
    assert not status["online"]
    assert "OLLAMA_HOST" in status["error"]
    with pytest.raises(ConnectionError, match="OLLAMA_HOST"):
        embedder.embed(["hello"])
    with pytest.raises(ConnectionError, match="OLLAMA_HOST"):
        provider.generate("sys", "user")
