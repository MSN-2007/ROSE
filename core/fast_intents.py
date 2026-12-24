"""
core/fast_intents.py — instant commands that need no language model.

Only whole-sentence matches count, so "open the discussion about volume" still
goes to the model. Actions run through the dispatcher and the broker like any other.
"""
from __future__ import annotations

import re
from datetime import datetime

Intent = tuple[str, dict, str]   # (tool, args, spoken reply); an empty tool means reply only
_NOT_APPS = re.compile(r"\b(and|then|file|folder|the|my|a|in|on|from|to|called|website|page|tab|door|garage)\b|[./]", re.I)


def match_fast_intent(text: str) -> Intent | None:
    t = re.sub(r"\s+", " ", text.strip().rstrip(".!?")).strip()
    t = re.sub(r"^(?:please|hey rose|ok rose|rose),? ", "", t, flags=re.I)
    t = re.sub(r",? please$", "", t, flags=re.I)
    low = t.lower()
    now = datetime.now()

    if re.fullmatch(r"(?:what(?:'s| is) the time(?: now)?|what time is it(?: now)?|tell me the time)", low):
        return "", {}, f"It's {now:%H:%M}."
    if re.fullmatch(r"(?:what(?:'s| is) (?:the date|today'?s date)(?: today)?|what day is it(?: today)?)", low):
        return "", {}, f"It's {now:%A}, {now.day} {now:%B %Y}."
    if m := re.fullmatch(r"(?:set |turn |put )?(?:the )?(volume|brightness) (?:to |at )?(\d{1,3}) ?(?:%|percent)?", low):
        level = min(100, int(m.group(2)))
        return "computer_settings", {"action": f"{m.group(1)}_set", "value": level}, f"{m.group(1).title()}'s at {level}%."
    if m := re.fullmatch(r"(?:turn )?(?:the )?(volume|brightness) (up|down)|turn (up|down) the (volume|brightness)", low):
        what, way = m.group(1) or m.group(4), m.group(2) or m.group(3)
        return "computer_settings", {"action": f"{what}_{way}"}, f"{what.title()} {way}."
    if re.fullmatch(r"(?:mute|unmute)(?: the)?(?: volume| sound| computer)?", low):
        return "computer_settings", {"action": "mute"}, "Done."
    if re.fullmatch(r"(?:system status|(?:how(?:'s| is) )?(?:my |the )?(?:computer|system|pc) (?:doing|status))", low):
        return "system_status", {}, ""
    if m := re.fullmatch(r"(?:open|launch|start) ([\w+ ]{2,30})", t, re.I):
        app = m.group(1).strip()
        if len(app.split()) <= 3 and not _NOT_APPS.search(app):
            return "open_app", {"app_name": app}, ""
    if m := re.fullmatch(r"(?:what(?:'s| is) the )?weather (?:in|for) ([\w ,'-]{2,40})", low):
        city = re.sub(r" (?:today|tomorrow|now|right now|this week)$", "", m.group(1))
        return "weather_report", {"city": city.title()}, ""
    return None
