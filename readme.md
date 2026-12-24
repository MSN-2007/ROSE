<p align="center"><img src="docs/images/banner.svg" alt="ROSE: a personal assistant that lives on your computer, learns how you work, and asks before it acts." width="100%"></p>

ROSE is a desktop assistant you can talk or type to. It writes text and code, uses your apps and files, and shows a 3D rose that opens and moves with your voice. It runs on your own computer with [Ollama](https://ollama.com) and picks up your preferences over time. Anything that deletes, sends, runs code or spends waits for your approval.

<p align="center"><img src="docs/images/demo.gif" alt="Asking ROSE to fix a failing test, approving the change, and seeing the tests pass" width="760"></p>
<p align="center"><sub>The real dashboard, recorded with scripted model replies. Your answers depend on the model you choose.</sub></p>

## Get started

You need [Python 3.11 or newer](https://www.python.org/downloads/) and Git.

```bash
git clone https://github.com/MSN-2007/ROSE.git
```
```bash
cd ROSE
```
```bash
python setup.py
```

Setup installs the Python packages, a browser for web tasks, [Ollama](https://ollama.com/download), a language model that suits your memory, and the speech model. It asks before the big downloads. On Linux, or if Ollama can't be installed for you, it gives you the link. Run it again any time: finished steps are skipped.

Then start ROSE. On Windows, double-click `start.bat` or run:

```bash
start.bat
```

On macOS or Linux:

```bash
./start.sh
```

If something doesn't work, see what is missing:

```bash
python setup.py --check
```

The desktop window opens, and the dashboard is at **http://localhost:8000**. Choose **Start privately** to keep everything local, or enter a Gemini API key to use Google's live voice model.

On a computer without a screen, use the dashboard alone:

```bash
./start.sh --headless
```

## Code with it

Say what you want built or fixed. ROSE reads the files, writes the change, runs it and works on the errors, one step at a time.

<p align="center"><img src="docs/images/chat.png" alt="ROSE listing the steps it took to fix a bug, then its summary" width="760"></p>

- It works in one folder, which you choose on the **Code** page. The default is `RoseProjects` in your home folder.
- New files are written straight away. Changes to existing files and every command wait for you, with the exact change shown.
- After you approve a step, it carries on by itself.

**How good is it?** That depends on the model. The small models that run on a normal laptop can write scripts and simple pages, and they make mistakes. For results close to Claude, connect Claude itself: in Settings, choose an OpenAI-style server, enter `https://api.anthropic.com`, your own API key and a model name. That costs money per use and sends your requests to that service.

## Talk instead of typing

- **Dictate** (Ctrl+M) turns your voice into text in the message box. It appears each time you pause, so you can edit it before you send.
- **Talk** is a spoken conversation: ROSE listens, answers aloud and listens again.

Speech is recognised on your computer and isn't stored.

## What it does

| | |
|---|---|
| **Talk or type** | Local speech recognition (faster-whisper) and speech (Kokoro), with an optional wake phrase |
| **Use your computer** | Open apps, manage files, change volume and brightness, control the browser, read text on screen |
| **Research** | Search the web, read the pages and answer with sources |
| **Remember** | Facts about you, and answers from your own documents |
| **Automate** | Scheduled requests, topic watching, reminders and a morning briefing |
| **Connect** | Gmail, calendar, Notion, Slack, Telegram, WhatsApp, RSS, Obsidian, Home Assistant and MCP tool servers |
| **Code** | Read, write, edit and run code in a folder you choose |
| **Write** | Letters, essays, emails and documents |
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

<p align="center"><img src="docs/images/approvals.png" alt="An approval request showing the exact code change, with Approve and Reject buttons" width="760"></p>

| Tier | Examples | What happens |
|---|---|---|
| 0 | Search, read, list | Runs |
| 1 | Open an app, create a file, turn on a light | Runs and is logged |
| 2 | Delete, overwrite, send, run code, unlock a door | Waits for you |
| 3 | Checkout | Waits for you, every time |

The model can't approve its own actions. Requests expire after 15 minutes.

**Privacy.** In local mode your voice, chats and files stay on your computer, unless you connect a hosted model. Web search, weather, connected accounts and the optional Edge voice do contact their services. Gemini mode sends your voice and requests to Google.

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

[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use. Built on Mark-L by FatihMakes and ideas from OpenJarvis. Fonts are under the SIL Open Font License; Three.js is under the MIT License.
