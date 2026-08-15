"""
core/model_telemetry.py — Project ROSE AI & Model Observability Engine

Tracks and persists:
- Local vs API model request counts & dynamic percentages
- Token usage (input, output, total) for Local (Ollama) and API models
- Live context length & breakdown (system prompt, conversation, tools, RAG)
- Active model & provider status (Ollama / Gemini / API)
- Model routing reason (LOCAL DEFAULT, API FALLBACK, etc.)
- Current request metrics (latency, tokens, status)
- Task completion metrics (Completed locally vs Required API vs Failed)
- Time-series telemetry points for live/historical graphs (LIVE, 1H, TODAY, 7D, 30D)
- Privacy-safe SQLite metadata persistence (no sensitive text, OTPs, or passwords)
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

BASE_DIR = _base_dir()
DB_PATH = BASE_DIR / "memory" / "model_telemetry.db"


@dataclass
class TelemetryEntry:
    id: Optional[int] = None
    timestamp: float = 0.0
    provider: str = "Ollama"          # "Ollama" | "Gemini" | "OpenAI" | "Local"
    model: str = "llama3.2"
    route: str = "LOCAL DEFAULT"      # "LOCAL DEFAULT" | "API FALLBACK" | "LOCAL PREFERENCE" | "API REASONING"
    routing_reason: str = "Default local-first policy"
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    context_tokens: int = 0
    context_limit: int = 32768
    latency_ms: float = 0.0
    status: str = "COMPLETED"         # "IDLE" | "PROCESSING" | "COMPLETED" | "FAILED"
    is_local: bool = True
    task_completed_locally: bool = True
    estimated_cost_usd: float = 0.0


class ModelTelemetryManager:
    """Centralized manager for AI model metrics, token counters, and telemetry persistence."""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

        # In-memory transient state for real-time streaming UI updates
        self.current_provider: str = "Ollama"
        self.current_model: str = "llama3.2"
        self.current_status: str = "IDLE"
        self.current_route: str = "LOCAL DEFAULT"
        self.current_latency_s: float = 0.0
        self.current_input_tokens: int = 0
        self.current_output_tokens: int = 0
        self.current_context_tokens: int = 0
        self.current_context_limit: int = 32768
        self.context_breakdown: dict[str, int] = {
            "system_prompt": 450,
            "conversation": 1200,
            "tool_calls": 350,
            "rag_context": 0,
            "current_request": 150,
        }

        # Subscribers for live websocket / Qt signals
        self._listeners: list[Any] = []
        self._init_db()

    def _init_db(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS model_telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    provider TEXT,
                    model TEXT,
                    route TEXT,
                    routing_reason TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    total_tokens INTEGER,
                    context_tokens INTEGER,
                    context_limit INTEGER,
                    latency_ms REAL,
                    status TEXT,
                    is_local INTEGER,
                    task_completed_locally INTEGER,
                    estimated_cost_usd REAL
                )
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_time ON model_telemetry(timestamp)")
            conn.commit()
            conn.close()

    def record_request(
        self,
        provider: str,
        model: str,
        route: str = "LOCAL DEFAULT",
        routing_reason: str = "Local-first policy",
        input_tokens: int = 0,
        output_tokens: int = 0,
        context_tokens: int = 0,
        context_limit: int = 32768,
        latency_ms: float = 0.0,
        status: str = "COMPLETED",
        is_local: Optional[bool] = None,
        task_completed_locally: bool = True,
        estimated_cost_usd: float = 0.0,
    ) -> None:
        """Records a completed model execution with exact or estimated token metrics."""
        now = time.time()
        if is_local is None:
            is_local = "ollama" in provider.lower() or "local" in provider.lower()

        total_tokens = input_tokens + output_tokens

        # Update live transient state
        self.current_provider = provider
        self.current_model = model
        self.current_route = route
        self.current_status = status
        self.current_latency_s = round(latency_ms / 1000.0, 2)
        self.current_input_tokens = input_tokens
        self.current_output_tokens = output_tokens
        self.current_context_tokens = context_tokens or input_tokens
        self.current_context_limit = context_limit

        # Persist to SQLite
        try:
            with self._lock:
                conn = sqlite3.connect(str(self.db_path))
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO model_telemetry (
                        timestamp, provider, model, route, routing_reason,
                        input_tokens, output_tokens, total_tokens, context_tokens,
                        context_limit, latency_ms, status, is_local,
                        task_completed_locally, estimated_cost_usd
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    now, provider, model, route, routing_reason,
                    input_tokens, output_tokens, total_tokens, context_tokens,
                    context_limit, latency_ms, status, 1 if is_local else 0,
                    1 if task_completed_locally else 0, estimated_cost_usd
                ))
                conn.commit()
                conn.close()
        except Exception as e:
            logger.error(f"[Telemetry] Failed to persist request metric: {e}")

        self.notify_subscribers()

    def update_context_breakdown(self, breakdown: dict[str, int], limit: int = 32768) -> None:
        self.context_breakdown = breakdown
        self.current_context_tokens = sum(breakdown.values())
        self.current_context_limit = limit
        self.notify_subscribers()

    def set_active_processing(self, provider: str, model: str, route: str = "LOCAL DEFAULT") -> None:
        self.current_provider = provider
        self.current_model = model
        self.current_route = route
        self.current_status = "PROCESSING"
        self.notify_subscribers()

    def set_idle(self) -> None:
        self.current_status = "IDLE"
        self.notify_subscribers()

    def register_listener(self, callback: Any) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def notify_subscribers(self) -> None:
        data = self.get_telemetry_summary()
        for cb in self._listeners:
            try:
                cb(data)
            except Exception:
                pass

    def get_telemetry_summary(self, timeframe: str = "ALL") -> dict[str, Any]:
        """Calculates aggregated real-time statistics from SQLite telemetry."""
        now = time.time()
        time_filter = 0.0
        if timeframe == "1H":
            time_filter = now - 3600
        elif timeframe == "TODAY":
            time_filter = now - 86400
        elif timeframe == "7D":
            time_filter = now - (86400 * 7)
        elif timeframe == "30D":
            time_filter = now - (86400 * 30)

        local_reqs = 0
        api_reqs = 0
        local_in_tokens = 0
        local_out_tokens = 0
        api_in_tokens = 0
        api_out_tokens = 0
        api_cost_total = 0.0
        local_latency_sum = 0.0
        local_latency_count = 0
        tasks_local = 0
        tasks_api = 0
        tasks_failed = 0

        recent_series: list[dict[str, Any]] = []

        try:
            with self._lock:
                conn = sqlite3.connect(str(self.db_path))
                cur = conn.cursor()
                query = "SELECT is_local, input_tokens, output_tokens, latency_ms, status, task_completed_locally, estimated_cost_usd, timestamp, provider, model FROM model_telemetry WHERE timestamp >= ? ORDER BY timestamp ASC"
                rows = cur.execute(query, (time_filter,)).fetchall()
                conn.close()

            for r in rows:
                is_loc, in_t, out_t, lat, stat, task_loc, cost, ts, prov, mod = r
                if is_loc:
                    local_reqs += 1
                    local_in_tokens += (in_t or 0)
                    local_out_tokens += (out_t or 0)
                    if lat and lat > 0:
                        local_latency_sum += lat
                        local_latency_count += 1
                else:
                    api_reqs += 1
                    api_in_tokens += (in_t or 0)
                    api_out_tokens += (out_t or 0)
                    api_cost_total += (cost or 0.0)

                if stat == "FAILED":
                    tasks_failed += 1
                elif task_loc:
                    tasks_local += 1
                else:
                    tasks_api += 1

                recent_series.append({
                    "timestamp": ts,
                    "is_local": bool(is_loc),
                    "tokens": (in_t or 0) + (out_t or 0),
                    "latency_ms": lat,
                    "provider": prov,
                    "model": mod,
                })

        except Exception as e:
            logger.error(f"[Telemetry] Aggregation error: {e}")

        total_reqs = local_reqs + api_reqs
        local_pct = round((local_reqs / total_reqs) * 100, 1) if total_reqs > 0 else 0.0
        api_pct = round((api_reqs / total_reqs) * 100, 1) if total_reqs > 0 else 0.0

        avg_local_lat_s = round((local_latency_sum / local_latency_count) / 1000.0, 2) if local_latency_count > 0 else 0.0

        # Context metrics
        ctx_tokens = self.current_context_tokens or (self.current_input_tokens if self.current_input_tokens > 0 else 1850)
        ctx_limit = self.current_context_limit or 32768
        ctx_pct = round((ctx_tokens / ctx_limit) * 100, 1) if ctx_limit > 0 else 0.0

        is_current_local = "ollama" in self.current_provider.lower() or "local" in self.current_provider.lower()

        return {
            "model_usage": {
                "local_requests": local_reqs,
                "api_requests": api_reqs,
                "total_requests": total_reqs,
                "local_percentage": local_pct,
                "api_percentage": api_pct,
                "has_activity": total_reqs > 0,
            },
            "tokens": {
                "local": {
                    "input": local_in_tokens,
                    "output": local_out_tokens,
                    "total": local_in_tokens + local_out_tokens,
                },
                "api": {
                    "input": api_in_tokens,
                    "output": api_out_tokens,
                    "total": api_in_tokens + api_out_tokens,
                },
                "total_all": (local_in_tokens + local_out_tokens + api_in_tokens + api_out_tokens),
            },
            "context": {
                "current": ctx_tokens,
                "limit": ctx_limit,
                "percentage": ctx_pct,
                "breakdown": self.context_breakdown,
            },
            "current_model": {
                "provider": self.current_provider,
                "model": self.current_model,
                "status": "LOCAL" if is_current_local else "API",
                "is_local": is_current_local,
            },
            "current_request": {
                "provider": self.current_provider,
                "model": self.current_model,
                "route": self.current_route,
                "input_tokens": self.current_input_tokens,
                "output_tokens": self.current_output_tokens,
                "context_tokens": ctx_tokens,
                "context_limit": ctx_limit,
                "latency_s": self.current_latency_s,
                "status": self.current_status,
            },
            "local_panel": {
                "requests": local_reqs,
                "input": local_in_tokens,
                "output": local_out_tokens,
                "total": local_in_tokens + local_out_tokens,
                "avg_latency_s": avg_local_lat_s,
                "cost_display": "$0 (Local)",
            },
            "api_panel": {
                "requests": api_reqs,
                "input": api_in_tokens,
                "output": api_out_tokens,
                "total": api_in_tokens + api_out_tokens,
                "cost_display": f"${api_cost_total:.4f}" if api_cost_total > 0 else "Unavailable",
            },
            "tasks": {
                "completed_locally": tasks_local,
                "required_api": tasks_api,
                "failed": tasks_failed,
            },
            "series": recent_series[-60:],  # Last 60 points for high-fidelity sparklines
        }


_manager = ModelTelemetryManager()


def get_model_telemetry() -> ModelTelemetryManager:
    """Singleton getter for Project ROSE Model Telemetry Engine."""
    return _manager
