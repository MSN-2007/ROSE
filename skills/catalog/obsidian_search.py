"""
skills/catalog/obsidian_search.py — Headless Obsidian Vault Skill

Wraps `actions.obsidian_tool.obsidian_action` to search, inspect, set up, read, list,
and append to daily notes in a local Obsidian vault without any UI dependency.

Security Tiers:
- Tier 0: search, setup, read, list (read-only / local vault inspection)
- Tier 1: daily (reversible append to today's daily note)
"""

from __future__ import annotations

from typing import Any

from actions.obsidian_tool import obsidian_action

SKILL_META: dict[str, Any] = {
    "name": "obsidian_search",
    "description": (
        "Search, read, list, set up, and append daily notes in your local Obsidian vault."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["obsidian", "notes", "knowledge", "vault", "search", "headless"],
    "tier": 0,
}

SUPPORTED_ACTIONS: tuple[str, ...] = ("search", "setup", "read", "list", "daily")


def run(
    action: str = "search",
    query: str = "",
    note_name: str = "",
    content: str = "",
    tags: str = "",
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - search: Search notes in the local Obsidian vault by `query`.
    - setup: Inspect or initialize the local Obsidian vault (optional path in `query`).
    - read: Read a specific note by `note_name`.
    - list: List recently modified notes in the vault.
    - daily: Append `content` to today's daily note.
    """
    act = (action or "search").strip().lower()
    if act not in SUPPORTED_ACTIONS:
        return (
            f"Unknown obsidian_search action '{action}'. "
            f"Available: {', '.join(SUPPORTED_ACTIONS)}."
        )
    return obsidian_action(
        action=act,
        query=query,
        note_name=note_name,
        content=content,
        tags=tags,
    )
