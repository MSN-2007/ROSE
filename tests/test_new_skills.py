"""Isolated headless tests for the 4 new task-first skills and SkillManager telemetry."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

import core.self_improvement as si
import skills.manager as sm
from actions.security_broker import SecurityBroker

NEW_SKILLS = ("memory_maintenance", "skill_evolver", "obsidian_search", "messaging_hub")
CATALOG_DIR = Path(__file__).resolve().parent.parent / "skills" / "catalog"


# ── Discovery, Registration & Static Hygiene ────────────────────────────────


def test_new_skills_discovered_and_bundled() -> None:
    listed = {s["id"]: s for s in sm.list_skills()}
    for skill_id in NEW_SKILLS:
        assert skill_id in sm._BUNDLED, f"{skill_id} missing from skills.manager._BUNDLED"
        assert skill_id in listed, f"{skill_id} not discovered by skills.manager.list_skills()"
        meta = listed[skill_id]
        assert meta["bundled"] is True
        assert meta["tier"] == 0
        assert meta["supported"] is True
        assert meta["enabled"] is True
        assert skill_id in SecurityBroker.TOOL_TIERS


@pytest.mark.parametrize("skill_id", NEW_SKILLS)
def test_new_skills_typed_and_headless_no_ui_imports(skill_id: str) -> None:
    path = CATALOG_DIR / f"{skill_id}.py"
    assert path.is_file()
    tree = ast.parse(path.read_text(encoding="utf-8"))

    # Zero ui / ui.py imports
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "ui" and not alias.name.startswith("ui.")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert mod != "ui" and not mod.startswith("ui.")

    # Typed run() function present
    run_fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run"), None)
    assert run_fn is not None, f"{skill_id}.py missing run()"
    assert run_fn.returns is not None, f"{skill_id}.run() missing return type annotation"
    for arg in run_fn.args.args:
        assert arg.annotation is not None, f"{skill_id}.run() arg '{arg.arg}' missing type annotation"


# ── Automatic SkillManager Telemetry ────────────────────────────────────────


def test_execute_skill_records_success_and_failure_telemetry() -> None:
    assert not si.EVOLUTION_FILE.exists()

    out = sm.execute_skill("memory_maintenance", action="policy")
    assert "tiers" in out or "retention" in out.lower()
    assert si.EVOLUTION_FILE.exists()

    store = json.loads(si.EVOLUTION_FILE.read_text(encoding="utf-8"))
    rec = store["skills"]["memory_maintenance"]
    assert rec["total_runs"] == 1
    assert rec["total_successes"] == 1
    assert rec["total_failures"] == 0
    assert rec["runs"][-1]["success"] is True
    assert rec["runs"][-1]["latency_ms"] >= 0.0

    # Trigger an execution error (unexpected kwarg) and verify failure telemetry is recorded safely
    err_out = sm.execute_skill("memory_maintenance", unexpected_kwarg=True)
    assert "error" in err_out.lower()

    store_after = json.loads(si.EVOLUTION_FILE.read_text(encoding="utf-8"))
    rec_after = store_after["skills"]["memory_maintenance"]
    assert rec_after["total_runs"] == 2
    assert rec_after["total_successes"] == 1
    assert rec_after["total_failures"] == 1
    assert rec_after["runs"][-1]["success"] is False
    assert "TypeError" in rec_after["runs"][-1]["error"]


# ── Headless Execution of Each New Skill ────────────────────────────────────


def test_memory_maintenance_headless_policy_and_dry_run() -> None:
    policy_raw = sm.execute_skill("memory_maintenance", action="policy")
    policy = json.loads(policy_raw)
    assert isinstance(policy, dict)
    assert any(k in policy for k in ("tiers", "conversation_retention_days", "policy"))

    maint_raw = sm.execute_skill("memory_maintenance", action="maintenance", dry_run=True)
    maint = json.loads(maint_raw)
    assert isinstance(maint, dict)
    assert maint.get("dry_run") is True

    prune_raw = sm.execute_skill("memory_maintenance", action="prune_conversations", dry_run=True)
    prune = json.loads(prune_raw)
    assert isinstance(prune, dict)
    assert prune.get("dry_run") is True


def test_skill_evolver_headless_health_cycle_and_tier2_gate(broker: Any) -> None:
    # Seed a telemetry run first
    sm.execute_skill("memory_maintenance", action="policy")

    health_raw = sm.execute_skill("skill_evolver", action="health")
    health = json.loads(health_raw)
    assert isinstance(health, dict)

    cycle_raw = sm.execute_skill("skill_evolver", action="cycle", dry_run=True)
    cycle = json.loads(cycle_raw)
    assert isinstance(cycle, dict)

    # Live promotion must be Tier 2 SecurityBroker gated
    prop_raw = sm.execute_skill(
        "skill_evolver",
        action="propose",
        skill_name="memory_maintenance",
        note="Add clearer dry_run summary output.",
        dry_run=False,
        promote=True,
    )
    prop = json.loads(prop_raw)
    assert prop.get("status") == "pending_approval" or prop.get("promotion", {}).get("status") == "pending_approval"


def test_obsidian_search_headless_setup_and_search(tmp_path: Path) -> None:
    vault = tmp_path / "obsidian_vault"
    vault.mkdir()
    (vault / "project_rose.md").write_text(
        "# Project ROSE\nLocal-first autonomous task engine with headless skills.\n",
        encoding="utf-8",
    )

    setup_out = sm.execute_skill("obsidian_search", action="setup", query=str(vault))
    assert "obsidian" in setup_out.lower() or "vault" in setup_out.lower()

    search_out = sm.execute_skill("obsidian_search", action="search", query="autonomous task engine")
    assert "project_rose" in search_out.lower()


def test_messaging_hub_headless_status_draft_and_tier2_send_gate(broker: Any) -> None:
    status_raw = sm.execute_skill("messaging_hub", action="status")
    status = json.loads(status_raw)
    assert status["ok"] is True
    platform_ids = {p["id"] for p in status["platforms"]}
    assert {"slack", "telegram", "whatsapp", "discord", "matrix", "signal", "webhook"}.issubset(platform_ids)

    draft_raw = sm.execute_skill(
        "messaging_hub",
        action="draft",
        platform="slack",
        target="#ops",
        text="Build complete",
    )
    draft = json.loads(draft_raw)
    assert draft["ok"] is True
    assert draft["tier"] == 1
    assert draft["status"] == "draft"
    assert draft["platform"] == "slack"
    assert draft["text"] == "Build complete"

    # Tier 2 Security Broker gating on send with dry_run=False
    send_raw = sm.execute_skill(
        "messaging_hub",
        action="send",
        platform="slack",
        target="#ops",
        text="Deploy ready",
        dry_run=False,
    )
    send = json.loads(send_raw)
    assert send.get("status") == "pending_approval"
    assert send.get("tier") == 2
    assert send.get("action_id")
