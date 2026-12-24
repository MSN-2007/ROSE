"""
actions/briefing_engine.py — morning and evening briefings (Tier 0).

Collects weather, calendar, unread mail, scheduled tasks and headlines in
parallel. A source that is not connected is left out instead of guessed.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from connectors.connector_manager import get_connector_manager
from memory.config_manager import load_api_keys
from memory.memory_manager import load_memory, pop_last_session


def _known(field: str) -> str:
    entry = load_memory().get("identity", {}).get(field, {})
    return str(entry.get("value", "") if isinstance(entry, dict) else entry).strip()


def _weather(city: str) -> str:
    if city in ("", "auto"):
        city = str(load_api_keys().get("city") or _known("city"))
    if not city:
        return ""
    from actions.weather_report import weather_action
    return weather_action({"city": city}).split("\nTomorrow")[0]


def _items(source: str, limit: int) -> list[dict[str, Any]]:
    mgr = get_connector_manager()
    if not mgr.is_connected(source):
        return []
    return mgr.fetch_data(source, limit=limit).get("items", [])


def _headlines() -> list[str]:
    items = _items("rss", 3)
    if not items:
        from actions.web_search import _ddg_news
        items = _ddg_news("top world news today", max_results=3)
    return [i["title"] for i in items][:3]


def _tasks_today() -> list[str]:
    from actions.task_scheduler import get_scheduler
    today = datetime.now().date()
    return [t["prompt"] for t in get_scheduler().list_tasks()
            if t["enabled"] and t["next_run"] and datetime.fromtimestamp(t["next_run"]).date() == today]


class BriefingEngine:
    def _collect(self, city: str) -> dict[str, Any]:
        jobs = {"weather": lambda: _weather(city), "events": lambda: _items("gcalendar", 6),
                "mail": lambda: _items("gmail", 5), "headlines": _headlines, "tasks": _tasks_today}
        out: dict[str, Any] = {}
        with ThreadPoolExecutor(max_workers=5) as pool:
            for name, future in {n: pool.submit(f) for n, f in jobs.items()}.items():
                try:
                    out[name] = future.result(timeout=25)
                except Exception as e:
                    print(f"[Briefing] {name} skipped: {e}")
                    out[name] = []
        today = datetime.now().date().isoformat()
        out["events"] = [e for e in out["events"] if str(e.get("start", "")).startswith(today)]
        return out

    def generate_morning_briefing(self, city: str = "auto") -> dict[str, Any]:
        now = datetime.now()
        name = str(load_api_keys().get("user_name") or _known("name"))
        part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
        previous = pop_last_session()   # consumed, so it is mentioned only once
        data = self._collect(city)

        lines = [f"Good {part}{', ' + name if name else ''}. It's {now.strftime('%A, %B')} {now.day}."]
        if previous:
            lines.append(f"Last time: {previous['summary']}")
        if data["weather"]:
            lines.append(data["weather"])
        if data["events"]:
            lines.append("Today: " + "; ".join(f"{e['title']} ({e['published'].split(', ')[-1]})" for e in data["events"]))
        if data["tasks"]:
            lines.append("Scheduled: " + "; ".join(data["tasks"][:5]))
        if data["mail"]:
            lines.append(f"Unread mail: {'; '.join(m['title'] for m in data['mail'][:3])}")
        if data["headlines"]:
            lines.append("Headlines: " + " | ".join(data["headlines"]))
        return {"type": "morning_briefing", "date": now.strftime("%A, %B %d"), "text": "\n".join(lines),
                "yesterday_recap": previous, "weather": data["weather"], **{k: data[k] for k in ("events", "mail", "headlines")}}

    def generate_evening_briefing(self) -> dict[str, Any]:
        from actions.trace_logger import get_trace_logger
        now = datetime.now()
        projects = load_memory().get("projects", {})
        today = now.date().isoformat()
        done = [t for t in get_trace_logger().get_recent_traces(200)
                if t.get("status") == "success" and datetime.fromisoformat(t["timestamp"]).astimezone().date().isoformat() == today]
        lines = [f"Wrapping up {now.strftime('%A, %B')} {now.day}.",
                 f"I ran {len(done)} action{'s' if len(done) != 1 else ''} for you today."]
        if projects:
            lines.append("Active projects: " + ", ".join(k.replace("_", " ") for k in list(projects)[:5]) + ".")
        return {"type": "evening_briefing", "date": now.strftime("%A, %B %d"), "text": " ".join(lines),
                "projects_count": len(projects), "actions_today": len(done)}


_briefing_engine = BriefingEngine()


def get_briefing_engine() -> BriefingEngine:
    return _briefing_engine


def daily_briefing(parameters: dict, player=None) -> str:
    if str(parameters.get("kind", "")).lower() == "evening":
        return _briefing_engine.generate_evening_briefing()["text"]
    return _briefing_engine.generate_morning_briefing(str(parameters.get("city") or "auto"))["text"]
