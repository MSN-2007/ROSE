"""Isolated tests for ROSE's headless Self-Improving Skill Engine (`core/self_improvement.py`)."""
from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import core.agent_skills as agent_skills
import core.learning as learning
import core.self_improvement as si

REF_NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def test_record_skill_run_isolated_and_prunes_90d_raw_logs(isolated: Path) -> None:
    assert si.EVOLUTION_FILE.parent == isolated

    old_ts = REF_NOW - timedelta(days=100)
    recent_ts = REF_NOW - timedelta(days=2)

    si.record_skill_run("deploy-app", success=True, latency_ms=100.0, now=old_ts)
    res = si.record_skill_run("deploy-app", success=False, latency_ms=200.0, error="timeout", now=recent_ts)

    assert si.EVOLUTION_FILE.is_file()
    assert res["total_runs"] == 2
    assert res["total_successes"] == 1
    assert res["total_failures"] == 1
    assert res["avg_latency_ms"] == 150.0
    assert res["recent_runs_count"] == 1
    assert res["pruned_runs"] == 1
    assert res["pruned_now"] == 1


def test_evaluate_repair_trigger_recent_failures_and_low_rate() -> None:
    # >= 2 recent failures -> repair with top_errors
    si.record_skill_run("flaky-fetch", success=True, now=REF_NOW - timedelta(hours=3))
    si.record_skill_run("flaky-fetch", success=False, error="HTTP 502", now=REF_NOW - timedelta(hours=2))
    si.record_skill_run("flaky-fetch", success=False, error="HTTP 502", now=REF_NOW - timedelta(hours=1))

    ev = si.evaluate_skill_health("flaky-fetch", now=REF_NOW)
    assert ev["tracked"] is True
    assert ev["action"] == "repair"
    assert "repair" in ev["triggers"]
    assert ev["top_errors"] == [{"error": "HTTP 502", "count": 2}]

    # < 60% success rate with >= 3 runs (1/3 = 33.3%, even with only 1 recent failure if older failed)
    si.record_skill_run("low-rate", success=False, error="err-a", now=REF_NOW - timedelta(days=10))
    si.record_skill_run("low-rate", success=False, error="err-b", now=REF_NOW - timedelta(days=5))
    si.record_skill_run("low-rate", success=True, now=REF_NOW - timedelta(days=1))
    ev2 = si.evaluate_skill_health("low-rate", now=REF_NOW)
    assert ev2["action"] == "repair"
    assert ev2["success_rate"] < 0.60


def test_evaluate_crystallize_trigger_consecutive_successes() -> None:
    for i in range(3):
        si.record_skill_run(
            "daily-digest",
            success=True,
            latency_ms=45.0,
            context=f"run {i}",
            now=REF_NOW - timedelta(hours=3 - i),
        )

    ev = si.evaluate_skill_health("daily-digest", now=REF_NOW)
    assert ev["action"] == "crystallize"
    assert "crystallize" in ev["triggers"]
    assert ev["consecutive_successes"] == 3


def test_evaluate_archive_candidate_stale_and_chronic_failure() -> None:
    # Case 1: unused > 180 days
    si.record_skill_run("old-tool", success=True, now=REF_NOW - timedelta(days=200))
    ev_stale = si.evaluate_skill_health("old-tool", now=REF_NOW)
    assert ev_stale["action"] == "archive_candidate"
    assert "archive_candidate" in ev_stale["triggers"]

    # Case 2: < 40% success rate over >= 5 runs (1/5 = 20%)
    si.record_skill_run("broken-tool", success=True, now=REF_NOW - timedelta(hours=5))
    for i in range(4):
        si.record_skill_run("broken-tool", success=False, error="crash", now=REF_NOW - timedelta(hours=4 - i))
    ev_chronic = si.evaluate_skill_health("broken-tool", now=REF_NOW)
    assert ev_chronic["action"] == "archive_candidate"
    assert "archive_candidate" in ev_chronic["triggers"]
    assert "repair" in ev_chronic["triggers"]


def test_evaluate_unknown_and_healthy_skill() -> None:
    unknown = si.evaluate_skill_health("never-ran", now=REF_NOW)
    assert unknown["tracked"] is False
    assert unknown["action"] == "unknown"

    si.record_skill_run("steady-skill", success=True, now=REF_NOW - timedelta(hours=2))
    si.record_skill_run("steady-skill", success=True, now=REF_NOW - timedelta(hours=1))
    healthy = si.evaluate_skill_health("steady-skill", now=REF_NOW)
    assert healthy["action"] == "healthy"
    assert healthy["triggers"] == []


def test_propose_skill_update_dry_run_and_tier2_gating(isolated: Path, broker: Any) -> None:
    # 1. Default dry_run=True -> zero disk writes, logged via SecurityBroker
    dry = si.propose_skill_update(
        "Daily Digest",
        "Always include action items at the top.",
        broker=broker,
    )
    assert dry["status"] == "dry_run"
    assert dry["tier"] == 2
    assert dry["draft_saved"] is False
    assert not Path(dry["draft_path"]).exists()
    assert not Path(dry["live_path"]).exists()

    # 2. Tier 1 draft only (dry_run=False, promote=False) -> writes draft, not live catalog
    draft_only = si.propose_skill_update(
        "Daily Digest",
        "Always include action items at the top.",
        dry_run=False,
        promote=False,
        broker=broker,
    )
    assert draft_only["status"] == "draft_saved"
    assert draft_only["tier"] == 1
    assert draft_only["draft_saved"] is True
    assert Path(draft_only["draft_path"]).is_file()
    assert not Path(draft_only["live_path"]).exists()

    # 3. Tier 2 live promotion (dry_run=False, promote=True) -> pending approval until approved
    staged = si.propose_skill_update(
        "Daily Digest",
        "Always include action items at the top.",
        dry_run=False,
        promote=True,
        broker=broker,
    )
    assert staged["status"] == "pending_approval"
    assert staged["tier"] == 2
    assert staged["action_id"]
    assert not Path(staged["live_path"]).exists()

    approved = broker.approve_action(staged["action_id"])
    assert approved["ok"] is True
    assert approved["action"]["status"] == "executed"
    assert Path(staged["live_path"]).is_file()
    loaded = agent_skills.load_skill("daily-digest")
    assert loaded is not None
    assert "Always include action items at the top." in loaded


def test_run_improvement_cycle_headless_and_auto_propose(broker: Any) -> None:
    # Seed 4 skills: repair, crystallize, archive_candidate, healthy
    for _ in range(2):
        si.record_skill_run("needs-repair", success=False, error="ECONNRESET", now=REF_NOW)
    for _ in range(3):
        si.record_skill_run("ready-to-learn", success=True, now=REF_NOW)
    si.record_skill_run("ancient-skill", success=True, now=REF_NOW - timedelta(days=200))
    si.record_skill_run("normal-skill", success=True, now=REF_NOW)

    cycle = si.run_improvement_cycle(now=REF_NOW, dry_run=True, auto_propose=True, broker=broker)
    assert cycle["dry_run"] is True
    assert cycle["total_skills"] == 4
    assert [r["skill_name"] for r in cycle["repairs"]] == ["needs-repair"]
    assert [c["skill_name"] for c in cycle["crystallizations"]] == ["ready-to-learn"]
    assert [a["skill_name"] for a in cycle["archive_candidates"]] == ["ancient-skill"]
    assert cycle["healthy"] == ["normal-skill"]
    assert len(cycle["proposals"]) == 2
    assert all(p["status"] == "dry_run" for p in cycle["proposals"])


def test_learning_hooks_delegate_and_respect_flag(isolated: Path) -> None:
    out = learning.record_skill_outcome("hook-skill", success=True, latency_ms=25.0)
    assert out["total_runs"] == 1

    report = learning.skill_health_report(now=REF_NOW, dry_run=True)
    assert report["total_skills"] == 1

    # Disable learning in isolated config
    cfg = isolated / "api_keys.json"
    cfg.write_text(json.dumps({"mode": "local", "learning_enabled": False}), encoding="utf-8")
    skipped = learning.record_skill_outcome("hook-skill", success=True)
    assert skipped["skipped"] is True

    root = Path(__file__).resolve().parent.parent
    tree = ast.parse((root / "core" / "self_improvement.py").read_text(encoding="utf-8"))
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
