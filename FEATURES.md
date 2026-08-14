# FEATURES.md — Rose feature tracker

Status legend: `[ ]` planned · `[~]` in progress · `[x]` done · `[!]` blocked

Agents: only build items under "Core roadmap." Items under "Proposed additions" need to be promoted into the roadmap by the user before you implement them.

## Phase 1 — Core voice & wake word
- [ ] Custom multi-phrase wake word (Porcupine, 10-15 sample training)
- [ ] Local STT pipeline (faster-whisper)
- [ ] Local TTS pipeline (Kokoro runtime + XTTS v2 voice clone)
- [ ] Local LLM serving via Ollama, single-node
- [ ] Hybrid keyboard text and voice input (ref: Mark-L)
- [ ] Silent auto language detection & adaptation (ref: Mark-L)

## Phase 2 — System access, RAG, security
- [ ] Security broker with tiered permissions (see STANDARDS.md) — build before any Tier 2/3 tool
- [ ] File system + shell tool integration, gated by broker
- [ ] Local RAG pipeline (LanceDB)
- [ ] Local OCR (PaddleOCR + Surya)
- [ ] Skill capture & execution engine adopting `agentskills.io` standard (ref: OpenJarvis skills)
- [ ] Model Context Protocol (MCP) client integration for external tool servers (ref: OpenJarvis mcp)
- [ ] OS system control — volume, brightness, power, shortcuts (Tier 2/3 gated via security broker) (ref: Mark-L/Mark-XL)
- [ ] Desktop & window management (Tier 2 gated via security broker) (ref: Mark-L)
- [ ] Cross-platform messaging — WhatsApp/Telegram drafts (Tier 1/2 gated via security broker) (ref: Mark-L)
- [ ] OS-native scheduled reminders (ref: Mark-L)
- [ ] Multi-mode web search with parallel source race pattern (ref: Mark-L)
- [ ] Clipboard intelligence — translate/summarize/fix on copy (ref: Mark-L)
- [ ] Session-summary memory — 1-2 sentence recaps consumed in next briefing (ref: Mark-L)

## Phase 3 — Mobile companion & networking
- [ ] WebSocket server on orchestrator (token auth, rate limiting, signed commands)
- [ ] Mobile client app (voice in/out, push notifications, approve/reject UI)
- [ ] Web dashboard — local config/control UI with dynamic content panel and QR-pairing handoff (ref: OpenJarvis frontend/, Mark-L remote dashboard + dynamic content panel)
- [ ] Tailscale remote access setup
- [ ] Live persona & identity customization via UI/config (ref: Mark-L)

## Phase 4 — Cluster, Agents & Data Connectors
- [ ] `exo` cluster setup across 4x M5 (wired 2.5GbE)
- [ ] Compute-aware job scheduler for cluster (queues heavy jobs for idle time)
- [ ] Task scheduler — cron/interval/once scheduled background execution (ref: OpenJarvis scheduler)
- [ ] Personal data source connectors — Gmail, GCalendar, GDrive, Slack, Notion, RSS (ref: OpenJarvis connectors)
- [ ] Deep research agent — multi-hop query decomposition, source citation & verification (ref: OpenJarvis deep_research)
- [ ] Long-horizon background monitoring agent with memory compression (crypto/trading hard-blocked) (ref: OpenJarvis monitor_operative, Mark-L background monitoring)
- [ ] Proactive check-in engine — time/context-aware non-repetitive check-ins with cooldown (ref: Mark-L proactive 2.0)
- [ ] Proactive daily morning briefing (calendar + news + tasks + session digest) (ref: OpenJarvis morning_digest, Mark-L morning briefing)
- [ ] Developer automation: Aider integration (git-native edits)
- [ ] OpenHands integration (sandboxed multi-file tasks) (ref: OpenJarvis native_openhands)
- [ ] Image generation (ComfyUI API + SD Forge)
- [ ] Real-time web/news digestion into Obsidian vault
- [ ] Vision/screen mirroring (Qwen2.5-VL) — read-and-display only, see STANDARDS.md
- [ ] Purchase assistance flow — cart fill + checkout prep, confirmation required every time regardless of amount
- [ ] Smart home integration (Home Assistant)
- [ ] Presence-aware context (webcam, opt-in, local-only)
- [ ] Specialized utility tools — weather, flight finder, game updates, media/YouTube playback (ref: Mark-L)

## Phase 5 — Alpha/beta, hardening & Observability
- [ ] End-to-end command testing across all tool tiers
- [ ] Security audit pass on Tier 2/3 code paths
- [ ] Latency optimization (streaming TTS, model swap strategy)
- [ ] Resource/thermal monitoring dashboard with telemetry alerts (ref: Mark-L)
- [ ] Agent execution trace logging & optimization loop (ref: OpenJarvis traces & learning)
- [ ] OS startup registration (auto-start on boot) (ref: Mark-L)

## Proposed additions (not yet approved — confirm with user before building)
- [ ] Session handoff between desktop and mobile
- [ ] Semantic file organizer (auto-tag Downloads by content via OCR/RAG)
- [ ] Meeting/call companion (local transcription + summary, visible recording indicator)
- [ ] Read-only financial visibility assistant (kept in a separate trust boundary from purchase automation)
- [ ] Adaptive notification triage/batching
- [ ] Study partner / active-recall tutor over personal notes
- [ ] Static analysis pass (bandit/semgrep) on any auto-generated or auto-healed script before it gets shell/file access
- [ ] Ambient task detection from OCR (flight confirmation → calendar, recipe → grocery list)
- [ ] Compute-aware job scheduler reporting (what ran where, cluster utilization)
