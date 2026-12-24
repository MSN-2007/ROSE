"""
memory/memory_architecture.py — Project ROSE 4-Tier Memory Architecture & Retention/Pruning Engine

Defines explicit retention, pruning, compaction, and skill-update trigger policies across
ROSE's four local-first memory tiers:

- Tier A — Working / Short-Term: in-memory session buffer (cleared on reset/idle).
- Tier B — Episodic / Conversations: `memory/rose.db`, archived by `memory/archive.py`, and `long_term.json['sessions']`
  (90-day retention, auto-pruned on startup, write, and daily maintenance).
- Tier C — Semantic / Long-Term User Memory: `memory/long_term.json` (`identity` and
  `preferences` are permanent/pinned; stale `notes` and `wishes` older than 180 days without
  reinforcement are auto-pruned).
- Tier D — Procedural / Traces & Skill Knowledge: `memory/agent_traces.json` compacted and
  pruned after 30 days once distilled into aggregate stats; `memory/hardware_kb.json` and
  `memory/model_benchmarks.json` retain learned knowledge permanently while capping raw
  feedback logs to 90 days.

Security Tiers:
- Tier 0 (read-only): `get_retention_policy()`, `should_trigger_skill_update()`,
  `run_memory_maintenance(dry_run=True)`
- Tier 1 (reversible local maintenance): `run_memory_maintenance(dry_run=False)`,
  `prune_and_compact_traces(dry_run=False)`, `prune_procedural_feedback_logs(dry_run=False)`

Headless, task-first, zero UI coupling, zero external dependencies.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from memory import memory_manager as mm
from memory.config_manager import write_json_atomic

# ── Retention & Trigger Constants ─────────────────────────────────────────────

WORKING_IDLE_TIMEOUT_MINUTES: int = 30
CONVERSATION_RETENTION_DAYS: int = mm.CONVERSATION_RETENTION_DAYS  # 90
STALE_NOTE_RETENTION_DAYS: int = mm.STALE_NOTE_RETENTION_DAYS      # 180
TRACE_RETENTION_DAYS: int = 30
FEEDBACK_LOG_RETENTION_DAYS: int = 90

# Skill-update decision thresholds (aligned with core/self_improvement.py)
REPAIR_FAILURE_COUNT: int = 2
REPAIR_MIN_RUNS: int = 3
REPAIR_SUCCESS_RATE_THRESHOLD: float = 0.60
CRYSTALLIZE_CONSECUTIVE_SUCCESSES: int = 3
ARCHIVE_UNUSED_DAYS: int = 180
ARCHIVE_MIN_RUNS: int = 5
ARCHIVE_SUCCESS_RATE_THRESHOLD: float = 0.40

TRACES_FILE: Path = mm.BASE_DIR / "memory" / "agent_traces.json"

_lock = threading.RLock()


def _normalize_now(now: datetime | None) -> datetime:
    ref = now or datetime.now(timezone.utc)
    return ref if ref.tzinfo is not None else ref.replace(tzinfo=timezone.utc)


def _resolve_traces_file() -> Path:
    """Resolve trace archive file (supports `actions.trace_logger.TRACES_FILE` if present, else `TRACES_FILE`)."""
    try:
        import actions.trace_logger as tl
        if hasattr(tl, "TRACES_FILE"):
            return Path(tl.TRACES_FILE)
    except Exception:
        pass
    return Path(TRACES_FILE)


def _resolve_hardware_kb_file() -> Path:
    """Resolve `skills.catalog.hardware_controller.KB_FILE` dynamically."""
    try:
        import skills.catalog.hardware_controller as hc
        return Path(hc.KB_FILE)
    except Exception:
        return mm.BASE_DIR / "memory" / "hardware_kb.json"


def _resolve_benchmark_file() -> Path:
    """Resolve `skills.catalog.model_selector.BENCHMARK_FILE` dynamically."""
    try:
        import skills.catalog.model_selector as ms
        return Path(ms.BENCHMARK_FILE)
    except Exception:
        return mm.BASE_DIR / "memory" / "model_benchmarks.json"


def get_retention_policy() -> dict[str, Any]:
    """
    Return the canonical, machine-readable retention, pruning, and skill-update policy
    across all 4 memory tiers (Tier 0 read-only).
    """
    return {
        "version": 1,
        "constants": {
            "working_idle_timeout_minutes": WORKING_IDLE_TIMEOUT_MINUTES,
            "conversation_retention_days": CONVERSATION_RETENTION_DAYS,
            "stale_note_retention_days": STALE_NOTE_RETENTION_DAYS,
            "trace_retention_days": TRACE_RETENTION_DAYS,
            "feedback_log_retention_days": FEEDBACK_LOG_RETENTION_DAYS,
        },
        "tiers": {
            "tier_a_working": {
                "name": "Working / Short-Term",
                "storage": ["in-memory session buffer"],
                "persistence": "ephemeral",
                "retention_days": 0,
                "idle_timeout_minutes": WORKING_IDLE_TIMEOUT_MINUTES,
                "pruning_triggers": ["session_reset", "idle_timeout", "process_exit"],
                "permanent_keys": [],
                "skill_update_role": (
                    "Captures live user corrections and multi-step tool trajectories "
                    "within the active session."
                ),
            },
            "tier_b_episodic": {
                "name": "Episodic / Conversations",
                "storage": [
                    "memory/rose.db",
                    "memory/long_term.json['sessions']",
                ],
                "persistence": "local_json",
                "retention_days": CONVERSATION_RETENTION_DAYS,
                "pruning_triggers": ["startup", "on_write", "daily_maintenance"],
                "permanent_keys": [],
                "skill_update_role": (
                    "Supplies recent conversational context and session summaries "
                    "before raw turns expire at 90 days."
                ),
            },
            "tier_c_semantic": {
                "name": "Semantic / Long-Term User Memory",
                "storage": [
                    "memory/long_term.json",
                    "memory/lessons.json",
                ],
                "persistence": "local_json",
                "retention_days": STALE_NOTE_RETENTION_DAYS,
                "prunable_categories": list(mm.PRUNABLE_NOTE_CATEGORIES),
                "permanent_keys": sorted(mm.PERMANENT_CATEGORIES),
                "pruning_triggers": ["daily_maintenance", "explicit_forget"],
                "skill_update_role": (
                    "Pinned identity/preferences and user lessons guide all prompts "
                    "and skill parameterization."
                ),
            },
            "tier_d_procedural": {
                "name": "Procedural / Traces & Skill Knowledge",
                "storage": [
                    "memory/agent_traces.json",
                    "memory/trace_summaries.json",
                    "memory/hardware_kb.json",
                    "memory/model_benchmarks.json",
                ],
                "persistence": "local_json",
                "trace_retention_days": TRACE_RETENTION_DAYS,
                "feedback_log_retention_days": FEEDBACK_LOG_RETENTION_DAYS,
                "permanent_keys": [
                    "hardware_kb.boards",
                    "model_benchmarks.archived_summary",
                    "trace_summaries.tools",
                ],
                "pruning_triggers": ["daily_maintenance", "distill_and_compact"],
                "skill_update_role": (
                    "Raw traces and feedback logs drive automated repair, "
                    "crystallization, and archive-candidate signals."
                ),
            },
        },
        "skill_update_thresholds": {
            "repair": {
                "recent_failures_gte": REPAIR_FAILURE_COUNT,
                "or_min_runs_gte": REPAIR_MIN_RUNS,
                "and_success_rate_lt": REPAIR_SUCCESS_RATE_THRESHOLD,
            },
            "crystallize": {
                "consecutive_successes_gte": CRYSTALLIZE_CONSECUTIVE_SUCCESSES,
            },
            "archive_candidate": {
                "unused_days_gt": ARCHIVE_UNUSED_DAYS,
                "or_min_runs_gte": ARCHIVE_MIN_RUNS,
                "and_success_rate_lt": ARCHIVE_SUCCESS_RATE_THRESHOLD,
            },
        },
    }


def prune_and_compact_traces(
    retention_days: int = TRACE_RETENTION_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Tier D maintenance: compact `agent_traces.json` entries older than `retention_days`
    (default: 30 days) into distilled per-tool aggregates in `trace_summaries.json`,
    then prune the raw expired traces.
    """
    ref_now = _normalize_now(now)
    cutoff = ref_now - timedelta(days=retention_days)
    traces_file = _resolve_traces_file()
    summary_file = traces_file.parent / "trace_summaries.json"

    pruned_traces = 0
    kept_traces = 0
    compacted_tools: dict[str, dict[str, Any]] = {}

    with _lock:
        if traces_file.exists():
            try:
                raw_traces = json.loads(traces_file.read_text(encoding="utf-8"))
            except Exception:
                raw_traces = []

            if isinstance(raw_traces, list):
                kept: list[dict[str, Any]] = []
                expired: list[dict[str, Any]] = []
                for entry in raw_traces:
                    if not isinstance(entry, dict):
                        continue
                    ts = str(entry.get("timestamp", ""))
                    if mm._is_within_retention(ts, cutoff):
                        kept.append(entry)
                    else:
                        expired.append(entry)

                kept_traces = len(kept)
                pruned_traces = len(expired)

                if expired:
                    # Distill expired traces into per-tool aggregate stats
                    for entry in expired:
                        tool = str(entry.get("tool_name") or "unknown")
                        bucket = compacted_tools.setdefault(
                            tool,
                            {
                                "calls": 0,
                                "successes": 0,
                                "errors": 0,
                                "gated": 0,
                                "total_latency_ms": 0.0,
                            },
                        )
                        bucket["calls"] += 1
                        status = str(entry.get("status", "")).lower()
                        if status == "success":
                            bucket["successes"] += 1
                        elif status == "error":
                            bucket["errors"] += 1
                        elif status == "gated":
                            bucket["gated"] += 1
                        try:
                            bucket["total_latency_ms"] += float(entry.get("latency_ms", 0.0) or 0.0)
                        except (TypeError, ValueError):
                            pass

                    if not dry_run:
                        # Merge into persistent distilled trace summary store
                        existing_summary: dict[str, Any] = {"version": 1, "tools": {}}
                        if summary_file.exists():
                            try:
                                loaded_sum = json.loads(summary_file.read_text(encoding="utf-8"))
                                if isinstance(loaded_sum, dict) and isinstance(loaded_sum.get("tools"), dict):
                                    existing_summary = loaded_sum
                            except Exception:
                                pass

                        tools_store: dict[str, dict[str, Any]] = existing_summary.setdefault("tools", {})
                        for tool, stats in compacted_tools.items():
                            prev = tools_store.get(
                                tool,
                                {"calls": 0, "successes": 0, "errors": 0, "gated": 0, "total_latency_ms": 0.0},
                            )
                            total_calls = int(prev.get("calls", 0)) + stats["calls"]
                            total_lat = float(prev.get("total_latency_ms", 0.0)) + stats["total_latency_ms"]
                            tools_store[tool] = {
                                "calls": total_calls,
                                "successes": int(prev.get("successes", 0)) + stats["successes"],
                                "errors": int(prev.get("errors", 0)) + stats["errors"],
                                "gated": int(prev.get("gated", 0)) + stats["gated"],
                                "total_latency_ms": round(total_lat, 2),
                                "avg_latency_ms": round(total_lat / max(1, total_calls), 2),
                                "last_compacted_at": ref_now.isoformat(),
                            }

                        existing_summary["updated_at"] = ref_now.isoformat()
                        summary_file.parent.mkdir(parents=True, exist_ok=True)
                        write_json_atomic(summary_file, existing_summary, private=True)
                        write_json_atomic(traces_file, kept, private=True)

    return {
        "pruned_traces": pruned_traces,
        "kept_traces": kept_traces,
        "compacted_tools": sorted(compacted_tools.keys()),
        "retention_days": retention_days,
        "dry_run": dry_run,
    }


def prune_procedural_feedback_logs(
    retention_days: int = FEEDBACK_LOG_RETENTION_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Tier D maintenance: cap raw feedback logs in `hardware_kb.json` (`feedback_log`) and
    `model_benchmarks.json` (`records`) to `retention_days` (default: 90 days) while
    preserving all learned board profiles and distilled benchmark summaries.
    """
    ref_now = _normalize_now(now)
    cutoff = ref_now - timedelta(days=retention_days)

    pruned_hardware_feedback = 0
    pruned_benchmark_records = 0

    with _lock:
        # 1. Hardware KB: preserve `boards` permanently, cap `feedback_log` to 90 days
        kb_file = _resolve_hardware_kb_file()
        if kb_file.exists():
            try:
                kb = json.loads(kb_file.read_text(encoding="utf-8"))
                if isinstance(kb, dict) and isinstance(kb.get("feedback_log"), list):
                    raw_log = kb["feedback_log"]
                    kept_log = [
                        item for item in raw_log
                        if isinstance(item, dict)
                        and mm._is_within_retention(str(item.get("timestamp", "")), cutoff)
                    ]
                    pruned_hardware_feedback = len(raw_log) - len(kept_log)
                    if pruned_hardware_feedback > 0 and not dry_run:
                        kb["feedback_log"] = kept_log
                        write_json_atomic(kb_file, kb, private=True)
            except Exception as e:
                print(f"[MemoryArch] ⚠️ Hardware feedback prune error: {e}")

        # 2. Model Benchmarks: distill expired `records` into `archived_summary`, cap raw logs to 90 days
        bench_file = _resolve_benchmark_file()
        if bench_file.exists():
            try:
                bench = json.loads(bench_file.read_text(encoding="utf-8"))
                if isinstance(bench, dict) and isinstance(bench.get("records"), list):
                    raw_records = bench["records"]
                    kept_records: list[dict[str, Any]] = []
                    expired_records: list[dict[str, Any]] = []
                    for rec in raw_records:
                        if not isinstance(rec, dict):
                            continue
                        if mm._is_within_retention(str(rec.get("timestamp", "")), cutoff):
                            kept_records.append(rec)
                        else:
                            expired_records.append(rec)

                    pruned_benchmark_records = len(expired_records)
                    if pruned_benchmark_records > 0 and not dry_run:
                        archived = bench.setdefault("archived_summary", {})
                        for rec in expired_records:
                            key = f"{rec.get('model', 'unknown')}::{rec.get('task', 'chat')}"
                            prev = archived.get(
                                key,
                                {"count": 0, "total_tps": 0.0, "total_rating": 0.0},
                            )
                            count = int(prev.get("count", 0)) + 1
                            total_tps = float(prev.get("total_tps", 0.0)) + float(rec.get("tokens_per_sec", 0.0) or 0.0)
                            total_rating = float(prev.get("total_rating", 0.0)) + float(rec.get("rating", 3) or 3)
                            archived[key] = {
                                "count": count,
                                "total_tps": round(total_tps, 2),
                                "avg_tokens_per_sec": round(total_tps / count, 2),
                                "total_rating": round(total_rating, 2),
                                "avg_rating": round(total_rating / count, 2),
                                "updated_at": ref_now.isoformat(),
                            }
                        bench["records"] = kept_records
                        write_json_atomic(bench_file, bench, private=True)
            except Exception as e:
                print(f"[MemoryArch] ⚠️ Model benchmark prune error: {e}")

    return {
        "pruned_hardware_feedback": pruned_hardware_feedback,
        "pruned_benchmark_records": pruned_benchmark_records,
        "retention_days": retention_days,
        "dry_run": dry_run,
    }


def prune_database_records(
    conversation_days: int = CONVERSATION_RETENTION_DAYS,
    run_days: int = TRACE_RETENTION_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Prune SQLite `memory/rose.db` by age (90d conversations + messages, 30d runs + steps),
    compacting expired step rows into `trace_summaries.json` before deletion.
    `audit` remains row-capped at 5,000 entries.
    """
    ref_now = _normalize_now(now)
    traces_path = _resolve_traces_file()
    summary_path = traces_path.parent / "trace_summaries.json"

    try:
        from memory.db import get_db
        res = get_db().prune_by_age(
            conversation_days=conversation_days,
            run_days=run_days,
            now_ts=ref_now.timestamp(),
            dry_run=dry_run,
        )
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "dry_run": dry_run,
            "pruned_conversations": 0,
            "pruned_messages": 0,
            "pruned_runs": 0,
            "pruned_steps": 0,
            "compacted_tools": [],
        }

    distilled_steps: list[dict[str, Any]] = res.pop("distilled_steps", [])
    compacted_tools: set[str] = set()

    if distilled_steps and not dry_run:
        with _lock:
            existing: dict[str, Any] = {"version": 1, "tools": {}}
            if summary_path.exists():
                try:
                    loaded = json.loads(summary_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict) and isinstance(loaded.get("tools"), dict):
                        existing = loaded
                except Exception:
                    pass
            tools_map = existing.setdefault("tools", {})
            for step in distilled_steps:
                tname = str(step.get("tool_name") or "unknown")
                compacted_tools.add(tname)
                bucket = tools_map.setdefault(
                    tname,
                    {"calls": 0, "successes": 0, "failures": 0, "total_latency_ms": 0.0, "last_seen": ""},
                )
                bucket["calls"] = int(bucket.get("calls", 0)) + 1
                status = str(step.get("status") or "").lower()
                if status in ("success", "ok"):
                    bucket["successes"] = int(bucket.get("successes", 0)) + 1
                elif status in ("error", "failed", "failure"):
                    bucket["failures"] = int(bucket.get("failures", 0)) + 1
                bucket["total_latency_ms"] = round(
                    float(bucket.get("total_latency_ms", 0.0)) + float(step.get("latency_ms", 0.0)), 2
                )
                ts_str = str(step.get("timestamp") or "")
                if ts_str and ts_str > str(bucket.get("last_seen", "")):
                    bucket["last_seen"] = ts_str
                bucket["avg_latency_ms"] = round(bucket["total_latency_ms"] / max(1, bucket["calls"]), 2)
                bucket["success_rate"] = round(bucket["successes"] / max(1, bucket["calls"]), 4)
            existing["updated_at"] = ref_now.isoformat()
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(summary_path, existing, private=True)
    elif distilled_steps:
        compacted_tools = {str(s.get("tool_name") or "unknown") for s in distilled_steps}

    return {
        "ok": True,
        **res,
        "compacted_tools": sorted(compacted_tools),
        "summary_file": str(summary_path),
    }


def run_memory_maintenance(
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Execute retention & pruning across all 4 memory tiers (including SQLite
    `memory/rose.db` and JSON stores) and return structured counts and timestamps.

    Safe for headless execution (startup hook, daily cron/scheduler, or CLI).
    """
    ref_now = _normalize_now(now)

    tier_b = mm.prune_old_conversations(
        retention_days=CONVERSATION_RETENTION_DAYS,
        now=ref_now,
        dry_run=dry_run,
    )
    tier_c = mm.prune_stale_notes(
        retention_days=STALE_NOTE_RETENTION_DAYS,
        now=ref_now,
        dry_run=dry_run,
    )
    tier_d_traces = prune_and_compact_traces(
        retention_days=TRACE_RETENTION_DAYS,
        now=ref_now,
        dry_run=dry_run,
    )
    tier_d_feedback = prune_procedural_feedback_logs(
        retention_days=FEEDBACK_LOG_RETENTION_DAYS,
        now=ref_now,
        dry_run=dry_run,
    )
    db_prune = prune_database_records(
        conversation_days=CONVERSATION_RETENTION_DAYS,
        run_days=TRACE_RETENTION_DAYS,
        now=ref_now,
        dry_run=dry_run,
    )

    pruned_turns = int(tier_b.get("pruned_turns", 0))
    pruned_sessions = int(tier_b.get("pruned_sessions", 0))
    pruned_notes = int(tier_c.get("pruned_notes", 0))
    pruned_wishes = int(tier_c.get("pruned_wishes", 0))
    pruned_traces = int(tier_d_traces.get("pruned_traces", 0))
    pruned_hw = int(tier_d_feedback.get("pruned_hardware_feedback", 0))
    pruned_bench = int(tier_d_feedback.get("pruned_benchmark_records", 0))
    pruned_db_convs = int(db_prune.get("pruned_conversations", 0))
    pruned_db_msgs = int(db_prune.get("pruned_messages", 0))
    pruned_db_runs = int(db_prune.get("pruned_runs", 0))
    pruned_db_steps = int(db_prune.get("pruned_steps", 0))

    total_pruned = (
        pruned_turns
        + pruned_sessions
        + pruned_notes
        + pruned_wishes
        + pruned_traces
        + pruned_hw
        + pruned_bench
        + pruned_db_convs
        + pruned_db_msgs
        + pruned_db_runs
        + pruned_db_steps
    )

    return {
        "timestamp": ref_now.isoformat(),
        "dry_run": dry_run,
        "tiers": {
            "tier_a_working": {
                "status": "ephemeral_in_memory",
                "idle_timeout_minutes": WORKING_IDLE_TIMEOUT_MINUTES,
            },
            "tier_b_episodic": tier_b,
            "tier_c_semantic": tier_c,
            "tier_d_procedural": {
                "traces": tier_d_traces,
                "feedback_logs": tier_d_feedback,
            },
            "database": db_prune,
        },
        "totals": {
            "pruned_turns": pruned_turns,
            "pruned_sessions": pruned_sessions,
            "pruned_notes": pruned_notes,
            "pruned_wishes": pruned_wishes,
            "pruned_traces": pruned_traces,
            "pruned_hardware_feedback": pruned_hw,
            "pruned_benchmark_records": pruned_bench,
            "pruned_db_conversations": pruned_db_convs,
            "pruned_db_messages": pruned_db_msgs,
            "pruned_db_runs": pruned_db_runs,
            "pruned_db_steps": pruned_db_steps,
            "total_pruned": total_pruned,
        },
    }


def should_trigger_skill_update(trace_stats: dict[str, Any]) -> dict[str, Any]:
    """
    Evaluate distilled trace/execution metrics and decide whether memory signals
    should trigger a skill update (Tier 0 read-only decision contract).

    Accepted `trace_stats` keys (all optional, sensible defaults):
    - `total_runs` or `calls`: int
    - `failures`: int
    - `recent_failures`: int (defaults to `failures`)
    - `success_rate`: float in [0.0, 1.0] (computed if omitted)
    - `consecutive_successes`: int
    - `days_since_last_used`: float | int | None

    Returns:
    - `should_update`: bool
    - `action`: `"repair"` | `"crystallize"` | `"archive_candidate"` | `"none"`
    - `reasons`: list[str]
    - `recommended_tier`: int (0 = none, 1 = draft, 2 = live catalog mutation)
    - `metrics`: normalized metrics dict
    """
    total_runs = int(trace_stats.get("total_runs", trace_stats.get("calls", 0)) or 0)
    failures = int(trace_stats.get("failures", 0) or 0)
    recent_failures = int(trace_stats.get("recent_failures", failures) or 0)
    consecutive_successes = int(trace_stats.get("consecutive_successes", 0) or 0)
    raw_days = trace_stats.get("days_since_last_used")
    days_since_last_used: float | None = float(raw_days) if raw_days is not None else None

    if "success_rate" in trace_stats and trace_stats["success_rate"] is not None:
        success_rate = max(0.0, min(1.0, float(trace_stats["success_rate"])))
    elif total_runs > 0:
        success_rate = max(0.0, min(1.0, (total_runs - failures) / total_runs))
    else:
        success_rate = 1.0

    reasons: list[str] = []
    action = "none"
    recommended_tier = 0

    # 1. Archive candidate: stale (> 180 days unused) OR chronically failing (< 40% over >= 5 runs)
    if days_since_last_used is not None and days_since_last_used > ARCHIVE_UNUSED_DAYS:
        action = "archive_candidate"
        recommended_tier = 2
        reasons.append(
            f"Unused for {days_since_last_used:.0f} days (threshold > {ARCHIVE_UNUSED_DAYS} days)."
        )
    elif total_runs >= ARCHIVE_MIN_RUNS and success_rate < ARCHIVE_SUCCESS_RATE_THRESHOLD:
        action = "archive_candidate"
        recommended_tier = 2
        reasons.append(
            f"Success rate {success_rate:.0%} across {total_runs} runs is below "
            f"{ARCHIVE_SUCCESS_RATE_THRESHOLD:.0%} archive threshold."
        )
    # 2. Repair trigger: >= 2 recent failures OR success rate < 60% over >= 3 runs
    elif recent_failures >= REPAIR_FAILURE_COUNT or (
        total_runs >= REPAIR_MIN_RUNS and success_rate < REPAIR_SUCCESS_RATE_THRESHOLD
    ):
        action = "repair"
        recommended_tier = 2
        if recent_failures >= REPAIR_FAILURE_COUNT:
            reasons.append(
                f"{recent_failures} recent failure(s) (threshold >= {REPAIR_FAILURE_COUNT})."
            )
        if total_runs >= REPAIR_MIN_RUNS and success_rate < REPAIR_SUCCESS_RATE_THRESHOLD:
            reasons.append(
                f"Success rate {success_rate:.0%} across {total_runs} runs is below "
                f"{REPAIR_SUCCESS_RATE_THRESHOLD:.0%} repair threshold."
            )
    # 3. Crystallize / Promote trigger: >= 3 consecutive successes on a repeated pattern
    elif consecutive_successes >= CRYSTALLIZE_CONSECUTIVE_SUCCESSES:
        action = "crystallize"
        recommended_tier = 1
        reasons.append(
            f"{consecutive_successes} consecutive successes (threshold >= "
            f"{CRYSTALLIZE_CONSECUTIVE_SUCCESSES}); ready to draft reusable SKILL.md."
        )

    return {
        "should_update": action != "none",
        "action": action,
        "reasons": reasons,
        "recommended_tier": recommended_tier,
        "metrics": {
            "total_runs": total_runs,
            "failures": failures,
            "recent_failures": recent_failures,
            "success_rate": round(success_rate, 4),
            "consecutive_successes": consecutive_successes,
            "days_since_last_used": days_since_last_used,
        },
    }
