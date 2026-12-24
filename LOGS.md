# LOGS.md — Multi-Agent Activity, Locks & Handoff Log

This file is the live coordination board for all AI agents and human contributors working on **Project ROSE**.

> **Protocol**: Read this file before starting work (see `AGENTS.md`). Claim files under **Active Agent Locks** before editing shared code, release locks when done, and append an entry to the **Agent Activity Log** before ending your turn or session. High-level milestone summaries also go in `PROGRESS.md`.

---

## 🔒 Active Agent Locks

Keep this table accurate so concurrent agents do not edit the same files simultaneously. Remove or mark rows `Released` once your branch is merged or work is paused.

| Agent / Tool | Branch / Worktree | Claimed Files / Modules | Status | Started (UTC/Local) | Notes |
|---|---|---|---|---|---|
| *(none active)* | — | — | Idle | — | Workspace clear for new agent claims |

---

## 📋 Handoff Queue & Open Blockers

Add items here when handing off incomplete work, follow-up tests, or review tasks to another agent.

| Priority | Task / Scope | Target Files | From Agent | Status | Details / Next Step |
|---|---|---|---|---|---|
| Normal | Background wake-word listener (Porcupine / openWakeWord) | `core/local_orchestrator.py`, `core/` | Antigravity | Open | Next recommended Phase 1 task from `PROGRESS.md` |

---

## 📝 Log Entry Template

Copy and append this template under **Agent Activity Log** (newest entries at the bottom):

```markdown
### [YYYY-MM-DD HH:MM] — <Agent / Tool Name> — <Short Task Title>
- **Branch / Commit:** `<branch-name>` (`<short-sha>` or `uncommitted`)
- **Scope:** <Brief description of what was done>
- **Files Touched:** `<file1>`, `<file2>`
- **Verification:** <Exact command(s) run and pass/fail result, or `n/a (docs only)`>
- **Decisions / Gotchas:** <Key tradeoffs, assumptions, or warnings for the next agent>
- **Handoff / Next Step:** <What the next agent should do, or `None`>
```

---

## 📜 Agent Activity Log

> *Historical Sessions 0–4 (2026-08-14 to 2026-08-15) are archived in `PROGRESS.md`.*

### [2026-12-24 16:50] — Antigravity — Initialize Multi-Agent Coordination Framework
- **Branch / Commit:** `main` (working tree)
- **Scope:** Established multi-agent collaboration workflow by upgrading `AGENTS.md` with pre-flight, concurrency, hot-file, and handoff rules; creating `LOGS.md` for live locks and agent activity tracking; updating `CLAUDE.md`, `readme.md`, and `PROGRESS.md`.
- **Files Touched:** `AGENTS.md`, `LOGS.md`, `CLAUDE.md`, `readme.md`, `PROGRESS.md`
- **Verification:** `n/a (documentation and governance files only)`
- **Decisions / Gotchas:**
  - Separated live operational coordination (`LOGS.md` — active locks, handoff queue, fine-grained activity log) from milestone session history (`PROGRESS.md`) so multiple agents can collaborate safely without bloating session recaps.
  - Updated build/test commands in `AGENTS.md` to highlight `python run_tests.py` and `python test_all.py` alongside `pytest`.
- **Handoff / Next Step:** Any new agent joining the repo should read `AGENTS.md` and `LOGS.md`, claim its target files in the **Active Agent Locks** table, and work on an isolated `agent/<name>/<topic>` branch.
