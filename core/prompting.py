"""
core/prompting.py — builds the system prompt and picks tools for each request.

Shared by the Gemini and local engines so ROSE behaves the same in both.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from core.agent_skills import match_skill, skill_tools, skills_prompt, without_file_names
from core.hinglish import meaning, reply_rule
from core.learning import lessons_prompt, reliability_prompt
from core.tool_declarations import openai_schema
from memory.config_manager import load_api_keys
from memory.memory_manager import format_memory_for_prompt, load_memory

PROMPT_PATH = Path(__file__).resolve().parent / "prompt.txt"
_FALLBACK = "You are ROSE, a personal assistant. Be concise. Use your tools; never pretend an action happened."


def build_system_prompt(personal: bool = True) -> str:
    """The part of the prompt that stays the same from one request to the next.

    A model server reads a prompt once and reuses it for as long as its beginning is unchanged.
    Anything that changes per request belongs in turn_context(), or every reply gets slower.
    personal=False leaves out what ROSE knows about the user and this computer.
    """
    cfg = load_api_keys()
    name = str(cfg.get("assistant_name") or "ROSE").strip()
    user = str(cfg.get("user_name") or "").strip()
    try:
        base = PROMPT_PATH.read_text(encoding="utf-8")
    except OSError:
        base = _FALLBACK
    address = f"Call the user '{user}' now and then." if user and user.lower() != "sir" else ""
    if not personal:
        return "\n".join([f"Your name is {name}.\n", base, skills_prompt()])
    from actions.coder import workspace
    parts = [
        f"Your name is {name}. {address}\n", base, f"[CODE WORKSPACE]\n{workspace()}\n", skills_prompt(),
        reliability_prompt(), lessons_prompt(), format_memory_for_prompt(load_memory()),
    ]
    return "\n".join(p for p in parts if p)


_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"


def _dates(request: str, today: date) -> list[str]:
    """The exact date of a day the user names. Small models count badly and put "5 January" in the year that is ending.

    Only said when a day is named: a note about dates in every message made the 4B set reminders in emotional chats.
    """
    low, found = request.lower(), []
    if re.search(r"\b(tomorrow|kal)\b", low):
        # Measured wording: with only the bare date, the 4B often added another day to it.
        tomorrow = today + timedelta(days=1)
        found.append(f"Tomorrow (kal) is {tomorrow:%A, %d %B %Y}, written {tomorrow}.")
    named = [(d, m) for d, m in re.findall(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}\b(?!,?\s+\d{{4}})", low)]
    named += [(d, m) for m, d in re.findall(rf"\b{_MONTH}\s+{_DAY}\b(?!,?\s+\d{{4}})", low)]
    for day, month in dict.fromkeys(named):
        number = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month) + 1
        for year in (today.year, today.year + 1):
            try:
                when = date(year, number, int(day))
            except ValueError:   # 31 April, or 29 February in most years
                continue
            if when >= today:
                found.append(f"The next {day} {when:%B} is {when}.")
                break
    return found


# Next to the message this works; the same rule in prompt.txt made no difference to the 4B, which answered
# "I got the job!" by saving a memory. The order matters too: requests first, or emotional ones get missed.
_DECIDE = ("First decide what this message is. A request or a question about something current: call the tool for it, even if it is emotional. "
           "A lasting fact, such as a name, job, diet, taste or birthday: call save_memory. Only news, a mood or small talk: answer in words, no tool.")
# Plain facts are saved more reliably without that note.
_FACT = re.compile(r"\b(?:my .{2,30}(?:\bname\b|\bcalled\b|\bbirthday\b)|my (?:name|birthday|favou?rite)|i (?:work|study|live|hate|love|like|prefer|speak)\b"
                   r"|i(?:'m| am) (?:an? \w+$|allergic|vegetarian|vegan|from)|remember (?:that|this|it)|mera naam|meri? .{2,20} ka naam)", re.I)


_WHEN = r"(?:day|morning|afternoon|evening|night|week|month|hour|weekday|weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+ (?:minutes|hours|days))"
_HINTS_FOR = (
    # The 4B set one reminder for "every day at 8" and said it would come daily.
    (re.compile(rf"\b(?:(?:every|each) {_WHEN}|day every|daily|weekly|monthly|hourly)\b", re.I),
     "If they want something at regular times, call schedule_task with action add. reminder works only once."),
    # It tried to type a letter into whichever window was open.
    (re.compile(r"\b(?:write|draft|likh\w*)\b.{0,40}\b(?:letter|application|essay|e-?mail|report|post|speech|paragraph|poem|story|article)\b"
                r"|\b(?:letter|application|essay|e-?mail|speech|paragraph|poem|story)\b.{0,30}\blikh", re.I),
     "Write the whole text in your reply. Don't type it into another app."),
)


def turn_context(request: str = "") -> str:
    """What changes per request: the time, the reply language and a skill that fits. Goes in front of the message."""
    now = datetime.now().astimezone()
    parts = [f"It is {now:%A, %d %B %Y, %H:%M (UTC%z)}.", *_dates(request, now.date())]
    parts += [hint for pattern, hint in _HINTS_FOR if pattern.search(f"{request} {meaning(request)}")]
    if request and not _FACT.search(request.replace("\u2019", "'").strip(" .!")):
        parts.append(_DECIDE)
    if rule := reply_rule(request):
        parts.append(rule.strip())
    if request and (skill := match_skill(f"{request} {meaning(request)}")):
        parts.append(f"The skill '{skill}' looks right for this. If you agree, call use_skill with that name first.")
    return "[Context: " + "\n".join(parts) + "]\n"


CODING = ("code script python javascript js threejs webgl html css java function class bug program run error traceback test build project "
          "app website game repository repo fix refactor debug install git commit folder api file compile approval")
# Offered every time, in this order, so the start of the prompt doesn't change between requests.
_ALWAYS = ("open_app", "web_search", "computer_settings", "file_controller", "reminder", "weather_report", "smart_home", "youtube_video",
           "send_message", "schedule_task", "read_connector", "recall_chats", "system_status", "use_skill", "save_memory", "learn_lesson")
_HINTS = {
    "weather_report": "weather rain temperature forecast hot cold sunny umbrella",
    "reminder": "remind reminder alarm timer",
    "schedule_task": "schedule every daily weekly morning automatically recurring cron later monday tuesday wednesday thursday friday saturday sunday",
    "send_message": "message whatsapp telegram text send tell",
    "youtube_video": "youtube video play song music watch",
    "screen_process": "screen see look camera looking showing",
    "browser_control": "browser website page click tab site navigate google go",
    "system_status": "cpu ram memory gpu slow performance battery system",
    "deep_research": "research report compare investigate sources study",
    "knowledge_search": "document documents notes files pdf paper knowledge contract agreement policy",
    "recall_chats": "earlier before previous last yesterday week month continue resume remember chat conversation discussed talked",
    "knowledge_index": "index add documents folder knowledge",
    "obsidian": "obsidian note notes vault journal daily",
    "daily_briefing": "briefing brief",
    "read_connector": "mail email inbox calendar meeting event slack telegram whatsapp discord matrix signal webhook notion news feed agenda",
    "send_connector_message": "slack telegram whatsapp discord matrix signal webhook n8n send message channel room notify post",
    "smart_home": "light lights lamp thermostat heating door lock home fan scene plug",
    "shopping_cart": "cart buy shopping order purchase checkout",
    "generate_image": "image picture draw generate art illustration",
    "sort_files": "sort organize organise tidy clean downloads folder files undo",
    "meeting": "meeting record recording minutes transcribe call",
    "money": "bank statement spending spent expenses money budget subscriptions",
    "study": "study quiz flashcards cards revise revision exam learn test",
    "spot_tasks": "grocery groceries recipe ingredients ticket event calendar screen",
    "activity_report": "ran running jobs activity took slowest report",
    "ocr": "read text image screenshot screen ocr",
    **dict.fromkeys(("write_code", "read_code", "edit_code", "run_command", "list_code", "search_code"), CODING),
    "write_3d_page": "threejs js webgl",
    "code_helper": "explain code",
    "dev_agent": "scaffold",
    "run_skill": "calculate convert unit units arxiv paper bitcoin crypto speed test backup github skill",
    "list_skills": "skill skills can",
    "learn_skill": "learn teach skill",
    "create_skill": "learn teach skill steps",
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


def select_tools(text: str, recent: list[str] | None = None, extra: int = 8, keep: list[str] | None = None) -> list[dict[str, Any]]:
    """The everyday tools, then those a request hints at. Fifty schemas would swamp a small local model.

    `keep` names tools offered earlier in the conversation. They stay in place, so the prompt can be reused.
    """
    said = [text, *(recent or [])]
    words = set(re.findall(r"[a-z]+", without_file_names(" ".join([*said, *map(meaning, said)])).lower()))
    words |= {w[:-1] for w in words if w.endswith("s")}
    schemas = {t["function"]["name"]: t for t in openai_schema()}

    skill = match_skill(f"{text} {meaning(text)}")
    needed = skill_tools(skill) if skill else set()

    def score(name: str) -> int:
        return 3 * (name in needed) + 2 * len(words & set(_HINTS.get(name, "").split())) + len(words & set(name.split("_")))

    kept = [n for n in keep or [] if n in schemas and n not in _ALWAYS]
    # A new tool near the start makes the model read everything after it again, so one is added only if it fits better.
    enough = max(2, *map(score, _ALWAYS))
    hinted = sorted((n for n in schemas if n not in _ALWAYS and n not in kept and score(n) >= enough), key=lambda n: -score(n))[:extra]
    if len(kept) + len(hinted) > 2 * extra:
        kept = []   # the topic moved on; start again rather than grow without end
    return [schemas[n] for n in (*_ALWAYS, *kept, *hinted) if n in schemas]
