# Project ROSE — Memory Architecture & Retention Policy

Project ROSE uses a **4-tier, local-first, headless memory architecture** implemented in [`memory/memory_architecture.py`](memory/memory_architecture.py) and [`memory/memory_manager.py`](memory/memory_manager.py). All memory lives on disk as local JSON/SQLite under `memory/` with zero cloud or UI (`ui.py`) dependencies.

---

## 1. The 4 Memory Tiers

| Tier | Name | Storage | Retention Duration | Pinned / Permanent Data | Pruning Triggers |
|---|---|---|---|---|---|
| **Tier A** | **Working / Short-Term** | In-memory session buffer (ephemeral) | Active session (`30 min` idle timeout) | None | Session reset, idle timeout, process exit |
| **Tier B** | **Episodic / Conversations** | SQLite `memory/rose.db` (archived to `memory/archive/` by `memory/archive.py`) & legacy `memory/conversations.json` / `memory/long_term.json['sessions']` | **90 days** (`CONVERSATION_RETENTION_DAYS = 90`) | Pinned chats | Safe archive copy→verify→7-day buffer→remove (`memory/archive.py`); daily maintenance & `--maintain` CLI |
| **Tier C** | **Semantic / Long-Term User Memory** | `memory/long_term.json` & `memory/lessons.json` | **Permanent** for `identity` & `preferences`; **180 days** for unreinforced `notes` & `wishes` (`STALE_NOTE_RETENTION_DAYS = 180`) | `identity`, `preferences`, plus any entry with `"pinned": true` | Daily maintenance (`run_memory_maintenance()`), explicit `prune_stale_notes()`, or explicit `forget()` |
| **Tier D** | **Procedural / Traces & Skill Knowledge** | SQLite `memory/rose.db` (`runs`, `steps`), `memory/agent_traces.json`, `memory/trace_summaries.json`, `memory/skill_evolution.json`, `memory/hardware_kb.json`, `memory/model_benchmarks.json` | **30 days** raw runs/steps/traces (distilled & compacted before pruning); **90 days** raw feedback/run logs; **Permanent** distilled knowledge | `hardware_kb.boards`, `model_benchmarks.archived_summary`, `trace_summaries.tools` | Daily maintenance (`run_memory_maintenance()`), distill-and-compact pass (`audit` stays row-capped at 5,000) |

---

## 2. Detailed Tier Breakdown

### Tier A — Working / Short-Term Memory
- **What it stores:** Active conversation turns, tool outputs for the current task, and transient scratchpad state held in RAM.
- **Retention:** Ephemeral — cleared on explicit session reset, after `30 minutes` of inactivity, or on process exit.
- **Why:** Keeps prompt context tight and prevents stale task state from leaking across unrelated tasks.

### Tier B — Episodic / Conversations
- **What it stores:**
  - `memory/rose.db` — conversations. Old ones are copied to `memory/archive/` and checked before removal (`memory/archive.py`).
  - `memory/long_term.json["sessions"]` — rolling 1–2 sentence session summaries (`date`, `summary`, `language`) used for continuity briefings.
- **Retention:** **90 days**.
- **Pruning Schedule & Triggers:**
  1. **On write / consume:** `append_conversation_turn()`, `save_session_summary()`, and `pop_last_session()` automatically drop entries older than 90 days.
  2. **On read / startup:** `load_conversations()` and startup hooks run `prune_old_conversations()`.
  3. **Daily maintenance:** `run_memory_maintenance()` prunes expired turns and sessions and reports exact counts.

### Tier C — Semantic / Long-Term User Memory
- **What it stores:**
  - `memory/long_term.json` — structured profile categories: `identity`, `preferences`, `projects`, `relationships`, `wishes`, and `notes`.
  - `memory/lessons.json` — user-stated standing corrections and behavioral rules (capped at 60 entries in `core/learning.py`).
- **Retention:**
  - `identity` and `preferences` are **permanent / pinned** — never auto-pruned by retention sweeps or size trimming.
  - `notes` and `wishes` older than **180 days** without reinforcement (`updated` or `reinforced_at` timestamp) are auto-pruned by `prune_stale_notes(retention_days=180)`. Any individual entry with `"pinned": true` is preserved.
  - `projects` and `relationships` are retained until explicitly updated or forgotten by the user.
- **Pruning Schedule & Triggers:** Executed during daily maintenance (`run_memory_maintenance()`) or on-demand via `memory_manager.prune_stale_notes()`.

### Tier D — Procedural / Traces & Skill Knowledge
- **What it stores:**
  - `memory/agent_traces.json` — raw tool execution traces (`trace_id`, `tool_name`, `parameters`, `result`, `latency_ms`, `status`, `tier`, `timestamp`).
  - `memory/trace_summaries.json` — permanent distilled per-tool aggregates (`calls`, `successes`, `errors`, `gated`, `avg_latency_ms`) compacted from expired traces.
  - `memory/hardware_kb.json` — learned board profiles, pinouts, notes, recipes (`boards`), plus raw `feedback_log`.
  - `memory/model_benchmarks.json` — raw local LLM speed/rating `records` plus distilled `archived_summary`.
- **Retention & Compaction:**
  - Raw traces in `agent_traces.json` older than **30 days** (`TRACE_RETENTION_DAYS = 30`) are distilled into `trace_summaries.json` and pruned from the raw log.
  - Learned knowledge in `hardware_kb.json["boards"]` is **retained permanently**, while raw `feedback_log` entries are capped to **90 days** (`FEEDBACK_LOG_RETENTION_DAYS = 90`).
  - Raw benchmark `records` in `model_benchmarks.json` older than **90 days** are distilled into `archived_summary` (preserving average tokens/sec and ratings per `model::task`) and pruned.

---

## 3. When Memory Triggers Skill Updates

Procedural memory (Tier D traces and skill telemetry) feeds the decision contract `should_trigger_skill_update(trace_stats)` in [`memory/memory_architecture.py`](memory/memory_architecture.py), which aligns with `core/self_improvement.py`:

| Action | Trigger Condition | Security Tier | Next Step |
|---|---|---|---|
| **`archive_candidate`** | Unused for **> 180 days** OR success rate **< 40%** across **≥ 5 runs** | Tier 2 (live archive) | Flag skill for user review / archival |
| **`repair`** | **≥ 2 recent failures** OR success rate **< 60%** across **≥ 3 runs** | Tier 2 (live edit) | Draft repair patch from recurring error patterns; require Security Broker approval before applying |
| **`crystallize`** | **≥ 3 consecutive successes** on a repeated multi-step workflow | Tier 1 (draft) / Tier 2 (promote) | Draft reusable `SKILL.md` in `skills/learned/` |
| **`none`** | Healthy or insufficient data | Tier 0 | Continue collecting traces |

---

## 4. Public Headless APIs

```python
from memory.memory_architecture import (
    get_retention_policy,
    run_memory_maintenance,
    prune_and_compact_traces,
    prune_procedural_feedback_logs,
    should_trigger_skill_update,
)
from memory.memory_manager import (
    prune_old_conversations,
    prune_stale_notes,
)

# Inspect canonical policy (Tier 0)
policy = get_retention_policy()

# Preview maintenance without mutating files (Tier 0)
preview = run_memory_maintenance(dry_run=True)

# Execute full 4-tier maintenance (Tier 1)
report = run_memory_maintenance(dry_run=False)

# Evaluate whether trace metrics should trigger a skill update (Tier 0)
decision = should_trigger_skill_update({
    "total_runs": 4,
    "failures": 2,
    "recent_failures": 2,
    "consecutive_successes": 0,
})
```
