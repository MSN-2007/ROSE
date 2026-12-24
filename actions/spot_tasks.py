"""
actions/spot_tasks.py — find things to do in a text, a picture or the screen.

It looks when asked and never watches the screen by itself. It finds dates, flights and
recipes. The user then decides: a date becomes a calendar file, ingredients go on the
grocery list.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from memory.db import keep_note, read_note

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_DATE = re.compile(rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\.?(?:,?\s+\d{{4}})?\b|\b{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b|"
                   r"\b\d{1,2}[/.]\d{1,2}[/.]\d{4}\b", re.I)
_TIME = re.compile(r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\s*(?:[ap]\.?m\b\.?)?|\b(?:1[0-2]|[1-9])\s*[ap]\.?m\b", re.I)
_FLIGHT = re.compile(r"\b(?!AM|PM)([A-Z][A-Z0-9]|[0-9][A-Z])[ -]?(\d{2,4})\b")
_INGREDIENT = re.compile(r"^\W*((?:\d+(?:[./]\d+)?|[½¼¾⅓⅔]|\d+\s?[½¼¾])\s*(?:g|kg|ml|l|cups?|tbsps?|tsps?|tablespoons?|teaspoons?|oz|lbs?|pounds?|cloves?|pinch|"
                         r"large|small|medium|slices?|cans?|bunch)\b.{2,60}|(?:a )?(?:pinch|handful|bunch) of .{2,40})$", re.I | re.M)


def _when(text: str, now: datetime) -> tuple[datetime, bool] | None:
    """(start, has a time) of the first date in a line."""
    from dateutil import parser
    day = _DATE.search(text)
    if not day:
        return None
    try:
        start = parser.parse(day[0], dayfirst=not re.match(r"\d{4}-", day[0]), default=now.replace(hour=0, minute=0, second=0, microsecond=0))
    except (ValueError, OverflowError):
        return None
    if not re.search(r"\d{4}", day[0]) and start.date() < now.date() - timedelta(days=30):
        start = start.replace(year=start.year + 1)   # "3 January", read in December
    rest = text[:day.start()] + " " + text[day.end():]
    if clock := _TIME.search(rest):
        try:
            at = parser.parse(clock[0].replace(".", ":", 1) if re.match(r"\d{1,2}\.\d\d", clock[0]) else clock[0])
            return start.replace(hour=at.hour, minute=at.minute), True
        except (ValueError, OverflowError):
            pass
    return start, False


def find(text: str, now: datetime | None = None) -> dict[str, list]:
    now = now or datetime.now()
    lines = [" ".join(x.split()) for x in text.splitlines() if x.strip()]
    events, seen = [], set()
    travel = bool(re.search(r"\b(flight|boarding|departure|airlines?|pnr)\b", text, re.I))
    for i, line in enumerate(lines):
        # The time is often on the line below the date.
        near = line if _TIME.search(_DATE.sub(" ", line)) or i + 1 == len(lines) or _DATE.search(lines[i + 1]) else f"{line} {lines[i + 1]}"
        found = _when(near, now) if _DATE.search(line) else None
        if not found or found[0].date() < now.date() or found[0] in seen:
            continue
        seen.add(found[0])
        flight = _FLIGHT.search(" ".join(lines[max(0, i - 4):i + 4])) if travel else None
        name = f"Flight {flight[1]}{flight[2]}" if flight else (_DATE.sub("", _TIME.sub("", line)).strip(" ,:-–|") or (lines[i - 1] if i else "Event"))[:80]
        events.append({"title": name, "start": found[0].strftime("%Y-%m-%dT%H:%M" if found[1] else "%Y-%m-%d")})
    food = [m[1].strip() for m in _INGREDIENT.finditer(text)]
    return {"events": events[:10], "ingredients": food[:40] if len(food) >= 3 else []}


def _ics(text: str) -> str:
    return re.sub(r"([\\;,])", r"\\\1", text).replace("\r", "").replace("\n", "\\n")


def calendar_file(title: str, start: str, minutes: int = 60, place: str = "") -> Path:
    """Write an .ics file, which any calendar program can open."""
    from actions.file_controller import _get_documents
    begins = datetime.fromisoformat(start)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start):
        when = [f"DTSTART;VALUE=DATE:{begins:%Y%m%d}", f"DTEND;VALUE=DATE:{begins + timedelta(days=1):%Y%m%d}"]
    else:   # without a zone, a calendar takes this as local time, which is what the text meant
        when = [f"DTSTART:{begins:%Y%m%dT%H%M%S}", f"DTEND:{begins + timedelta(minutes=max(5, minutes)):%Y%m%dT%H%M%S}"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ROSE//EN", "BEGIN:VEVENT", f"UID:{uuid.uuid4()}@rose.local",
             f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", *when, f"SUMMARY:{_ics(title)}",
             *([f"LOCATION:{_ics(place)}"] if place else []), "END:VEVENT", "END:VCALENDAR", ""]
    folder = _get_documents() / "ROSE events"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w -]+", "", title).strip()[:50] or "event"
    path, n = folder / f"{begins:%Y-%m-%d} {name}.ics", 2
    while path.exists():
        path, n = folder / f"{begins:%Y-%m-%d} {name} ({n}).ics", n + 1
    path.write_text("\r\n".join(lines), encoding="utf-8", newline="")
    return path


def spot_tasks(parameters: dict, player: Any = None) -> str:
    action = str(parameters.get("action") or "find").lower()
    text = str(parameters.get("text") or "")
    if action == "find":
        if not text:
            from actions.ocr import ocr
            text = ocr({"path": str(parameters.get("path") or "")})
            if text.startswith(("Could not read", "File not found")):
                raise RuntimeError(text)
        got = find(text)
        out = [f"- Date: {e['title']}, {e['start'].replace('T', ' at ')}" for e in got["events"]]
        out += [f"- Recipe with {len(got['ingredients'])} ingredients: " + "; ".join(got["ingredients"])] if got["ingredients"] else []
        return ("Found:\n" + "\n".join(out) + "\nOffer to put dates in the calendar (add_event) or ingredients on the grocery list (add_groceries). "
                "Do neither before the user agrees.") if out else "I found no dates, flights or recipes there."
    if action == "add_event":
        title = str(parameters.get("title") or "").strip()
        if not title or not parameters.get("start"):
            raise ValueError("An event needs a title and a start, such as 2027-01-31T18:30.")
        path = calendar_file(title, str(parameters["start"]), int(parameters.get("minutes") or 60), str(parameters.get("place") or ""))
        return f"Saved {path}. Open it to add the event to your calendar."
    items: list[str] = read_note("groceries", [])
    if action == "add_groceries":
        new = [x.strip(" -•\t") for x in re.split(r"[\n;]+", text) if x.strip(" -•\t")]
        have = {x.lower() for x in items}
        new = [x[:100] for x in dict.fromkeys(new) if x.lower() not in have]
        keep_note("groceries", (items + new)[:200])
        return f"Added {len(new)} to the grocery list."
    if action == "groceries":
        return "\n".join(f"- {x}" for x in items) or "The grocery list is empty."
    if action == "clear_groceries":
        keep_note("groceries", [])
        return "The grocery list is empty now."
    raise ValueError(f"Unknown action {action}. Use find, add_event, add_groceries, groceries or clear_groceries.")
