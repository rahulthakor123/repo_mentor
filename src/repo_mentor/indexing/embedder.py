from abc import ABC, abstractmethod
from repo_mentor.config import settings


class Embedder(ABC):
    model_name: str

    @abstractmethod
    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]: ...


class OllamaEmbedder(Embedder):
    def __init__(self):
        self._client = None
        self._host = None
        self.model_name = settings.ollama_embedding_model

    def _get_client(self):
        from repo_mentor.llm.ollama_client import make_ollama_client
        host = (settings.ollama_host or "").strip().rstrip("/")
        if self._client is None or self._host != host:
            self._client = make_ollama_client(timeout=120)
            self._host = host
        return self._client

    def embed(self, texts, kind="document"):
        prefix = "search_query: " if kind == "query" else "search_document: "
        texts = [prefix + t for t in texts]
        return self._get_client().embed(model=self.model_name, input=texts)["embeddings"]


def get_embedder() -> Embedder:
    name = settings.embedding_provider.lower()
    if name == "ollama":
        return OllamaEmbedder()
    # later: add OpenAIEmbedder / VoyageEmbedder here
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {name}")