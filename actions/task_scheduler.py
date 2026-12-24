"""
actions/task_scheduler.py — ROSE Task Scheduler

Provides background scheduling for cron, interval, and one-off tasks, and for
heavy jobs ("idle") that wait until nobody is using the computer.
Tasks are persisted to memory/scheduled_tasks.json.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from memory.config_manager import write_json_atomic

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
TASKS_FILE = BASE_DIR / "memory" / "scheduled_tasks.json"
_lock = threading.RLock()


MIN_INTERVAL_SEC = 30
IDLE_GAP_SEC = 60   # between idle checks, and between two idle jobs
_CRON_NAMES = {n: i for i, n in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DOW_NAMES = {n: i for i, n in enumerate("sun mon tue wed thu fri sat".split())}
_CRON_ALIASES = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@weekly": "0 0 * * 0",
                 "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *"}


def _cron_field(spec: str, lo: int, hi: int, names: dict[str, int] | None = None) -> set[int]:
    def num(token: str) -> int:
        value = (names or {}).get(token.lower())
        value = int(token) if value is None else value
        if not lo <= value <= hi:
            raise ValueError(f"'{token}' is outside {lo}-{hi}")
        return value

    out: set[int] = set()
    for part in spec.split(","):
        body, _, step = part.partition("/")
        stride = int(step) if step else 1
        if stride < 1:
            raise ValueError("cron step must be at least 1")
        if body == "*":
            start, end = lo, hi
        elif "-" in body:
            start, end = (num(x) for x in body.split("-", 1))
        else:
            start = num(body)
            end = hi if step else start
        if start > end:
            raise ValueError(f"bad cron range '{body}'")
        out.update(range(start, end + 1, stride))
    return out


def next_cron_run(spec: str, after: datetime) -> datetime:
    """Next local time matching a 5-field cron expression, strictly after `after`."""
    fields = _CRON_ALIASES.get(spec.strip().lower(), spec).split()
    if len(fields) != 5:
        raise ValueError("cron needs 5 fields: minute hour day month weekday")
    minutes = _cron_field(fields[0], 0, 59)
    hours   = _cron_field(fields[1], 0, 23)
    days    = _cron_field(fields[2], 1, 31)
    months  = _cron_field(fields[3], 1, 12, _CRON_NAMES)
    dows    = {d % 7 for d in _cron_field(fields[4], 0, 7, _DOW_NAMES)}
    any_day, any_dow = fields[2].startswith("*"), fields[4].startswith("*")

    day = after.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(366 * 5):   # long enough to reach 29 February
        in_dom, in_dow = day.day in days, (day.weekday() + 1) % 7 in dows
        # Standard cron: when both day fields are restricted, either may match.
        day_ok = (in_dom and in_dow) if (any_day or any_dow) else (in_dom or in_dow)
        if day.month in months and day_ok:
            for h in sorted(hours):
                for m in sorted(minutes):
                    candidate = day.replace(hour=h, minute=m)
                    if candidate > after:
                        return candidate
        day += timedelta(days=1)
    raise ValueError(f"cron expression '{spec}' never matches")


def _first_run(schedule_type: str, value: str, now: float) -> float:
    """Validate a schedule and return its first run time. Raises ValueError."""
    if schedule_type == "idle":
        return 0.0   # no clock time: the idle check decides
    if schedule_type == "interval":
        secs = float(value)
        if not MIN_INTERVAL_SEC <= secs < float("inf"):
            raise ValueError(f"interval must be at least {MIN_INTERVAL_SEC} seconds")
        return now + secs
    if schedule_type == "once":
        run_at = datetime.fromisoformat(value).timestamp()
        if run_at <= now:
            raise ValueError("that time has already passed")
        return run_at
    if schedule_type == "cron":
        return next_cron_run(value, datetime.fromtimestamp(now)).timestamp()
    raise ValueError(f"unknown schedule type '{schedule_type}'")


@dataclass
class ScheduledTask:
    id: str
    prompt: str
    schedule_type: str  # "interval" | "cron" | "once" | "idle"
    schedule_value: str  # interval seconds, cron spec, ISO datetime, or empty for idle
    enabled: bool = True
    next_run: float = 0.0
    last_run: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduledTask:
        return cls(
            id=data["id"],
            prompt=data["prompt"],
            schedule_type=data.get("schedule_type", "interval"),
            schedule_value=str(data.get("schedule_value", "3600")),
            enabled=data.get("enabled", True),
            next_run=float(data.get("next_run", 0.0)),
            last_run=data.get("last_run"),
            created_at=data.get("created_at", datetime.now(timezone.utc).isoformat()),
            metadata=data.get("metadata", {}),
        )


class TaskScheduler:
    """Manages scheduled tasks with persistent storage and a background tick loop."""

    def __init__(self, callback: Callable[[str, ScheduledTask], Any] | None = None) -> None:
        self._callback = callback
        self._idle_check: Callable[[], bool] | None = None
        self._next_idle_look = 0.0
        self._running = False
        self._thread: threading.Thread | None = None
        TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)

    def set_callback(self, callback: Callable[[str, ScheduledTask], Any]) -> None:
        self._callback = callback

    def set_idle_check(self, check: Callable[[], bool]) -> None:
        """`check` says whether an "idle" job may start now."""
        self._idle_check = check

    def _load_tasks(self) -> list[ScheduledTask]:
        with _lock:
            if not TASKS_FILE.exists():
                return []
            try:
                data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
                return [ScheduledTask.from_dict(t) for t in data if isinstance(t, dict)]
            except Exception as e:
                logger.error(f"Error loading tasks: {e}")
                return []

    def _save_tasks(self, tasks: list[ScheduledTask]) -> None:
        with _lock:
            write_json_atomic(TASKS_FILE, [t.to_dict() for t in tasks])

    def list_tasks(self) -> list[dict[str, Any]]:
        return [t.to_dict() for t in self._load_tasks()]

    def add_task(self, prompt: str, schedule_type: str, schedule_value: str) -> dict[str, Any]:
        """Create a task. Raises ValueError when the schedule is invalid."""
        next_run = _first_run(schedule_type, str(schedule_value), time.time())
        task = ScheduledTask(
            id=str(uuid.uuid4())[:8],
            prompt=prompt,
            schedule_type=schedule_type,
            schedule_value=str(schedule_value),
            enabled=True,
            next_run=next_run,
        )

        with _lock:
            tasks = self._load_tasks()
            tasks.append(task)
            self._save_tasks(tasks)
        return task.to_dict()

    def remove_task(self, task_id: str) -> bool:
        with _lock:
            tasks = self._load_tasks()
            kept = [t for t in tasks if t.id != task_id]
            if len(kept) == len(tasks):
                return False
            self._save_tasks(kept)
            return True

    def toggle_task(self, task_id: str, enabled: bool) -> bool:
        with _lock:
            tasks = self._load_tasks()
            for t in tasks:
                if t.id == task_id:
                    if enabled:
                        try:
                            t.next_run = _first_run(t.schedule_type, t.schedule_value, time.time())
                        except ValueError:
                            return False   # e.g. a one-off whose time has passed
                    t.enabled = enabled
                    self._save_tasks(tasks)
                    return True
        return False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="ROSE-Scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            try:
                self._tick()
            except Exception as e:
                logger.error(f"Scheduler tick error: {e}")
            time.sleep(5)

    def _tick(self) -> None:
        now = time.time()
        due: list[ScheduledTask] = []
        with _lock:   # reschedule and save first; callbacks run outside the lock
            tasks = self._load_tasks()
            for task in tasks:
                if not task.enabled or task.next_run <= 0 or now < task.next_run:
                    continue
                task.last_run = datetime.now(timezone.utc).isoformat()
                if task.schedule_type == "once":
                    task.enabled, task.next_run = False, 0.0
                else:
                    try:
                        task.next_run = _first_run(task.schedule_type, task.schedule_value, now)
                    except ValueError as e:
                        logger.error(f"Disabling task {task.id}: {e}")
                        task.enabled = False
                due.append(task)
            if due:
                self._save_tasks(tasks)

        job = self._take_idle_job(now)
        for task in [*due, *([job] if job else [])]:
            if self._callback:
                try:
                    self._callback(task.prompt, task)
                except Exception as e:
                    logger.error(f"Task callback error: {e}")


    def _take_idle_job(self, now: float) -> ScheduledTask | None:
        """The oldest waiting idle job, once nobody is using the computer. It is marked done as it starts."""
        def waiting(tasks: list[ScheduledTask]) -> list[ScheduledTask]:
            return [t for t in tasks if t.enabled and t.schedule_type == "idle"]

        if not self._idle_check or now < self._next_idle_look or not waiting(self._load_tasks()):
            return None
        self._next_idle_look = now + IDLE_GAP_SEC
        if not self._idle_check():   # outside the lock: it takes a moment
            return None
        with _lock:
            tasks = self._load_tasks()
            job = next(iter(waiting(tasks)), None)
            if job:
                job.enabled, job.last_run = False, datetime.now(timezone.utc).isoformat()
                self._save_tasks(tasks)
        return job


_scheduler_instance = TaskScheduler()

def get_scheduler() -> TaskScheduler:
    return _scheduler_instance
