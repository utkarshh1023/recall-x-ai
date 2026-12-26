"""Semantic chunking: cut where the topic changes, not every N characters.

Adjacent sentence groups are embedded; a chunk ends where similarity drops into the lowest
quartile for that block, or when the size limit is hit. Chunks never cross a page, heading or
timestamp block, so every citation points to one place.
"""
from dataclasses import dataclass

import numpy as np

from app.embeddings.engine import get_embedder
from app.ingestion.types import Block
from app.nlp.text import looks_like_injection, sentences

MIN_WORDS, MAX_WORDS = 60, 220


@dataclass
class Chunk:
    text: str
    heading: str
    page: int | None
    start_seconds: float | None
    token_count: int
    injection_flag: bool


def _split_long(sentence: str) -> list[str]:
    words = sentence.split()
    if len(words) <= MAX_WORDS:
        return [sentence] if len(sentence) < 4000 else [sentence[i:i + 1200] for i in range(0, len(sentence), 1200)]
    return [" ".join(words[i:i + MAX_WORDS]) for i in range(0, len(words), MAX_WORDS)]


def _boundaries(parts: list[str]) -> set[int]:
    """Indices i such that a topic break falls between parts[i-1] and parts[i]."""
    if len(parts) < 6:
        return set()
    vectors = get_embedder().documents(parts)
    similarity = []
    for i in range(1, len(parts)):
        left, right = vectors[max(0, i - 2):i].mean(0), vectors[i:i + 2].mean(0)
        similarity.append(float(left @ right / (np.linalg.norm(left) * np.linalg.norm(right) + 1e-9)))
    threshold = np.percentile(similarity, 25)
    return {i + 1 for i, s in enumerate(similarity) if s <= threshold}


def chunk_blocks(blocks: list[Block], language: str) -> list[Chunk]:
    chunks = []
    for block in blocks:
        parts = [p for s in sentences(block.text, language) for p in _split_long(s)]
        breaks = _boundaries(parts) if len(block.text.split()) > MAX_WORDS else set()
        groups: list[list[str]] = [[]]
        size = 0
        for i, part in enumerate(parts):
            words = len(part.split())
            if groups[-1] and (size + words > MAX_WORDS or (i in breaks and size >= MIN_WORDS)):
                groups.append([])
                size = 0
            groups[-1].append(part)
            size += words
        # A tiny tail reads better attached to its neighbour than alone.
        if len(groups) > 1 and sum(len(p.split()) for p in groups[-1]) < 20:
            groups[-2] += groups.pop()
        for group in groups:
            if text := "\n".join(group).strip():
                chunks.append(Chunk(text, block.heading, block.page, block.start_seconds,
                                    max(1, len(text) // 4), looks_like_injection(text)))
    return chunks


def contextual_text(title: str, heading: str, text: str) -> str:
    """What is embedded and reranked: the chunk plus the context a reader would have on the page."""
    return "\n".join(p for p in (title, heading, text) if p)
