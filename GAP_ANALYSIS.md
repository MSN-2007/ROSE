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

The complete unbuilt backlog from `FEATURES.md` (all items currently at `[ ]`):

### Phase 1 — Core voice & wake word
- `[ ]` Custom multi-phrase wake word (Porcupine, 10-15 sample training)
- `[ ]` Local STT pipeline (faster-whisper)
- `[ ]` Local TTS pipeline (Kokoro runtime + XTTS v2 voice clone)
- `[ ]` Local LLM serving via Ollama, single-node
- `[ ]` Hybrid keyboard text and voice input (ref: Mark-L)
- `[ ]` Silent auto language detection & adaptation (ref: Mark-L)

### Phase 2 — System access, RAG, security
- `[ ]` Security broker with tiered permissions (see STANDARDS.md) — build before any Tier 2/3 tool
- `[ ]` File system + shell tool integration, gated by broker
- `[ ]` Local RAG pipeline (LanceDB)
- `[ ]` Local OCR (PaddleOCR + Surya)
- `[ ]` Skill capture & execution engine adopting `agentskills.io` standard (ref: OpenJarvis skills)
- `[ ]` Model Context Protocol (MCP) client integration for external tool servers (ref: OpenJarvis mcp)
- `[ ]` OS system control — volume, brightness, power, shortcuts (Tier 2/3 gated via security broker) (ref: Mark-L/Mark-XL)
- `[ ]` Desktop & window management (Tier 2 gated via security broker) (ref: Mark-L)
- `[ ]` Cross-platform messaging — WhatsApp/Telegram drafts (Tier 1/2 gated via security broker) (ref: Mark-L)
- `[ ]` OS-native scheduled reminders (ref: Mark-L)
- `[ ]` Multi-mode web search with parallel source race pattern (ref: Mark-L)
- `[ ]` Clipboard intelligence — translate/summarize/fix on copy (ref: Mark-L)
- `[ ]` Session-summary memory — 1-2 sentence recaps consumed in next briefing (ref: Mark-L)

### Phase 3 — Mobile companion & networking
- `[ ]` WebSocket server on orchestrator (token auth, rate limiting, signed commands)
- `[ ]` Mobile client app (voice in/out, push notifications, approve/reject UI)
- `[ ]` Web dashboard — local config/control UI with dynamic content panel and QR-pairing handoff (ref: OpenJarvis frontend/, Mark-L remote dashboard + dynamic content panel)
- `[ ]` Tailscale remote access setup
- `[ ]` Live persona & identity customization via UI/config (ref: Mark-L)

### Phase 4 — Cluster, Agents & Data Connectors
- `[ ]` `exo` cluster setup across 4x M5 (wired 2.5GbE)
- `[ ]` Compute-aware job scheduler for cluster (queues heavy jobs for idle time)
- `[ ]` Task scheduler — cron/interval/once scheduled background execution (ref: OpenJarvis scheduler)
- `[ ]` Personal data source connectors — Gmail, GCalendar, GDrive, Slack, Notion, RSS (ref: OpenJarvis connectors)
- `[ ]` Deep research agent — multi-hop query decomposition, source citation & verification (ref: OpenJarvis deep_research)
- `[ ]` Long-horizon background monitoring agent with memory compression (crypto/trading hard-blocked) (ref: OpenJarvis monitor_operative, Mark-L background monitoring)
- `[ ]` Proactive check-in engine — time/context-aware non-repetitive check-ins with cooldown (ref: Mark-L proactive 2.0)
- `[ ]` Proactive daily morning briefing (calendar + news + tasks + session digest) (ref: OpenJarvis morning_digest, Mark-L morning briefing)
- `[ ]` Developer automation: Aider integration (git-native edits)
- `[ ]` OpenHands integration (sandboxed multi-file tasks) (ref: OpenJarvis native_openhands)
- `[ ]` Image generation (ComfyUI API + SD Forge)
- `[ ]` Real-time web/news digestion into Obsidian vault
- `[ ]` Vision/screen mirroring (Qwen2.5-VL) — read-and-display only, see STANDARDS.md
- `[ ]` Purchase assistance flow — cart fill + checkout prep, confirmation required every time regardless of amount
- `[ ]` Smart home integration (Home Assistant)
- `[ ]` Presence-aware context (webcam, opt-in, local-only)
- `[ ]` Specialized utility tools — weather, flight finder, game updates, media/YouTube playback (ref: Mark-L)

### Phase 5 — Alpha/beta, hardening & Observability
- `[ ]` End-to-end command testing across all tool tiers
- `[ ]` Security audit pass on Tier 2/3 code paths
- `[ ]` Latency optimization (streaming TTS, model swap strategy)
- `[ ]` Resource/thermal monitoring dashboard with telemetry alerts (ref: Mark-L)
- `[ ]` Agent execution trace logging & optimization loop (ref: OpenJarvis traces & learning)
- `[ ]` OS startup registration (auto-start on boot) (ref: Mark-L)
