<p align="center"><img src="docs/images/banner.svg" alt="ROSE: a personal assistant that lives on your computer, learns how you work, and asks before it acts." width="100%"></p>

ROSE is a desktop assistant you can talk or type to. It runs on your own computer with [Ollama](https://ollama.com), uses your apps and files, and picks up your preferences over time. Anything that deletes, sends, runs code or spends waits for your approval.

<p align="center"><img src="docs/images/demo.gif" alt="Asking ROSE a question, teaching it a preference, then approving a file deletion" width="760"></p>
<p align="center"><sub>The real dashboard, recorded with scripted model replies. Your answers depend on the model you choose.</sub></p>

## Get started

You need Python 3.11 or newer and [Ollama](https://ollama.com/download).

```bash
git clone https://github.com/MSN-2007/ROSE.git
```
```bash
cd ROSE
```
```bash
python -m venv .venv
```

Turn the environment on. On Windows:

```bash
.venv\Scripts\activate
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

Then install ROSE and a model, and start it:

```bash
python setup.py
```
```bash
ollama pull llama3.2
```
```bash
python main.py
```

The desktop window opens, and the dashboard is at **http://localhost:8000**. Choose **Start privately** to keep everything local, or enter a Gemini API key to use Google's live voice model.

On a computer without a screen, use the dashboard alone:

```bash
python main.py --headless
```

`llama3.2` is small and quick. A larger model that supports tools follows multi-step skills far more reliably; choose one in Settings.

## What it does

| | |
|---|---|
| **Talk or type** | Local speech recognition (faster-whisper) and speech (Kokoro), with an optional wake phrase |
| **Use your computer** | Open apps, manage files, change volume and brightness, control the browser, read text on screen |
| **Research** | Search the web, read the pages and answer with sources |
| **Remember** | Facts about you, and answers from your own documents |
| **Automate** | Scheduled requests, topic watching, reminders and a morning briefing |
| **Connect** | Gmail, calendar, Notion, Slack, Telegram, WhatsApp, RSS, Obsidian, Home Assistant and MCP tool servers |
| **Build** | Write small programs, run them and repair their errors |
| **Tinker** | Identify ESP32, Arduino and Raspberry Pi boards, keep notes on them and generate starter code |
| **Tune** | Suggest which local model suits your hardware, and what to close when memory runs low |
| **Shop** | Keep a cart and open the product pages. You always pay yourself |

## Skills and learning

Skills are plain `SKILL.md` files: a name, when to use it, and the steps. ROSE sees the list, loads the one that matches your request and follows it. Eight are included, among them deep research, debugging, study coaching and planning your day. Add your own on the Skills page or in `skills/learned/<name>/SKILL.md`.

ROSE learns in three ways:

- **Your preferences.** Say "from now on, keep it short" and it saves a rule it follows in every later chat.
- **New skills.** After a task with several steps, it can draft a reusable skill. You approve it first.
- **What works.** It tracks which tools succeed and fail.

You can read and delete everything it has learned. This guides the model through its instructions; it does not retrain the model.

## You stay in control

<p align="center"><img src="docs/images/approvals.png" alt="An approval request to delete a file, with Approve and Reject buttons" width="760"></p>

| Tier | Examples | What happens |
|---|---|---|
| 0 | Search, read, list | Runs |
| 1 | Open an app, create a file, turn on a light | Runs and is logged |
| 2 | Delete, overwrite, send, run code, unlock a door | Waits for you |
| 3 | Checkout | Waits for you, every time |

The model can't approve its own actions. Requests expire after 15 minutes.

**Privacy.** In local mode your voice, chats and files stay on your computer. Web search, weather, connected accounts and the optional Edge voice do contact their services. Gemini mode sends your voice and requests to Google.

## Use it from your phone

<img src="docs/images/phone.png" alt="ROSE on a phone in dark mode" width="240" align="right">

In Settings, choose **Connect a phone** and scan the code. Your phone needs to be on the same Wi-Fi. The first visit shows a certificate warning because your own computer made the certificate.

Each code works once. Until you connect a phone, ROSE only listens on your own computer.

<br clear="right">

## For developers

```bash
pip install -r requirements-dev.txt
```
```bash
python run_tests.py
```

The tests use temporary files and mocked services. They do not cover microphones, speakers, a live model or real accounts.

```text
main.py          starts everything
ui.py            desktop window
core/            conversation loop, tool dispatcher, skills, learning, speech
actions/         the tools, and security_broker.py which gates them
connectors/      accounts ROSE can read
dashboard/       web server and pages
skills/          SKILL.md library and Python skills
```

Every tool call goes through `ToolDispatcher` and then the security broker. To add a tool, declare it in `core/tool_declarations.py`, map it in `core/tool_dispatcher.py` and give it a tier in `actions/security_broker.py`. See [STANDARDS.md](STANDARDS.md) for the rules and [FEATURES.md](FEATURES.md) for the roadmap.

AI agents and people work on this repository together. Read [AGENTS.md](AGENTS.md) first, and claim files in [LOGS.md](LOGS.md) before editing them.

## Not built yet

A native mobile app, acoustic wake-word detection, voice cloning, Tailscale setup and model clusters. Image generation needs your own Stable Diffusion server.

## License

[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use. Built on Mark-L by FatihMakes and ideas from OpenJarvis. Fonts are under the SIL Open Font License.
