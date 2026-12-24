# AGENTS.md — Agent Guidelines & Tech Stack for Project Rose

## Operating Rules for Agents
1. **Security Broker is Mandatory**: Never bypass the security broker for any Tier 2/3 actions (file deletion, destructive writes, system modifications, financial actions, purchasing).
2. **Local-First Default**: Prioritize local inference, local storage (LanceDB), local STT/TTS, and offline execution over cloud dependencies.
3. **Dependency Sandboxing**: Test new unvetted dependencies in isolation before adding to the primary environment.
4. **Preserve Integrity**: Update documentation (`FEATURES.md`, `PROGRESS.md`, `STANDARDS.md`, `GAP_ANALYSIS.md`) when architectural decisions change.

## Tech Stack Decisions

| Subsystem | Planned Component / Standard | Notes |
|---|---|---|
| **Orchestrator** | Python 3.11+ / FastAPI | Core agent event loop, WebSocket broker |
| **STT** | faster-whisper | Offline local speech recognition |
| **TTS** | Kokoro runtime | XTTS v2 cloning planned |
| **LLM Inference** | Ollama / llama.cpp / exo cluster | Local model serving (4x M5 cluster or local GPU) |
| **Skills & Tool Standard** | `agentskills.io` standard *(updated from bespoke)* | Interoperable skill definitions compatible with OpenJarvis / Hermes / OpenClaw catalogs |
| **RAG** | BM25 + optional Ollama embeddings | JSON index in memory/; LanceDB was never used |
| **OCR** | Tesseract today; PaddleOCR + Surya planned | Local document & screen text extraction |
| **Vision / Screen Analysis** | Qwen2.5-VL | Local vision-language model (read-and-display only) |
| **Developer Agents** | Aider / OpenHands | Git-native diffs and sandboxed coding |
| **Web Dashboard** | FastAPI + Vanilla / Modern UI (static/app.html) | LAN & Tailscale accessible, QR pairing, dynamic content panel |
| **Security Broker** | Python Tier Gatekeeper | Enforces Tier 0-3 policies (see STANDARDS.md) |

## Build & Test Commands
```bash
# Run tests
pip install -r requirements-dev.txt
python run_tests.py

# Run Dashboard / Orchestrator
python main.py            # desktop window and dashboard
python main.py --headless # dashboard only
```
