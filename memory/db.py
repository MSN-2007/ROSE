"""
memory/db.py — ROSE's local database (memory/rose.db, SQLite).

Holds everything that grows: conversations, requests and their steps, the
approval log and the document index. Small files a person may want to read or
edit (config, long_term.json, lessons.json, scheduled_tasks.json) stay JSON.

One connection is shared behind a lock. WAL mode means a crash or power cut
loses at most the write in progress, never the file. Schema changes are the
numbered steps in _MIGRATIONS: append a step, never edit an old one.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).resolve().parent / "rose.db"

_MIGRATIONS = [
    """
    CREATE TABLE conversations (
        id INTEGER PRIMARY KEY, started REAL NOT NULL, updated REAL NOT NULL, title TEXT NOT NULL DEFAULT '');
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        event TEXT NOT NULL);
    CREATE INDEX messages_by_conversation ON messages(conversation_id, id);

    CREATE TABLE runs (
        id TEXT PRIMARY KEY, conversation_id INTEGER REFERENCES conversations(id) ON DELETE CASCADE,
        started REAL NOT NULL, source TEXT NOT NULL, request TEXT NOT NULL,
        status TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '', skill TEXT NOT NULL DEFAULT '', seconds REAL NOT NULL DEFAULT 0);
    CREATE INDEX runs_by_time ON runs(started);
    CREATE INDEX runs_by_conversation ON runs(conversation_id);
    CREATE TABLE steps (
        id INTEGER PRIMARY KEY, trace_id TEXT NOT NULL, run_id TEXT REFERENCES runs(id) ON DELETE CASCADE,
        timestamp TEXT NOT NULL, tool_name TEXT NOT NULL, parameters TEXT NOT NULL, result TEXT NOT NULL,
        latency_ms REAL NOT NULL, status TEXT NOT NULL, tier INTEGER NOT NULL);
    CREATE INDEX steps_by_run ON steps(run_id);

    CREATE TABLE audit (id INTEGER PRIMARY KEY, action_id TEXT NOT NULL, entry TEXT NOT NULL);

    CREATE TABLE sources (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, mtime REAL NOT NULL DEFAULT 0, size INTEGER NOT NULL DEFAULT 0,
        embed_model TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}');
    CREATE TABLE chunks (
        id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
        content TEXT NOT NULL, vector BLOB);
    CREATE INDEX chunks_by_source ON chunks(source_id);
    CREATE VIRTUAL TABLE chunks_fts USING fts5(content, content='chunks', content_rowid='id', tokenize='porter unicode61');
    CREATE TRIGGER chunks_added AFTER INSERT ON chunks BEGIN
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content); END;
    CREATE TRIGGER chunks_removed AFTER DELETE ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content); END;
    """,
    # Paired phones. Only a hash is kept, so a copy of this file can't be used to sign in.
    "CREATE TABLE devices (token_hash TEXT PRIMARY KEY, added REAL NOT NULL)",
    # Old chats, kept as checked files in memory/archive. conversation_id is set while the chat itself is still here.
    """
    ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE archives (
        id INTEGER PRIMARY KEY, conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
        title TEXT NOT NULL, handoff TEXT NOT NULL, updated REAL NOT NULL, messages INTEGER NOT NULL,
        created REAL NOT NULL, file TEXT NOT NULL, sha256 TEXT NOT NULL);
    CREATE INDEX archives_by_conversation ON archives(conversation_id);
    CREATE TABLE notes (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    # Study cards, and which model answered a request.
    """
    CREATE TABLE cards (
        id INTEGER PRIMARY KEY, deck TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
        due REAL NOT NULL, days REAL NOT NULL DEFAULT 0, ease REAL NOT NULL DEFAULT 2.5,
        reviews INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX cards_by_due ON cards(due);
    ALTER TABLE runs ADD COLUMN engine TEXT NOT NULL DEFAULT '';
    """,
]

# Newest rows kept per table; older ones are removed when ROSE starts. Old chats go through memory/archive.py instead.
_KEEP = {"runs": ("started", 3000), "steps": ("id", 15000), "audit": ("id", 5000)}


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = self._open()
        except sqlite3.DatabaseError as e:
            if isinstance(e, sqlite3.OperationalError):
                raise   # locked, full disk or no permission: the file itself may be fine
            aside = path.with_name(f"{path.name}.damaged-{int(time.time())}")
            logger.error("The database can't be read (%s). It was moved to %s and a new one started.", e, aside.name)
            os.replace(path, aside)
            for suffix in ("-wal", "-shm"):
                path.with_name(path.name + suffix).unlink(missing_ok=True)
            self._conn = self._open()

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None, timeout=15)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")   # deleted chats are overwritten, not just unlinked
            os.chmod(self.path, 0o600)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(_MIGRATIONS[version:], version + 1):
                conn.executescript(f"BEGIN IMMEDIATE;{script};PRAGMA user_version={number};COMMIT;")
            if version == 0:
                _import_json(conn, self.path.parent)
            for table, (order, keep) in _KEEP.items():
                conn.execute(f"DELETE FROM {table} WHERE rowid NOT IN "
                             f"(SELECT rowid FROM {table} ORDER BY {order} DESC LIMIT {keep})")
            return conn
        except BaseException:
            conn.close()
            raise

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """A transaction: everything inside is saved together, or not at all."""
        with self._lock:
            if self._conn.in_transaction:   # nested: the outer block commits
                yield self._conn
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def all(self, sql: str, params: Any = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: Any = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def prune_by_age(
        self,
        conversation_days: int = 90,
        run_days: int = 30,
        now_ts: float | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Age-based retention pruning for SQLite (`rose.db`).
        - Deletes `runs` older than `run_days` (cascades to linked `steps`).
        - Deletes orphan `steps` whose ISO timestamp is older than `run_days`.
        - Does NOT delete `conversations` directly: `memory/archive.py` is the sole
          owner of conversation archiving/removal (copy -> verify -> 7-day buffer -> delete).
        - Keeps `audit` row-capped via `_KEEP`.
        Returns counts plus distilled step aggregates so callers can update `trace_summaries.json`.
        """
        from datetime import datetime, timezone

        ref_ts = float(now_ts if now_ts is not None else time.time())
        run_cutoff = ref_ts - (run_days * 86400)
        step_cutoff_iso = datetime.fromtimestamp(run_cutoff, tz=timezone.utc).isoformat()

        with self._lock:
            run_ids = [
                r["id"] for r in self._conn.execute(
                    "SELECT id FROM runs WHERE started < ?", (run_cutoff,)
                ).fetchall()
            ]

            step_rows: list[sqlite3.Row]
            if run_ids:
                ph = ",".join("?" for _ in run_ids)
                step_rows = self._conn.execute(
                    f"SELECT id, tool_name, status, latency_ms, timestamp FROM steps "
                    f"WHERE run_id IN ({ph}) OR (run_id IS NULL AND timestamp < ?)",
                    (*run_ids, step_cutoff_iso),
                ).fetchall()
            else:
                step_rows = self._conn.execute(
                    "SELECT id, tool_name, status, latency_ms, timestamp FROM steps "
                    "WHERE run_id IS NULL AND timestamp < ?",
                    (step_cutoff_iso,),
                ).fetchall()

            step_ids = [r["id"] for r in step_rows]
            distilled: list[dict[str, Any]] = [
                {
                    "tool_name": str(r["tool_name"]),
                    "status": str(r["status"]),
                    "latency_ms": float(r["latency_ms"] or 0.0),
                    "timestamp": str(r["timestamp"]),
                }
                for r in step_rows
            ]

            if not dry_run and (run_ids or step_ids):
                with self.write() as conn:
                    if step_ids:
                        ph = ",".join("?" for _ in step_ids)
                        conn.execute(f"DELETE FROM steps WHERE id IN ({ph})", step_ids)
                    if run_ids:
                        ph = ",".join("?" for _ in run_ids)
                        conn.execute(f"DELETE FROM runs WHERE id IN ({ph})", run_ids)

        return {
            "dry_run": dry_run,
            "conversation_days": conversation_days,
            "run_days": run_days,
            "pruned_conversations": 0,
            "pruned_messages": 0,
            "pruned_runs": len(run_ids),
            "pruned_steps": len(step_ids),
            "distilled_steps": distilled,
        }


def _import_json(conn: sqlite3.Connection, folder: Path) -> None:
    """Bring in the JSON files earlier versions used, then rename each to *.imported."""
    from array import array

    def traces(rows: list[dict[str, Any]]) -> None:
        for t in rows:
            conn.execute("INSERT INTO steps(trace_id, timestamp, tool_name, parameters, result, latency_ms, status, tier)"
                         " VALUES (?,?,?,?,?,?,?,?)",
                         (t["trace_id"], t["timestamp"], t["tool_name"], json.dumps(t.get("parameters") or {}, default=str),
                          str(t.get("result", "")), t.get("latency_ms", 0), t.get("status", "success"), t.get("tier", 0)))

    def audit(rows: list[dict[str, Any]]) -> None:
        for e in rows:
            conn.execute("INSERT INTO audit(action_id, entry) VALUES (?,?)", (str(e.get("id", "")), json.dumps(e, default=str)))

    def knowledge(rows: list[dict[str, Any]]) -> None:
        for c in rows:
            conn.execute("INSERT OR IGNORE INTO sources(name, metadata) VALUES (?,?)",
                         (c["source"], json.dumps(c.get("metadata") or {}, default=str)))
            source = conn.execute("SELECT id FROM sources WHERE name=?", (c["source"],)).fetchone()[0]
            vector = array("f", c["vector"]).tobytes() if c.get("vector") else None
            conn.execute("INSERT INTO chunks(source_id, content, vector) VALUES (?,?,?)", (source, c["content"], vector))

    for name, load in (("agent_traces.json", traces), ("security_audit.json", audit), ("knowledge_index.json", knowledge)):
        old = folder / name
        if not old.is_file():
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            rows = json.loads(old.read_text(encoding="utf-8"))
            load(rows)
            conn.execute("COMMIT")
            os.replace(old, old.with_name(name + ".imported"))
            logger.info("Imported %d entries from %s", len(rows), name)
        except Exception as e:   # one unreadable file must not stop ROSE from starting
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            logger.error("Could not import %s, so it was left as it is: %s", name, e)


_db: Database | None = None
_open_lock = threading.Lock()


def get_db() -> Database:
    global _db
    with _open_lock:
        if _db is None or _db.path != DB_PATH:
            _db = Database(DB_PATH)
        return _db


def read_note(name: str, default: Any) -> Any:
    """A small value kept between runs, such as the grocery list."""
    row = get_db().one("SELECT value FROM notes WHERE name=?", (name,))
    return json.loads(row["value"]) if row else default


def keep_note(name: str, value: Any) -> None:
    with get_db().write() as db:
        db.execute("INSERT INTO notes(name, value) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                   (name, json.dumps(value, ensure_ascii=False)))
