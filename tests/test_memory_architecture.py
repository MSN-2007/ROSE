"""Isolated tests for Project ROSE's 4-tier Memory Architecture & Retention/Pruning Engine."""
from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import actions.trace_logger as trace_logger
import memory.memory_architecture as ma
import memory.memory_manager as mm
import skills.catalog.hardware_controller as hw_ctrl
import skills.catalog.model_selector as model_sel

REF_NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def test_get_retention_policy_structure() -> None:
    policy = ma.get_retention_policy()
    assert policy["version"] == 1

    consts = policy["constants"]
    assert consts["conversation_retention_days"] == 90
    assert consts["stale_note_retention_days"] == 180
    assert consts["trace_retention_days"] == 30
    assert consts["feedback_log_retention_days"] == 90

    tiers = policy["tiers"]
    assert set(tiers.keys()) == {
        "tier_a_working",
        "tier_b_episodic",
        "tier_c_semantic",
        "tier_d_procedural",
    }
    assert tiers["tier_a_working"]["persistence"] == "ephemeral"
    assert tiers["tier_b_episodic"]["retention_days"] == 90
    assert tiers["tier_c_semantic"]["retention_days"] == 180
    assert set(tiers["tier_c_semantic"]["permanent_keys"]) == {"identity", "preferences"}
    assert tiers["tier_d_procedural"]["trace_retention_days"] == 30
    assert tiers["tier_d_procedural"]["feedback_log_retention_days"] == 90
    assert "skill_update_thresholds" in policy


def test_tier_b_conversation_and_session_90d_pruning(isolated: Path) -> None:
    old_ts = (REF_NOW - timedelta(days=95)).isoformat()
    recent_ts = (REF_NOW - timedelta(days=10)).isoformat()
    mm.CONVERSATION_LOG_PATH.write_text(
        json.dumps([
            {"timestamp": old_ts, "speaker": "user", "text": "expired turn"},
            {"timestamp": recent_ts, "speaker": "user", "text": "fresh turn"},
        ]),
        encoding="utf-8",
    )
    mm.MEMORY_PATH.write_text(
        json.dumps({
            **mm._empty_memory(),
            "sessions": [
                {"date": (REF_NOW - timedelta(days=100)).strftime("%Y-%m-%d"), "summary": "old session"},
                {"date": (REF_NOW - timedelta(days=5)).strftime("%Y-%m-%d"), "summary": "recent session"},
            ],
        }),
        encoding="utf-8",
    )

    preview = mm.prune_old_conversations(retention_days=90, now=REF_NOW, dry_run=True)
    assert preview["pruned_turns"] == 1
    assert preview["pruned_sessions"] == 1
    assert preview["dry_run"] is True
    assert len(json.loads(mm.CONVERSATION_LOG_PATH.read_text(encoding="utf-8"))) == 2

    applied = mm.prune_old_conversations(retention_days=90, now=REF_NOW, dry_run=False)
    assert applied["pruned_turns"] == 1
    assert applied["pruned_sessions"] == 1
    remaining_turns = json.loads(mm.CONVERSATION_LOG_PATH.read_text(encoding="utf-8"))
    assert [t["text"] for t in remaining_turns] == ["fresh turn"]
    remaining_sessions = json.loads(mm.MEMORY_PATH.read_text(encoding="utf-8"))["sessions"]
    assert [s["summary"] for s in remaining_sessions] == ["recent session"]


def test_tier_c_stale_notes_180d_pruning_preserves_identity_and_preferences(isolated: Path) -> None:
    old_date = (REF_NOW - timedelta(days=200)).strftime("%Y-%m-%d")
    fresh_date = (REF_NOW - timedelta(days=20)).strftime("%Y-%m-%d")

    mm.MEMORY_PATH.write_text(
        json.dumps({
            "identity": {"name": {"value": "Alex", "updated": old_date}},
            "preferences": {"theme": {"value": "dark", "updated": old_date}},
            "projects": {"rose": {"value": "local ai", "updated": old_date}},
            "relationships": {"sam": {"value": "teammate", "updated": old_date}},
            "notes": {
                "stale_note": {"value": "old reminder", "updated": old_date},
                "fresh_note": {"value": "recent reminder", "updated": fresh_date},
                "pinned_note": {"value": "keep forever", "updated": old_date, "pinned": True},
                "reinforced_note": {
                    "value": "revisited note",
                    "updated": old_date,
                    "reinforced_at": fresh_date,
                },
            },
            "wishes": {
                "stale_wish": {"value": "old wish", "updated": old_date},
                "fresh_wish": {"value": "new wish", "updated": fresh_date},
            },
        }),
        encoding="utf-8",
    )

    preview = mm.prune_stale_notes(retention_days=180, now=REF_NOW, dry_run=True)
    assert preview["pruned_notes"] == 1
    assert preview["pruned_wishes"] == 1
    assert preview["total_pruned"] == 2
    assert "stale_note" in mm.load_memory()["notes"]

    result = mm.prune_stale_notes(retention_days=180, now=REF_NOW, dry_run=False)
    assert result["pruned_notes"] == 1
    assert result["pruned_wishes"] == 1
    assert result["preserved_categories"] == ["identity", "preferences"]

    mem = mm.load_memory()
    assert "name" in mem["identity"]
    assert "theme" in mem["preferences"]
    assert "rose" in mem["projects"]
    assert "sam" in mem["relationships"]
    assert set(mem["notes"].keys()) == {"fresh_note", "pinned_note", "reinforced_note"}
    assert set(mem["wishes"].keys()) == {"fresh_wish"}


def test_tier_c_trim_to_limit_protects_permanent_categories() -> None:
    mem = mm._empty_memory()
    mem["identity"]["name"] = {"value": "Alex", "updated": "2020-01-01"}
    mem["preferences"]["editor"] = {"value": "neovim", "updated": "2020-01-01"}
    for i in range(120):
        mem["notes"][f"note_{i}"] = {"value": "x" * 300, "updated": f"2025-01-{(i % 28) + 1:02d}"}

    trimmed = mm._trim_to_limit(mem)
    assert "name" in trimmed["identity"]
    assert "editor" in trimmed["preferences"]
    assert len(trimmed["notes"]) < 120


def test_tier_d_trace_30d_compaction_and_pruning(isolated: Path) -> None:
    old_ts = (REF_NOW - timedelta(days=45)).isoformat()
    recent_ts = (REF_NOW - timedelta(days=5)).isoformat()

    ma.TRACES_FILE.write_text(
        json.dumps([
            {"tool_name": "web_search", "status": "success", "latency_ms": 120.0, "timestamp": old_ts},
            {"tool_name": "web_search", "status": "error", "latency_ms": 80.0, "timestamp": old_ts},
            {"tool_name": "create_skill", "status": "gated", "latency_ms": 10.0, "timestamp": old_ts},
            {"tool_name": "web_search", "status": "success", "latency_ms": 50.0, "timestamp": recent_ts},
        ]),
        encoding="utf-8",
    )

    preview = ma.prune_and_compact_traces(retention_days=30, now=REF_NOW, dry_run=True)
    assert preview["pruned_traces"] == 3
    assert preview["kept_traces"] == 1
    assert not (isolated / "trace_summaries.json").exists()

    applied = ma.prune_and_compact_traces(retention_days=30, now=REF_NOW, dry_run=False)
    assert applied["pruned_traces"] == 3
    assert applied["kept_traces"] == 1
    assert applied["compacted_tools"] == ["create_skill", "web_search"]

    remaining = json.loads(ma.TRACES_FILE.read_text(encoding="utf-8"))
    assert len(remaining) == 1
    assert remaining[0]["timestamp"] == recent_ts

    summary_file = isolated / "trace_summaries.json"
    assert summary_file.exists()
    summary = json.loads(summary_file.read_text(encoding="utf-8"))
    ws = summary["tools"]["web_search"]
    assert ws["calls"] == 2
    assert ws["successes"] == 1
    assert ws["errors"] == 1
    assert ws["avg_latency_ms"] == 100.0
    assert summary["tools"]["create_skill"]["gated"] == 1


def test_tier_d_procedural_feedback_90d_pruning(isolated: Path) -> None:
    old_ts = (REF_NOW - timedelta(days=120)).isoformat()
    recent_ts = (REF_NOW - timedelta(days=15)).isoformat()

    hw_ctrl.KB_FILE.write_text(
        json.dumps({
            "boards": {"esp32": {"pins": 38}},
            "feedback_log": [
                {"board": "esp32", "note": "old", "timestamp": old_ts},
                {"board": "esp32", "note": "recent", "timestamp": recent_ts},
            ],
        }),
        encoding="utf-8",
    )
    model_sel.BENCHMARK_FILE.write_text(
        json.dumps({
            "records": [
                {"model": "qwen2.5", "task": "code", "tokens_per_sec": 40.0, "rating": 5, "timestamp": old_ts},
                {"model": "qwen2.5", "task": "code", "tokens_per_sec": 60.0, "rating": 4, "timestamp": recent_ts},
            ],
        }),
        encoding="utf-8",
    )

    preview = ma.prune_procedural_feedback_logs(retention_days=90, now=REF_NOW, dry_run=True)
    assert preview["pruned_hardware_feedback"] == 1
    assert preview["pruned_benchmark_records"] == 1

    applied = ma.prune_procedural_feedback_logs(retention_days=90, now=REF_NOW, dry_run=False)
    assert applied["pruned_hardware_feedback"] == 1
    assert applied["pruned_benchmark_records"] == 1

    kb = json.loads(hw_ctrl.KB_FILE.read_text(encoding="utf-8"))
    assert kb["boards"] == {"esp32": {"pins": 38}}
    assert len(kb["feedback_log"]) == 1
    assert kb["feedback_log"][0]["note"] == "recent"

    bench = json.loads(model_sel.BENCHMARK_FILE.read_text(encoding="utf-8"))
    assert len(bench["records"]) == 1
    assert bench["archived_summary"]["qwen2.5::code"]["count"] == 1
    assert bench["archived_summary"]["qwen2.5::code"]["avg_tokens_per_sec"] == 40.0


def test_run_memory_maintenance_all_tiers_and_dry_run(isolated: Path) -> None:
    old_200d = (REF_NOW - timedelta(days=200)).strftime("%Y-%m-%d")
    old_100d = (REF_NOW - timedelta(days=100)).isoformat()
    old_40d = (REF_NOW - timedelta(days=40)).isoformat()

    mm.CONVERSATION_LOG_PATH.write_text(
        json.dumps([{"timestamp": old_100d, "speaker": "user", "text": "old"}]),
        encoding="utf-8",
    )
    mm.MEMORY_PATH.write_text(
        json.dumps({
            **mm._empty_memory(),
            "identity": {"name": {"value": "Alex", "updated": old_200d}},
            "notes": {"stale": {"value": "drop me", "updated": old_200d}},
            "sessions": [{"date": old_200d, "summary": "old session"}],
        }),
        encoding="utf-8",
    )
    ma.TRACES_FILE.write_text(
        json.dumps([{"tool_name": "cmd", "status": "success", "latency_ms": 12.0, "timestamp": old_40d}]),
        encoding="utf-8",
    )

    dry = ma.run_memory_maintenance(now=REF_NOW, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["totals"]["total_pruned"] == 4
    assert dry["tiers"]["tier_a_working"]["status"] == "ephemeral_in_memory"

    live = ma.run_memory_maintenance(now=REF_NOW, dry_run=False)
    assert live["dry_run"] is False
    assert live["totals"]["pruned_turns"] == 1
    assert live["totals"]["pruned_sessions"] == 1
    assert live["totals"]["pruned_notes"] == 1
    assert live["totals"]["pruned_traces"] == 1
    assert live["totals"]["total_pruned"] == 4
    assert mm.load_memory()["identity"]["name"]["value"] == "Alex"

    second = ma.run_memory_maintenance(now=REF_NOW, dry_run=False)
    assert second["totals"]["total_pruned"] == 0


def test_should_trigger_skill_update_contracts() -> None:
    stale = ma.should_trigger_skill_update({"total_runs": 4, "failures": 0, "days_since_last_used": 190})
    assert stale["should_update"] is True
    assert stale["action"] == "archive_candidate"
    assert stale["recommended_tier"] == 2

    chronic = ma.should_trigger_skill_update({"total_runs": 5, "failures": 4})
    assert chronic["should_update"] is True
    assert chronic["action"] == "archive_candidate"

    repair_recent = ma.should_trigger_skill_update({"total_runs": 4, "failures": 2, "recent_failures": 2})
    assert repair_recent["should_update"] is True
    assert repair_recent["action"] == "repair"
    assert repair_recent["recommended_tier"] == 2

    crystallize = ma.should_trigger_skill_update({"total_runs": 3, "failures": 0, "consecutive_successes": 3})
    assert crystallize["should_update"] is True
    assert crystallize["action"] == "crystallize"
    assert crystallize["recommended_tier"] == 1

    healthy = ma.should_trigger_skill_update({"total_runs": 2, "failures": 0, "consecutive_successes": 2})
    assert healthy["should_update"] is False
    assert healthy["action"] == "none"
    assert healthy["recommended_tier"] == 0


def test_headless_and_docs_present() -> None:
    root = Path(__file__).resolve().parent.parent
    tree = ast.parse((root / "memory" / "memory_architecture.py").read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert "ui" not in imported

    doc = root / "MEMORY_ARCHITECTURE.md"
    assert doc.is_file()
    text = doc.read_text(encoding="utf-8")
    for marker in ("Tier A", "Tier B", "Tier C", "Tier D", "90 days", "180 days", "30 days"):
        assert marker in text
