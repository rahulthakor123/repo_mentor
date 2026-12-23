from typing import Iterator
from repo_mentor.config import settings
from repo_mentor.llm.base import LLMProvider
from repo_mentor.llm.ollama_client import make_ollama_client


class OllamaProvider(LLMProvider):
    def __init__(self):
        self._client = None
        self._host = None
        self.options = {"num_ctx": settings.ollama_num_ctx, "temperature": 0.2}

    def _get_client(self):
        host = (settings.ollama_host or "").strip().rstrip("/")
        if self._client is None or self._host != host:
            self._client = make_ollama_client(timeout=300)
            self._host = host
        return self._client

    def _messages(self, system, user):
        return [{"role": "system", "content": system},
                {"role": "user", "content": user}]

    def generate(self, system: str, user: str) -> str:
        r = self._get_client().chat(model=settings.ollama_llm_model,
                                    messages=self._messages(system, user),
                                    options=self.options)
        return r["message"]["content"]

    def stream(self, system: str, user: str) -> Iterator[str]:
        for part in self._get_client().chat(model=settings.ollama_llm_model,
                                            messages=self._messages(system, user),
                                            options=self.options,
                                            stream=True):
            yield part["message"]["content"]