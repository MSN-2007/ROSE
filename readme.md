<p align="center"><img src="docs/images/banner.svg" alt="ROSE: a task-first local AI assistant that lives on your computer, learns how you work, and asks before it acts." width="100%"></p>

# ROSE — Task-First, Local-First Autonomous Assistant

**ROSE** is a local-first AI work engine built to **get real tasks done reliably** — not to be a heavy UI showcase. It runs on your own machine with [Ollama](https://ollama.com), executes tools and self-improving skills headlessly or through a lightweight control surface, optimizes around your hardware (RAM/VRAM), connects to embedded boards and messaging apps, and gates every destructive, external, or financial action behind your explicit approval.

<p align="center"><img src="docs/images/demo.gif" alt="Asking ROSE to fix a failing test, approving the change, and seeing the tests pass" width="760"></p>
<p align="center"><sub>Task execution and approval workflow recorded with scripted model replies. Real results depend on the model you choose.</sub></p>

---

## Get Started

Requires [Python 3.11+](https://www.python.org/downloads/) and Git.

```bash
git clone https://github.com/MSN-2007/ROSE.git
cd ROSE
python setup.py
```

`setup.py` installs Python dependencies, browser automation, [Ollama](https://ollama.com/download), a local model sized to your RAM/VRAM, and local speech models (asking before large downloads). Re-run it any time — completed steps are skipped. Check your environment with:

```bash
python setup.py --check
```

### Run ROSE (Task-First / Headless Recommended)

```bash
# Headless task engine (no desktop GUI overhead — recommended for work & low RAM)
python main.py --headless
# or on macOS / Linux:
./start.sh --headless

# Run a single skill directly from the CLI and exit (zero UI)
python main.py --skill ram_optimizer
python main.py --skill model_selector --args '{"action":"matrix"}'
python main.py --skill hardware_controller --args '{"action":"scan"}'

# Optional desktop window + web dashboard at http://localhost:8000
start.bat        # Windows
./start.sh       # macOS / Linux
```

Choose **Start privately** to keep everything local, or add a Gemini / OpenAI-compatible API key in Settings when you want a larger hosted model.

---

## Core Capabilities

| Area | What ROSE Actually Does |
|---|---|
| **Code & Dev Work** | Reads files, edits code in your chosen workspace (`RoseProjects` by default), runs tests, and iterates on errors step-by-step with approval gates (`actions/coder.py`, `actions/dev_agent.py`) |
| **Hardware & Embedded (Self-Improving)** | Scans USB/serial ports and Raspberry Pi hosts, identifies **ESP32 / ESP8266 / Arduino / Raspberry Pi Pico**, explains what each board does, generates starter code, sends Tier-2 gated serial commands, and learns from your custom board notes/recipes (`skills/catalog/hardware_controller.py`) |
| **RAM Optimizer & 90% Kill Advisor** | Monitors live RAM/swap, ranks which queued tasks to run first for your available memory, and recommends safe non-OS processes to close when RAM ≥ 90% while strictly protecting OS & ROSE processes (`skills/catalog/ram_optimizer.py`) |
| **Hardware-Aware Model Selector** | Probes host **RAM** and **GPU VRAM** (`nvidia-smi` / Apple Silicon / Windows WMI / CPU-only) plus installed Ollama models, selects the best local model per task (`coding`, `reasoning`, `chat`, `vision`, `hardware`, `fast`, `embeddings`), and improves via benchmark logs (`skills/catalog/model_selector.py`) |
| **Messaging & Data Connectors** | **Slack**, **Telegram**, **WhatsApp** (local bridge or Cloud API), Gmail, Google Calendar, Notion, RSS, Obsidian Vault, Home Assistant, and MCP servers (`connectors/`) |
| **Research & Local RAG** | Web search with citations (`actions/deep_research.py`), BM25 + optional Ollama embeddings over local documents (`actions/local_rag.py`), and local OCR (`actions/ocr.py`) |
| **Automation & Scheduling** | Real cron/interval scheduled tasks, topic monitors, reminders, and morning briefings (`actions/task_scheduler.py`, `actions/briefing_engine.py`) |
| **Voice & Dictation (Local)** | Offline speech recognition (`faster-whisper`) and TTS (`Kokoro`): **Dictate** (`Ctrl+M`) for speech-to-text, or **Talk** for spoken back-and-forth |
| **Computer & Browser Control** | Launch apps, manage files, adjust volume/brightness, automate browser tasks, and prep shopping carts (you always pay yourself) |

---

## Skills & Self-Improvement

ROSE supports both **`agentskills.io` `SKILL.md` playbooks** (`skills/library/` and `skills/learned/`) and **executable Python skills** (`skills/catalog/`).

ROSE improves over time in four concrete ways:
1. **Preferences** — Say *"from now on, keep it short"* and it persists a rule applied to future sessions.
2. **Reusable Skills** — Multi-step workflows can be saved as `SKILL.md` skills after your approval.
3. **Hardware & Model Knowledge** — Feed board pinouts/recipes to `hardware_controller` (`memory/hardware_kb.json`) and real speed/quality ratings to `model_selector` (`memory/model_benchmarks.json`).
4. **Tool Reliability Tracking** — Records which tools succeed or fail so routing gets smarter.

Everything learned is stored locally as plain JSON/Markdown that you can inspect, edit, or delete anytime.

---

## Security Broker — You Stay in Control

Every tool call passes through `core/tool_dispatcher.py` and `actions/security_broker.py` — no model can bypass approval or approve its own actions.

<p align="center"><img src="docs/images/approvals.png" alt="An approval request showing the exact code change, with Approve and Reject buttons" width="760"></p>

| Tier | Examples | Rule |
|---|---|---|
| **0 — Read-only** | Search, read files, hardware scan, RAM/VRAM probe | Runs immediately, logged |
| **1 — Reversible write** | Create new file, open app, draft message, update local KB | Runs and is logged |
| **2 — Destructive / External** | Overwrite/delete file, run code/shell, send Slack/Telegram/WhatsApp, serial write, kill process | **Waits for explicit approval** (honors `dry_run`) |
| **3 — Financial / Irreversible** | Checkout, payments, permanent delete | **Waits for explicit approval every single time** |

Requests expire after 15 minutes. In local mode, voice, chats, and files stay on your machine unless you explicitly enable cloud tools or a hosted model.

---

## Optional Remote Access (Phone)

<img src="docs/images/phone.png" alt="ROSE on a phone in dark mode" width="220" align="right">

When running the web server (`http://localhost:8000`), open **Settings → Connect a phone** and scan the one-time QR code on the same Wi-Fi network. Until paired, ROSE listens on localhost only.

<br clear="right">

---

## Multi-Agent & Contributor Workflow

Project ROSE is built collaboratively by **human contributors and multiple AI agents** (Antigravity, Claude Code, Codex, Aider, Cursor, etc.).

### Before You Edit
1. **Sync with `main` first** so you never overwrite another contributor's work:
   ```bash
   git pull --rebase origin main
   ```
2. **Read the governance docs**:
   - **[AGENTS.md](AGENTS.md)** — Operating rules (**Task-First, Minimal UI**), concurrency protocol, hot-file rules, and tech stack.
   - **[LOGS.md](LOGS.md)** — Live **Active Agent Locks**, **Handoff Queue**, and chronological activity log. Claim target files before editing shared code.
   - **[STANDARDS.md](STANDARDS.md)** — Security broker tiers, coding conventions, and commit format.
   - **[PROGRESS.md](PROGRESS.md)** — Session history and architectural context.
   - **[FEATURES.md](FEATURES.md)** & **[GAP_ANALYSIS.md](GAP_ANALYSIS.md)** — Roadmap and backlog.
3. **Use isolated branches** for parallel features (`git checkout -b agent/<name>/<topic>` or `git worktree`), run the test suite, and release your lock in `LOGS.md` when done.

### Testing & Project Layout

```bash
pip install -r requirements-dev.txt
python run_tests.py
```

The isolated `pytest` suite (`tests/`) runs with temporary files and mocked external services (no real accounts, microphones, or live models required).

```text
main.py          Entrypoint (--headless, --skill CLI, or optional desktop UI)
core/            Tool dispatcher, local orchestrator, HeadlessUI, learning, speech
actions/         Tools, workspace coder, RAG, scheduler, and security_broker.py
skills/          SKILL.md library (skills/library/) and Python catalog (skills/catalog/)
connectors/      Slack, Telegram, WhatsApp, Gmail, Calendar, Notion, Obsidian, RSS
rose_platform/   Cross-platform OS adapters (Windows / Linux / macOS)
dashboard/       Optional FastAPI web server and lightweight remote UI
ui.py            Optional desktop window (lazy-loaded only when not --headless)
tests/           Isolated pytest suite (run via `python run_tests.py`)
AGENTS.md        Multi-agent rules, task-first mandate & concurrency protocol
LOGS.md          Live agent locks, handoff queue & activity log
```

Every new tool must be declared in `core/tool_declarations.py`, routed in `core/tool_dispatcher.py`, assigned a tier in `actions/security_broker.py`, and work headlessly.

---

## Not Built Yet

Native mobile app, acoustic wake-word detection (Porcupine / openWakeWord), XTTS v2 voice cloning, automated Tailscale setup, and multi-machine `exo` model clusters. Image generation requires your own local Stable Diffusion server.

## License

[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) — personal and non-commercial use. Built on Mark-L by FatihMakes and ideas from OpenJarvis. Fonts under SIL Open Font License; Three.js under MIT License.
