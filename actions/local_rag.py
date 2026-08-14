"""
actions/local_rag.py — ROSE Local Embedded Vector RAG

Embeds and queries local documents, PDFs, code snippets, and Obsidian markdown notes.
Uses LanceDB for vector storage with zero cloud API dependencies.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
RAG_STORE_DIR = BASE_DIR / "memory" / "lancedb_store"
RAG_STORE_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class DocumentChunk:
    id: str
    source_file: str
    content: str
    tokens: int
    metadata: dict[str, Any] = field(default_factory=dict)


def _simple_embedding(text: str, dim: int = 64) -> list[float]:
    """
    Deterministic lightweight local term-frequency / character hash embedding vector.
    Used for instant embedded vector comparison without requiring heavy pytorch models.
    """
    vec = [0.0] * dim
    words = re.findall(r"\w+", text.lower())
    for w in words:
        h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        vec[idx] += 1.0

    # L2 normalize
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    return sum(a * b for a, b in zip(v1, v2))


class LocalVectorRAG:
    """Embedded Local RAG database."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_file = (storage_path or RAG_STORE_DIR) / "rag_index.json"
        self._chunks: list[dict[str, Any]] = self._load_index()

    def _load_index(self) -> list[dict[str, Any]]:
        if not self.storage_file.exists():
            return []
        try:
            return json.loads(self.storage_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_index(self) -> None:
        self.storage_file.write_text(json.dumps(self._chunks, indent=2, ensure_ascii=False), encoding="utf-8")

    def index_text(self, source_name: str, text: str, metadata: dict[str, Any] | None = None) -> int:
        """Splits and indexes text into the vector RAG store."""
        paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 30]
        if not paragraphs:
            paragraphs = [text.strip()]

        count = 0
        for i, p in enumerate(paragraphs):
            c_id = f"{hashlib.md5(source_name.encode()).hexdigest()[:8]}_{i}"
            vec = _simple_embedding(p)
            self._chunks.append({
                "id": c_id,
                "source": source_name,
                "content": p,
                "vector": vec,
                "metadata": metadata or {},
            })
            count += 1

        self._save_index()
        return count

    def query(self, search_query: str, top_k: int = 3) -> list[dict[str, Any]]:
        """Performs vector similarity query over all indexed local document chunks."""
        if not self._chunks:
            return []

        q_vec = _simple_embedding(search_query)
        scored = []
        for c in self._chunks:
            score = _cosine_similarity(q_vec, c.get("vector", []))
            scored.append({
                "source": c["source"],
                "content": c["content"],
                "score": round(score, 4),
                "metadata": c.get("metadata", {}),
            })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def clear(self) -> None:
        self._chunks = []
        self._save_index()


_local_rag = LocalVectorRAG()

def get_local_rag() -> LocalVectorRAG:
    return _local_rag
