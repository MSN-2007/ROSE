"""
actions/task_scheduler.py — ROSE Task Scheduler

Provides background scheduling for cron, interval, and one-off tasks.
Tasks are persisted to memory/scheduled_tasks.json.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
TASKS_FILE = BASE_DIR / "memory" / "scheduled_tasks.json"
_lock = threading.RLock()


@dataclass
class ScheduledTask:
    id: str
    prompt: str
    schedule_type: str  # "interval" | "cron" | "once"
    schedule_value: str  # interval seconds, cron spec, or ISO datetime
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
        self._running = False
        self._thread: threading.Thread | None = None
        TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)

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
            TASKS_FILE.write_text(
                json.dumps([t.to_dict() for t in tasks], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def list_tasks(self) -> list[dict[str, Any]]:
        return [t.to_dict() for t in self._load_tasks()]

    def add_task(self, prompt: str, schedule_type: str, schedule_value: str) -> dict[str, Any]:
        now = time.time()
        next_run = now

        if schedule_type == "interval":
            try:
                secs = float(schedule_value)
                next_run = now + secs
            except ValueError:
                secs = 3600.0
                next_run = now + secs
        elif schedule_type == "once":
            try:
                dt = datetime.fromisoformat(schedule_value)
                next_run = dt.timestamp()
            except Exception:
                next_run = now + 60.0

        task = ScheduledTask(
            id=str(uuid.uuid4())[:8],
            prompt=prompt,
            schedule_type=schedule_type,
            schedule_value=schedule_value,
            enabled=True,
            next_run=next_run,
        )

        tasks = self._load_tasks()
        tasks.append(task)
        self._save_tasks(tasks)
        return task.to_dict()

    def remove_task(self, task_id: str) -> bool:
        tasks = self._load_tasks()
        initial_len = len(tasks)
        tasks = [t for t in tasks if t.id != task_id]
        if len(tasks) < initial_len:
            self._save_tasks(tasks)
            return True
        return False

    def toggle_task(self, task_id: str, enabled: bool) -> bool:
        tasks = self._load_tasks()
        for t in tasks:
            if t.id == task_id:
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
        tasks = self._load_tasks()
        changed = False

        for task in tasks:
            if not task.enabled:
                continue
            if task.next_run > 0 and now >= task.next_run:
                task.last_run = datetime.now(timezone.utc).isoformat()
                if self._callback:
                    try:
                        self._callback(task.prompt, task)
                    except Exception as e:
                        logger.error(f"Task callback error: {e}")

                if task.schedule_type == "interval":
                    try:
                        secs = float(task.schedule_value)
                    except ValueError:
                        secs = 3600.0
                    task.next_run = now + secs
                    changed = True
                elif task.schedule_type == "once":
                    task.enabled = False
                    task.next_run = 0.0
                    changed = True
                elif task.schedule_type == "cron":
                    task.next_run = now + 3600.0  # basic cron fallback step
                    changed = True

        if changed:
            self._save_tasks(tasks)


_scheduler_instance = TaskScheduler()

def get_scheduler() -> TaskScheduler:
    return _scheduler_instance
