"""Embedding + reranking behind small interfaces, so a model swap is a config change.

`version` is written on every document and into the Qdrant collection name. Vectors from
different models are never compared; after a swap run `python -m app.cli reindex`.
"""
import hashlib
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np

from app.core.config import get_settings


class Embedder(Protocol):
    version: str
    dimension: int

    def documents(self, texts: list[str]) -> np.ndarray: ...
    def query(self, text: str) -> np.ndarray: ...


def device() -> str:
    import torch
    wanted = get_settings().device
    return ("cuda" if torch.cuda.is_available() else "cpu") if wanted == "auto" else wanted


# (query prefix, document prefix) the model families were trained with.
PREFIXES = {"bge-": ("Represent this sentence for searching relevant passages: ", ""),
            "e5-": ("query: ", "passage: ")}


class SentenceTransformerEmbedder:
    def __init__(self, name: str):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(name, device=device())
        if self.model.device.type == "cuda":
            self.model.half()  # fp16: half the VRAM
        short = Path(name).name
        # bge-m3 shares the family name but was trained without an instruction.
        self.query_prefix, self.document_prefix = next(
            (p for k, p in PREFIXES.items() if k in short.lower() and "m3" not in short.lower()), ("", ""))
        self.dimension = self.model.encode(["x"]).shape[1]
        self.version = f"{short}-{self.dimension}"
        self.lock = threading.Lock()

    def _encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        with self.lock:
            return self.model.encode(texts, batch_size=32, normalize_embeddings=True,
                                     show_progress_bar=False).astype(np.float32)

    def documents(self, texts):
        return self._encode([self.document_prefix + t for t in texts])

    def query(self, text):
        return self._encode([self.query_prefix + text])[0]


class HashingEmbedder:
    """Bag of hashed words. For fast tests only: it has no semantic knowledge."""
    dimension, version = 256, "hashing-test-256"

    def documents(self, texts):
        out = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row, text in zip(out, texts, strict=True):
            for word in re.findall(r"[a-z0-9]{3,}", text.lower()):
                row[int(hashlib.md5(word[:6].encode()).hexdigest(), 16) % self.dimension] += 1
            row[0] += 1e-6
            row /= np.linalg.norm(row)
        return out

    def query(self, text):
        return self.documents([text])[0]


class CrossEncoderReranker:
    def __init__(self, name: str):
        import torch
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(name, device=device(), max_length=512, activation_fn=torch.nn.Identity())
        self.version = Path(name).name
        self.lock = threading.Lock()

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        with self.lock:
            return [float(x) for x in self.model.predict([(query, p) for p in passages], batch_size=32,
                                                         show_progress_bar=False)]


class OverlapReranker:
    """Test double: word overlap mapped onto a logit-like range."""
    version = "overlap-test"

    def score(self, query, passages):
        def words(t):
            return {w[:6] for w in re.findall(r"[a-z0-9]{4,}", t.lower())}
        q = words(query)
        return [12 * len(q & words(p)) / max(1, len(q)) - 7 for p in passages]


@lru_cache
def get_embedder() -> Embedder:
    name = get_settings().embedding_model
    return HashingEmbedder() if name == "hashing" else SentenceTransformerEmbedder(name)


@lru_cache
def get_reranker():
    name = get_settings().reranker_model
    return OverlapReranker() if name == "overlap" else CrossEncoderReranker(name)
