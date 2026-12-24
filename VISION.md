# VISION.md — Project Rose

## Elevator pitch

Rose is a fully local, privacy-first AI companion. She runs on your own hardware, sees your files when you let her, hears you through a custom wake word, and acts on your behalf — from running scripts to controlling your smart home to handling online purchases — without sending your data to a third-party cloud. A mobile app gives you the same Rose from anywhere, over an encrypted connection back to your own machine.

## Why local-first

No API dependency, no per-token cost, no vendor able to see your files, your voice, or your habits. The tradeoff is that Rose has to be smart about hardware constraints, and has to earn the trust that comes with deep system access — which is why the architecture below puts a permission layer between "Rose decided to do something" and "it actually happened."

## Task-First, Not UI-First

Rose is built to **finish real work and tasks reliably**, not to be a flashy UI demo. The core runtime, tool dispatcher, skills, hardware controllers, RAM/model optimizers, and messaging connectors must all run cleanly headlessly (`--headless`, `--skill`, CLI, or API) with minimal memory overhead. Desktop and web UIs are strictly optional, thin control surfaces — never the primary focus or a blocker for getting tasks done.

## Architecture

Rose is not one program — it's an orchestrator with four surrounding systems:

- **Orchestrator** — routes voice/text intent, decides whether a fast local model or the full reasoning model is needed, calls tools.
- **Security broker** — sits between the orchestrator and every tool call. Classifies each action by tier (see `STANDARDS.md`) and gates anything destructive, financial, or irreversible behind an explicit confirmation — a push notification, a voice "approve," a tap. This is the one piece that was missing from the earliest draft of this idea and is now treated as core, not optional.
- **Tool registry** — shell/file access, browser automation, Home Assistant control, purchase automation, coding agents (Aider/OpenHands), image generation.
- **Memory layer** — one local SQLite database for conversations, activity and search over your files (see `docs/ARCHITECTURE.md`), a self-learning skill library (recurring multi-step tasks get saved as reusable skill recipes), and structured habit/preference memory.

The mobile app connects to the orchestrator over WebSocket — locally on the home LAN, or through Tailscale when away. The `exo`-pooled 4x M5 cluster gives the orchestrator access to a much larger reasoning model than any single laptop could run.

## Capabilities (see FEATURES.md for build status)

- Offline voice control with a custom multi-phrase wake word
- Full local file/system access, gated by the security broker
- Local RAG + OCR across personal documents
- Voice cloning for Rose's own TTS voice
- Automated dev workflows (git commits, browser automation) via Aider/OpenHands
- Real-time web/news digestion into a local Obsidian vault
- Mobile screen mirroring for OCR-assisted context — including reading a confirmation code to show you, never to auto-submit one (see `STANDARDS.md`)
- Purchase assistance: Rose can fill a cart and prep checkout, but every purchase, regardless of amount, waits for your explicit confirmation
- Smart home control via Home Assistant
- Presence-aware context (webcam-based, opt-in, local-only — never uploaded)

## Hardware

Primary compute: 4x Apple M5 laptops, pooled via `exo` over a wired 2.5GbE LAN, enabling large local models no single machine could run. Legacy fallback target: a single HP Victus (i5-13th gen, RTX 3050 6GB, 16GB RAM) for a lighter single-machine deployment once the full system is proven out on the cluster.

## What changed from the original concept

The earliest brainstorm described Rose as "zero-guardrail" and framed OTP handling as fully autonomous under a price threshold. Both were revised after review, for engineering-risk reasons, not policy ones:

- "Zero guardrail" became "confirmation-gated autonomy." Rose still never lectures you or refuses on ideological grounds — but irreversible, financial, or destructive actions get a tiered permission check, because that protects *you*: accidental deletions, compromised dependencies, or a prompt-injected web page shouldn't be able to act through Rose unsupervised.
- OTP handling stays read-and-display, never read-and-auto-submit — for the same reason 2FA exists in the first place, so a compromised or confused agent can't complete a transaction or account change on its own.

Neither change limits what Rose can do — she still does everything in the original capability list. They're about who has final say over the handful of actions that are hard to undo.
