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
    current = ""
    for line in m.group(1).splitlines():
        if line.startswith((" ", "\t")):   # a folded value: skills written for other agents often wrap descriptions
            if current:
                meta[current] = f"{meta[current]} {line.strip()}".strip()
            continue
        key, sep, value = line.partition(":")
        current = key.strip().lower() if sep else ""
        if current:
            value = value.strip()
            meta[current] = "" if value in (">", "|", ">-", "|-", ">+", "|+") else value.strip("\"'")
    return meta, m.group(2).strip()


def list_agent_skills() -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for origin, folder in (("learned", LEARNED_DIR), ("library", LIBRARY_DIR)):
        for md in sorted(folder.glob("*/SKILL.md")):
            name = md.parent.name
            if name in found or not _NAME.fullmatch(name):
                continue
            meta, body = parse_skill(md.read_text(encoding="utf-8-sig", errors="replace"))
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
    # Names only: turn_context() points out the one that fits, and descriptions would double what a model reads.
    return ("[SKILLS]\nEach skill holds step-by-step instructions. When a bigger task matches one, call use_skill "
            f"with its name first, then follow what it says: {', '.join(s['name'] for s in skills)}.\n")


def _stems(text: str) -> set[str]:
    return {re.sub(r"(ing|ed|es|s|e)$", "", w) for w in re.findall(r"[a-z]{4,}", text.lower())} - _COMMON


_COMMON = {"this", "that", "with", "from", "what", "when", "user", "them", "into", "your", "want", "need", "someth",
           "anyth", "have", "make", "mak", "help", "pleas", "about", "some", "will", "should", "could", "find", "good",
           "their", "they", "before", "after", "someon", "ask", "whenever"}


def match_skill(request: str) -> str | None:
    """The skill that clearly fits a request, or None. Small models often forget to look, so it is pointed out."""
    request = without_file_names(request)
    text, words = request.lower(), _stems(request)
    best, best_score = None, 0
    for skill in list_agent_skills():
        phrases = [p for p in re.findall(r"'([^']{3,})'", skill["description"].lower()) if re.search(rf"\b{re.escape(p)}\b", text)]
        score = 3 * len(phrases) + 2 * len(words & _stems(skill["name"].replace("-", " "))) + len(words & _stems(skill["description"]))
        if score > best_score and (phrases or score >= 4):
            best, best_score = skill["name"], score
    return best


def without_file_names(text: str) -> str:
    """'delete old_notes.txt' is about a file, not about notes."""
    return re.sub(r"\S*\w\.(?!js\b)[A-Za-z]\w{1,4}\b", " ", text)


def skill_tools(name: str) -> set[str]:
    """Tool names a skill's instructions mention in backticks, so they can be offered to the model."""
    return set(re.findall(r"`([a-z_]+)`", load_skill(name) or ""))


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
