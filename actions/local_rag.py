"""
actions/local_rag.py — local knowledge base over your own documents.

Hybrid search: BM25 keyword ranking always, combined with Ollama embeddings
when "embed_model" is configured. Everything stays in memory/knowledge_index.json.
Searching is Tier 0; indexing is Tier 1 (it only writes the index).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from memory.config_manager import load_api_keys, write_json_atomic

BASE_DIR = Path(__file__).resolve().parent.parent
INDEX_FILE = BASE_DIR / "memory" / "knowledge_index.json"

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".yaml", ".yml", ".html", ".tex", ".log",
            ".py", ".js", ".ts", ".java", ".c", ".cpp", ".go", ".rs", ".sql", ".sh"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".obsidian", ".trash"}
SKIP_NAMES = re.compile(r"^\.env|secret|credential|password|api_keys|id_rsa|\.pem$|\.key$", re.I)
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES = 2000
CHUNK_CHARS = 1000


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _chunk(text: str) -> list[str]:
    """Pack paragraphs into chunks of about CHUNK_CHARS; split oversized paragraphs."""
    chunks, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        while len(para) > CHUNK_CHARS:
            cut = para.rfind(" ", 0, CHUNK_CHARS)
            cut = cut if cut > 0 else CHUNK_CHARS
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:cut])
            para = para[cut:].strip()
        if not para:
            continue
        if current and len(current) + len(para) > CHUNK_CHARS:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


def extract_text(path: Path) -> str:
    """Plain text of a supported document. Raises ValueError for unsupported types."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if ext == ".docx":
        from docx import Document
        return "\n\n".join(p.text for p in Document(str(path)).paragraphs)
    if ext in TEXT_EXT:
        return path.read_text(encoding="utf-8", errors="ignore")
    raise ValueError(f"unsupported file type '{ext}'")


def _embed(texts: list[str]) -> list[list[float]] | None:
    """Embeddings from Ollama, or None when not configured or not reachable."""
    model = load_api_keys().get("embed_model")
    if not model:
        return None
    try:
        import requests
        from core.llm_client import get_llm_settings
        url, _ = get_llm_settings()
        resp = requests.post(f"{url}/api/embed", json={"model": model, "input": texts}, timeout=120)
        resp.raise_for_status()
        return resp.json()["embeddings"]
    except Exception as e:
        print(f"[Knowledge] Embeddings unavailable, using keyword search: {e}")
        return None


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class LocalVectorRAG:
    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_file = (storage_path / "knowledge_index.json") if storage_path else INDEX_FILE
        self._lock = threading.RLock()
        self._chunks: list[dict[str, Any]] = self._load()
        self._counts = [Counter(_tokens(c["content"])) for c in self._chunks]

    def _load(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.storage_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _replace(self, source: str, text: str, metadata: dict[str, Any] | None) -> int:
        new = [{"id": f"{hashlib.sha1(source.encode()).hexdigest()[:10]}_{i}", "source": source,
                "content": c, "metadata": metadata or {}} for i, c in enumerate(_chunk(text))]
        vectors = _embed([c["content"] for c in new]) if new else None
        for chunk, vec in zip(new, vectors or []):
            chunk["vector"] = vec
        with self._lock:
            self._chunks = [c for c in self._chunks if c["source"] != source] + new
        return len(new)

    def _save(self) -> None:
        with self._lock:
            self._counts = [Counter(_tokens(c["content"])) for c in self._chunks]
            write_json_atomic(self.storage_file, self._chunks, private=True)

    def index_text(self, source_name: str, text: str, metadata: dict[str, Any] | None = None) -> int:
        """Index text under a name, replacing whatever that name held before."""
        count = self._replace(source_name, text, metadata)
        self._save()
        return count

    def index_path(self, raw_path: str) -> dict[str, Any]:
        """Index a file, or every supported file under a folder."""
        root = Path(raw_path).expanduser().resolve()
        if not root.exists():
            return {"ok": False, "error": f"Not found: {raw_path}"}
        if root.is_file():
            files = [root]
        else:
            files = []
            for folder, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
                files += [Path(folder) / n for n in names
                          if Path(n).suffix.lower() in TEXT_EXT | {".pdf", ".docx"} and not SKIP_NAMES.search(n)]
        truncated = len(files) > MAX_FILES
        indexed, chunks, errors = 0, 0, []
        for f in files[:MAX_FILES]:
            try:
                if f.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError("larger than 10 MB")
                stat = f.stat()
                added = self._replace(str(f), extract_text(f), {"mtime": stat.st_mtime})
                chunks += added
                indexed += bool(added)
            except Exception as e:
                errors.append(f"{f.name}: {e}")
        self._save()
        ok = indexed > 0 or not errors
        return {"ok": ok, "files": indexed, "chunks": chunks, "errors": errors[:10], "truncated": truncated,
                **({} if ok else {"error": errors[0]})}

    def query(self, search_query: str, top_k: int = 3) -> list[dict[str, Any]]:
        terms = set(_tokens(search_query))
        with self._lock:
            if len(self._counts) != len(self._chunks):   # an index run is in progress
                self._counts = [Counter(_tokens(c["content"])) for c in self._chunks]
            chunks, counts = list(self._chunks), list(self._counts)
        if not chunks or not terms:
            return []
        lengths = [sum(c.values()) for c in counts]
        avg = sum(lengths) / len(lengths) or 1.0
        scores = [0.0] * len(chunks)
        for term in terms:
            df = sum(1 for c in counts if term in c)
            if not df:
                continue
            idf = math.log(1 + (len(chunks) - df + 0.5) / (df + 0.5))
            for i, c in enumerate(counts):
                tf = c.get(term, 0)
                if tf:
                    scores[i] += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * lengths[i] / avg))
        top = max(scores) or 1.0
        final = [s / top for s in scores]
        if any("vector" in c for c in chunks):
            qv = _embed([search_query])
            if qv:
                final = [0.5 * s + 0.5 * max(0.0, _cosine(qv[0], c["vector"])) if "vector" in c else 0.5 * s
                         for s, c in zip(final, chunks)]
        ranked = sorted(range(len(chunks)), key=lambda i: final[i], reverse=True)[:max(1, top_k)]
        return [{"source": chunks[i]["source"], "content": chunks[i]["content"], "score": round(final[i], 4),
                 "metadata": chunks[i].get("metadata", {})} for i in ranked if final[i] > 0]

    def list_sources(self) -> list[dict[str, Any]]:
        with self._lock:
            tally = Counter(c["source"] for c in self._chunks)
        return [{"source": s, "chunks": n} for s, n in sorted(tally.items())]

    def remove_source(self, source: str) -> bool:
        with self._lock:
            kept = [c for c in self._chunks if c["source"] != source]
            if len(kept) == len(self._chunks):
                return False
            self._chunks = kept
            self._save()
            return True

    def clear(self) -> None:
        with self._lock:
            self._chunks = []
            self._save()


_local_rag: LocalVectorRAG | None = None
_init_lock = threading.Lock()


def get_local_rag() -> LocalVectorRAG:
    global _local_rag
    with _init_lock:
        if _local_rag is None:
            _local_rag = LocalVectorRAG()
        return _local_rag
