"""
memory/conversations.py — chats that survive a restart.

Each stored event is what the dashboard shows: a message, or something learned.
The current conversation is the most recently updated one. An empty one is not
stored, so "New conversation" leaves nothing behind.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from memory import archive
from memory.db import get_db

_lock = threading.RLock()


class Conversations:
    def __init__(self) -> None:
        row = get_db().one("SELECT id FROM conversations ORDER BY updated DESC, id DESC LIMIT 1")
        self.current: int | None = row["id"] if row else None

    def add(self, event: dict[str, Any]) -> None:
        now = time.time()
        with _lock, get_db().write() as db:
            if self.current is None:
                self.current = db.execute("INSERT INTO conversations(started, updated) VALUES (?,?)", (now, now)).lastrowid
            db.execute("INSERT INTO messages(conversation_id, event) VALUES (?,?)",
                       (self.current, json.dumps(event, ensure_ascii=False, default=str)))
            title = " ".join(str(event.get("text", "")).split())[:80] if event.get("speaker") == "user" else ""
            db.execute("UPDATE conversations SET updated=?, title=CASE title WHEN '' THEN ? ELSE title END WHERE id=?",
                       (now, title, self.current))

    def items(self, limit: int = 200) -> list[dict[str, Any]]:
        """The newest events of the current conversation, oldest first."""
        rows = get_db().all("SELECT event FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (self.current, limit))
        return [json.loads(r["event"]) for r in reversed(rows)]

    def start_new(self) -> None:
        with _lock:
            self.current = None

    def open(self, conversation_id: int) -> bool:
        with _lock, get_db().write() as db:
            found = db.execute("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conversation_id)).rowcount
            if found:
                self.current = conversation_id
            return bool(found)

    def pin(self, conversation_id: int, pinned: bool) -> bool:
        """A pinned chat is never archived."""
        with get_db().write() as db:
            return bool(db.execute("UPDATE conversations SET pinned=? WHERE id=?", (pinned, conversation_id)).rowcount)

    def restore(self, archive_id: int) -> bool:
        with _lock:
            found = archive.restore(archive_id)
            if found is not None:
                self.current = found
            return found is not None

    def delete(self, conversation_id: int) -> bool:
        archive.delete(conversation_id=conversation_id)   # deleting a chat deletes its copy too
        with _lock, get_db().write() as db:
            found = db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,)).rowcount
            if found and self.current == conversation_id:
                self.current = None
            return bool(found)

    def search(self, text: str = "", limit: int = 50) -> list[dict[str, Any]]:
        """Past conversations, newest first. `text` must appear in something either side said."""
        pattern = "%" + text.strip().replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
        rows = get_db().all(
            "SELECT id, title, updated, pinned, (SELECT count(*) FROM messages WHERE conversation_id=c.id) AS messages "
            "FROM conversations c WHERE EXISTS (SELECT 1 FROM messages WHERE conversation_id=c.id "
            r"AND json_extract(event, '$.text') LIKE ? ESCAPE '\') ORDER BY updated DESC, id DESC LIMIT ?", (pattern, limit))
        return [{**dict(r), "title": r["title"] or "Untitled", "current": r["id"] == self.current} for r in rows]
