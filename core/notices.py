"""
core/notices.py — when to mention things nobody asked for right now.

Headlines from watched topics are held and told together, never one by one. Quiet hours hold
them until morning. When nobody reacts, ROSE waits longer before the next round, up to eight
hours; one reaction brings it back to an hour. Warnings about the computer don't pass through here.
"""
from __future__ import annotations

import time
from datetime import datetime

from memory.config_manager import load_api_keys
from memory.db import keep_note, read_note

SHORTEST, LONGEST, REACTION = 3600.0, 8 * 3600.0, 900.0


def in_quiet_hours(now: datetime | None = None) -> bool:
    cfg = load_api_keys()
    start, end = str(cfg.get("quiet_from") or ""), str(cfg.get("quiet_to") or "")
    if not start or not end or start == end:
        return False
    at = (now or datetime.now()).strftime("%H:%M")
    return start <= at < end if start < end else at >= start or at < end


class Notices:
    def _load(self) -> dict:
        return {"held": [], "wait": SHORTEST, "last": 0.0, "open": False, **read_note("notices", {})}

    def add(self, text: str) -> None:
        state = self._load()
        if text not in state["held"]:
            state["held"] = [*state["held"], text][-20:]
            keep_note("notices", state)

    def heard_user(self) -> None:
        """The user spoke. Soon after a round, that counts as a reaction."""
        state = self._load()
        if state["open"]:
            if time.time() - state["last"] <= REACTION:
                state["wait"] = SHORTEST
            else:
                state["wait"] = min(LONGEST, state["wait"] * 2)
            state["open"] = False
            keep_note("notices", state)

    def take(self) -> list[str]:
        """Everything held, when this is a good moment. Otherwise nothing."""
        state = self._load()
        if not state["held"] or in_quiet_hours():
            return []
        wait = min(LONGEST, state["wait"] * 2) if state["open"] and time.time() - state["last"] > REACTION else state["wait"]
        if time.time() - state["last"] < wait:
            return []
        keep_note("notices", {"held": [], "wait": wait, "last": time.time(), "open": True})
        return state["held"]
