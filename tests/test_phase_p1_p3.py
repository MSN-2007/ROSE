"""Isolated tests for rose.db step/run compaction, send_connector_message, WakeGate, and new SKILL.md playbooks."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import connectors.connector_manager as cm
import connectors.slack_connector as slack
import core.agent_skills as agent_skills
import core.wake_word as wake_word
import memory.db as db_mod
import memory.memory_architecture as ma


def test_wake_gate_transcript_fallback() -> None:
    gate = wake_word.WakeGate({"wake_word_enabled": True, "assistant_name": "ROSE"})
    assert gate.filter("random chatter") is None
    assert gate.filter("hey rose check status") == "check status"
    # Follow-up window stays briefly open right after wake phrase
    assert gate.filter("and open notes") == "and open notes"


def test_db_prune_by_age_compacts_runs_and_preserves_conversations_for_archive(isolated: Path) -> None:
    """
    Per memory/archive.py ownership, `prune_by_age()` compacts & deletes expired
    `runs`/`steps` (>30d) while leaving `conversations` untouched for `memory/archive.py`.
    """
    now_ts = time.time()
    old_95d = now_ts - (95 * 86400)
    old_40d = now_ts - (40 * 86400)
    fresh = now_ts - (2 * 86400)
    old_40d_iso = datetime.fromtimestamp(old_40d, tz=timezone.utc).isoformat()
    fresh_iso = datetime.fromtimestamp(fresh, tz=timezone.utc).isoformat()

    db = db_mod.get_db()
    with db.write() as conn:
        old_conv = conn.execute(
            "INSERT INTO conversations(started, updated, title) VALUES (?,?,?)",
            (old_95d, old_95d, "expired"),
        ).lastrowid
        fresh_conv = conn.execute(
            "INSERT INTO conversations(started, updated, title) VALUES (?,?,?)",
            (fresh, fresh, "recent"),
        ).lastrowid
        conn.execute("INSERT INTO messages(conversation_id, event) VALUES (?,?)", (old_conv, '{"text":"old"}'))
        conn.execute("INSERT INTO messages(conversation_id, event) VALUES (?,?)", (fresh_conv, '{"text":"new"}'))
        conn.execute(
            "INSERT INTO runs(id, conversation_id, started, source, request, status) VALUES (?,?,?,?,?,?)",
            ("run_old", fresh_conv, old_40d, "user", "old req", "done"),
        )
        conn.execute(
            "INSERT INTO runs(id, conversation_id, started, source, request, status) VALUES (?,?,?,?,?,?)",
            ("run_new", fresh_conv, fresh, "user", "new req", "done"),
        )
        conn.execute(
            "INSERT INTO steps(trace_id, run_id, timestamp, tool_name, parameters, result, latency_ms, status, tier)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("t1", "run_old", old_40d_iso, "web_search", "{}", "ok", 42.0, "success", 0),
        )
        conn.execute(
            "INSERT INTO steps(trace_id, run_id, timestamp, tool_name, parameters, result, latency_ms, status, tier)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("t2", "run_new", fresh_iso, "open_app", "{}", "ok", 10.0, "success", 1),
        )
        conn.execute("INSERT INTO audit(action_id, entry) VALUES (?,?)", ("a1", "{}"))

    preview = ma.run_memory_maintenance(now=datetime.fromtimestamp(now_ts, tz=timezone.utc), dry_run=True)
    db_prev = preview["tiers"]["database"]
    assert db_prev["pruned_conversations"] == 0
    assert db_prev["pruned_runs"] == 1
    assert db_prev["pruned_steps"] == 1

    applied = ma.run_memory_maintenance(now=datetime.fromtimestamp(now_ts, tz=timezone.utc), dry_run=False)
    db_res = applied["tiers"]["database"]
    assert db_res["ok"] is True
    assert db_res["pruned_conversations"] == 0
    assert db_res["pruned_runs"] == 1
    assert db_res["pruned_steps"] == 1
    # Conversations stay intact for memory/archive.py
    assert db.one("SELECT COUNT(*) AS c FROM conversations")["c"] == 2
    assert db.one("SELECT COUNT(*) AS c FROM messages")["c"] == 2
    assert db.one("SELECT COUNT(*) AS c FROM runs")["c"] == 1
    assert db.one("SELECT COUNT(*) AS c FROM steps")["c"] == 1
    assert db.one("SELECT COUNT(*) AS c FROM audit")["c"] == 1

    summary = json.loads((isolated / "trace_summaries.json").read_text(encoding="utf-8"))
    assert "web_search" in summary["tools"]
    assert summary["tools"]["web_search"]["calls"] >= 1


def test_send_connector_message_is_tier2_gated_without_double_approval(dispatcher: Any, broker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = cm.send_connector_message({"platform": "slack", "target": "C123", "text": "hi"})
    assert "Blocked" in blocked

    sent_calls: list[tuple[str | None, str]] = []

    def _fake_deliver(target: str | None, text: str) -> dict[str, Any]:
        sent_calls.append((target, text))
        return {"ok": True}

    monkeypatch.setattr(slack, "_deliver_message", _fake_deliver)

    out = dispatcher.run("send_connector_message", {"platform": "slack", "target": "C123", "text": "Deploy done"})
    assert dispatcher.last_status == "pending"
    assert "NOT DONE YET" in out
    assert sent_calls == []

    action_id = dispatcher.last_action_id
    approved = broker.approve_action(action_id, approver="test")
    assert approved["ok"] is True
    assert approved["action"]["status"] == "executed"
    assert sent_calls == [("C123", "Deploy done")]
    assert "Sent slack message" in str(approved["result"])


def test_new_library_playbooks_discover_and_match() -> None:
    names = {s["name"] for s in agent_skills.list_agent_skills()}
    assert {"hardware-tinker", "system-tune", "vault-and-memory"}.issubset(names)
    assert agent_skills.match_skill("scan my esp32 pinout wiring") == "hardware-tinker"
    assert agent_skills.match_skill("ram memory full which model fits vram") == "system-tune"
    assert agent_skills.match_skill("prune memory retention and obsidian vault") == "vault-and-memory"
