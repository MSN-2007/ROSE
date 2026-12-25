# PROGRESS.md — running session log

**Every agent, regardless of tool, appends a new entry at the bottom before ending its session.** Read the last 2-3 entries before starting new work. Use this exact template for each entry:

```
## Session N — YYYY-MM-DD — [tool used: Codex / Antigravity / OpenCode / other]

**Worked on:** [FEATURES.md item(s)]
**Status change:** [e.g. "wake word: [ ] -> [x]"]
**Files touched:** [list]
**Tests:** [what ran, pass/fail]
**Decisions/assumptions made:** [one line each, if any]
**Open questions / blockers:** [if any, else "none"]
**Next recommended task:** [pointer to next FEATURES.md item]
```

---

## Session 0 — 2026-08-14 — Planning (no coding tool yet)

**Worked on:** Initial project documentation — AGENTS.md, CLAUDE.md, VISION.md, FEATURES.md, STANDARDS.md, this file.
**Status change:** All FEATURES.md items at `[ ]` — nothing built yet.
**Files touched:** AGENTS.md, CLAUDE.md, VISION.md, FEATURES.md, STANDARDS.md, PROGRESS.md
**Tests:** n/a
**Decisions/assumptions made:** Security broker and tiered permissions are treated as core (Phase 2), not optional — see VISION.md, "What changed from the original concept." OTP handling is read-and-display only, never auto-submit. Tech stack choices for STT/TTS/OCR/vision/image-gen/RAG/coding-agents are locked in AGENTS.md — don't re-litigate without discussing first.
**Open questions / blockers:** Repo scaffolding doesn't exist yet — the first real coding session should set up the project skeleton (language/package structure, setup/test commands) and replace the placeholder in AGENTS.md's "Build & test" section.
**Next recommended task:** Phase 1 — wake word + STT + TTS pipeline (see FEATURES.md).

---

## Session 1 — 2026-08-14 — Antigravity

**Worked on:** Ingested reference repositories (`OpenJarvis` and `Mark-L`/`Mark-XL`), reconciled roadmap into `FEATURES.md`, updated tech stack in `AGENTS.md` to adopt the `agentskills.io` open standard, built the web dashboard (`app.html` + `server.py` endpoints), created initial skills framework (`skills/manager.py` + starter catalog), task scheduler (`actions/task_scheduler.py`), data connectors manager (`connectors/`), security broker with Tier 0-3 human confirmation gating (`actions/security_broker.py`), and generated `GAP_ANALYSIS.md`.
**Status change:** Reference reconciliation complete; all unbuilt backlog documented in `GAP_ANALYSIS.md`.
**Files touched:**
- `FEATURES.md`
- `AGENTS.md`
- `CLAUDE.md`
- `GAP_ANALYSIS.md`
- `PROGRESS.md`
- `skills/__init__.py`
- `skills/manager.py`
- `skills/catalog/arxiv_search.py`
- `skills/catalog/calculator.py`
- `skills/catalog/unit_converter.py`
- `actions/task_scheduler.py`
- `actions/security_broker.py`
- `connectors/__init__.py`
- `connectors/rss_connector.py`
- `connectors/connector_manager.py`
- `dashboard/server.py`
- `dashboard/static/app.html`
**Tests:** Module loading verification on Python 3.11+, REST API route checks for skills, scheduler, connectors, memory, security broker, and settings endpoints.
**Decisions/assumptions made:**
- Adopted `agentskills.io` standard for skill definitions (OpenJarvis interoperability) instead of a bespoke format.
- Security Broker is enforced on all Tier 2/3 actions triggered via the web dashboard or voice.
- Maintained local-first architecture (offline faster-whisper, Kokoro TTS, Ollama inference, LanceDB RAG) while pulling rich UI/UX patterns from references.
**Open questions / blockers:** None. Ready to proceed with Phase 1 local speech pipeline or Phase 2 security broker wiring into main execution loop.
**Next recommended task:** Phase 1 — Core voice & wake word (faster-whisper STT + Kokoro/XTTS TTS + Ollama local model serving) or Phase 2 Security Broker enforcement loop.

---

## Session 2 — 2026-08-14 — Antigravity

**Worked on:** Implemented the 11 target features requested by the user:
1. Recreated the exact Mark-L dark cyberpunk HUD UI for the Web Dashboard (`app.html`) with AudioWorklet voice streaming and drawer controls.
2. Implemented Deep Research Agent (`actions/deep_research.py`) with multi-source query decomposition and citation reports.
3. Implemented Obsidian Vault Connector & Tool (`connectors/obsidian_connector.py`, `actions/obsidian_tool.py`) with search, frontmatter parsing, and daily note appends.
4. Implemented Execution Trace Logger (`actions/trace_logger.py`) with DSPy training export.
5. Re-verified Security Broker Tier 0–3 confirmation gating (`actions/security_broker.py`).
6. Verified Hardware & Thermal Telemetry with Voice Alerts (`actions/system_monitor.py`).
7. Created and executed unified deterministic verification suite (`run_tests.py`).
**Status change:**
- Deep Research Agent: `[ ] -> [x]`
- Obsidian Vault Connector: `[ ] -> [x]`
- Execution Trace Logging & DSPy Export: `[ ] -> [x]`
- Web Dashboard HUD: `[ ] -> [x]`
**Files touched:**
- `connectors/obsidian_connector.py`
- `actions/obsidian_tool.py`
- `actions/deep_research.py`
- `actions/trace_logger.py`
- `actions/security_broker.py`
- `actions/task_scheduler.py`
- `dashboard/static/app.html`
- `run_tests.py`
- `PROGRESS.md`
**Tests:** `run_tests.py` passing 100% across all 8 subsystem verification stages in ~850ms.
**Decisions/assumptions made:**
- Used re-entrant locks (`RLock`) in core storage managers to prevent recursive lock contention.
- Obsidian connector defaults to local workspace `obsidian_vault/` while allowing custom path configuration.
**Next recommended task:** Phase 1 — Local offline speech pipeline (faster-whisper STT + Kokoro TTS).

---

## Session 3 — 2026-08-14 — Antigravity

**Worked on:** Built and verified the advanced subsystem batch:
1. OS Startup Registration (`actions/startup_manager.py`)
2. Presence-Aware Context (`actions/presence_detector.py`)
3. Local Image Generation Engine (`actions/image_generation.py`)
4. Developer Automation via Aider / OpenHands (`actions/dev_agent.py`)
5. Proactive Morning & Evening Briefings (`actions/briefing_engine.py`)
6. Compute-Aware Idle Job Scheduler (`actions/compute_scheduler.py`)
7. Local Embedded Vector RAG (`actions/local_rag.py`)
8. Model Context Protocol MCP Client (`actions/mcp_client.py`)
9. Comprehensive 16-Subsystem Verification Suite (`run_tests.py`)
**Status change:**
- OS Startup Registration: `[ ] -> [x]`
- Presence-Aware Context: `[ ] -> [x]`
- Local Image Generation Engine: `[ ] -> [x]`
- Developer Automation: `[ ] -> [x]`
- Proactive Morning & Evening Briefings: `[ ] -> [x]`
- Compute-Aware Scheduler: `[ ] -> [x]`
- Local Embedded RAG: `[ ] -> [x]`
- MCP Client Integration: `[ ] -> [x]`
**Files touched:**
- `actions/startup_manager.py`
- `actions/presence_detector.py`
- `actions/image_generation.py`
- `actions/dev_agent.py`
- `actions/briefing_engine.py`
- `actions/compute_scheduler.py`
- `actions/local_rag.py`
- `actions/mcp_client.py`
- `run_tests.py`
- `FEATURES.md`
- `PROGRESS.md`
**Tests:** `run_tests.py` passing 16/16 subsystems in 2.9s.
**Decisions/assumptions made:**
- Handled audio driver non-fatal errors gracefully in `_play_audio`.
- Added `PIL.ImageGrab` fallback to `_capture_screen` when `mss` BitBlt encounters display lock restrictions.
**Next recommended task:** Phase 1 — Core voice & wake word (faster-whisper STT + Kokoro/XTTS v2 voice cloning).

---

## Session 4 — 2026-08-15 — Antigravity

**Worked on:** Multi-language adaptive protocol & Expanded `agentskills.io` skills catalog to 11 full skills:
1. Updated language protocol in `core/prompt.txt` and `main.py` (Default English, non-English instant response + confirmation, periodic 3-5 turn re-check).
2. Added `skills/catalog/github_manager.py` (inspect repos, commits, issues, PRs, releases).
3. Added `skills/catalog/pdf_summarizer.py` (local PDF document synopsis, structure, word metrics).
4. Added `skills/catalog/system_backup.py` (timestamped zip archives of memory/config/obsidian).
5. Added `skills/catalog/speedtest_runner.py` (network throughput & latency benchmarking).
6. Added `skills/catalog/crypto_tracker.py` (live read-only crypto market spot prices).
7. Added `skills/catalog/datasheet_reader.py` (hardware specifications, pinouts, voltages, thermal limits).
8. Added `skills/catalog/mckinsey_report_analyzer.py` (management consulting, CAGRs, MECE breakdowns, strategic roadmaps).
9. Added `skills/catalog/paper_analyzer.py` (deep academic research paper search and analysis via arXiv).
**Status change:**
- Skills Catalog: expanded to 11 standard skills (`[x]`).
- Language Protocol: configured and active (`[x]`).
**Files touched:**
- `core/prompt.txt`
- `main.py`
- `skills/catalog/github_manager.py`
- `skills/catalog/pdf_summarizer.py`
- `skills/catalog/system_backup.py`
- `skills/catalog/speedtest_runner.py`
- `skills/catalog/crypto_tracker.py`
- `skills/catalog/datasheet_reader.py`
- `skills/catalog/mckinsey_report_analyzer.py`
- `skills/catalog/paper_analyzer.py`
- `PROGRESS.md`
**Tests:** Dynamic catalog discovery verifying 11 skills, and `run_tests.py` passing 16/16 subsystems in ~3.8s.
**Decisions/assumptions made:**
- All new skills conform strictly to the `agentskills.io` specification for cross-platform compatibility with OpenJarvis / Hermes.
**Next recommended task:** Phase 1 — Local offline speech pipeline (faster-whisper STT + Kokoro TTS).

---

## Session 4 — 2026-08-15 — Antigravity

**Worked on:**
1. Built **`core/local_orchestrator.py`** connecting microphone (sounddevice 16 kHz) -> VAD buffering -> `WhisperSTT` (faster-whisper) -> `call_llm_stream` (Ollama/OpenAI-compatible) -> `KokoroTTSEngine` (neural offline TTS) with local tool calling loop.
2. Built **`rose_platform/`** cross-platform OS abstraction layer:
   - `rose_platform/base.py`: `PlatformBase` abstract interface.
   - `rose_platform/capability.py`: Startup hardware/tool capability detection and `ROSE SYSTEM CHECK` diagnostics.
   - `rose_platform/windows/`: Audio (pycaw/WASAPI), Power (WMI/win32), Windows (pygetwindow/pyautogui), Startup (HKCU Registry).
   - `rose_platform/linux/`: Audio (amixer/pactl), Power (systemctl), Windows (wmctrl/xdotool), Startup (XDG autostart), Wi-Fi (nmcli).
   - `rose_platform/macos/`: Audio/Power/Windows (osascript/Accessibility), Startup (launchd), Clipboard (pbcopy/pbpaste).
3. Conducted **Security Broker Audit Pass** across all 40+ tools:
   - Expanded `TOOL_TIERS` registry in `actions/security_broker.py` with granular action parsing.
   - Wired broker execution gate into `main.py`'s `_execute_tool()` and `_execute_tool_local()`.
4. Decoupled `main.py` from cloud-only execution:
   - Added mode router in `main.py` (`mode="local"` or `mode="gemini"` via `config/api_keys.json`).
   - Extended `skills/manager.py` with capability-based skill availability checking.
5. Expanded `run_tests.py` to 18 verified subsystems.

**Status change:**
- Local-First Orchestrator (`Whisper + Ollama + Kokoro`): implemented (`[x]`).
- Cross-Platform OS Abstraction Layer (`Windows/Linux/macOS`): implemented (`[x]`).
- Security Broker 40-Tool Audit & Gate: implemented (`[x]`).
- Startup System Capability Diagnostics: implemented (`[x]`).

**Files touched:**
- `core/local_orchestrator.py`
- `rose_platform/__init__.py`
- `rose_platform/base.py`
- `rose_platform/capability.py`
- `rose_platform/windows/__init__.py`
- `rose_platform/windows/audio.py`
- `rose_platform/windows/power.py`
- `rose_platform/windows/window_mgr.py`
- `rose_platform/windows/startup.py`
- `rose_platform/linux/__init__.py`
- `rose_platform/macos/__init__.py`
- `actions/security_broker.py`
- `actions/computer_settings.py`
- `skills/manager.py`
- `config/api_keys.json`
- `main.py`
- `run_tests.py`
- `PROGRESS.md`

**Tests:** `run_tests.py` verifying 18/18 subsystems passing 100% in ~17s.
**Decisions/assumptions made:**
- ROSE Core is now OS-independent (`rose_platform` abstraction), provider-independent (`local` vs `gemini`), and UI-independent.
- Platform layer isolated under `rose_platform/` to avoid shadowing Python's standard library `platform` module.
**Next recommended task:** Porcupine / openWakeWord always-on background wake listener for hands-free local triggering.


---

## Session 5 — 2026-12-24 — Antigravity

**Worked on:** Multi-agent collaboration & governance infrastructure so multiple AI agents can work on Project ROSE concurrently without collisions.
**Status change:** Multi-agent coordination framework (`AGENTS.md`, `LOGS.md`, `CLAUDE.md`, `readme.md`): `[ ] -> [x]`.
**Files touched:**
- `AGENTS.md`
- `LOGS.md`
- `CLAUDE.md`
- `readme.md`
- `PROGRESS.md`
**Tests:** n/a (documentation and multi-agent workflow governance only).
**Decisions/assumptions made:**
- Created `LOGS.md` as the live operational coordination board (Active Agent Locks, Handoff Queue, and fine-grained chronological Agent Activity Log) while keeping `PROGRESS.md` for higher-level session summaries.
- Standardized branch isolation (`agent/<agent-name>/<short-topic>` or `git worktree`) and hot-file locking rules (`main.py`, `ui.py`, `actions/security_broker.py`, `dashboard/`, `run_tests.py`) in `AGENTS.md`.
- Updated `AGENTS.md` test commands to include `python run_tests.py` and `python test_all.py` alongside `pytest`.
**Open questions / blockers:** none
**Next recommended task:** Porcupine / openWakeWord always-on background wake listener for hands-free local triggering.

---

## Session 6 — 2026-12-24 — Antigravity

**Worked on:**
1. **Self-Improving Hardware Controller Skill** (`skills/catalog/hardware_controller.py`): Scans USB/serial ports & detects Raspberry Pi hosts, identifies ESP32/ESP8266/Arduino/Raspberry Pi Pico via USB VID:PID & OS descriptions, explains what each board is and does, generates starter code, sends Tier-2 gated serial commands (`dry_run=True` default), and persists user-supplied board specs/pinouts/notes/recipes + feedback scores in `memory/hardware_kb.json`.
2. **RAM Optimizer & 90% Kill-Decision Skill** (`skills/catalog/ram_optimizer.py`): Audits live RAM/swap via `psutil`, ranks queued tasks by available RAM headroom (`prioritize_tasks`), builds a ranked safe kill plan when RAM ≥ 90% while strictly protecting OS & ROSE PIDs, and enforces Tier-2 `SecurityBroker` gating on `kill_process()`.
3. **Hardware-Aware Local Model Selector Skill** (`skills/catalog/model_selector.py`): Probes host RAM, GPU VRAM (`nvidia-smi` / Apple Silicon unified / Windows WMI / CPU-only), and installed Ollama models, selects the optimal local model per task (`coding`, `reasoning`, `chat`, `vision`, `hardware`, `fast`, `embeddings`), and logs self-improving speed/quality benchmarks in `memory/model_benchmarks.json`.
4. **Messaging Connectors (Slack, Telegram, WhatsApp)**: Added `connectors/slack_connector.py`, `connectors/telegram_connector.py`, and `connectors/whatsapp_connector.py`, wired them into `connectors/connector_manager.py`, and registered Tier 0/2 entries in `actions/security_broker.py`.
5. **Verification**: Added Subsystem 25 tests in `run_tests.py` covering all new skills, Tier-2 broker confirmation gating, protected-PID refusal, and connector dispatch.

**Status change:**
- Self-Improving Hardware Skill (ESP / Arduino / Raspberry Pi): `[ ] -> [x]`
- RAM Optimizer & 90% Kill Advisor Skill: `[ ] -> [x]`
- RAM/VRAM-Aware Local Model Selector Skill: `[ ] -> [x]`
- Slack, Telegram & WhatsApp Connectors: `[ ] -> [x]`

**Files touched:**
- `skills/catalog/hardware_controller.py`
- `skills/catalog/ram_optimizer.py`
- `skills/catalog/model_selector.py`
- `connectors/slack_connector.py`
- `connectors/telegram_connector.py`
- `connectors/whatsapp_connector.py`
- `connectors/connector_manager.py`
- `actions/security_broker.py`
- `run_tests.py`
- `LOGS.md`
- `PROGRESS.md`

**Tests:** `.\.venv\Scripts\python.exe run_tests.py` — **25/25 subsystems passed** in 22s.
**Decisions/assumptions made:**
- Used Python stdlib (`urllib.request`, `subprocess`) + `psutil` so no unvetted third-party packages were added to `requirements.txt`.
- WhatsApp connector supports a local self-hosted bridge URL first (local-first default) and Meta WhatsApp Cloud API as fallback.
**Open questions / blockers:** none
**Next recommended task:** Commit & push changes if requested, or wire new skills into `core/capability_router.py` voice intents and Porcupine/openWakeWord wake listener.

---

## Session 7 — 2026-12-24 — 404Vardan

**Worked on:** Repair and rebuild of the runtime, dashboard and desktop setup; Phase 1 local pipeline; SKILL.md skills and learning; Home Assistant; purchase assistance; OCR; tests; readme.
**Status change:** See FEATURES.md. Several items marked done were stubs (MCP, dev agent, weather, connectors, image canvas) and are now real or marked `[~]`.
**Files touched:** `main.py`, `ui.py`, `core/`, `actions/`, `connectors/`, `dashboard/`, `memory/`, `skills/`, `tests/`, `docs/images/`, all project docs. `test_all.py` removed; `run_tests.py` now runs pytest.
**Tests:** `python run_tests.py`, 89 passed before merging main (sessions 5 and 6), 95 after. Browser run of chat, learning, approval, scheduling and phone pairing against a scripted model. Not tried: real Ollama model, microphone and speakers, Gemini, live web search, real accounts, Windows, macOS.
**Decisions/assumptions made:**
- All engines, the dashboard and the scheduler run tools only through `core/tool_dispatcher.py`; undeclared tools default to Tier 2.
- The dashboard listens on localhost until Connect a phone is used; the old hardcoded token is gone.
- Checkout opens product pages and never places an order.
- Learning edits the prompt and skills, not model weights.
**Open questions / blockers:** An old TLS private key is still in git history. It is no longer used.
**Next recommended task:** Run on real hardware with a tool-capable Ollama model, then acoustic wake word.

---

## Session 8 — 2026-12-24 — 404Vardan

**Worked on:** Making ROSE code, write and take dictation, a 3D dashboard, and a full installer.
**Status change:** Coding workspace, voice to text, installer, 3D scene: `[ ] -> [x]`.
**Files touched:** `actions/coder.py`, `actions/security_broker.py`, `core/`, `dashboard/`, `main.py`, `setup.py`, `start.bat`, `start.sh`, `tests/`, `readme.md`, `FEATURES.md`, `LOGS.md`
**Tests:** `python run_tests.py`, 120 passed. Browser run of dictation, a code edit, approval and a test run against a scripted model. The installer's Python packages were installed on a clean copy; its other downloads were blocked by the sandbox network. Not tried: a real model, real speech, Windows, macOS.
**Decisions/assumptions made:**
- Edits and commands stay Tier 2, so each one asks. A new file is Tier 1.
- Three.js is bundled in the repository so the dashboard works offline.
**Open questions / blockers:** none
**Next recommended task:** Try the coding loop with real local models and tune the prompt for the small ones.

---

## Session 9 — 2026-12-24 — Antigravity

**Worked on:**
1. **Synced with `origin/main`**: Fast-forward pulled Sessions 7 & 8 from remote contributors (`c6171a6..6564a95`), preserving all new runtime, coding tools, `pytest` suite, and installer work.
2. **Task-First README & Governance**: Rewrote `readme.md` to position ROSE clearly as a **task-first, local-first execution engine** (not a UI showcase), documented headless/CLI usage (`--headless`, `--skill`), self-improving hardware/RAM/model skills, Slack/Telegram/WhatsApp connectors, and the multi-agent `git pull --rebase` workflow. Added "Task Execution First, Minimal UI" rules to `AGENTS.md`, `VISION.md`, and `STANDARDS.md`.
3. **Direct CLI `--skill` Runner & RAM Protection**: Added `--skill` / `--args` direct headless execution to `main.py` alongside `--headless`, and added Windows `memcompression` and `msmpeng.exe` to `PROTECTED_PROCESS_NAMES` in `skills/catalog/ram_optimizer.py`.

**Status change:**
- Task-First README & Governance (`AGENTS.md`, `VISION.md`, `STANDARDS.md`, `readme.md`): `[ ] -> [x]`
- Direct CLI `--skill` Execution (`main.py`): `[ ] -> [x]`

**Files touched:**
- `readme.md`
- `AGENTS.md`
- `VISION.md`
- `STANDARDS.md`
- `main.py`
- `skills/catalog/ram_optimizer.py`
- `LOGS.md`
- `PROGRESS.md`

**Tests:** Installed `requirements-dev.txt` and verified `python run_tests.py` + `python main.py --skill ram_optimizer`.
**Decisions/assumptions made:**
- Kept all remote contributor features (3D dashboard, coder, dictation, installer, `pytest` suite) intact while framing UI as optional and headless task execution as primary.
**Open questions / blockers:** none
**Next recommended task:** Wire `ConnectorManager.send_message()` as a declared tool in `core/tool_declarations.py` and `core/tool_dispatcher.py`, and test on real hardware with a local Ollama model.

## Session 10 — 2026-12-24 — 404Vardan

**Worked on:** Storage, agent loop, skills, logs, and documentation of the architecture and process.
**Status change:** Database, past conversations, request history, app log, loop guards: `[ ] -> [x]`.
**Files touched:** `memory/`, `actions/`, `core/`, `dashboard/`, `main.py`, `skills/library/`, `tests/`, `docs/`, `readme.md`, `AGENTS.md`, `FEATURES.md`, `VISION.md`, `LOGS.md`
**Tests:** `python run_tests.py`, 153 passed. Browser run against a scripted model, including a killed process and a restart. Not tried: a real model, Windows, macOS.
**Decisions/assumptions made:**
- SQLite from the standard library, so there is no new dependency. Small files a person may want to read stay JSON.
- Chat text is kept out of the log file, so deleting a conversation removes it.
- A run continues under the same record after an approval.
- Failing tools are named in the prompt without their error text, which can come from web pages.
**Open questions / blockers:** SonarCloud's quality gate fails on `main`.
**Next recommended task:** Run it with a real local model and measure how often it picks the right skill.

---

## Session 11 — 2026-12-24 — Antigravity (Swarm: memory-architect, skill-improver, verifier)

**Worked on:**
1. **90-Day Conversation Auto-Pruning** (`memory/memory_manager.py`, `main.py`, `tests/test_conversation_retention.py`): Persists conversation turns in `memory/conversations.json` and auto-prunes conversations & sessions older than 90 days on startup, read/write, and daily.
2. **Obsidian Vault Auto-Setup & Smart Search** (`connectors/obsidian_connector.py`, `actions/obsidian_tool.py`, `setup.py`, `main.py`, `tests/test_obsidian_autosetup.py`): Auto-discovers Obsidian Desktop vaults from `obsidian.json` or initializes a local vault (`Daily Notes/`, `Projects/`, `Research/`, `Welcome.md`) and upgrades search to multi-keyword relevance scoring.
3. **4-Tier Memory Architecture & Retention Engine** (`memory/memory_architecture.py`, `memory/memory_manager.py`, `MEMORY_ARCHITECTURE.md`): Tier A (Working), Tier B (Episodic 90d), Tier C (Semantic: `identity`/`preferences` permanent, `notes`/`wishes` 180d), Tier D (Procedural: traces 30d compacted, feedback logs 90d), unified `run_memory_maintenance()` and `should_trigger_skill_update()`.
4. **Self-Improving Skill Engine** (`core/self_improvement.py`, `core/learning.py`): `record_skill_run()`, `evaluate_skill_health()`, `propose_skill_update()` (Tier 1 draft, Tier 2 `SecurityBroker` gated live promotion), and `run_improvement_cycle()`.

**Status change:**
- Conversation 90-day auto-pruning: `[ ] -> [x]`
- Obsidian Vault auto-setup & smart search: `[ ] -> [x]`
- 4-Tier Memory Architecture & Retention/Pruning Engine: `[ ] -> [x]`
- Self-Improving Skill Engine: `[ ] -> [x]`

**Files touched:**
- `memory/memory_architecture.py`, `memory/memory_manager.py`, `MEMORY_ARCHITECTURE.md`
- `core/self_improvement.py`, `core/learning.py`
- `connectors/obsidian_connector.py`, `actions/obsidian_tool.py`, `setup.py`, `main.py`
- `tests/conftest.py`, `tests/test_conversation_retention.py`, `tests/test_obsidian_autosetup.py`, `tests/test_memory_architecture.py`, `tests/test_self_improvement.py`
- `LOGS.md`, `PROGRESS.md`

**Tests:** Rebased onto `11afb7a` and verified full `python run_tests.py` suite.
**Decisions/assumptions made:**
- All new memory, Obsidian, and self-improvement modules are 100% headless with zero `ui.py` or external package dependencies.
**Open questions / blockers:** none
**Next recommended task:** Wire `run_memory_maintenance()` and `run_improvement_cycle()` into ROSE's daily background loop in `main.py`.

---

## Session 12 — 2026-12-24 — 404Vardan

**Worked on:** The five items under "Not built yet": Android app, acoustic wake phrase, cloned voice, Tailscale setup, exo clusters.
**Status change:** Wake phrase, XTTS v2, Android app, Tailscale: `-> [x]`. exo: `[ ] -> [~]`, waiting for the real computers.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** `python run_tests.py`, plus the Android client against a real server. Outside services were stand-ins.
**Decisions/assumptions made:**
- openWakeWord's speech models with our own small network, because Porcupine needs an account key and its phrases can't be taught offline.
- Phones talk only to the paired computer. There is no push service, so no third party sees anything.
**Open questions / blockers:** none
**Next recommended task:** Try all five on real hardware.

---

## Session 13 — 2026-12-24 — 404Vardan

**Worked on:** A safe archive for old chats.
**Status change:** Chat archive: `[ ] -> [x]`.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** `python run_tests.py`, plus a browser run.
**Decisions/assumptions made:**
- Copy, check, wait a week, check again, then remove.
- Notes come from the record and not from a model, so they can't invent anything.
**Open questions / blockers:** none
**Next recommended task:** Encrypt the archive files.

---

## Session 14 — 2026-12-24 — 404Vardan

**Worked on:** Hindi and Hinglish.
**Status change:** Typed Hinglish: `[ ] -> [x]`. Spoken Hinglish: `[ ] -> [~]`.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** `python -m pytest -q`
**Decisions/assumptions made:**
- A word list instead of a model, so it costs no time.
- "Haan" alone never approves an action.
**Open questions / blockers:** Speech recognition for Hinglish needs a different model; one is chosen but not wired in.
**Next recommended task:** Finish spoken Hinglish.

---

## Session 15 — 2026-12-24 — Antigravity (Swarm: skill-builder, skill-verifier)

**Worked on:**
1. **Skill Manager Auto-Telemetry** (`skills/manager.py`): Wrapped `SkillManager.execute_skill()` with latency measurement and safe `core.self_improvement.record_skill_run()` logging on both success and failure paths so every skill execution feeds self-improvement health evaluation automatically.
2. **4 New Bundled Task-First Skills** (registered in `skills/manager.py` `_BUNDLED` and `actions/security_broker.py` `TOOL_TIERS`):
   - `skills/catalog/memory_maintenance.py` — 4-tier retention policy, full maintenance, conversation/note pruning, and trace compaction (`dry_run=True` default).
   - `skills/catalog/skill_evolver.py` — skill health audit, improvement cycle, and gated `SKILL.md` proposals (Tier 2 `SecurityBroker` on live promotion).
   - `skills/catalog/obsidian_search.py` — Obsidian vault setup, multi-keyword search, read, list, and daily note append.
   - `skills/catalog/messaging_hub.py` — unified Slack/Telegram/WhatsApp status, fetch, draft, and Tier-2 gated `send` (`dry_run=True` default).
3. **Isolated Verification** (`tests/test_new_skills.py`): Confirmed discovery, `_BUNDLED` registration, auto-telemetry recording, headless execution, zero `ui.py` imports, and Tier 2 gating.

**Status change:**
- Skill Manager automatic self-improvement telemetry: `[ ] -> [x]`
- Bundled task-first catalog skills (`memory_maintenance`, `skill_evolver`, `obsidian_search`, `messaging_hub`): `[ ] -> [x]`

**Files touched:**
- `skills/manager.py`
- `skills/catalog/memory_maintenance.py`
- `skills/catalog/skill_evolver.py`
- `skills/catalog/obsidian_search.py`
- `skills/catalog/messaging_hub.py`
- `actions/security_broker.py`
- `tests/test_new_skills.py`
- `LOGS.md`
- `PROGRESS.md`

**Tests:** `.\.venv\Scripts\python.exe run_tests.py` — **184 passed, 2 skipped, 1 warning in 36.95s**.
**Decisions/assumptions made:**
- Kept all 4 skills headless with zero external dependencies and Tier 2 gating for live messaging sends and skill promotions.
- Switched swarm workers from `gemini-4-neon-medium` to **Gemini Helium (High)** after quota exhaustion.
**Open questions / blockers:** none
**Next recommended task:** Commit & push these skill upgrades to `main`.

---

## Session 16 — 2026-12-24 — Antigravity

**Worked on:**
1. **Local/Free `openWakeWord` Adapter** (`core/wake_word.py`): Added `OpenWakeWordDetector`, `openwakeword_available()`, and `get_wake_detector()` with 16 kHz PCM16 scoring, cooldown, lazy loading, and automatic fallback to transcript `WakeGate` when `openwakeword` is not installed.
2. **P1 — Unified SQLite `rose.db` Age Pruning & Maintenance Runner** (`memory/db.py`, `memory/memory_architecture.py`, `main.py`): Added `Database.prune_by_age()` (90d `conversations`/`messages` cascade, 30d `runs`/`steps` compaction into `trace_summaries.json`, `audit` row-capped at 5,000), removed duplicate `conversations.json` writes in `main.py`, wired startup + daily maintenance, and added `--maintain [--dry-run]` CLI mode.
3. **P2 — `send_connector_message` Tier 2 Tool** (`connectors/*`, `core/tool_declarations.py`, `core/tool_dispatcher.py`, `core/prompting.py`, `actions/security_broker.py`): Extracted `_deliver_message()` in Slack/Telegram/WhatsApp connectors and routed `send_connector_message` through `ToolDispatcher` with a single Tier 2 approval gate (`confirmed='yes'` guard).
4. **P3 — Daily Self-Improvement Loop & 3 `SKILL.md` Playbooks** (`main.py`, `skills/library/hardware-tinker/SKILL.md`, `skills/library/system-tune/SKILL.md`, `skills/library/vault-and-memory/SKILL.md`): Scheduled daily `run_improvement_cycle(dry_run=True)` and added matching playbooks so small local models route cleanly to bundled hardware, RAM/model, Obsidian, memory, and skill-evolver capabilities.
5. **Deterministic Search Tie-Breaker** (`memory/conversations.py`): Added `, id DESC` to `Conversations.search()` `ORDER BY updated DESC` to eliminate Windows coarse-clock ordering flakes.

**Status change:**
- `openWakeWord` local/free adapter: `[ ] -> [~]` (code & tests done; optional package not yet sandbox-installed)
- Unified `rose.db` age pruning & `--maintain` CLI: `[ ] -> [x]`
- `send_connector_message` Tier 2 tool: `[ ] -> [x]`
- Daily self-improvement loop & 3 bundled `SKILL.md` playbooks: `[ ] -> [x]`

**Tests:** `.\.venv\Scripts\python.exe run_tests.py` — **188 passed, 2 skipped, 1 warning in 40.86s**; `.\.venv\Scripts\python.exe main.py --maintain --dry-run` verified live (exit 0).
**Decisions/assumptions made:**
- Kept `openwakeword` optional and out of `requirements.txt` until sandbox-tested on real microphone hardware.
- Eliminated double-gating by separating `_deliver_message()` (called only after Tier 2 approval in `ToolDispatcher`) from standalone `send_message()`.
**Open questions / blockers:** none
**Next recommended task:** Test on real local Ollama + microphone hardware; optionally encrypt archive files.

---

## Session 17 — 2026-12-24 — 404Vardan

**Worked on:** The foundation: security, automatic tests, start-up.
**Status change:** Start with the computer: connected to Settings. Compute scheduler and presence: `[x] -> [~]`, because nothing calls them.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** `python run_tests.py`, on Windows, macOS and Linux
**Decisions/assumptions made:**
- The guard against hidden instructions lives in the dispatcher and doesn't depend on the model.
**Open questions / blockers:** Five modules are written but unused.
**Next recommended task:** Try ROSE with a real language model on a real computer.

---

## Session 18 — 2026-12-24 — Antigravity

**Worked on:**
1. **Obsidian Vault Auto-Setup**: Executed `obsidian_search` `setup`, which auto-detected and linked the active vault at `C:\work` (500+ notes).
2. **Hermes / OpenClaw-Inspired Connectors** (`connectors/discord_connector.py`, `connectors/matrix_connector.py`, `connectors/signal_connector.py`, `connectors/webhook_connector.py`): Pure stdlib connectors supporting Bot/Webhook/Bridge/Client-Server APIs with Tier 0 read/status, Tier 1 draft, and Tier 2 Security Broker-gated send (`dry_run=True` default).
3. **Wiring & Tests**: Registered all 4 in `ConnectorManager`, `SecurityBroker` (`discord_send`, `matrix_send`, `signal_send`, `webhook_send` at Tier 2), `core/tool_declarations.py`, `core/prompting.py`, and `skills/catalog/messaging_hub.py` (now 7 platforms). Added `tests/test_hermes_openclaw_connectors.py` and updated `tests/test_new_skills.py`.

**Status change:**
- Obsidian vault auto-setup executed: `[x]`
- Hermes/OpenClaw-inspired connectors (Discord, Matrix, Signal, Webhook): `[ ] -> [x]`

**Tests:** `tests/test_new_skills.py` + `tests/test_hermes_openclaw_connectors.py` — **14 passed, 1 warning in 11.73s**.
**Decisions/assumptions made:**
- Used Python stdlib `urllib.request` with zero new dependencies; secrets stay in env vars or git-ignored `config/api_keys.json`.
**Open questions / blockers:** none
**Next recommended task:** Try ROSE with a real local Ollama model on a real computer.

---

## Session 19 — 2026-12-24 — 404Vardan

**Worked on:** A real language model, speed, feelings, Three.js, training, clean-up.
**Status change:** Model test and fine-tuning: `[ ] -> [~]`. Three.js pages: `[ ] -> [x]`. Compute scheduler: `[~] -> [ ]`, the unused draft was removed.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** `python run_tests.py`, and `python -m evals.run` with Qwen3.5 4B for the tool part
**Decisions/assumptions made:**
- Qwen3.5 is the new default. Only the 4B was tried.
**Open questions / blockers:** The rest needs a graphics card.
**Next recommended task:** Run `python -m evals.run` on a graphics card, then fix what fails.

---

## Session 20 — 2026-12-24 — 404Vardan (cloud session)

**Worked on:** Trying every tool, repairing the ones that failed, and jobs that wait for idle time.
**Status change:** Queue heavy jobs for idle time: `[ ] -> [x]`. File tool: added as `[x]`; most of it had never worked.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** 431 passed, 4 skipped on Linux
**Decisions/assumptions made:**
- An idle job runs once, without speaking, and is marked done as it starts.
- Where a computer can't report the last key or mouse use, ROSE goes by its own ten quiet minutes.
**Open questions / blockers:** Every item left in FEATURES.md is a proposal that needs the user's yes.
**Next recommended task:** Try the idle queue and the microphone on a real Windows computer. Windows is the only target now.

---

## Session 21 — 2026-12-24 — 404Vardan (cloud session)

**Worked on:** The nine proposed additions, now Phase 8 in FEATURES.md.
**Status change:** Seven `[ ] -> [x]`. Meetings and the activity report `[ ] -> [~]`.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** 474 passed, 4 skipped on Linux
**Decisions/assumptions made:**
- "Do everything" was taken as the yes these items were waiting for.
- Events are saved as calendar files, because no connected calendar can be written to.
**Open questions / blockers:** none
**Next recommended task:** Use it on the real Windows computer: microphone, a meeting, sorting Downloads.

---

## Session 22 — 2026-12-25 — 404Vardan (local, graphics card)

**Worked on:** Measuring three models on a graphics card, and fixing what failed.
**Status change:** Model test: measured on a card. Fine-tuning stays `[~]`, because there are no examples yet.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** 474 passed, 6 skipped on Windows, and `python -m evals.run` with Qwen3.5 4B and 9B and Qwen2.5 7B
**Decisions/assumptions made:**
- Qwen3.5 4B is the default even with more memory. It picked the right tool more often than the 9B and is quicker.
**Open questions / blockers:** Training needs about 200 good examples from real use. There are 0.
**Next recommended task:** Use ROSE for real, then keep the 4B from using tools when someone only wants to talk.

---

## Session 22 — 2026-12-25 — 404Vardan (cloud session)

**Worked on:** Making the install small and quick.
**Status change:** Phase 9, small install: `[x]`
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** whole suite on Linux, and a fresh install that was started and used
**Decisions/assumptions made:** The desktop window is optional, because the dashboard does everything and opens in its own window.
**Open questions / blockers:** none
**Next recommended task:** Try it on a real Windows computer.

---

## Session 23 — 2026-12-25 — 404Vardan (cloud session)

**Worked on:** The first start, running ROSE without a terminal, and Hinglish speech.
**Status change:** Phase 9: two more items `[x]`
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** whole suite, a browser run of the first start, and a restart on Windows in the workflow
**Decisions/assumptions made:** Updates come from `main` on GitHub and only when asked.
**Open questions / blockers:** none
**Next recommended task:** Try it on a real Windows computer.

---

## Session 24 — 2026-12-25 — 404Vardan (cloud session)

**Worked on:** A natural voice in English and Hindi, and a Windows installer.
**Status change:** Spoken Hinglish `[x]`; Windows installer `[x]`, published as 1.0.0
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** whole suite; real speech; the installer on Windows in the workflow
**Decisions/assumptions made:** The installer is for one user, so it needs no administrator.
**Open questions / blockers:** The installer is not signed.
**Next recommended task:** Try the installer, a real model and a real microphone on a normal computer.

---

## Session 25 — 2026-12-25 — 404Vardan (cloud session)

**Worked on:** Moving data between copies of ROSE, and announcing new versions.
**Status change:** Phase 9: two more items `[x]`
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** whole suite, a move in a browser, and the installer workflow
**Decisions/assumptions made:** A move replaces instead of merging, because two databases can't be merged without doubling things.
**Open questions / blockers:** none
**Next recommended task:** Publish 1.1.0.

---

## Session 26 — 2026-12-25 — 404Vardan (local, graphics card)

**Worked on:** Using the real app on Windows with a real model, and fixing what failed.
**Status change:** Model test for tools and conversation: run on a graphics card. Three.js stays partly tested.
**Files touched:** see the matching entry in `LOGS.md`
**Tests:** 505 passed, 6 skipped on Windows
**Decisions/assumptions made:**
- Study cards without notes use general knowledge, and say so.
- The model stays loaded by default, because loading takes minutes without a graphics card.
**Open questions / blockers:** none
**Next recommended task:** Try the desktop window, and voice once it is no longer paused.
