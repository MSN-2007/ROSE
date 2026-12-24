"""
actions/local_rag.py — local knowledge base over your own documents.

Hybrid search: SQLite full-text search (BM25, matching word endings) always, combined
with Ollama embeddings when "embed_model" is configured. Everything stays in
memory/rose.db. Indexing a folder again only reads the files that changed.
Searching is Tier 0; indexing is Tier 1 (it only writes the index).
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from memory.config_manager import load_api_keys
from memory.db import get_db

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".yaml", ".yml", ".html", ".tex", ".log",
            ".py", ".js", ".ts", ".java", ".c", ".cpp", ".go", ".rs", ".sql", ".sh"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".obsidian", ".trash"}
SKIP_NAMES = re.compile(r"^\.env|secret|credential|password|api_keys|id_rsa|\.pem$|\.key$", re.I)
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES = 2000
CHUNK_CHARS = 1000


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


def _match_query(text: str) -> str:
    """Any of the words, each quoted so search operators in the question are plain text."""
    words = dict.fromkeys(w.replace('"', "") for w in text.lower().split() if any(c.isalnum() for c in w))
    return " OR ".join(f'"{w}"' for w in list(words)[:40])


class LocalVectorRAG:
    def __init__(self) -> None:
        self._lock = threading.RLock()   # one indexing run at a time; searches are not held up

    def _replace(self, source: str, text: str, metadata: dict[str, Any] | None, mtime: float = 0, size: int = 0) -> int:
        """Store a source in one transaction, so a failure keeps the previous version."""
        parts = _chunk(text)
        vectors = _embed(parts) if parts else None
        model = str(load_api_keys().get("embed_model") or "") if vectors else ""
        with get_db().write() as db:
            db.execute("DELETE FROM sources WHERE name=?", (source,))
            if parts:
                source_id = db.execute("INSERT INTO sources(name, mtime, size, embed_model, metadata) VALUES (?,?,?,?,?)",
                                       (source, mtime, size, model, json.dumps(metadata or {}, default=str))).lastrowid
                db.executemany("INSERT INTO chunks(source_id, content, vector) VALUES (?,?,?)", [
                    (source_id, part, np.asarray(vec, dtype=np.float32).tobytes() if vec is not None else None)
                    for part, vec in zip(parts, vectors or [None] * len(parts))])
        return len(parts)

    def index_text(self, source_name: str, text: str, metadata: dict[str, Any] | None = None) -> int:
        """Index text under a name, replacing whatever that name held before."""
        with self._lock:
            return self._replace(source_name, text, metadata)

    @staticmethod
    def _files(root: Path) -> list[Path]:
        if root.is_file():
            return [root]
        found: list[Path] = []
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            found += [Path(folder) / n for n in names
                      if Path(n).suffix.lower() in TEXT_EXT | {".pdf", ".docx"} and not SKIP_NAMES.search(n)]
        return found

    def index_path(self, raw_path: str) -> dict[str, Any]:
        """Index a file, or every supported file under a folder. Unchanged files are skipped."""
        root = Path(raw_path).expanduser().resolve()
        if not root.exists():
            return {"ok": False, "error": f"Not found: {raw_path}"}
        files, indexed, unchanged, chunks, errors = self._files(root), 0, 0, 0, []
        model = str(load_api_keys().get("embed_model") or "")
        with self._lock:
            known = {r["name"]: r for r in get_db().all("SELECT name, mtime, size, embed_model FROM sources")}
            removed = self._forget_missing(root, known)
            for f in files[:MAX_FILES]:
                try:
                    stat, old = f.stat(), known.get(str(f))
                    if stat.st_size > MAX_FILE_BYTES:
                        raise ValueError("larger than 10 MB")
                    if old and (old["mtime"], old["size"], old["embed_model"]) == (stat.st_mtime, stat.st_size, model):
                        unchanged += 1
                        continue
                    added = self._replace(str(f), extract_text(f), None, stat.st_mtime, stat.st_size)
                    chunks += added
                    indexed += bool(added)
                except Exception as e:
                    errors.append(f"{f.name}: {e}")
        ok = indexed + unchanged > 0 or not errors
        return {"ok": ok, "files": indexed, "unchanged": unchanged, "removed": removed, "chunks": chunks,
                "errors": errors[:10], "truncated": len(files) > MAX_FILES, **({} if ok else {"error": errors[0]})}

    def _forget_missing(self, root: Path, known: dict[str, Any]) -> int:
        """Drop files that were deleted from a folder since it was last indexed."""
        gone = [n for n in known if Path(n).is_absolute() and root in Path(n).parents and not Path(n).exists()]
        with get_db().write() as db:
            db.executemany("DELETE FROM sources WHERE name=?", [(n,) for n in gone])
        return len(gone)

    def query(self, search_query: str, top_k: int = 3) -> list[dict[str, Any]]:
        match, top_k = _match_query(search_query), max(1, top_k)
        if not match:
            return []
        rows = get_db().all("SELECT rowid AS id, -bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH ? "
                            "ORDER BY score DESC LIMIT ?", (match, max(50, top_k)))
        best = max((r["score"] for r in rows), default=0) or 1.0
        scores = {r["id"]: r["score"] / best for r in rows}
        for chunk_id, similarity in self._similar(search_query, max(50, top_k)).items():
            scores[chunk_id] = 0.5 * scores.get(chunk_id, 0.0) + 0.5 * similarity
        ranked = [i for i in sorted(scores, key=scores.__getitem__, reverse=True) if scores[i] > 0][:top_k]
        found = {r["id"]: r for r in get_db().all(
            "SELECT c.id, c.content, s.name, s.metadata FROM chunks c JOIN sources s ON s.id=c.source_id "
            f"WHERE c.id IN ({','.join('?' * len(ranked))})", ranked)}
        return [{"source": found[i]["name"], "content": found[i]["content"], "score": round(scores[i], 4),
                 "metadata": json.loads(found[i]["metadata"])} for i in ranked if i in found]

    @staticmethod
    def _similar(text: str, limit: int) -> dict[int, float]:
        """Closest chunks by meaning, when embeddings are configured."""
        model = str(load_api_keys().get("embed_model") or "")
        if not model or not get_db().one("SELECT 1 FROM chunks WHERE vector IS NOT NULL LIMIT 1"):
            return {}
        vector = _embed([text])
        if not vector:
            return {}
        q = np.asarray(vector[0], dtype=np.float32)
        rows = get_db().all("SELECT id, vector FROM chunks WHERE length(vector)=?", (q.nbytes,))
        if not rows:
            return {}
        matrix = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
        similarity = matrix @ q / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(q) + 1e-9)
        return {rows[i]["id"]: float(similarity[i]) for i in np.argsort(-similarity)[:limit] if similarity[i] > 0}

    def list_sources(self) -> list[dict[str, Any]]:
        return [dict(r) for r in get_db().all("SELECT s.name AS source, count(c.id) AS chunks FROM sources s "
                                              "LEFT JOIN chunks c ON c.source_id=s.id GROUP BY s.id ORDER BY s.name")]

    def remove_source(self, source: str) -> bool:
        with get_db().write() as db:
            return bool(db.execute("DELETE FROM sources WHERE name=?", (source,)).rowcount)

    def clear(self) -> None:
        with get_db().write() as db:
            db.execute("DELETE FROM sources")


_local_rag: LocalVectorRAG | None = None
_init_lock = threading.Lock()


def get_local_rag() -> LocalVectorRAG:
    global _local_rag
    with _init_lock:
        if _local_rag is None:
            _local_rag = LocalVectorRAG()
        return _local_rag
