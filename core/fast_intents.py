"""
core/fast_intents.py — instant commands that need no language model.

Only whole-sentence matches count, so "open the discussion about volume" still
goes to the model. Actions run through the dispatcher and the broker like any other.
"""
from __future__ import annotations

import re
from datetime import datetime

from core import hinglish

Intent = tuple[str, dict, str]   # (tool, args, spoken reply); an empty tool means reply only
_NOT_APPS = re.compile(r"\b(and|then|file|folder|the|my|a|in|on|from|to|called|website|page|tab|door|garage|gate|window|lock)\b|[./]", re.I)


_KARO = r"(?:karo|kar do|kar de|kar dena|kar)"
_HINDI_APP = re.compile(rf"(.{{2,30}}?) (?:ko )?(?:kholo|kholo do|kholo de|open {_KARO})")


def _match_hindi(text: str) -> Intent | None:
    """The same instant commands in Hindi or Hinglish. Works on one spelling, so variants need no extra patterns."""
    t = re.sub(r"\b(?:please|zara|yaar|bhai|ji|hey|abhi|rose)\b", " ", hinglish.usual(text))
    t = re.sub(r"\s+", " ", t).strip()
    now = datetime.now()

    def say(roman: str, native: str) -> str:
        return native if hinglish.in_devanagari(text) else roman

    if re.fullmatch(r"(?:kitne baje hain?|(?:time|samay|waqt) (?:kya|kitna) (?:hua |ho raha )?hai|kya (?:time|samay) (?:hua |ho raha )?hai|(?:time|samay) batao)", t):
        return "", {}, say(f"Abhi {now:%H:%M} baje hain.", f"अभी {now:%H:%M} बजे हैं।")
    if re.fullmatch(r"aaj (?:kya |kaunsa |kaun sa )?(?:date|tarikh|din)(?: kya)? hai|aaj ki (?:date|tarikh) (?:kya hai|batao)", t):
        return "", {}, say(f"Aaj {now.day} {now:%B %Y} hai, {now:%A}.", f"आज {now.day} {now:%B %Y} है, {now:%A}।")
    level = r"(volume|awaaz|brightness)"
    if m := re.fullmatch(rf"{level} (?:ko )?(\d{{1,3}}) ?(?:%|percent|pratishat)?(?: par| pe)?(?: set)? {_KARO}", t):
        what, to = "brightness" if m[1] == "brightness" else "volume", min(100, int(m[2]))
        return "computer_settings", {"action": f"{what}_set", "value": to}, say(f"{what.title()} {to}% kar diya.", f"{what.title()} {to}% कर दिया।")
    if m := re.fullmatch(rf"{level} (?:ko )?(?:thoda )?(?:(badhao(?: do| de)?|(?:tez|zyada|upar) {_KARO})|(?:ghatao(?: do| de)?|(?:kam|dheere|neeche) {_KARO}))", t):
        what, way = "brightness" if m[1] == "brightness" else "volume", "up" if m[2] else "down"
        roman, native = ("badha di", "बढ़ा दी") if m[2] else ("kam kar di", "कम कर दी")
        return "computer_settings", {"action": f"{what}_{way}"}, say(f"{what.title()} {roman}.", f"{what.title()} {native}।")
    if re.fullmatch(rf"(?:awaaz |volume )?(?:band|mute) {_KARO}", t) and re.match("awaaz|volume|mute", t):
        return "computer_settings", {"action": "mute"}, say("Ho gaya.", "हो गया।")
    if m := _HINDI_APP.fullmatch(t):
        app = m[1]
        # Hindi words are things such as doors, files or "my": those go to the model.
        known_app = re.fullmatch(r"youtube|spotify|chrome|whatsapp|google|notepad|calculator|calendar", app)
        if known_app or (re.fullmatch(r"[a-z0-9 ]+", app) and len(app.split()) <= 3 and not _NOT_APPS.search(app)
                         and not any(hinglish.known(w) for w in app.split())):
            return "open_app", {"app_name": app}, ""
    return None


def match_fast_intent(text: str) -> Intent | None:
    if hinglish.is_hindi(text):
        return _match_hindi(text)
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
    if m := re.fullmatch(r"(mute|unmute)(?: the)?(?: volume| sound| computer)?", low):
        return "computer_settings", {"action": m.group(1)}, "Done."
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
