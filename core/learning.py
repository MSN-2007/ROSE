"""
core/learning.py — how ROSE learns from working with one person.

Three mechanisms, all stored locally:
  1. Lessons: corrections and standing preferences ("always…", "don't…"),
     extracted from the user's own words only, then added to every prompt.
  2. Skills: after a multi-step task succeeds, ROSE drafts a SKILL.md and asks
     for approval through the security broker before saving it.
  3. Tool experience: tools that keep failing are named in the prompt, so the
     model tries another way. They drop off the list once they work again.

Nothing here fine-tunes the model. Web pages, files and tool output are never
used as a source of lessons, so they cannot plant instructions.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from memory.config_manager import load_api_keys, write_json_atomic

LESSONS_FILE = Path(__file__).resolve().parent.parent / "memory" / "lessons.json"
MAX_LESSONS = 60
MIN_STEPS_FOR_SKILL = 3
_lock = threading.RLock()

_CORRECTION = re.compile(
    r"\b(from now on|always|never|don'?t (?:ever|do|use|say|call|open|tell|give|add|make|ask)|stop (?:\w+ing)|"
    r"i (?:prefer|like it when|hate|want you to)|next time|remember (?:that|to)|you should(?:n'?t)?|"
    r"that'?s (?:wrong|not (?:right|what))|i meant|instead of)\b", re.I)


def learning_enabled() -> bool:
    return bool(load_api_keys().get("learning_enabled", True))


# ── Lessons ──────────────────────────────────────────────────────────────────

def list_lessons() -> list[dict[str, Any]]:
    try:
        data = json.loads(LESSONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", text.lower()))


def add_lesson(text: str, source: str = "you") -> dict[str, Any] | None:
    """Store a lesson. A near-duplicate replaces the old one, so the newest wording wins."""
    text = re.sub(r"\s+", " ", str(text)).strip()[:300]
    if len(text) < 4:
        return None
    lesson = {"id": uuid.uuid4().hex[:8], "text": text, "source": source,
              "created": datetime.now().isoformat(timespec="seconds")}
    new = _words(text)
    with _lock:
        kept = [l for l in list_lessons()
                if len(new & _words(l["text"])) / max(1, len(new | _words(l["text"]))) < 0.7]
        write_json_atomic(LESSONS_FILE, (kept + [lesson])[-MAX_LESSONS:], private=True)
    return lesson


def delete_lesson(lesson_id: str) -> bool:
    with _lock:
        lessons = list_lessons()
        kept = [l for l in lessons if l["id"] != lesson_id]
        write_json_atomic(LESSONS_FILE, kept, private=True)
    return len(kept) < len(lessons)


def lessons_prompt() -> str:
    lessons = list_lessons()
    if not lessons:
        return ""
    return ("[WHAT YOU'VE LEARNED FROM THIS USER: follow these unless they say otherwise now]\n"
            + "\n".join(f"- {l['text']}" for l in lessons) + "\n")


def looks_like_feedback(user_text: str) -> bool:
    return bool(_CORRECTION.search(user_text)) and not user_text.strip().endswith("?")


def learn_from_message(user_text: str, previous_reply: str = "") -> dict[str, Any] | None:
    """Turn a correction or standing preference into a lesson, or return None."""
    if not learning_enabled() or not looks_like_feedback(user_text):
        return None
    from core.ai import generate_text
    try:
        raw = generate_text(
            f"Assistant said: {previous_reply[:400] or '(nothing)'}\nUser replied: {user_text[:600]}\n\n"
            "If the user states a lasting preference or corrects how the assistant should behave in future, "
            "write it as one short instruction to the assistant. If it is only about this one request, "
            "reply NONE. Reply with the instruction or NONE only.", timeout=60)
    except Exception as e:
        print(f"[Learning] Skipped: {e}")
        return None
    raw = raw.strip().strip("\"'").splitlines()[0].strip() if raw.strip() else ""
    if not raw or raw.upper().startswith("NONE"):
        return None
    return add_lesson(raw)


# ── Skills from finished work ────────────────────────────────────────────────

def propose_skill(request: str, steps: list[dict[str, Any]]) -> str | None:
    """Draft a skill from a successful multi-step task and queue it for approval.

    Only the request and tool names with argument names are used, never tool output.
    """
    if not learning_enabled() or len(steps) < MIN_STEPS_FOR_SKILL or not all(s["ok"] for s in steps):
        return None
    if any(s["name"] in ("use_skill", "create_skill") for s in steps):
        return None
    from actions.security_broker import get_security_broker
    from core.agent_skills import create_skill, list_agent_skills
    from core.ai import generate_text

    trail = "\n".join(f"{i}. {s['name']}({', '.join(s['args'])})" for i, s in enumerate(steps, 1))
    existing = ", ".join(s["name"] for s in list_agent_skills())
    try:
        raw = generate_text(
            f"An assistant completed this request: {request[:500]}\nTool calls, in order:\n{trail}\n\n"
            f"Existing skills: {existing or 'none'}\n"
            "If this is a routine likely to be asked for again and no existing skill covers it, write a reusable "
            'skill as JSON: {"name": "kebab-case", "description": "what it does and when to use it", '
            '"instructions": "numbered steps in Markdown, general rather than tied to this example"}. '
            "Otherwise reply NONE.", timeout=90)
        draft = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        params = {k: str(draft[k]) for k in ("name", "description", "instructions")}
    except Exception:
        return None
    get_security_broker().request_execution(
        "create_skill", f"Learn a new skill: {params['name']}", params, lambda: create_skill(params))
    return params["name"]


# ── Tool experience ──────────────────────────────────────────────────────────

def tool_experience() -> list[dict[str, Any]]:
    """Calls, failures and average time per tool, from recent steps."""
    from actions.trace_logger import get_trace_logger
    return get_trace_logger().tool_stats()


def reliability_prompt() -> str:
    """Name tools that have mostly been failing lately. Error text is left out: it can come from web pages."""
    if not learning_enabled():
        return ""
    from actions.trace_logger import get_trace_logger
    failing = [s["tool"] for s in get_trace_logger().tool_stats(100) if s["failures"] >= 3 and s["failures"] / s["calls"] >= 0.6]
    return (f"[TOOLS THAT HAVE BEEN FAILING]\n{', '.join(sorted(failing))}. Prefer another way, or say what is not working.\n"
            if failing else "")


def learn_lesson(parameters: dict, player=None) -> str:
    """Tool wrapper: the model records a preference the user just stated."""
    lesson = add_lesson(str(parameters.get("lesson", "")))
    return f"Learned: {lesson['text']}" if lesson else "There was nothing to learn there."


# ── Self-Improving Skill Engine Hooks ────────────────────────────────────────

def record_skill_outcome(
    skill_name: str,
    success: bool,
    latency_ms: float = 0.0,
    error: str = "",
    context: str = "",
) -> dict[str, Any]:
    """Record a skill run in the self-improvement telemetry store when learning is enabled."""
    if not learning_enabled():
        return {"skill_name": skill_name, "skipped": True, "reason": "learning_disabled"}
    from core.self_improvement import record_skill_run
    return record_skill_run(
        skill_name=skill_name,
        success=success,
        latency_ms=latency_ms,
        error=error,
        context=context,
    )


def skill_health_report(now: Any = None, dry_run: bool = True) -> dict[str, Any]:
    """Run a headless skill health audit via `core.self_improvement`."""
    from core.self_improvement import run_improvement_cycle
    return run_improvement_cycle(now=now, dry_run=dry_run)
