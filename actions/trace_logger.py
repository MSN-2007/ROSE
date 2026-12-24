"""
actions/trace_logger.py — what ROSE was asked, the steps it took and how each went.

A run is one request. A step is one tool call inside it. A step approved later
still belongs to the run that asked for it. Credentials are masked, results are
cut to 500 characters, and everything stays in memory/rose.db.
"""
from __future__ import annotations

import json
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from actions.security_broker import redact
from memory.db import get_db

current_run: ContextVar[str | None] = ContextVar("current_run", default=None)


@dataclass
class ToolTrace:
    trace_id: str
    tool_name: str
    parameters: dict[str, Any]
    result: Any
    latency_ms: float
    status: str  # "success" | "error"
    tier: int
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _step(row: Any) -> dict[str, Any]:
    return {**{k: row[k] for k in ("trace_id", "timestamp", "tool_name", "result", "latency_ms", "status", "tier")},
            "parameters": json.loads(row["parameters"])}


def _engine() -> str:
    """The model that answers now, and whose computer it runs on."""
    from core.cluster import URL
    from core import llm_client
    from memory.config_manager import get_mode, load_api_keys
    cfg = load_api_keys()
    if get_mode() != "local":
        return "Google Gemini (cloud)"
    url = str(cfg.get("llm_url") or "http://localhost")
    where = "your computers together" if url.rstrip("/") == URL else "this computer" if llm_client.is_local_url(url) else "another server"
    found = llm_client._cached_resolved_model   # the installed model that stands in for the chosen one
    model = found[2] if found and found[0] == url.rstrip("/") else cfg.get("llm_model") or llm_client._DEFAULTS["llm_model"]
    return f"{model} ({where})"


class TraceLogger:
    # ── Runs ─────────────────────────────────────────────────────────────────

    def start_run(self, request: str, source: str = "user") -> str:
        run_id = uuid.uuid4().hex[:12]
        with get_db().write() as db:
            # Tied to the open conversation, so deleting that also deletes this.
            db.execute("INSERT INTO runs(id, conversation_id, started, source, request, status, engine) VALUES "
                       "(?, (SELECT id FROM conversations ORDER BY updated DESC, id DESC LIMIT 1), ?, ?, ?, 'running', ?)",
                       (run_id, time.time(), source, request[:2000], _engine()))
        return run_id

    def finish_run(self, run_id: str, status: str, reply: str = "", seconds: float = 0.0, skill: str = "") -> None:
        """status: done | failed | stopped | waiting. Time adds up when a run continues after an approval."""
        with get_db().write() as db:
            db.execute("UPDATE runs SET status=?, reply=CASE ? WHEN '' THEN reply ELSE ? END, seconds=seconds+?, "
                       "skill=CASE ? WHEN '' THEN skill ELSE ? END WHERE id=?",
                       (status, reply, reply[:2000], round(seconds, 2), skill, skill, run_id))

    def close_open_runs(self) -> None:
        """At start-up nothing can still be running or waiting: approvals do not outlive the process."""
        with get_db().write() as db:
            db.execute("UPDATE runs SET status='stopped' WHERE status IN ('running', 'waiting')")

    def get_runs(self, limit: int = 40, problems_only: bool = False) -> list[dict[str, Any]]:
        where = ("WHERE status='failed' OR EXISTS (SELECT 1 FROM steps WHERE run_id=runs.id AND status='error')"
                 if problems_only else "")
        runs = [dict(r) for r in get_db().all(f"SELECT * FROM runs {where} ORDER BY started DESC, rowid DESC LIMIT ?", (limit,))]
        steps: dict[str, list[dict[str, Any]]] = {r["id"]: [] for r in runs}
        marks = ",".join("?" * len(runs))
        for row in get_db().all(f"SELECT * FROM steps WHERE run_id IN ({marks}) ORDER BY id", list(steps)):
            steps[row["run_id"]].append(_step(row))
        return [{**r, "steps": steps[r["id"]]} for r in runs]

    def clear(self) -> None:
        """Delete requests and steps. The approval log is separate and stays."""
        with get_db().write() as db:
            db.execute("DELETE FROM steps")
            db.execute("DELETE FROM runs WHERE status NOT IN ('running', 'waiting')")

    # ── Steps ────────────────────────────────────────────────────────────────

    def log_tool_call(self, tool_name: str, parameters: dict[str, Any], result: Any, duration_sec: float,
                      tier: int = 0, status: str = "success", run_id: str | None = None) -> ToolTrace:
        trace = ToolTrace(trace_id=uuid.uuid4().hex[:12], tool_name=tool_name, parameters=redact(parameters),
                          result=str(result)[:500], latency_ms=round(duration_sec * 1000, 2), tier=tier, status=status)
        shown = {k: v[:1000] + " …" if isinstance(v, str) and len(v) > 1000 else v for k, v in trace.parameters.items()}
        with get_db().write() as db:
            db.execute("INSERT INTO steps(trace_id, run_id, timestamp, tool_name, parameters, result, latency_ms, status, tier)"
                       " VALUES (?,(SELECT id FROM runs WHERE id=?),?,?,?,?,?,?,?)",
                       (trace.trace_id, run_id or current_run.get(), trace.timestamp, tool_name,
                        json.dumps(shown, ensure_ascii=False, default=str),
                        trace.result, trace.latency_ms, status, tier))
        return trace

    def get_recent_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        """The newest steps, oldest first."""
        return [_step(r) for r in reversed(get_db().all("SELECT * FROM steps ORDER BY id DESC LIMIT ?", (limit,)))]

    def tool_stats(self, recent: int = 500) -> list[dict[str, Any]]:
        return [dict(r) for r in get_db().all(
            "SELECT tool_name AS tool, count(*) AS calls, sum(status='error') AS failures, "
            "round(avg(latency_ms)) AS average_ms FROM (SELECT * FROM steps ORDER BY id DESC LIMIT ?) "
            "GROUP BY tool_name ORDER BY calls DESC, tool_name", (recent,))]

    def report(self, days: int = 7) -> dict[str, Any]:
        """What ran in the last days, on which model, for how long and how it ended."""
        since = time.time() - days * 86400
        jobs = [dict(r) for r in get_db().all(
            "SELECT source, engine, count(*) AS requests, round(sum(seconds), 1) AS seconds, sum(status='failed') AS failed, "
            "sum(status='done') AS done FROM runs WHERE started>=? GROUP BY source, engine ORDER BY seconds DESC", (since,))]
        tools = [dict(r) for r in get_db().all(
            "SELECT tool_name AS tool, count(*) AS calls, round(sum(latency_ms)/1000, 1) AS seconds, sum(status='error') AS failed "
            "FROM steps WHERE timestamp>=? GROUP BY tool_name ORDER BY seconds DESC LIMIT 8",
            (datetime.fromtimestamp(since, timezone.utc).isoformat(),))]
        slowest = [dict(r) for r in get_db().all(
            "SELECT request, seconds, engine FROM runs WHERE started>=? AND seconds>0 ORDER BY seconds DESC LIMIT 3", (since,))]
        return {"days": days, "jobs": jobs, "tools": tools, "slowest": slowest}

    def skill_stats(self) -> dict[str, dict[str, Any]]:
        """How often each skill was used, how often that request ended well, and when it was last used."""
        return {r["skill"]: dict(r) for r in get_db().all(
            "SELECT skill, count(*) AS uses, sum(status='done') AS finished, max(started) AS last_used "
            "FROM runs WHERE skill<>'' GROUP BY skill")}

_trace_logger_instance = TraceLogger()


def get_trace_logger() -> TraceLogger:
    return _trace_logger_instance


SOURCES = {"user": "Asked by you", "schedule": "Scheduled", "system": "Started by ROSE", "voice": "Asked by you"}


def activity_report(parameters: dict, player: Any = None) -> str:
    days = max(1, min(90, int(parameters.get("days") or 7)))
    r = get_trace_logger().report(days)
    if not r["jobs"] and not r["tools"]:
        return f"Nothing ran in the last {days} days."
    lines = [f"Last {days} days:"]
    lines += [f"- {SOURCES.get(j['source'], j['source'])}, {j['engine'] or 'model not recorded'}: {j['requests']} requests, "
              f"{j['seconds']} s in total, {j['failed']} failed" for j in r["jobs"]]
    lines += ["Tools that took the most time:"] + [f"- {t['tool']}: {t['calls']} times, {t['seconds']} s, {t['failed']} failed" for t in r["tools"]]
    if r["slowest"]:
        lines += ["Slowest requests:"] + [f"- {s['request'][:80]}: {s['seconds']} s" for s in r["slowest"]]
    return "\n".join(lines)
