"""
core/self_improvement.py — ROSE Headless Self-Improving Skill Engine.

Defines WHEN and HOW skills evolve safely from real execution telemetry:
  - Telemetry storage: local-first JSON at `memory/skill_evolution.json`
    (auto-prunes raw run logs older than 90 days while retaining aggregate stats).
  - Health evaluation (Tier 0 — read-only):
      * Repair trigger: >= 2 failures in recent runs OR success rate < 60% (with >= 3 runs).
      * Crystallize trigger: >= 3 consecutive successes on a repeated workflow/task pattern.
      * Archive trigger: unused for > 180 days OR success rate < 40% over >= 5 runs.
  - Skill update proposals:
      * Drafts (`skills/learned/_drafts/<slug>/SKILL.md`): Tier 1 (reversible write).
      * Live catalog promotion (`skills/learned/<slug>/SKILL.md`): Tier 2, gated
        through `actions.security_broker.SecurityBroker` with `dry_run=True` default.

Completely headless — zero GUI or external dependencies.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from actions.security_broker import SecurityBroker, get_security_broker
from core import agent_skills
from memory.config_manager import write_json_atomic

BASE_DIR = Path(__file__).resolve().parent.parent
EVOLUTION_FILE = BASE_DIR / "memory" / "skill_evolution.json"
# Optional override for tests; when None, resolves under agent_skills.LEARNED_DIR / "_drafts".
DRAFTS_DIR: Path | None = None

RAW_LOG_RETENTION_DAYS = 90
ARCHIVE_INACTIVITY_DAYS = 180
RECENT_RUN_WINDOW = 5
REPAIR_MIN_RECENT_FAILURES = 2
REPAIR_MIN_RUNS = 3
REPAIR_SUCCESS_RATE_THRESHOLD = 0.60
CRYSTALLIZE_CONSECUTIVE_SUCCESSES = 3
ARCHIVE_MIN_RUNS = 5
ARCHIVE_SUCCESS_RATE_THRESHOLD = 0.40
MAX_STORED_RUNS_PER_SKILL = 1000

_lock = threading.RLock()


# ── Time & Storage Helpers ───────────────────────────────────────────────────

def _parse_now(now: datetime | str | None = None) -> datetime:
    """Normalize `now` into a timezone-aware UTC datetime."""
    if now is None:
        return datetime.now(timezone.utc)
    if isinstance(now, str):
        dt = datetime.fromisoformat(now)
    elif isinstance(now, datetime):
        dt = now
    else:
        raise TypeError(f"Unsupported timestamp type: {type(now).__name__}")
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _drafts_dir() -> Path:
    if DRAFTS_DIR is not None:
        return DRAFTS_DIR
    return agent_skills.LEARNED_DIR / "_drafts"


def _empty_store() -> dict[str, Any]:
    return {"version": 1, "updated_at": None, "skills": {}}


def _load_store() -> dict[str, Any]:
    with _lock:
        if not EVOLUTION_FILE.exists():
            return _empty_store()
        try:
            data = json.loads(EVOLUTION_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("skills"), dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return _empty_store()


def _save_store(store: dict[str, Any], now_dt: datetime) -> None:
    store["updated_at"] = now_dt.isoformat()
    write_json_atomic(EVOLUTION_FILE, store, private=True)


def _prune_raw_runs(record: dict[str, Any], now_dt: datetime) -> int:
    """Drop raw run entries older than RAW_LOG_RETENTION_DAYS while keeping aggregate stats."""
    cutoff = now_dt - timedelta(days=RAW_LOG_RETENTION_DAYS)
    runs = record.get("runs", [])
    if not isinstance(runs, list):
        record["runs"] = []
        return 0
    kept: list[dict[str, Any]] = []
    pruned = 0
    for entry in runs:
        ts_raw = entry.get("timestamp") if isinstance(entry, dict) else None
        if not ts_raw:
            pruned += 1
            continue
        try:
            ts = _parse_now(ts_raw)
        except (ValueError, TypeError):
            pruned += 1
            continue
        if ts >= cutoff:
            kept.append(entry)
        else:
            pruned += 1
    if len(kept) > MAX_STORED_RUNS_PER_SKILL:
        overflow = len(kept) - MAX_STORED_RUNS_PER_SKILL
        pruned += overflow
        kept = kept[-MAX_STORED_RUNS_PER_SKILL:]
    record["runs"] = kept
    if pruned:
        record["pruned_runs"] = int(record.get("pruned_runs", 0)) + pruned
    return pruned


def _normalize_error_key(error: str) -> str:
    cleaned = " ".join(str(error).strip().split())
    return cleaned[:160] if cleaned else "unknown_error"


def _top_errors(record: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    raw_counts = record.get("error_counts")
    if isinstance(raw_counts, dict):
        for err, cnt in raw_counts.items():
            try:
                c = int(cnt)
            except (TypeError, ValueError):
                continue
            if c > 0:
                counts[str(err)] = c
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{"error": err, "count": cnt} for err, cnt in ordered]


# ── Telemetry Recording (Tier 1) ─────────────────────────────────────────────

def record_skill_run(
    skill_name: str,
    success: bool,
    latency_ms: float = 0.0,
    error: str = "",
    context: str = "",
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Log execution telemetry for a skill in `memory/skill_evolution.json`.

    Auto-prunes raw run logs older than 90 days while preserving aggregate stats.
    """
    name = str(skill_name).strip()
    if not name:
        raise ValueError("skill_name must be a non-empty string")

    now_dt = _parse_now(now)
    now_iso = now_dt.isoformat()
    ok = bool(success)
    latency = max(0.0, float(latency_ms))
    err_text = str(error or "").strip()[:500]
    ctx_text = str(context or "").strip()[:500]

    with _lock:
        store = _load_store()
        skills: dict[str, dict[str, Any]] = store.setdefault("skills", {})
        rec = skills.get(name)
        if not isinstance(rec, dict):
            rec = {
                "skill_name": name,
                "total_runs": 0,
                "total_successes": 0,
                "total_failures": 0,
                "consecutive_successes": 0,
                "consecutive_failures": 0,
                "total_latency_ms": 0.0,
                "avg_latency_ms": 0.0,
                "first_run_at": now_iso,
                "last_run_at": now_iso,
                "last_success_at": None,
                "last_failure_at": None,
                "error_counts": {},
                "pruned_runs": 0,
                "runs": [],
            }
            skills[name] = rec

        rec["total_runs"] = int(rec.get("total_runs", 0)) + 1
        rec["total_latency_ms"] = float(rec.get("total_latency_ms", 0.0)) + latency
        rec["avg_latency_ms"] = round(rec["total_latency_ms"] / rec["total_runs"], 2)
        rec["last_run_at"] = now_iso
        if not rec.get("first_run_at"):
            rec["first_run_at"] = now_iso

        if ok:
            rec["total_successes"] = int(rec.get("total_successes", 0)) + 1
            rec["consecutive_successes"] = int(rec.get("consecutive_successes", 0)) + 1
            rec["consecutive_failures"] = 0
            rec["last_success_at"] = now_iso
        else:
            rec["total_failures"] = int(rec.get("total_failures", 0)) + 1
            rec["consecutive_failures"] = int(rec.get("consecutive_failures", 0)) + 1
            rec["consecutive_successes"] = 0
            rec["last_failure_at"] = now_iso
            err_key = _normalize_error_key(err_text)
            err_counts = rec.setdefault("error_counts", {})
            err_counts[err_key] = int(err_counts.get(err_key, 0)) + 1

        rec.setdefault("runs", []).append({
            "timestamp": now_iso,
            "success": ok,
            "latency_ms": round(latency, 2),
            "error": err_text,
            "context": ctx_text,
        })
        pruned_now = _prune_raw_runs(rec, now_dt)
        _save_store(store, now_dt)

        success_rate = rec["total_successes"] / rec["total_runs"]
        return {
            "skill_name": name,
            "success": ok,
            "total_runs": rec["total_runs"],
            "total_successes": rec["total_successes"],
            "total_failures": rec["total_failures"],
            "success_rate": round(success_rate, 4),
            "consecutive_successes": rec["consecutive_successes"],
            "consecutive_failures": rec["consecutive_failures"],
            "avg_latency_ms": rec["avg_latency_ms"],
            "recent_runs_count": len(rec["runs"]),
            "pruned_runs": rec["pruned_runs"],
            "pruned_now": pruned_now,
            "last_run_at": rec["last_run_at"],
        }


# ── Health Evaluation (Tier 0) ───────────────────────────────────────────────

def _evaluate_record(name: str, rec: dict[str, Any], now_dt: datetime) -> dict[str, Any]:
    total_runs = int(rec.get("total_runs", 0))
    total_successes = int(rec.get("total_successes", 0))
    total_failures = int(rec.get("total_failures", 0))
    consecutive_successes = int(rec.get("consecutive_successes", 0))
    consecutive_failures = int(rec.get("consecutive_failures", 0))
    avg_latency_ms = float(rec.get("avg_latency_ms", 0.0))
    success_rate = (total_successes / total_runs) if total_runs > 0 else 0.0

    last_run_raw = rec.get("last_run_at")
    days_since_last_run: float | None = None
    if last_run_raw:
        try:
            delta = now_dt - _parse_now(last_run_raw)
            days_since_last_run = max(0.0, delta.total_seconds() / 86400.0)
        except (ValueError, TypeError):
            days_since_last_run = None

    runs = rec.get("runs", []) if isinstance(rec.get("runs"), list) else []
    recent_window = runs[-RECENT_RUN_WINDOW:]
    recent_failures = sum(1 for r in recent_window if isinstance(r, dict) and not r.get("success", False))

    triggers: list[str] = []
    reasons: list[str] = []

    # 1. Prune / Archive trigger: unused > 180 days OR success rate < 40% over >= 5 runs
    is_stale = days_since_last_run is not None and days_since_last_run > ARCHIVE_INACTIVITY_DAYS
    is_chronic_failure = total_runs >= ARCHIVE_MIN_RUNS and success_rate < ARCHIVE_SUCCESS_RATE_THRESHOLD
    if is_stale or is_chronic_failure:
        triggers.append("archive_candidate")
        if is_stale:
            reasons.append(f"Unused for {days_since_last_run:.1f} days (>{ARCHIVE_INACTIVITY_DAYS} days).")
        if is_chronic_failure:
            reasons.append(
                f"Low success rate {success_rate:.0%} over {total_runs} runs "
                f"(<{ARCHIVE_SUCCESS_RATE_THRESHOLD:.0%} over >={ARCHIVE_MIN_RUNS} runs)."
            )

    # 2. Repair trigger: >= 2 failures in recent runs OR success rate < 60% (with >= 3 runs)
    has_recent_failures = recent_failures >= REPAIR_MIN_RECENT_FAILURES
    has_low_rate = total_runs >= REPAIR_MIN_RUNS and success_rate < REPAIR_SUCCESS_RATE_THRESHOLD
    if has_recent_failures or has_low_rate:
        triggers.append("repair")
        if has_recent_failures:
            reasons.append(f"{recent_failures} failures in last {len(recent_window)} runs (>={REPAIR_MIN_RECENT_FAILURES}).")
        if has_low_rate:
            reasons.append(
                f"Success rate {success_rate:.0%} over {total_runs} runs "
                f"(<{REPAIR_SUCCESS_RATE_THRESHOLD:.0%} with >={REPAIR_MIN_RUNS} runs)."
            )

    # 3. Promote / Crystallize trigger: >= 3 consecutive successes
    if consecutive_successes >= CRYSTALLIZE_CONSECUTIVE_SUCCESSES:
        triggers.append("crystallize")
        reasons.append(
            f"{consecutive_successes} consecutive successes (>={CRYSTALLIZE_CONSECUTIVE_SUCCESSES}); "
            "ready to crystallize into skills/learned/."
        )

    # Primary action precedence: archive_candidate > repair > crystallize > healthy
    if "archive_candidate" in triggers:
        action = "archive_candidate"
    elif "repair" in triggers:
        action = "repair"
    elif "crystallize" in triggers:
        action = "crystallize"
    else:
        action = "healthy"

    top_errs = _top_errors(rec)
    slug = agent_skills.slugify(name)
    is_learned = bool(slug and (agent_skills.LEARNED_DIR / slug / "SKILL.md").is_file())

    return {
        "skill_name": name,
        "tracked": True,
        "action": action,
        "triggers": triggers,
        "reasons": reasons,
        "total_runs": total_runs,
        "total_successes": total_successes,
        "total_failures": total_failures,
        "success_rate": round(success_rate, 4),
        "consecutive_successes": consecutive_successes,
        "consecutive_failures": consecutive_failures,
        "recent_failures": recent_failures,
        "avg_latency_ms": round(avg_latency_ms, 2),
        "days_since_last_run": round(days_since_last_run, 2) if days_since_last_run is not None else None,
        "last_run_at": last_run_raw,
        "top_errors": top_errs,
        "is_learned_skill": is_learned,
    }


def evaluate_skill_health(
    skill_name: str | None = None,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Evaluate one or all tracked skills and decide when to repair, crystallize, or archive."""
    now_dt = _parse_now(now)
    store = _load_store()
    skills: dict[str, dict[str, Any]] = store.get("skills", {})

    if skill_name is not None:
        name = str(skill_name).strip()
        rec = skills.get(name)
        if not isinstance(rec, dict):
            return {
                "skill_name": name,
                "tracked": False,
                "action": "unknown",
                "triggers": [],
                "reasons": ["No execution telemetry recorded for this skill."],
                "total_runs": 0,
                "total_successes": 0,
                "total_failures": 0,
                "success_rate": 0.0,
                "consecutive_successes": 0,
                "consecutive_failures": 0,
                "recent_failures": 0,
                "avg_latency_ms": 0.0,
                "days_since_last_run": None,
                "last_run_at": None,
                "top_errors": [],
                "is_learned_skill": False,
            }
        return _evaluate_record(name, rec, now_dt)

    evaluations: dict[str, dict[str, Any]] = {}
    counts = {"healthy": 0, "repair": 0, "crystallize": 0, "archive_candidate": 0}
    for name in sorted(skills.keys()):
        rec = skills[name]
        if not isinstance(rec, dict):
            continue
        ev = _evaluate_record(name, rec, now_dt)
        evaluations[name] = ev
        counts[ev["action"]] = counts.get(ev["action"], 0) + 1

    return {
        "evaluated_at": now_dt.isoformat(),
        "total_skills": len(evaluations),
        "skills": evaluations,
        "summary": counts,
    }


# ── Skill Update Proposal & Promotion (Tier 1 Draft / Tier 2 Live) ──────────

def _build_skill_document(
    slug: str,
    skill_name: str,
    improvement_note: str,
    description: str = "",
    health: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Compose (description, instructions, full_markdown) for a SKILL.md update."""
    existing_body = agent_skills.load_skill(slug) or ""
    existing_meta: dict[str, str] = {}
    for s in agent_skills.list_agent_skills():
        if s["name"] == slug:
            existing_meta = {"description": s["description"]}
            break

    desc = (
        description.strip()
        or existing_meta.get("description", "").strip()
        or f"Self-improved workflow skill for {skill_name}"
    )[:500]

    sections: list[str] = []
    if existing_body:
        sections.append(existing_body.strip())
    else:
        sections.append(f"# {skill_name}\n\nReusable workflow instructions for `{skill_name}`.")

    note_block = [f"## Improvement Recipe\n\n{improvement_note.strip()}"]
    if health and health.get("tracked"):
        rate_pct = f"{health['success_rate']:.0%}"
        note_block.append(
            f"- Telemetry snapshot: {health['total_runs']} runs, "
            f"{rate_pct} success rate, action=`{health['action']}`."
        )
        top_errs = health.get("top_errors") or []
        if top_errs:
            err_lines = ", ".join(f"`{e['error']}` ({e['count']}x)" for e in top_errs[:3])
            note_block.append(f"- Recurring errors addressed: {err_lines}.")
    sections.append("\n".join(note_block))

    instructions = "\n\n".join(sections).strip()
    if len(instructions) > agent_skills.MAX_BODY:
        instructions = instructions[: agent_skills.MAX_BODY]

    markdown = f"---\nname: {slug}\ndescription: {desc}\n---\n\n{instructions}\n"
    return desc, instructions, markdown


def propose_skill_update(
    skill_name: str,
    improvement_note: str,
    dry_run: bool = True,
    promote: bool = True,
    description: str = "",
    broker: SecurityBroker | None = None,
) -> dict[str, Any]:
    """Draft a SKILL.md update or improvement recipe.

    Security tiers:
      - `dry_run=True` (default): previews the generated SKILL.md and logs a Tier 2
        dry-run through `SecurityBroker` with zero filesystem mutations.
      - `dry_run=False, promote=False`: writes the draft to `skills/learned/_drafts/<slug>/SKILL.md`
        via Tier 1 (`create_file`, executes immediately).
      - `dry_run=False, promote=True`: writes the Tier 1 draft AND stages live promotion
        to `skills/learned/<slug>/SKILL.md` via Tier 2 (`create_skill`), requiring explicit
        SecurityBroker approval before modifying the live skill catalog.
    """
    slug = agent_skills.slugify(skill_name)
    note = str(improvement_note or "").strip()
    if not slug:
        raise ValueError("skill_name must contain at least one alphanumeric character")
    if not note:
        raise ValueError("improvement_note must be non-empty")

    sec = broker or get_security_broker()
    health = evaluate_skill_health(skill_name)
    desc, instructions, markdown = _build_skill_document(
        slug=slug,
        skill_name=skill_name.strip(),
        improvement_note=note,
        description=description,
        health=health,
    )

    draft_path = _drafts_dir() / slug / "SKILL.md"
    live_path = agent_skills.LEARNED_DIR / slug / "SKILL.md"
    promote_params = {
        "name": slug,
        "description": desc,
        "instructions": instructions,
        "draft_path": str(draft_path),
        "live_path": str(live_path),
    }

    if dry_run:
        tool_name = "create_skill" if promote else "create_file"
        broker_res = sec.request_execution(
            tool_name=tool_name,
            description=f"Update skill '{slug}' ({'live promotion' if promote else 'draft only'})",
            parameters=promote_params,
            execute_fn=lambda: None,
            dry_run=True,
        )
        return {
            "status": "dry_run",
            "tier": broker_res.get("tier", 2 if promote else 1),
            "skill_name": skill_name.strip(),
            "skill_slug": slug,
            "draft_saved": False,
            "draft_path": str(draft_path),
            "live_path": str(live_path),
            "draft_content": markdown,
            "broker": broker_res,
        }

    # Tier 1: write reversible draft to skills/learned/_drafts/<slug>/SKILL.md
    def _write_draft() -> str:
        draft_path.parent.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(markdown, encoding="utf-8")
        return str(draft_path)

    draft_res = sec.request_execution(
        tool_name="create_file",
        description=f"Save skill draft for '{slug}'",
        parameters={"path": str(draft_path), "skill": slug},
        execute_fn=_write_draft,
        dry_run=False,
    )
    if draft_res.get("status") != "executed":
        return {
            "status": "error",
            "tier": draft_res.get("tier", 1),
            "skill_name": skill_name.strip(),
            "skill_slug": slug,
            "draft_saved": False,
            "error": draft_res.get("error", "Failed to save draft"),
            "broker": draft_res,
        }

    if not promote:
        return {
            "status": "draft_saved",
            "tier": draft_res.get("tier", 1),
            "skill_name": skill_name.strip(),
            "skill_slug": slug,
            "draft_saved": True,
            "draft_path": str(draft_path),
            "live_path": str(live_path),
            "draft_content": markdown,
            "broker": draft_res,
        }

    # Tier 2: stage live promotion to skills/learned/<slug>/SKILL.md via SecurityBroker
    def _promote_live() -> str:
        return agent_skills.save_skill(slug, desc, instructions)

    broker_res = sec.request_execution(
        tool_name="create_skill",
        description=f"Promote updated skill '{slug}' to live learned catalog",
        parameters=promote_params,
        execute_fn=_promote_live,
        dry_run=False,
    )
    return {
        "status": broker_res.get("status", "pending_approval"),
        "tier": broker_res.get("tier", 2),
        "action_id": broker_res.get("action_id"),
        "skill_name": skill_name.strip(),
        "skill_slug": slug,
        "draft_saved": True,
        "draft_path": str(draft_path),
        "live_path": str(live_path),
        "draft_content": markdown,
        "broker": broker_res,
    }


# ── Headless Audit Cycle (Tier 0 / Dry-Run Default) ──────────────────────────

def _recommended_note(ev: dict[str, Any]) -> str:
    action = ev["action"]
    if action == "repair":
        top_errs = ev.get("top_errors") or []
        if top_errs:
            top = ", ".join(f"{e['error']} ({e['count']}x)" for e in top_errs[:3])
            return f"Add error handling and recovery steps for recurring failures: {top}."
        return "Review recent failures and add pre-flight validation and fallback handling."
    if action == "crystallize":
        return (
            f"Crystallize proven workflow ({ev['consecutive_successes']} consecutive successes) "
            "into a reusable SKILL.md with clear trigger conditions and step-by-step instructions."
        )
    if action == "archive_candidate":
        return "Review for archival or deprecation due to prolonged inactivity or low reliability."
    return ""


def run_improvement_cycle(
    now: datetime | str | None = None,
    dry_run: bool = True,
    auto_propose: bool = False,
    broker: SecurityBroker | None = None,
) -> dict[str, Any]:
    """Run a full headless audit across all tracked skills.

    Returns actionable recommendations grouped into `repairs`, `crystallizations`,
    and `archive_candidates`. When `auto_propose=True`, generates proposals for
    repairs and crystallizations (honoring `dry_run` and Tier 2 SecurityBroker gating).
    """
    now_dt = _parse_now(now)
    report = evaluate_skill_health(skill_name=None, now=now_dt)
    skills_map: dict[str, dict[str, Any]] = report["skills"]

    repairs: list[dict[str, Any]] = []
    crystallizations: list[dict[str, Any]] = []
    archive_candidates: list[dict[str, Any]] = []
    healthy: list[str] = []
    proposals: list[dict[str, Any]] = []

    for name, ev in skills_map.items():
        action = ev["action"]
        note = _recommended_note(ev)
        item = {**ev, "recommended_note": note}
        if action == "repair":
            repairs.append(item)
        elif action == "crystallize":
            crystallizations.append(item)
        elif action == "archive_candidate":
            archive_candidates.append(item)
        else:
            healthy.append(name)

    if auto_propose:
        for item in repairs + crystallizations:
            proposals.append(
                propose_skill_update(
                    skill_name=item["skill_name"],
                    improvement_note=item["recommended_note"],
                    dry_run=dry_run,
                    promote=True,
                    broker=broker,
                )
            )

    return {
        "evaluated_at": report["evaluated_at"],
        "dry_run": dry_run,
        "total_skills": report["total_skills"],
        "repairs": repairs,
        "crystallizations": crystallizations,
        "archive_candidates": archive_candidates,
        "healthy": healthy,
        "proposals": proposals,
    }
