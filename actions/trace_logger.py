"""
actions/trace_logger.py — ROSE Agent Execution Trace Logger

Logs tool calls, prompt completions, latencies, tokens, and outcomes.
Enables offline DSPy / prompt optimization and evaluation.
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
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
TRACES_FILE = BASE_DIR / "memory" / "agent_traces.json"
_lock = threading.RLock()

from actions.security_broker import redact
from memory.config_manager import write_json_atomic


@dataclass
class ToolTrace:
    trace_id: str
    tool_name: str
    parameters: dict[str, Any]
    result: Any
    latency_ms: float
    status: str  # "success" | "error" | "gated"
    tier: int
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class TraceLogger:
    def __init__(self) -> None:
        TRACES_FILE.parent.mkdir(parents=True, exist_ok=True)

    def _load_traces(self) -> list[dict[str, Any]]:
        with _lock:
            if not TRACES_FILE.exists():
                return []
            try:
                return json.loads(TRACES_FILE.read_text(encoding="utf-8"))
            except Exception:
                return []

    def log_tool_call(
        self,
        tool_name: str,
        parameters: dict[str, Any],
        result: Any,
        duration_sec: float,
        tier: int = 0,
        status: str = "success",
    ) -> ToolTrace:
        trace = ToolTrace(
            trace_id=str(uuid.uuid4())[:12],
            tool_name=tool_name,
            parameters=redact(parameters),
            result=str(result)[:500],
            latency_ms=round(duration_sec * 1000, 2),
            tier=tier,
            status=status,
        )

        with _lock:
            traces = self._load_traces()
            traces.append(asdict(trace))
            if len(traces) > 1000:
                traces = traces[-1000:]
            write_json_atomic(TRACES_FILE, traces, private=True)

        return trace

    def get_recent_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        traces = self._load_traces()
        return traces[-limit:]

    def export_dspy_dataset(self) -> list[dict[str, Any]]:
        """Exports traces formatted as DSPy training examples (input query -> tool trajectory -> result)."""
        traces = self._load_traces()
        dataset = []
        for t in traces:
            dataset.append({
                "example_id": t["trace_id"],
                "input_parameters": t["parameters"],
                "tool_selected": t["tool_name"],
                "execution_output": t["result"],
                "latency_ms": t["latency_ms"],
                "tier": t["tier"],
            })
        return dataset


_trace_logger_instance = TraceLogger()

def get_trace_logger() -> TraceLogger:
    return _trace_logger_instance
