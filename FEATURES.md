# FEATURES.md — Rose feature tracker

Status legend: `[ ]` planned · `[~]` in progress · `[x]` done · `[!]` blocked

Agents: only build items under "Core roadmap." Items under "Proposed additions" need to be promoted into the roadmap by the user before you implement them.

## Phase 1 — Core voice & wake word
- [x] Custom wake phrase, heard in the sound itself and taught from five recordings (tested with synthetic voices only) (ref: core/wake_word.py)
- [x] Local STT pipeline (faster-whisper) (not yet tried on real audio hardware)
- [x] Local TTS pipeline: Kokoro, and an optional XTTS v2 cloned voice (the model itself has not been run yet) (ref: core/tts.py)
- [x] Local LLM serving via Ollama, single-node
- [~] Model test for tools, conversation and Three.js; only the tool part has been run (ref: evals/run.py)
- [~] Fine-tuning on good conversations: export is tested, training has not been run (ref: training/)
- [x] Three.js pages, tested in a hidden browser before saving (ref: actions/page_3d.py)
- [x] Hybrid keyboard text and voice input (ref: Mark-L)
- [x] Hindi and Hinglish requests, instant commands and replies, typed (tried with Qwen3.5 4B)
- [x] Spoken Hinglish: a speech model trained for it (ref: core/stt.py) and a natural Hindi voice (ref: core/tts.py)
- [x] Silent auto language detection & adaptation (ref: Mark-L)

## Phase 2 — System access, RAG, security
- [x] Security broker with tiered permissions (see STANDARDS.md) — build before any Tier 2/3 tool
- [x] File system + shell tool integration, gated by broker
- [x] Step-by-step coding in one workspace folder: read, search, write, edit, run, and carry on after approval (ref: actions/coder.py)
- [x] Voice to text in the message box (ref: core/stt.py, /api/transcribe)
- [x] One-command installer and launchers (ref: setup.py, start.bat, start.sh)
- [x] 3D dashboard scene that follows ROSE's state and the voice level (ref: dashboard/static/scene.js)
- [x] Local RAG pipeline (BM25 plus optional Ollama embeddings, no LanceDB) (ref: local_rag.py)
- [~] Local OCR (Tesseract in actions/ocr.py; PaddleOCR + Surya not built)
- [x] SKILL.md skills the model loads on demand, and learned preferences the user can read and delete (ref: core/agent_skills.py, core/learning.py)
- [x] Skill capture & execution engine adopting `agentskills.io` standard (ref: OpenJarvis skills)
- [x] Model Context Protocol (MCP) client integration for external tool servers (ref: OpenJarvis mcp)
- [x] OS system control — volume, brightness, power, shortcuts (Tier 2/3 gated via security broker) (ref: Mark-L/Mark-XL)
- [x] Desktop & window management (Tier 2 gated via security broker) (ref: Mark-L)
- [x] Cross-platform messaging — WhatsApp/Telegram drafts (Tier 1/2 gated via security broker) (ref: Mark-L)
- [x] OS-native scheduled reminders (ref: Mark-L)
- [x] Multi-mode web search with parallel source race pattern (ref: Mark-L)
- [x] Clipboard intelligence — translate/summarize/fix on copy (ref: Mark-L)
- [x] Chat archive: full, checked copies before old chats are removed, with search, look-back, pin and restore (ref: memory/archive.py)
- [x] Session-summary memory — 1-2 sentence recaps consumed in next briefing (ref: Mark-L)

## Phase 3 — Mobile companion & networking
- [x] WebSocket server on orchestrator (token auth, rate limiting, signed commands)
- [x] Web dashboard — local config/control UI with dynamic content panel and QR-pairing handoff (ref: OpenJarvis frontend/, Mark-L remote dashboard + dynamic content panel)
- [x] Mobile client: Android app with chat, dictation, approvals and notifications, and an installable web app for other phones (not yet tried on a real phone) (ref: mobile/android/)
- [x] Tailscale remote access from Settings (tested against a stand-in) (ref: core/tailscale.py)
- [x] Live persona & identity customization via UI/config (ref: Mark-L)

## Phase 4 — Cluster, Agents & Data Connectors
- [~] `exo` cluster: ROSE finds it, loads a model across the computers and uses it (tested against a stand-in; not yet tried on the 4x M5) (ref: core/cluster.py)
- [x] Queue heavy jobs for idle time (tried on Linux with a shortened wait; reading the last key or mouse use is not yet tried by hand on Windows) (ref: actions/idle.py, actions/task_scheduler.py)
- [x] File tool: PDF, Word, spreadsheets, XML, recordings, video, archives, with tests on real files (ref: actions/file_processor.py)
- [x] Task scheduler — cron/interval/once scheduled background execution (ref: OpenJarvis scheduler)
- [x] Personal data source connectors — Gmail, GCalendar, Slack, Notion, RSS, Obsidian, Home Assistant (GDrive not built) (ref: OpenJarvis connectors)
- [x] Deep research agent — multi-hop query decomposition, source citation & verification (ref: OpenJarvis deep_research)
- [x] Long-horizon background monitoring agent with memory compression (crypto/trading hard-blocked) (ref: OpenJarvis monitor_operative, Mark-L background monitoring)
- [x] Proactive check-in engine — time/context-aware non-repetitive check-ins with cooldown (ref: Mark-L proactive 2.0)
- [x] Proactive daily morning & evening briefings (calendar + news + tasks + session digest) (ref: OpenJarvis morning_digest, Mark-L morning briefing)
- [x] Developer automation: Aider/OpenHands/OpenCode integration (git-native edits)
- [~] Local Image generation engine (needs a user-run Stable Diffusion server; the placeholder canvas was removed)
- [x] Real-time web/news digestion into Obsidian vault (ref: obsidian_connector.py)
- [x] Vision/screen mirroring & camera analysis (read-and-display only, see STANDARDS.md)
- [x] Purchase assistance flow — cart fill + checkout prep, confirmation required every time regardless of amount
- [x] Smart home integration (Home Assistant) (tested against mocks only)
- [~] Written but not connected to anything yet: presence-aware context (webcam face detection, opt-in, local-only)
- [x] Specialized utility tools — weather, flight finder, game updates, media/YouTube playback (ref: Mark-L)

## Phase 5 — Alpha/beta, hardening & Observability
- [x] End-to-end command testing across all tool tiers (ref: tests/)
- [x] Apps open without a shell, and quiet actions wait for approval after ROSE reads outside text (ref: core/outside_text.py)
- [x] Tests run on Windows after every push (ref: .github/workflows/tests.yml)
- [x] Security audit pass on Tier 2/3 code paths (ref: actions/security_broker.py)
- [x] Latency optimization (streaming TTS, sentence-boundary chunking)
- [x] Resource/thermal monitoring dashboard with telemetry alerts (ref: Mark-L)
- [x] Agent execution trace logging and training-example export (ref: actions/trace_logger.py)
- [x] One SQLite database for conversations, requests, steps, audit and documents, with import of the old JSON files (ref: memory/db.py)
- [x] Past conversations: search, reopen, delete, and carry on after a restart (ref: memory/conversations.py)
- [x] Request history with steps, a problem filter and an app log on the Activity page (ref: dashboard, core/logs.py)
- [x] Agent loop guards: stop button, repeated calls, unreadable arguments, skill tools (ref: core/local_orchestrator.py)
- [x] OS startup registration: "Start with this computer" in Settings (tested against a stand-in home folder) (ref: actions/startup_manager.py)

## Phase 9 — Small install (requested by the user on 2026-12-25)
- [x] Core install of 65 MB instead of 324 MB; voice, browser control, camera and desktop window are added in Settings (ref: core/extras.py)
- [x] First start in the dashboard: get Ollama, download a model with progress, or use Gemini (ref: core/local_models.py)
- [x] Update, start again, close and desktop icon from Settings; ROSE runs only once (ref: core/app_control.py)
- [x] Windows installer that needs neither Python nor Git, and updates itself. Not signed (ref: packaging/)
- [x] Bring chats, memory, settings and learned skills over from another ROSE folder (ref: core/move_in.py)
- [x] New versions are announced in the menu and once in the chat; the daily look can be turned off (ref: core/app_control.py)

## Phase 8 — Everyday helpers (approved by the user on 2026-12-24)
- [x] Session handoff between desktop and phone: one conversation, and a device that joins mid-answer sees that ROSE is working (ref: dashboard/server.py)
- [x] File organiser that sorts by what files are about: plan, one approval, undo. It reads names and document text, not pictures (ref: actions/sort_files.py)
- [~] Meeting companion: approval, red bar on every screen, local transcript and summary. Tried with a recorded voice, not yet with a real microphone (ref: core/meeting.py)
- [x] Read-only money overview from bank exports, apart from shopping; asks first when the model is in the cloud (ref: actions/money.py)
- [x] Notification batching: headlines are held and told together, less often when ignored, never in quiet hours (ref: core/notices.py)
- [x] Study cards from your own notes, with spaced repetition (ref: actions/study.py)
- [x] Check on generated code before ROSE runs it. It catches the obvious cases and is not a sandbox (ref: core/code_check.py)
- [x] Dates, flights and recipes found on request, saved as a calendar file or on the grocery list (ref: actions/spot_tasks.py)
- [~] Report of what ran, on which model, for how long. Gemini voice requests are not counted, only their tools (ref: actions/trace_logger.py)

## Proposed additions (not yet approved — confirm with user before building)
None at the moment.
