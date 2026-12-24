"""The database, past conversations, runs, the app log and the document index."""
import json
import logging
import sqlite3

import pytest

from actions.trace_logger import get_trace_logger
from memory.conversations import Conversations
from memory.db import Database, get_db


def test_old_json_files_are_imported_once(tmp_path):
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "agent_traces.json").write_text(json.dumps([{
        "trace_id": "a", "tool_name": "ocr", "parameters": {"path": "x"}, "result": "hi", "latency_ms": 5,
        "status": "success", "tier": 0, "timestamp": "2026-01-01T00:00:00+00:00"}]))
    (folder / "knowledge_index.json").write_text(json.dumps([
        {"id": "1", "source": "n.md", "content": "Prune roses in winter", "metadata": {}, "vector": [1.0, 0.5]}]))
    (folder / "security_audit.json").write_text("{ not json")
    db = Database(folder / "rose.db")
    assert db.one("SELECT tool_name FROM steps")["tool_name"] == "ocr"
    assert db.one("SELECT count(*) AS n FROM chunks_fts WHERE chunks_fts MATCH 'rose'")["n"] == 1
    assert db.one("SELECT length(vector) AS n FROM chunks")["n"] == 8
    assert (folder / "agent_traces.json.imported").exists() and (folder / "security_audit.json").exists()
    db.close()
    again = Database(folder / "rose.db")
    assert again.one("SELECT count(*) AS n FROM steps")["n"] == 1
    again.close()


def test_a_damaged_database_is_set_aside(tmp_path):
    path = tmp_path / "d" / "rose.db"
    path.parent.mkdir()
    path.write_bytes(b"this is not a database" * 200)
    db = Database(path)
    assert db.all("SELECT * FROM runs") == []
    assert any("damaged" in f.name for f in path.parent.iterdir())
    db.close()


def test_a_failed_write_changes_nothing():
    with pytest.raises(sqlite3.IntegrityError), get_db().write() as db:
        db.execute("INSERT INTO audit(action_id, entry) VALUES ('x', '{}')")
        db.execute("INSERT INTO audit(action_id, entry) VALUES (NULL, '{}')")
    assert get_db().one("SELECT count(*) AS n FROM audit")["n"] == 0


def test_conversations_survive_a_restart_and_can_be_found_and_deleted():
    first = Conversations()
    first.add({"type": "log", "speaker": "user", "text": "Plan a trip to Goa"})
    first.add({"type": "log", "speaker": "rose", "text": "Beaches are 100% worth it."})
    assert [e["text"] for e in Conversations().items()] == ["Plan a trip to Goa", "Beaches are 100% worth it."]
    old, gone = first.current, get_trace_logger().start_run("Plan a trip to Goa")
    get_trace_logger().log_tool_call("web_search", {"query": "Goa"}, "sand", 0.1, run_id=gone)
    first.start_new()
    assert first.items() == []
    first.add({"type": "log", "speaker": "user", "text": "Fix my code"})
    kept = get_trace_logger().start_run("Fix my code")
    assert [c["title"] for c in first.search()] == ["Fix my code", "Plan a trip to Goa"]
    assert [c["title"] for c in first.search("100%")] == ["Plan a trip to Goa"]
    assert first.search("speaker") == [] and first.search("_") == []
    assert first.open(old) and first.items()[0]["text"] == "Plan a trip to Goa"
    assert first.delete(old) and first.current is None and not first.open(old)
    assert not get_db().all("SELECT 1 FROM messages WHERE conversation_id=?", (old,))
    assert [r["id"] for r in get_trace_logger().get_runs()] == [kept] and not get_trace_logger().get_recent_traces()


def test_folder_reindex_only_touches_what_changed(tmp_path, monkeypatch):
    from actions import local_rag
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("The bakery opens at seven.")
    (docs / "b.md").write_text("The gym closes at ten.")
    rag = local_rag.get_local_rag()
    assert rag.index_path(str(docs))["files"] == 2
    (docs / "a.md").write_text("The bakery now opens at eight in the morning.")
    (docs / "b.md").unlink()
    res = rag.index_path(str(docs))
    assert (res["files"], res["unchanged"], res["removed"]) == (1, 0, 1)
    assert rag.index_path(str(docs))["unchanged"] == 1
    assert "eight" in rag.query('when does the "bakery" open? AND NOT (')[0]["content"] and not rag.query("gym")


def test_search_by_meaning(monkeypatch):
    from actions import local_rag
    from memory.config_manager import update_config
    update_config({"embed_model": "test"})
    monkeypatch.setattr(local_rag, "_embed", lambda texts: [[1.0, 0.0] if "car" in t or "vehicle" in t else [0.0, 1.0] for t in texts])
    rag = local_rag.get_local_rag()
    rag.index_text("car", "The car needs new tyres.")
    rag.index_text("cake", "Bake the cake slowly.")
    assert [h["source"] for h in rag.query("vehicle")] == ["car"]


def test_unreadable_memory_is_kept(isolated):
    from memory.memory_manager import load_memory, remember
    (isolated / "long_term.json").write_text('{"identity": {"name"')
    remember("tea", "oolong", "preferences")
    assert load_memory()["preferences"]["tea"]["value"] == "oolong"
    assert next(isolated.glob("long_term.json.damaged-*")).read_text() == '{"identity": {"name"'


def test_runs_filter_and_clear():
    log = get_trace_logger()
    good, bad = log.start_run("fine"), log.start_run("broken")
    log.log_tool_call("ocr", {"path": "a", "api_key": "hunter2"}, "ok", 0.1, run_id=good)
    log.log_tool_call("ocr", {}, "no file", 0.1, status="error", run_id=bad)
    log.finish_run(good, "done", "All good.", 1.5)
    log.finish_run(bad, "done")
    assert [r["request"] for r in log.get_runs(problems_only=True)] == ["broken"]
    assert next(r for r in log.get_runs() if r["id"] == good)["steps"][0]["parameters"]["api_key"] == "•••"
    log.clear()
    assert log.get_runs() == [] and log.get_recent_traces() == []


def test_app_log_masks_secrets(tmp_path, monkeypatch):
    from core import logs
    assert "abcdef123456" not in logs.mask("Authorization: Bearer abcdef123456") + logs.mask('{"api_key": "abcdef123456"}')
    assert logs.mask("sk-ant-abcdefghijkl failed") == "••• failed" and logs.mask("7 tokens: fine") == "7 tokens: fine"
    monkeypatch.setattr(logs, "LOG_FILE", tmp_path / "rose.log")
    logs.LOG_FILE.write_text("2026-01-01 00:00:00,000 INFO a: x\n2026-01-01 00:00:00,000 ERROR a: y\n")
    assert len(logs.recent_lines()) == 2 and logs.recent_lines(problems_only=True)[0].endswith("y")


def test_chats_saved_in_the_same_instant_stay_in_order(monkeypatch):
    import memory.conversations as c
    monkeypatch.setattr(c.time, "time", lambda: 1_800_000_000.0)   # Windows' clock moves in steps
    chats = Conversations()
    for text in ("one", "two", "three"):
        chats.start_new()
        chats.add({"type": "log", "speaker": "user", "text": text})
    assert [x["title"] for x in chats.search()] == ["three", "two", "one"]
