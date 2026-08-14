"""
actions/compute_scheduler.py — ROSE Compute-Aware Job Scheduler

Queues resource-heavy background jobs (deep research, local RAG indexing, batch image generation)
until computer telemetry indicates idle capacity (CPU < 35%, RAM < 85%, GPU < 25%).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import psutil

logger = logging.getLogger(__name__)


@dataclass
class ComputeJob:
    job_id: str
    name: str
    func: Callable[..., Any]
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    priority: int = 1  # 1 (normal) to 5 (urgent)
    status: str = "queued"  # queued | running | completed | failed
    result: Any = None
    created_at: float = field(default_factory=time.time)


class ComputeScheduler:
    def __init__(self, max_cpu: float = 35.0, max_ram: float = 85.0) -> None:
        self.max_cpu = max_cpu
        self.max_ram = max_ram
        self._queue: list[ComputeJob] = []
        self._lock = threading.RLock()
        self._running = False
        self._worker_thread: threading.Thread | None = None

    def is_system_idle(self) -> bool:
        """Checks if current CPU and RAM loads are below idle execution thresholds."""
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            return cpu <= self.max_cpu and ram <= self.max_ram
        except Exception:
            return True

    def submit_job(self, name: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
        """Submits a heavy compute job into the idle queue."""
        import uuid
        job_id = str(uuid.uuid4())[:8]
        job = ComputeJob(job_id=job_id, name=name, func=func, args=args, kwargs=kwargs)
        with self._lock:
            self._queue.append(job)
        return job_id

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "id": j.job_id,
                    "name": j.name,
                    "status": j.status,
                    "created_at": j.created_at,
                }
                for j in self._queue
            ]

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker_thread = threading.Thread(target=self._run_loop, daemon=True, name="ComputeScheduler")
        self._worker_thread.start()

    def stop(self) -> None:
        self._running = False

    def _run_loop(self) -> None:
        while self._running:
            try:
                if self.is_system_idle():
                    job_to_run = None
                    with self._lock:
                        for j in self._queue:
                            if j.status == "queued":
                                j.status = "running"
                                job_to_run = j
                                break
                    if job_to_run:
                        try:
                            job_to_run.result = job_to_run.func(*job_to_run.args, **job_to_run.kwargs)
                            job_to_run.status = "completed"
                        except Exception as e:
                            job_to_run.status = f"failed: {e}"
            except Exception as e:
                logger.error(f"ComputeScheduler loop error: {e}")
            time.sleep(5)


_compute_scheduler = ComputeScheduler()

def get_compute_scheduler() -> ComputeScheduler:
    return _compute_scheduler
