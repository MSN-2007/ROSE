"""
core/agent_skills.py — instruction skills in the open SKILL.md format.

A skill is a folder holding SKILL.md: YAML-style frontmatter (name, description)
followed by instructions. Only names and descriptions go in the system prompt.
The model loads the full text with `use_skill` when a request matches, so many
skills cost little context. Loading is Tier 0. Saving is Tier 2, because saved
instructions steer later behaviour.

Search order: skills/learned (yours, git-ignored), then skills/library (bundled).
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent / "skills"
LIBRARY_DIR = _ROOT / "library"
LEARNED_DIR = _ROOT / "learned"
MAX_BODY = 12_000
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:64]


def parse_skill(text: str) -> tuple[dict[str, str], str]:
    """Split SKILL.md into (frontmatter, body)."""
    m = re.match(r"\s*---\s*\n(.*?)\n---\s*\n?(.*)", text, re.S)
    if not m:
        return {}, text.strip()
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith((" ", "\t")):
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta, m.group(2).strip()


def list_agent_skills() -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for origin, folder in (("learned", LEARNED_DIR), ("library", LIBRARY_DIR)):
        for md in sorted(folder.glob("*/SKILL.md")):
            name = md.parent.name
            if name in found or not _NAME.fullmatch(name):
                continue
            meta, body = parse_skill(md.read_text(encoding="utf-8"))
            if meta.get("description"):
                found[name] = {"name": name, "description": meta["description"], "origin": origin, "body": body}
    return sorted(found.values(), key=lambda s: s["name"])


def load_skill(name: str) -> str | None:
    slug = slugify(name)
    skill = next((s for s in list_agent_skills() if s["name"] == slug), None)
    return skill["body"][:MAX_BODY] if skill else None


def save_skill(name: str, description: str, instructions: str) -> str:
    """Write a learned skill. Raises ValueError when something is missing."""
    slug = slugify(name)
    description = re.sub(r"\s+", " ", str(description)).strip()[:500]
    instructions = str(instructions).strip()
    if not slug or not description or not instructions:
        raise ValueError("a skill needs a name, a description and instructions")
    if len(instructions) > MAX_BODY:
        raise ValueError(f"instructions are longer than {MAX_BODY} characters")
    folder = LEARNED_DIR / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {slug}\ndescription: {description}\n---\n\n{instructions}\n", encoding="utf-8")
    return slug


def delete_skill(name: str) -> bool:
    folder = LEARNED_DIR / slugify(name)
    if not slugify(name) or not (folder / "SKILL.md").is_file():
        return False
    shutil.rmtree(folder)
    return True


def skills_prompt() -> str:
    skills = list_agent_skills()
    if not skills:
        return ""
    listing = "\n".join(f"- {s['name']}: {s['description']}" for s in skills)
    return ("[SKILLS]\nEach skill holds step-by-step instructions. When a request matches one, call "
            f"use_skill with its name first, then follow what it says.\n{listing}\n")


def use_skill(parameters: dict, player=None) -> str:
    body = load_skill(str(parameters.get("name", "")))
    if body is None:
        return "No skill has that name. Available: " + ", ".join(s["name"] for s in list_agent_skills())
    return f"[Skill instructions. Follow these for the current request.]\n{body}"


def create_skill(parameters: dict, player=None) -> str:
    try:
        slug = save_skill(parameters.get("name", ""), parameters.get("description", ""), parameters.get("instructions", ""))
        return f"Saved the skill '{slug}'. I'll use it when a request matches."
    except ValueError as e:
        return f"I couldn't save that skill: {e}."
