"""
skills/catalog/memory_maintenance.py — Headless Memory Architecture & Retention Skill

Wraps `memory.memory_architecture` and `memory.memory_manager` so ROSE can inspect its
4-tier memory retention policy and run safe, dry-run-by-default pruning and trace compaction
headlessly.

Security Tiers:
- Tier 0: policy, dry_run=True previews (read-only)
- Tier 1: maintenance / prune_* / compact_traces with dry_run=False (local maintenance)
"""

from __future__ import annotations

import json
from typing import Any

from memory import memory_architecture as ma
from memory import memory_manager as mm

SKILL_META: dict[str, Any] = {
    "name": "memory_maintenance",
    "description": (
        "Inspect ROSE's 4-tier memory retention policy and run headless pruning or "
        "trace compaction across conversations, stale notes, and procedural traces."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["memory", "retention", "pruning", "maintenance", "headless"],
    "tier": 0,
}


def run(
    action: str = "policy",
    dry_run: bool = True,
    retention_days: int | None = None,
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - policy: Return the 4-tier memory retention & skill-update policy.
    - maintenance: Run full retention & pruning across all memory tiers.
    - prune_conversations: Prune expired Tier B episodic conversations/sessions.
    - prune_notes: Prune stale Tier C unreinforced notes/wishes (preserves identity/preferences).
    - compact_traces: Distill and compact expired Tier D agent traces.
    """
    act = (action or "policy").strip().lower()

    if act == "policy":
        return json.dumps(ma.get_retention_policy(), indent=2)

    if act == "maintenance":
        res = ma.run_memory_maintenance(dry_run=dry_run)
        return json.dumps(res, indent=2)

    if act == "prune_conversations":
        days = int(retention_days) if retention_days is not None else ma.CONVERSATION_RETENTION_DAYS
        res = mm.prune_old_conversations(retention_days=days, dry_run=dry_run)
        return json.dumps(res, indent=2)

    if act == "prune_notes":
        days = int(retention_days) if retention_days is not None else ma.STALE_NOTE_RETENTION_DAYS
        res = mm.prune_stale_notes(retention_days=days, dry_run=dry_run)
        return json.dumps(res, indent=2)

    if act == "compact_traces":
        days = int(retention_days) if retention_days is not None else ma.TRACE_RETENTION_DAYS
        res = ma.prune_and_compact_traces(retention_days=days, dry_run=dry_run)
        return json.dumps(res, indent=2)

    return (
        f"Unknown memory_maintenance action '{action}'. "
        "Available: policy, maintenance, prune_conversations, prune_notes, compact_traces."
    )
