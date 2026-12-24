"""
core/wake_word.py — optional wake phrase, matched on the speech transcript.

This is not an acoustic detector such as Porcupine: Whisper transcribes each
utterance locally and ROSE ignores it unless it starts with a wake phrase or
follows a reply closely. Nothing is stored or sent for ignored speech.
"""
from __future__ import annotations

import re
import time
from typing import Any

FOLLOW_UP_SEC = 20.0


class WakeGate:
    def __init__(self, config: dict[str, Any]) -> None:
        self.enabled = bool(config.get("wake_word_enabled", False))
        name = str(config.get("assistant_name") or "ROSE").lower()
        phrases = config.get("wake_phrases") or [f"hey {name}", f"ok {name}", name]
        alternatives = "|".join(re.escape(str(p).lower().strip()) for p in sorted(phrases, key=len, reverse=True) if str(p).strip())
        self._pattern = re.compile(rf"^\W*(?:{alternatives or name})\b[\s,.!?:]*", re.I)
        self._open_until = 0.0

    def keep_open(self) -> None:
        """Accept follow-ups without the phrase for a short while."""
        self._open_until = time.monotonic() + FOLLOW_UP_SEC

    def filter(self, transcript: str) -> str | None:
        """The command to run, "" when only the wake phrase was said, or None to ignore."""
        text = transcript.strip()
        if not self.enabled:
            return text
        match = self._pattern.match(text)
        if match:
            self.keep_open()
            return text[match.end():].strip()
        return text if time.monotonic() < self._open_until else None
