"""
skills/catalog/skill_evolver.py — Headless Self-Improving Skill Engine Wrapper

Wraps `core.self_improvement` so ROSE can audit skill telemetry health, run improvement
cycles, and propose SKILL.md updates headlessly with Tier 2 Security Broker gating.

Security Tiers:
- Tier 0: health, cycle (read-only audit / dry-run default)
- Tier 1: propose with dry_run=False, promote=False (draft write)
- Tier 2: propose with dry_run=False, promote=True (gated via SecurityBroker)
"""

from __future__ import annotations

import json
from typing import Any

from core import self_improvement as si

SKILL_META: dict[str, Any] = {
    "name": "skill_evolver",
    "description": (
        "Audit skill execution telemetry, run self-improvement cycles, and safely "
        "propose SKILL.md repairs or crystallizations with Tier 2 Security Broker gating."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["skills", "self-improvement", "telemetry", "evolution", "headless"],
    "tier": 0,
}


def run(
    action: str = "health",
    skill_name: str = "",
    note: str = "",
    dry_run: bool = True,
    auto_propose: bool = False,
    promote: bool = True,
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - health: Evaluate health of a specific skill (if `skill_name` is set) or all tracked skills.
    - cycle: Run a full headless improvement audit across all tracked skills.
    - propose: Propose a SKILL.md update for `skill_name` using `note` (defaults to `dry_run=True`).
    """
    act = (action or "health").strip().lower()
    target_skill = (skill_name or "").strip()

    if act == "health":
        res = si.evaluate_skill_health(skill_name=target_skill or None)
        return json.dumps(res, indent=2)

    if act == "cycle":
        res = si.run_improvement_cycle(dry_run=dry_run, auto_propose=auto_propose)
        return json.dumps(res, indent=2)

    if act == "propose":
        improvement_note = (note or "").strip()
        if not target_skill:
            return json.dumps({"ok": False, "error": "Provide 'skill_name' to propose a skill update."}, indent=2)
        if not improvement_note:
            return json.dumps({"ok": False, "error": "Provide 'note' describing the proposed skill improvement."}, indent=2)
        res = si.propose_skill_update(
            skill_name=target_skill,
            improvement_note=improvement_note,
            dry_run=dry_run,
            promote=promote,
        )
        return json.dumps(res, indent=2)

    return f"Unknown skill_evolver action '{action}'. Available: health, cycle, propose."
