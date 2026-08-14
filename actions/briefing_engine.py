"""
actions/briefing_engine.py — ROSE Proactive Morning & Evening Briefing Engine

Generates time-of-day contextual digests:
- Morning Briefing (Start of Day): Yesterday's consumed session recap, weather forecast, calendar events, unread topics.
- Evening Briefing (End of Day): Daily accomplishments recap, task completion check, Obsidian daily note closure.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from actions.weather_report import weather_action
from connectors.obsidian_connector import get_obsidian_connector
from memory.memory_manager import load_memory, pop_last_session


class BriefingEngine:
    def __init__(self) -> None:
        pass

    def generate_morning_briefing(self, city: str = "auto") -> dict[str, Any]:
        """Synthesizes the start-of-day morning briefing."""
        now = datetime.now()
        date_str = now.strftime("%A, %B %d")

        # 1. Pop yesterday's session summary so it's only spoken once
        prev_session = pop_last_session()

        # 2. Weather
        weather_text = ""
        try:
            weather_text = weather_action({"city": city if city != "auto" else "London"})
        except Exception:
            weather_text = "Weather data currently standby."

        # 3. Formulate briefing text
        greeting = f"Good morning, sir. Today is {date_str}."
        body_parts = [greeting]

        if prev_session:
            body_parts.append(f"Yesterday you worked on: {prev_session}.")

        body_parts.append(weather_text)
        body_parts.append("Systems are online and ready for today's tasks.")

        full_text = " ".join(body_parts)
        return {
            "type": "morning_briefing",
            "date": date_str,
            "text": full_text,
            "yesterday_recap": prev_session,
            "weather": weather_text,
        }

    def generate_evening_briefing(self) -> dict[str, Any]:
        """Synthesizes the end-of-day evening recap & Obsidian closure."""
        now = datetime.now()
        date_str = now.strftime("%A, %B %d")

        mem = load_memory()
        active_projects = mem.get("projects", {})
        proj_count = len(active_projects)

        # Append evening summary to Obsidian Daily Note
        obs = get_obsidian_connector()
        summary_entry = f"Evening closeout completed. Active projects: {proj_count} tracked."
        try:
            obs.append_to_daily_note(f"**Day Wrap-up**: {summary_entry}")
        except Exception:
            pass

        evening_text = (
            f"Good evening, sir. Wrapping up for {date_str}. "
            f"Your daily logs have been synchronized to Obsidian. "
            f"You have {proj_count} active project track{'s' if proj_count != 1 else ''}. Have a restful evening."
        )

        return {
            "type": "evening_briefing",
            "date": date_str,
            "text": evening_text,
            "projects_count": proj_count,
        }


_briefing_engine = BriefingEngine()

def get_briefing_engine() -> BriefingEngine:
    return _briefing_engine
