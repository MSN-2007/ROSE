"""Old chats: copied, checked, and only then removed."""
from __future__ import annotations

import gzip
import json
import time

import pytest

from actions.trace_logger import get_trace_logger
from memory import archive
from memory.conversations import Conversations
from memory.db import get_db

DAY = archive.DAY


@pytest.fixture
def chats() -> Conversations:
    """An old chat about a calculator, and a newer one that is open."""
    c = Conversations()
    c.add({"type": "log", "speaker": "user", "text": "Hello, set up the project"})
    c.add({"type": "log", "speaker": "rose", "text": "Ready. Use token=abcdef123456 to sign in."})
    c.add({"type": "log", "speaker": "user", "text": "Make the tip calculator round up, except below 5 euro"})
    log = get_trace_logger()
    run = log.start_run("Make the tip calculator round up")
    log.log_tool_call("edit_code", {"path": "tip.py"}, "saved", 0.1, run_id=run)
    log.log_tool_call("run_command", {"command": "pytest"}, "1 failed", 0.1, status="error", run_id=run)
    log.finish_run(run, "stopped", "Half done")
    c.add({"type": "log", "speaker": "rose", "text": "It rounds up now. One test still fails."})
    c.start_new()
    c.add({"type": "log", "speaker": "user", "text": "Something new"})
    return c


def _age(days: float, title: str = "Hello%") -> None:
    with get_db().write() as db:
        db.execute("UPDATE conversations SET updated=? WHERE title LIKE ?", (time.time() - days * DAY, title))


def _titles(c: Conversations) -> list[str]:
    return [x["title"] for x in c.search()]


def _files() -> list:
    return sorted(archive._folder().glob("*")) if archive._folder().exists() else []


def test_a_chat_is_copied_first_and_removed_a_week_later(chats):
    _age(50)
    assert archive.run()["copied"] == 0 and not _files()
    _age(400)       # the computer was off for a year: still no removal without a copy that has aged
    first = archive.run()
    assert (first["copied"], first["removed"], first["problems"]) == (1, 0, [])
    assert len(_titles(chats)) == 2 and archive.search() == []
    assert archive.run(time.time() + 6 * DAY)["removed"] == 0
    assert archive.run(time.time() + 8 * DAY)["removed"] == 1
    assert _titles(chats) == ["Something new"]
    [kept] = archive.search()
    assert kept["title"].startswith("Hello") and archive.search("BELOW 5 euro") and not archive.search("pancakes")
    # The note leads with where it stopped, and says what is unfinished.
    note = kept["handoff"]
    assert note.index("Last request: Make the tip") < note.index("First request: Hello")
    assert "Files changed: tip.py" in note and "Tools that failed: run_command" in note and "not finished" in note


def test_copies_are_private_complete_and_hold_no_secrets(chats):
    _age(100)
    archive.run()
    [file] = _files()
    chat = json.loads(gzip.decompress(file.read_bytes()))
    assert [len(chat["messages"]), len(chat["runs"][0]["steps"])] == [4, 2]
    assert "abcdef123456" not in json.dumps(chat) and "•••" in chat["messages"][1]["text"]
    import os
    if os.name != "nt":
        assert file.stat().st_mode & 0o077 == 0


def test_nothing_is_removed_when_the_copy_fails(chats, monkeypatch):
    _age(100)
    monkeypatch.setattr(archive.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    report = archive.run()
    assert report["copied"] == report["removed"] == 0 and "disk full" in report["problems"][0]
    assert len(_titles(chats)) == 2 and not _files()
    now = time.time()
    assert not archive.due(now + 60) and archive.due(now + archive.RETRY_SECONDS + 5)
    monkeypatch.undo()


def test_a_damaged_copy_is_made_again_while_the_chat_is_still_here(chats):
    _age(100)
    archive.run()
    _files()[0].write_bytes(b"broken")
    later = archive.run(time.time() + 8 * DAY)
    assert (later["copied"], later["removed"]) == (1, 0) and len(_titles(chats)) == 2
    assert archive.run(time.time() + 16 * DAY)["removed"] == 1


def test_a_damaged_archive_is_reported(chats):
    _age(100)
    archive.run()
    archive.run(time.time() + 8 * DAY)
    _files()[0].unlink()
    assert "missing" in archive.run()["problems"][0]
    [row] = archive.search("tip calculator")     # still found through its note
    with pytest.raises(ValueError, match="missing"):
        archive.restore(row["id"])
    assert archive.search()


def test_pinned_open_and_continued_chats_stay(chats):
    _age(400)
    _age(300, "Something%")
    pinned = next(c["id"] for c in chats.search() if c["title"].startswith("Hello"))
    assert chats.pin(pinned, True)
    assert archive.run()["copied"] == 0
    chats.pin(pinned, False)
    archive.run()
    chats.open(pinned)
    chats.add({"type": "log", "speaker": "user", "text": "One more thing"})
    _age(299, "Something%")
    assert archive.run(time.time() + 8 * DAY)["removed"] == 0


def test_too_many_chats_are_archived_too(chats, monkeypatch):
    monkeypatch.setattr(archive, "KEEP_CHATS", 1)
    assert archive.run()["copied"] == 1
    assert archive.run(time.time() + 8 * DAY)["removed"] == 1 and archive.search()


def test_restoring_brings_everything_back(chats):
    _age(100)
    archive.run()
    archive.run(time.time() + 8 * DAY)
    assert chats.restore(archive.search()[0]["id"]) and not _files() and archive.search() == []
    assert [e["text"] for e in chats.items()][-1] == "It rounds up now. One test still fails."
    [run] = get_trace_logger().get_runs()
    assert [s["tool_name"] for s in run["steps"]] == ["edit_code", "run_command"] and run["reply"] == "Half done"
    assert not chats.restore(999)


def test_deleting_a_chat_deletes_its_copy(chats):
    _age(100)
    archive.run()
    chats.delete(next(c["id"] for c in chats.search() if c["title"].startswith("Hello")))
    assert not _files() and not get_db().all("SELECT 1 FROM archives")


def test_rose_can_look_back(chats):
    from core.tool_dispatcher import ToolDispatcher
    ask = {"query": "tip calculator rounding below euro"}
    live = archive.recall(ask["query"])
    assert "Files changed: tip.py" in live and "except below 5 euro" in live and "may have changed" in live
    _age(100)
    archive.run()
    archive.run(time.time() + 8 * DAY)
    assert "except below 5 euro" in ToolDispatcher(None, None).run("recall_chats", ask)
    assert archive.recall("pancakes") == "No past chat matches that."


def test_archive_over_the_api(server, local):
    server.conversations.add({"type": "log", "speaker": "user", "text": "Hello"})
    server.conversations.start_new()
    server.conversations.add({"type": "log", "speaker": "user", "text": "New"})
    _age(100, "Hello")
    archive.run()
    archive.run(time.time() + 8 * DAY)
    data = local.get("/api/conversations").json()
    assert [c["title"] for c in data["conversations"]] == ["New"] and data["archive"]["problems"] == [] and data["chat_days"] == 90
    assert local.post(f"/api/conversations/{data['conversations'][0]['id']}/pin", json={"pinned": True}).json()["ok"]
    [old] = data["archived"]
    assert local.post(f"/api/archives/{old['id']}/restore").json()["ok"] and server.conversations.items()[0]["text"] == "Hello"
    assert local.delete(f"/api/archives/{old['id']}").json() == {"ok": False}
    assert local.post("/api/settings", json={"chat_days": 2}).status_code == 400
    assert local.post("/api/settings", json={"chat_days": 30}).json()["ok"] and archive.chat_days() == 30
