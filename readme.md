# 🌹 PROJECT ROSE (v1.0)
### The Autonomous, Local-First, Self-Learning AI Desktop OS & Companion

[![License](https://img.shields.io/badge/License-Creative%20Commons%20BY--NC%204.0-blue.svg)](https://creativecommons.org/licenses/by-nc/4.0/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-brightgreen.svg)]()
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-yellow.svg)]()
[![Subsystems](https://img.shields.io/badge/Subsystems-22%2F22%20Verified%20%E2%9C%85-success.svg)]()
[![Standard](https://img.shields.io/badge/Skills%20Standard-agentskills.io-purple.svg)](https://agentskills.io)

> **Repository**: [https://github.com/MSN-2007/ROSE.git](https://github.com/MSN-2007/ROSE.git)

**Project ROSE** is an autonomous, privacy-centric, local-first artificial intelligence assistant and operating system companion. Built with a unified cross-platform abstraction layer, real-time voice interaction, a Tier 0–3 security broker gate, and a self-healing autonomous skill synthesis loop, ROSE is designed to learn, adapt, and scale securely without risking user data or finances.

---

## 🏛️ Core Architectural Pillars

```text
                                  USER INTERFACE
             ┌───────────────────────────┼───────────────────────────┐
             ▼                           ▼                           ▼
    🎙️ Real-time Voice (VAD)    💻 Cyberpunk Web HUD       ⌨️ Keyboard / CLI
             │                           │                           │
             └───────────────────────────┼───────────────────────────┘
                                         ▼
                        🧭 SEMANTIC INTENT INTERPRETER
                         (Object + Action Deconstruction)
                                         │
                                         ▼
                             CAPABILITY ROUTER & KNOWLEDGE
                 ┌───────────────────────┼───────────────────────┐
                 ▼                       ▼                       ▼
            [1. KNOWN]              [2. LEARNED]            [3. UNKNOWN]
         Native OS & Tools       Verified Skill Module       Novel Task
                 │                       │                       │
                 ▼                       ▼                       ▼
           Direct Execution      Integrity Check ➔ Run      Ask Permission
                                                                 │
                                                             [APPROVE]
                                                                 │
                                                          RESEARCH AGENT
                                                                 │
                                                          SYNTHESIZE CODE
                                                                 │
                                                          SANDBOX HARNESS
                                                           (Self-Healing)
                                                                 │
                                                          LEARN & PERSIST
                                                           (SKILL.md)
                                         │
                                         ▼
                            🛡️ SECURITY BROKER GATE
              ┌──────────────────────────┴──────────────────────────┐
              ▼                                                     ▼
     Phase 1: READ (Tier 0)                               Phase 2: PREPARE (Tier 1)
     • Web Scrape, Obsidian Search, PDF Analysis          • Staged Git Diff, Email Draft, Form Table
              │                                                     │
              │                                           [ Approve & Commit ]
              ▼                                                     ▼
     Autonomous Output                                    Phase 3: COMMIT (Tier 2/3)
                                                          • Send Email, Merge PR, Purchase, System Edit
```

---

## ✨ Key Subsystems & Capabilities

### 1. 🧭 Semantic Intent Interpreter & Multilingual Capability Router
- Deconstructs natural language by **Meaning (Intent + Target Type + Object)** rather than brittle function string matching.
- Native multilingual comprehension across English, Hindi, Telugu, Turkish, and more.
- Understands `"Start Brave"`, `"Chrome kholo"`, `"Open the MSN folder"`, `"Show what's inside MSN"`, `"Set sound to 100%"`, and `"Set the current tab volume to 50%"`.

### 2. 🧬 Autonomous Skill Synthesizer & Dynamic Learning Loop
- When encountering an **`UNKNOWN`** task, ROSE requests permission to research, learn, test, and save the capability.
- **10-Step Deep Technical Synthesis**: Queries official docs, GitHub repositories, arXiv papers, and technical articles.
- **Self-Healing Sandbox**: Executes dry-run tests in an isolated subprocess (`sandboxes/`), auto-repairing syntax or runtime errors up to 3 iterations.
- Generates interoperable **`agentskills.io` standard `SKILL.md`** documentation with all 12 metadata attributes.

### 3. 🛡️ Security Broker & Interactive Staged Previews
- **Tier 0 (Read-Only)**: Autonomous research, system telemetry, and document analysis.
- **Tier 1 (Staged & Preview)**: Synthesizes structured interactive previews on the Cyberpunk Web HUD:
  - 📝 **`git_diff`**: Unified additions/deletions syntax viewer.
  - ✉️ **`email_draft`**: Sender, recipient, subject, and body preview.
  - 🌐 **`browser_form`**: Table mapping every filled form field prior to submission.
  - 💳 **`cart_checkout`**: Total amount and Tier 3 OTP confirmation badge.
- **Tier 2/3 (Consequential & Financial)**: Gated behind explicit Web HUD approval or voice confirmation.

### 4. 🔊 Precision Audio & Process Session Controls
- **System Master Volume**: Configured via modern Windows Pycaw `EndpointVolume` with logarithmic dB conversion.
- **App & Browser Tab Volume**: Individual process session control via `AudioUtilities.GetAllSessions()` and `SimpleAudioVolume`.

### 5. 🖥️ Unified Cross-Platform OS Layer (`rose_platform/`)
- Native hardware adapters for **Windows**, **Linux**, and **macOS**:
  - Audio: WASAPI / pactl / osascript
  - Power: WMI / systemctl / AppleScript
  - Window Manager: pygetwindow / wmctrl / xdotool
  - Startup Registration: HKCU Registry / systemd user service / launchd plist

### 6. 🌐 Cyberpunk Web HUD Dashboard
- Fast Web HUD served via FastAPI (`http://localhost:8000`).
- Real-time audio waveform meter, WebSocket state sync, security drawer, and dynamic research results panel.

---

## 🚀 Quick Start

### 1. Clone & Setup Virtual Environment
```bash
git clone https://github.com/MSN-2007/ROSE.git
cd ROSE/Mark-L
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Keys & Settings
Edit `config/api_keys.json`:
```json
{
  "gemini_api_key": "YOUR_GEMINI_API_KEY",
  "mode": "gemini",
  "assistant_name": "ROSE",
  "user_name": "Sir"
}
```

### 3. Run Subsystem Verification
```bash
python run_tests.py
```

### 4. Launch Project ROSE
```bash
python main.py
```
Open your browser at **[http://localhost:8000](http://localhost:8000)** to view the live Cyberpunk Web HUD.

---

## 🤝 Multi-Agent Development & Collaboration

Project ROSE is structured so **multiple AI agents** (Antigravity, Claude Code, Codex, Aider, OpenCode, Cursor, etc.) and human developers can work on the codebase concurrently without conflicts or regressions.

### Agent Governance Files
| File | Purpose |
|---|---|
| **`AGENTS.md`** | Primary handbook: pre-flight checklist, multi-agent concurrency protocol, hot-file rules, tech stack, and test commands. |
| **`LOGS.md`** | Live coordination board: **Active Agent Locks**, **Handoff Queue**, and chronological agent activity log. |
| **`PROGRESS.md`** | Milestone session history (Sessions 0–5+) summarizing completed features and architectural decisions. |
| **`STANDARDS.md`** | Coding conventions, Tier 0–3 security broker mandates, testing requirements, and commit formatting. |
| **`CLAUDE.md`** | Quick-start entrypoint for Claude Code and compatible agents pointing to all governance docs. |
| **`FEATURES.md` & `GAP_ANALYSIS.md`** | Feature roadmap, completion status, and unbuilt backlog. |

### Concurrent Agent Workflow
1. **Check In**: Read `AGENTS.md`, `STANDARDS.md`, and `LOGS.md` to inspect active locks and open handoffs.
2. **Claim & Isolate**: Claim your target modules in `LOGS.md` (**Active Agent Locks**) and work on a dedicated branch (`agent/<agent-name>/<short-topic>`) or `git worktree`.
3. **Build Safely**: Honor the Security Broker (`actions/security_broker.py`) for all Tier 2/3 actions and prefer modular additions over large edits to hot files (`main.py`, `ui.py`, `run_tests.py`).
4. **Verify & Log**: Run `python run_tests.py`, release your lock in `LOGS.md`, append a log entry (plus any handoff notes), and record a session summary in `PROGRESS.md`.

---

## 🧪 Verified Subsystems (21/21)

| # | Subsystem | Verification Scope | Status |
|---|---|---|---|
| 01 | ⚡ **Skills Catalog & Calculator** | `agentskills.io` dynamic discovery & math execution | ✅ Operational |
| 02 | ⏱️ **Task Scheduler** | Cron & interval background task runner | ✅ Operational |
| 03 | 🛡️ **Security Broker** | Tier 0–3 policy enforcement & Interactive Preview generator | ✅ Operational |
| 04 | 🔌 **Data Connectors & Obsidian** | Obsidian vault search & structured data connectors | ✅ Operational |
| 05 | 🧠 **Long-Term Memory** | JSON persistent store, preferences, and session logs | ✅ Operational |
| 06 | 🔬 **Deep Research Agent** | Multi-hop search, citation synthesis & technical scraping | ✅ Operational |
| 07 | 📊 **Trace Logger & DSPy** | Action telemetry and optimization traces | ✅ Operational |
| 08 | 🌡️ **Hardware Telemetry** | CPU, RAM, GPU, temperature, and thermal alerts | ✅ Operational |
| 09 | 🚀 **OS Startup Registration** | Registry / systemd / launchd startup hooks | ✅ Operational |
| 10 | 👁️ **Presence Context** | Idle detection and presence-aware check-ins | ✅ Operational |
| 11 | 🎨 **Local Image Generation** | Image engine synthesis and visualization | ✅ Operational |
| 12 | 💻 **Dev Automation** | Aider / OpenHands sandboxed git code editing | ✅ Operational |
| 13 | ☀️ **Proactive Briefings** | Morning news recaps & evening summaries | ✅ Operational |
| 14 | ⚙️ **Compute-Aware Scheduler** | Background task execution on system idle | ✅ Operational |
| 15 | 📚 **Embedded Vector RAG** | LanceDB hybrid search and offline document embeddings | ✅ Operational |
| 16 | 🔗 **MCP Client** | Model Context Protocol integration | ✅ Operational |
| 17 | 🖥️ **Cross-Platform OS Layer** | Unified abstraction for Windows, Linux, and macOS | ✅ Operational |
| 18 | 🎙️ **Local-First Orchestrator** | Offline VAD $\rightarrow$ Whisper $\rightarrow$ Ollama $\rightarrow$ Kokoro loop | ✅ Operational |
| 19 | 🧬 **Tri-State Knowledge Engine** | `KNOWN` vs. `LEARNED` vs. `UNKNOWN` classification | ✅ Operational |
| 21 | 🧭 **Semantic Capability Router** | Object-and-action multilingual intent dispatching | ✅ Operational |
| 22 | 🛡️ **App Resolver & Anti-Self-Closure** | Safe application lifecycle, pronoun context tracking & self-protection | ✅ Operational |

---

## 🗂️ Project Directory Structure

```text
ROSE/
├── AGENTS.md                 # Multi-agent rules, concurrency protocol & tech stack
├── LOGS.md                   # Live agent locks, handoff queue & activity log
├── PROGRESS.md               # Milestone session history log
├── STANDARDS.md              # Coding standards & Tier 0-3 security broker rules
├── CLAUDE.md                 # Agent entrypoint referencing governance docs
├── FEATURES.md               # Roadmap & subsystem completion tracker
├── VISION.md                 # Project philosophy & architectural vision
├── GAP_ANALYSIS.md           # Reference comparison & unbuilt backlog
├── main.py                   # Main entrypoint & WebSocket session router
├── run_tests.py              # 21-subsystem full verification test suite
├── test_all.py               # Detailed subsystem test runner
├── ui.py                     # Cyberpunk GUI & audio visualizer
├── rose_platform/            # Cross-platform OS abstraction layer
│   ├── base.py               # Abstract platform interface (PlatformBase)
│   ├── capability.py         # Hardware & dependency probe
│   ├── windows/              # Windows WASAPI, WMI, Registry adapters
│   ├── linux/                # Linux pactl, systemd, XDG adapters
│   └── macos/                # macOS osascript, launchd adapters
├── core/
│   ├── capability_router.py  # Semantic Intent Interpreter & Multilingual Router
│   ├── local_orchestrator.py # Offline Whisper + Ollama + Kokoro execution pipeline
│   ├── llm_client.py         # Streaming LLM client (Local Ollama / Gemini)
│   ├── stt.py                # faster-whisper speech-to-text
│   └── tts.py                # Kokoro neural text-to-speech
├── actions/
│   ├── security_broker.py    # Tier 0-3 Broker, Staging Queue & Previews
│   ├── skill_synthesizer.py  # Autonomous Skill Synthesizer & Learning Loop
│   ├── sandbox_workspace.py  # Isolated sandbox containment environment
│   ├── deep_research.py      # Multi-source deep technical research agent
│   ├── computer_settings.py  # Master & app volume, brightness, power
│   ├── file_controller.py    # Native file manager & open_folder integration
│   ├── browser_control.py    # Playwright browser automation
│   └── open_app.py           # Application launcher
├── sandboxes/                # Isolated workspace sessions & dry-run tests
│   ├── temporary_files/
│   ├── test_projects/
│   └── test_outputs/
├── skills/
│   ├── manager.py            # agentskills.io catalog loader & metadata parser
│   ├── catalog/              # Executable Python skill modules
│   └── docs/                 # Standardized SKILL.md documentation
├── dashboard/
│   ├── server.py             # FastAPI Web HUD server
│   └── static/app.html       # Cyberpunk Interactive Staging HUD
├── memory/
│   ├── memory_manager.py     # Persistent memory manager
│   └── long_term.json        # User context, preferences, session memory
└── config/
    └── api_keys.json         # Runtime API keys and identity configuration
```

---

## ⚠️ License & Attribution

Personal and non-commercial use only. Licensed under **[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)**.

Built on the foundation of open-source research and modern agent standards (`agentskills.io`).
Contribute and star the project at [https://github.com/MSN-2007/ROSE.git](https://github.com/MSN-2007/ROSE.git).
