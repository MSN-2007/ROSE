# AGENTS.md — Multi-Agent Guidelines, Coordination & Tech Stack for Project ROSE

This repository is designed to be developed and maintained concurrently by **multiple AI agents** (e.g., Antigravity, Codex, Aider, OpenCode, Cursor) alongside human maintainers. Every agent working in this workspace MUST follow this protocol to prevent merge conflicts, regressions, and security violations.

---

## 1. Mandatory Pre-Flight Checklist (Before Editing Anything)

Before making any code or documentation changes, every agent MUST:
1. **Read core governance files**:
   - `AGENTS.md` (this file) — operating rules, concurrency protocol, tech stack, and commands.
   - `STANDARDS.md` — coding conventions, Tier 0–3 security broker rules, and commit format.
   - `LOGS.md` — check **Active Agent Locks** and recent handoffs so you do not collide with another agent.
   - `PROGRESS.md` — read the last 2–3 session entries for architectural context.
   - `docs/ARCHITECTURE.md` — how the parts fit together and where each kind of change belongs.
   - `FEATURES.md` & `GAP_ANALYSIS.md` — verify roadmap scope and avoid duplicating completed work.
2. **Inspect workspace state**:
   - Run `git status` and `git log -n 5 --oneline` to verify the current branch and ensure no uncommitted work from another agent is overwritten.
3. **Claim your work in `LOGS.md`**:
   - Add a row under **Active Agent Locks** listing your Agent ID, branch name, target files/modules, and timestamp before modifying shared files.

---

## 2. Operating Rules for All Agents

1. **Security Broker is Mandatory**: Never bypass `actions/security_broker.py` for any Tier 2/3 actions (file deletion, destructive writes, system modifications, financial actions, purchasing). New tools default to the highest plausible tier until explicitly downgraded in human review.
2. **Local-First Default**: Prioritize local inference (Ollama / llama.cpp / exo), local storage (SQLite / JSON), local STT/TTS (`faster-whisper` / Kokoro), and offline execution over cloud dependencies.
3. **Dependency Sandboxing**: Test any new unvetted dependency in isolation (`sandboxes/` or a disposable venv) before adding it to `requirements.txt` (small core packages only; large ones go in `requirements/` and `core/extras.py`) or the primary environment.
4. **Preserve Documentation Integrity**: Update `LOGS.md` on every task/handoff, append to `PROGRESS.md` at session end, and update `FEATURES.md`, `STANDARDS.md`, `GAP_ANALYSIS.md`, or `readme.md` whenever architecture or capabilities change.
5. **No Secrets in Git**: Never hardcode or commit API keys, tokens, OTPs, or credentials. Use environment variables or git-ignored local files (`config/api_keys.json`).
6. **Verify Before Handoff**: Always run the verification suite (`python run_tests.py`) after code changes and record the exact test result in `LOGS.md` and `PROGRESS.md`.
7. **Task Execution First, Minimal UI**: Project ROSE is a **work and task-completion engine**, not a UI showcase. Prioritize reliable tool execution, self-improving skills, hardware/RAM/model optimization, and connectors over visual polish, animations, or HUD cosmetics. Every new capability MUST work headlessly (`python main.py --headless` or `--skill <name>`) without depending on `ui.py`. Do not spend cycles redesigning UI aesthetics unless explicitly requested by the user.
8. **Windows First**: The user works on Windows. Build and test for Windows only. Leave the existing Linux and macOS code in place, but don't spend time on it unless asked.

---

## 3. Multi-Agent Concurrency & Coordination Protocol

### Branch & Worktree Strategy
- **Never have two agents edit the same working tree on `main` simultaneously.**
- For parallel feature or bugfix work, use an isolated branch or `git worktree`:
  ```bash
  git checkout -b agent/<agent-name>/<short-topic>
  # Example: agent/codex/ocr-surya
  ```
- Keep commits small, atomic, and formatted using Conventional Commits (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `refactor(scope): ...`).
- Rebase or merge cleanly from `main` before opening a PR or finalizing handoff, and re-run `python run_tests.py`.

### High-Contention ("Hot") Files
The following files are touched frequently and are high-risk for merge conflicts:
- `main.py`
- `ui.py`
- `actions/security_broker.py`
- `dashboard/server.py` and `dashboard/static/app.html`
- `core/local_orchestrator.py` and `memory/db.py`
- `run_tests.py`

**Rules for Hot Files:**
- Check `LOGS.md` **Active Agent Locks** before editing any hot file. If another agent holds an active lock on that file, coordinate via the **Handoff Queue** or work in a separate module until the lock is released.
- Prefer adding new capabilities as standalone modules under `actions/`, `core/`, `skills/catalog/`, `connectors/`, or `rose_platform/`, keeping edits to `main.py` and `run_tests.py` minimal and surgical.

### Handoff & Unlocking Contract
When finishing a task—or stopping partway due to a blocker:
1. Release or update your row in `LOGS.md` (**Active Agent Locks** -> move status to `Done` or `Blocked`).
2. Append a structured entry to the **Agent Activity Log** in `LOGS.md` with files touched, commits, test output, and next steps.
3. If another agent needs to pick up the work, add an actionable item to the **Handoff Queue** in `LOGS.md`.
4. Append a session summary to `PROGRESS.md`.

---

## 4. Tech Stack Decisions

| Subsystem | Planned Component / Standard | Notes |
|---|---|---|
| **Orchestrator** | Python 3.11+ / FastAPI | Core agent event loop, WebSocket broker (`main.py`, `core/local_orchestrator.py`) |
| **STT** | faster-whisper | Offline local speech recognition (`core/stt.py`) |
| **Wake phrase** | Speech embeddings + small NumPy network | `core/wake_word.py`; falls back to the transcript |
| **Phone app** | Native Kotlin, OkHttp | `mobile/android/`; pins the computer's key |
| **TTS** | Kokoro runtime | `core/tts.py`; optional XTTS v2 cloned voice (`setup.py --voice-cloning`) |
| **LLM Inference** | Ollama / llama.cpp / exo cluster | Local model serving (4x M5 cluster or local GPU) + Gemini fallback (`core/llm_client.py`) |
| **Skills & Tool Standard** | `agentskills.io` standard *(updated from bespoke)* | Interoperable skill definitions compatible with OpenJarvis / Hermes / OpenClaw catalogs (`skills/`) |
| **Storage** | SQLite (`memory/db.py`, `memory/rose.db`) | Conversations, runs, steps, audit, documents. Change the schema only by appending to `_MIGRATIONS` |
| **RAG** | SQLite FTS5 (BM25) + optional Ollama embeddings | `actions/local_rag.py`; LanceDB was never used |
| **OCR** | Tesseract today (`actions/ocr.py`); PaddleOCR + Surya planned | Local document & screen text extraction |
| **Vision / Screen Analysis** | Qwen2.5-VL | Local vision-language model (read-and-display only) |
| **Developer Agents** | Aider / OpenHands | Git-native diffs and sandboxed coding (`actions/dev_agent.py`) |
| **Web Dashboard** | FastAPI + Vanilla / Modern UI (`dashboard/static/app.html`) | Localhost only until a phone is paired by QR code |
| **Security Broker** | Python Tier Gatekeeper (`actions/security_broker.py`) | Enforces Tier 0–3 policies (see `STANDARDS.md`) |
| **OS Abstraction** | `rose_platform/` | Unified Windows / Linux / macOS adapters (audio, power, windows, startup) |

---

## 5. Repository Ownership Map

| Directory / File | Responsibility |
|---|---|
| `main.py`, `ui.py` | Main entrypoint, WebSocket session router, desktop Cyberpunk GUI |
| `core/` | Tool dispatcher (the only path from a model to an action), local orchestrator, learning, LLM client, STT/TTS, system prompts |
| `actions/` | Tool implementations, security broker, skill synthesizer, deep research, sandbox, RAG, MCP |
| `skills/` | `agentskills.io` skill manager, executable catalog (`skills/catalog/`), and `SKILL.md` docs |
| `rose_platform/` | Cross-platform OS adapters (`windows/`, `linux/`, `macos/`) and hardware capability probes |
| `connectors/` | External/local data connectors (Gmail, calendar, Slack, Telegram, WhatsApp, Obsidian, RSS, etc.) |
| `dashboard/` | FastAPI Web HUD backend (`server.py`) and frontend (`static/app.html`) |
| `memory/` | Database (`db.py`), saved conversations, long-term facts, config reader and writer |
| `docs/ARCHITECTURE.md` | How a request flows, the database, and where to change things. Read it before touching `core/` or `memory/` |
| `sandboxes/` | Isolated execution workspaces and dry-run test projects |
| `AGENTS.md`, `LOGS.md`, `PROGRESS.md`, `STANDARDS.md`, `CLAUDE.md` | Multi-agent governance, live locks, handoffs, session history, and engineering standards |

---

## 6. Build, Run & Test Commands

```bash
# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\activate

# Install test tools once
pip install -r requirements-dev.txt

# Run the pytest suite in tests/ (isolated: no real memory, config or network)
python run_tests.py

# Launch Project ROSE (Orchestrator + Web HUD at http://localhost:8000)
python main.py

# Dashboard only, no desktop window
python main.py --headless
```

---

## 7. When an Agent Must Stop and Ask the User

Per `STANDARDS.md`, pause and request human input if:
- A change touches Tier 2/3 security broker rules or could bypass confirmation gating.
- Two valid architectural approaches produce materially different user-facing behavior.
- A task in `FEATURES.md` is ambiguous enough that two agents could build conflicting implementations.
- Another agent holds an active lock on a file you must modify and the conflict cannot be cleanly isolated.
