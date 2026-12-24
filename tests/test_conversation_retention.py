"""Tests for automatic 90-day conversation and session pruning."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import memory.memory_manager as mm


def test_conversation_turns_auto_prune_after_90_days() -> None:
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    old_ts = (now - timedelta(days=91)).isoformat()
    edge_keep_ts = (now - timedelta(days=89)).isoformat()
    recent_ts = now.isoformat()

    mm.CONVERSATION_LOG_PATH.write_text(
        json.dumps([
            {"timestamp": old_ts, "speaker": "user", "text": "91 days ago"},
            {"timestamp": edge_keep_ts, "speaker": "user", "text": "89 days ago"},
            {"timestamp": recent_ts, "speaker": "ROSE", "text": "today"},
        ]),
        encoding="utf-8",
    )

    result = mm.prune_old_conversations(retention_days=90, now=now)
    assert result["pruned_turns"] == 1
    assert result["retention_days"] == 90

    remaining = mm.load_conversations(retention_days=90, now=now)
    assert [t["text"] for t in remaining] == ["89 days ago", "today"]


def test_append_conversation_turn_prunes_stale_entries() -> None:
    stale_ts = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
    mm.CONVERSATION_LOG_PATH.write_text(
        json.dumps([{"timestamp": stale_ts, "speaker": "user", "text": "expired"}]),
        encoding="utf-8",
    )

    mm.append_conversation_turn("user", "fresh message")
    remaining = mm.load_conversations()
    assert len(remaining) == 1
    assert remaining[0]["text"] == "fresh message"


def test_expired_sessions_pruned_and_skipped_on_pop() -> None:
    now = datetime.now(timezone.utc)
    old_date = (now - timedelta(days=95)).strftime("%Y-%m-%d")
    fresh_date = (now - timedelta(days=10)).strftime("%Y-%m-%d")

    mm.MEMORY_PATH.write_text(
        json.dumps({
            "identity": {},
            "preferences": {},
            "projects": {},
            "relationships": {},
            "wishes": {},
            "notes": {},
            "sessions": [
                {"date": old_date, "summary": "Very old session"},
                {"date": fresh_date, "summary": "Recent session"},
            ],
        }),
        encoding="utf-8",
    )

    entry = mm.pop_last_session()
    assert entry is not None
    assert entry["summary"] == "Recent session"

    # Next pop should return None because the 95-day-old session was auto-pruned
    assert mm.pop_last_session() is None
