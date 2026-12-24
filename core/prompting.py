"""
core/prompting.py — builds the system prompt and picks tools for each request.

Shared by the Gemini and local engines so ROSE behaves the same in both.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from core.agent_skills import match_skill, skills_prompt
from core.hinglish import meaning, reply_rule
from core.learning import lessons_prompt, reliability_prompt
from core.tool_declarations import openai_schema
from memory.config_manager import load_api_keys
from memory.memory_manager import format_memory_for_prompt, load_memory

PROMPT_PATH = Path(__file__).resolve().parent / "prompt.txt"
_FALLBACK = "You are ROSE, a personal assistant. Be concise. Use your tools; never pretend an action happened."


def build_system_prompt(request: str = "") -> str:
    """The full system prompt. With a request, a skill that clearly fits it is pointed out."""
    cfg = load_api_keys()
    name = str(cfg.get("assistant_name") or "ROSE").strip()
    user = str(cfg.get("user_name") or "").strip()
    try:
        base = PROMPT_PATH.read_text(encoding="utf-8")
    except OSError:
        base = _FALLBACK
    address = (f"Call the user '{user}'." if user and user.lower() != "sir"
               else "Be direct and natural. Do not call the user 'sir'.")
    from actions.coder import workspace
    parts = [
        f"[CURRENT DATE & TIME]\nIt is {datetime.now().astimezone():%A, %d %B %Y, %H:%M (UTC%z)}.\n",
        f"[IDENTITY]\nYour name is {name}. {address}\n",
        f"[CODE WORKSPACE]\n{workspace()}\n",
        base, format_memory_for_prompt(load_memory()), lessons_prompt(), reliability_prompt(), skills_prompt(),
    ]
    if rule := reply_rule(request):
        parts.append(rule)
    if request and (skill := match_skill(f"{request} {meaning(request)}")):
        parts.append(f"[THIS REQUEST]\nThe skill '{skill}' looks right for it. If you agree, call use_skill with that name first.\n")
    return "\n".join(p for p in parts if p)


CODING = ("code script python javascript html css java function class bug program run error traceback test build project "
          "app website game repository repo fix refactor debug install git commit folder api file compile approval")
_ALWAYS = {"open_app", "web_search", "use_skill", "save_memory", "learn_lesson", "computer_settings", "file_controller"}
_HINTS = {
    "weather_report": "weather rain temperature forecast hot cold sunny umbrella",
    "reminder": "remind reminder alarm timer",
    "schedule_task": "schedule every daily weekly morning automatically recurring cron later remind tomorrow",
    "send_message": "message whatsapp telegram text send tell",
    "youtube_video": "youtube video play song music watch",
    "screen_process": "screen see look camera looking showing",
    "browser_control": "browser website page click tab site navigate google go",
    "system_status": "cpu ram memory gpu slow performance battery system",
    "deep_research": "research report compare investigate sources study",
    "knowledge_search": "document documents notes files my pdf paper knowledge",
    "recall_chats": "earlier before previous last yesterday week month continue resume remember chat conversation discussed talked",
    "knowledge_index": "index add documents folder knowledge",
    "obsidian": "obsidian note notes vault journal daily",
    "daily_briefing": "briefing brief day morning evening today",
    "read_connector": "mail email inbox calendar meeting event slack telegram whatsapp discord matrix signal webhook notion news feed agenda",
    "send_connector_message": "slack telegram whatsapp discord matrix signal webhook n8n send message channel room notify post",
    "smart_home": "light lights lamp thermostat heating door lock home fan scene plug",
    "shopping_cart": "cart buy shopping order purchase checkout",
    "generate_image": "image picture draw generate art illustration",
    "ocr": "read text image screenshot screen ocr",
    **dict.fromkeys(("write_code", "read_code", "edit_code", "run_command", "list_code", "search_code"), CODING),
    "code_helper": "explain code",
    "dev_agent": "scaffold",
    "run_skill": "calculate convert unit units arxiv paper bitcoin crypto speed test backup github skill",
    "list_skills": "skill skills can",
    "learn_skill": "learn teach skill new",
    "create_skill": "learn teach skill how steps",
    "flight_finder": "flight flights fly airport ticket",
    "file_processor": "file pdf document summarize image audio video convert",
    "computer_control": "type click mouse press keyboard screenshot scroll",
    "desktop_control": "desktop wallpaper organize clean",
    "game_updater": "game steam epic update install",
    "manage_monitor": "monitor track watch topic alert",
    "mcp_tool": "mcp server tool", "list_mcp_tools": "mcp server tool",
    "forget_memory": "forget delete remove memory",
    "close_camera": "camera close", "shutdown_jarvis": "goodbye bye exit quit shutdown stop",
}


def tools_named(names: set[str]) -> list[dict[str, Any]]:
    return [t for t in openai_schema() if t["function"]["name"] in names]


def select_tools(text: str, recent: list[str] | None = None, limit: int = 16) -> list[dict[str, Any]]:
    """The tools most relevant to a request. Forty schemas would swamp a small local model."""
    said = [text, *(recent or [])]
    words = set(re.findall(r"[a-z]+", " ".join([*said, *map(meaning, said)]).lower()))
    words |= {w[:-1] for w in words if w.endswith("s")}

    def score(name: str) -> int:
        if name in _ALWAYS:
            return 100
        return len(words & set(_HINTS.get(name, "").split())) * 2 + len(words & set(name.split("_")))

    ranked = sorted(((score(t["function"]["name"]), t) for t in openai_schema()), key=lambda p: -p[0])
    return [t for points, t in ranked if points > 0][:limit]
