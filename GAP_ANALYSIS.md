# GAP_ANALYSIS.md — Rose Reference Repos Gap Analysis

This document reconciles Project Rose against **OpenJarvis** (Apache 2.0, Stanford local-first research platform) and **Mark-L / Mark-XL** (CC BY-NC 4.0, Gemini/Local AI assistant reference).

---

## 1. Adopted This Session

The following features were mined from the reference repositories, approved for roadmap integration, and tagged in `FEATURES.md`:

- **Skills System adopting `agentskills.io` Standard** `(ref: OpenJarvis skills)` — Replaced bespoke skill format with the open standard. Enables catalog discovery, YAML/Python descriptors, and catalog imports from Hermes Agent / OpenClaw. Implemented `skills/manager.py` and initial catalog (`arxiv_search`, `calculator`, `unit_converter`).
- **Task Scheduler (cron / interval / once)** `(ref: OpenJarvis scheduler)` — Background polling and execution scheduler for recurring agent tasks. Implemented `actions/task_scheduler.py` with persistent storage.
- **Personal Data Source Connectors** `(ref: OpenJarvis connectors)` — Connectors for Gmail, Google Calendar, Notion, RSS, Slack, and Obsidian. Implemented `connectors/` package.
- **Security Broker & Confirmation Flow** `(ref: STANDARDS.md)` — Tier 0-3 action gating with audit logging and human confirmation queue for destructive or irreversible actions. Implemented `actions/security_broker.py`.
- **Web Dashboard & Dynamic Content Panel** `(ref: OpenJarvis frontend/, Mark-L remote dashboard + dynamic content panel)` — Multi-pane local web UI served via FastAPI with QR-pairing mobile handoff, skills browser, task scheduler, data connectors, and security broker audit table. Implemented `dashboard/server.py` and `dashboard/static/app.html`.
- **Deep Research Agent Mode** `(ref: OpenJarvis deep_research)` — Multi-hop search and citation synthesis.
- **Long-Horizon Background Topic Monitoring** `(ref: OpenJarvis monitor_operative, Mark-L background monitoring)` — Continuous monitoring with memory compression and hard-coded crypto/trading filter.
- **Proactive Time/Context-Aware Check-in Engine** `(ref: Mark-L proactive 2.0)` — Non-repetitive proactive check-ins with cooldown and focus rotation.
- **Session-Summary Memory** `(ref: Mark-L session memory)` — 1-2 sentence session recaps consumed once in the next morning briefing.
- **Multi-Mode Web Search with Parallel Race** `(ref: Mark-L)` — First-valid-result-wins pattern across multiple search providers.
- **Utility Tools Suite** `(ref: Mark-L)` — Weather reports, flight finder, game update check, YouTube playback.
- **Clipboard Intelligence** `(ref: Mark-L)` — Copy text floating action panel for quick translate/summarize/fix.
- **Silent Auto Language Detection** `(ref: Mark-L)` — Detects user's spoken language on first turn and adapts silently.
- **Model Context Protocol (MCP) Client Integration** `(ref: OpenJarvis mcp)` — Extensible external tool integration protocol.

---

## 2. Considered and Skipped

The following features were evaluated but deliberately skipped or excluded from Rose's roadmap:

- **Ollama / Cloud Energy & Dollar Savings Tracker** `(OpenJarvis App.tsx)` — *Reason: Unnecessary telemetry overhead for a private local assistant; Rose is already local-first.*
- **Tauri / Rust Bridge Desktop Bundle** `(OpenJarvis desktop/)` — *Reason: Rose uses lightweight Python orchestrator + Web UI / PyQt HUD rather than bundling a heavy multi-gigabyte Rust compile.*
- **Direct Cloud Gemini Live API for Primary Audio** `(Mark-L main.py)` — *Reason: Violates Rose's local-first privacy-first mandate (VISION.md); Rose uses local faster-whisper + Kokoro + Ollama.*
- **Autonomous OTP Auto-Submission** `(Early Rose draft / OpenJarvis operative)` — *Reason: Hard security risk per STANDARDS.md; OTPs are read-and-display only, never auto-submitted.*
- **Direct Ungated OS Command Execution** `(Mark-L computer_control.py)` — *Reason: Refactored to strictly route through Security Broker Tier 2 confirmation rather than executing raw keystrokes directly.*

---

## 3. Not Yet Implemented

`FEATURES.md` holds the live status of every item. Still open:

- Acoustic wake word trained on samples (Porcupine). Transcript matching is in place.
- XTTS v2 voice cloning.
- PaddleOCR + Surya. Tesseract is in place.
- Google Drive connector.
- Native mobile app and push notifications. The dashboard installs as a web app.
- Tailscale setup.
- `exo` cluster.
- Built-in image model. An external Stable Diffusion server is needed.
