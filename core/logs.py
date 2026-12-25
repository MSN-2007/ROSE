"""
core/logs.py — ROSE's own log file: logs/rose.log.

Log records and anything a module prints go to one rotating file (three files
of 1 MB at most), with credentials masked. Conversations are not written here;
they live in the database, where deleting them really removes them.
"""
from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "rose.log"
_SECRET = re.compile(
    r"(?i)\b(bearer\s+|(?:api[_-]?key|token|secret|password|passwd|authorization)[\"']?\s*[=:]\s*[\"']?(?:bearer\s+|basic\s+)?)[^\s\"',&}]{6,}"
    r"|\b(?:sk-|ghp_|github_pat_|xox[abp]-|AIza)[\w-]{10,}")


def mask(text: str) -> str:
    return _SECRET.sub(lambda m: (m.group(1) or "") + "•••", text)


class _MaskingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return mask(super().format(record))


class _Tee:
    """Passes writes to the console (when there is one) and logs whole lines."""

    def __init__(self, console: Any, level: int) -> None:
        self._console, self._level, self._part = console, level, ""

    def write(self, text: str) -> int:
        if self._console:
            try:
                self._console.write(text)
            except (OSError, ValueError, UnicodeError):
                pass   # a closed or narrow console must not stop ROSE
        *lines, self._part = (self._part + text).split("\n")
        for line in lines:
            if line.strip():
                logging.getLogger("rose").log(self._level, line.rstrip())
        return len(text)

    def flush(self) -> None:
        if self._console:
            try:
                self._console.flush()
            except (OSError, ValueError):
                pass

    def isatty(self) -> bool:   # there is no console when ROSE is opened from its icon
        return bool(self._console) and self._console.isatty()

    @property
    def encoding(self) -> str:
        return getattr(self._console, "encoding", None) or "utf-8"

    def __getattr__(self, name: str) -> Any:   # fileno, buffer …
        return getattr(self._console, name)


def setup_logging() -> None:
    root = logging.getLogger()
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        file = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError as e:
        print(f"[Logs] No log file: {e}")
        return
    file.setFormatter(_MaskingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(file)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "urllib3", "asyncio", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sys.stdout, sys.stderr = _Tee(sys.stdout, logging.INFO), _Tee(sys.stderr, logging.ERROR)


def recent_lines(limit: int = 200, problems_only: bool = False) -> list[str]:
    try:
        with LOG_FILE.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    if problems_only:
        lines = [x for x in lines if re.search(r" (WARNING|ERROR|CRITICAL) ", x[:80])]
    return lines[-limit:]
