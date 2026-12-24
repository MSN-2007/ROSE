"""
actions/obsidian_tool.py — ROSE Obsidian Vault Action Tool

Enables ROSE to query personal notes, read docs, write summaries, and append to daily notes.
"""

from __future__ import annotations

import json
from typing import Any
from connectors.obsidian_connector import get_obsidian_connector


def obsidian_action(
    action: str,
    query: str = "",
    note_name: str = "",
    content: str = "",
    tags: str = "",
) -> str:
    """
    Interact with your local Obsidian vault.

    Args:
        action: 'search' | 'read' | 'write' | 'daily' | 'list'
        query: Search term for finding notes
        note_name: Title of note to read or create
        content: Text content to write or append
        tags: Comma-separated tags (e.g. 'project, idea, meeting')
    """
    obs = get_obsidian_connector()
    act = (action or "search").lower().strip()

    if act == "search":
        if not query:
            return "Please provide a search query for your Obsidian vault."
        results = obs.search_notes(query, max_results=5)
        if not results:
            return f"No notes found in Obsidian matching: '{query}'"
        lines = [f"📓 Obsidian notes matching '{query}':"]
        for r in results:
            tags_str = f" [tags: {', '.join(r['tags'])}]" if r.get("tags") else ""
            links_str = f" [links: {', '.join(r['wikilinks'])}]" if r.get("wikilinks") else ""
            lines.append(f"• **{r['title']}** ({r['path']}){tags_str}{links_str}\n  Snippet: {r['snippet']}")
        return "\n".join(lines)

    elif act == "read":
        if not note_name:
            return "Please specify the note name to read."
        res = obs.read_note(note_name)
        if "error" in res:
            return res["error"]
        wikis = f"\n\nConnected Links: {', '.join(res['wikilinks'])}" if res.get("wikilinks") else ""
        return f"📓 **{res['title']}**\n\n{res['content'][:1500]}{'…' if len(res['content']) > 1500 else ''}{wikis}"

    elif act == "write":
        if not note_name or not content:
            return "Note title and content are required to write a note."
        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else ["rose"]
        res = obs.write_note(note_name, content, tags=tag_list)
        return res["message"]

    elif act == "daily":
        if not content:
            return "Please provide content to append to today's daily note."
        res = obs.append_to_daily_note(content)
        return res["message"]

    elif act in ("list", "list_recent"):
        notes = obs.list_notes(max_results=10)
        if not notes:
            return "Your Obsidian vault is currently empty."
        lines = ["📓 Recent Obsidian notes:"]
        for n in notes:
            lines.append(f"• **{n['title']}** ({n['path']}) — modified {n['modified']}")
        return "\n".join(lines)

    elif act in ("setup", "status"):
        info = obs.auto_setup_vault(vault_path=query or None)
        return (
            f"📓 Obsidian vault ready at `{info['vault_path']}` "
            f"({info['note_count']} note(s), newly_created={info['created_new']})."
        )

    return f"Unknown Obsidian action: '{action}'. Available: search, read, write, daily, list, setup."
