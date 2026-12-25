<div align="center">

<img src="docs/images/banner.svg" alt="ROSE: a personal assistant that lives on your computer, learns how you work, and asks before it acts." width="100%">

<br><br>

<img src="https://img.shields.io/badge/Python-3.11+-ff7d9c?style=for-the-badge&logo=python&logoColor=white&labelColor=0b211b" alt="Python: 3.11+">
<img src="https://img.shields.io/badge/Ollama-local_AI-ff7d9c?style=for-the-badge&logo=ollama&logoColor=white&labelColor=0b211b" alt="Ollama: local AI">
<img src="https://img.shields.io/badge/SQLite-on_your_disk-ff7d9c?style=for-the-badge&logo=sqlite&logoColor=white&labelColor=0b211b" alt="SQLite: on your disk">
<img src="https://img.shields.io/badge/Three.js-3D_dashboard-ff7d9c?style=for-the-badge&logo=threedotjs&logoColor=white&labelColor=0b211b" alt="Three.js: 3D dashboard">

<br>

**A task-first AI assistant that runs on your own computer.**<br>
Built to finish real work, with or without a screen. It writes text and code, uses your apps, files and boards,<br>
learns how you like things, and waits for your **yes** before anything risky.

[Get started](#get-started) · [Features](#what-it-does) · [How it works](#how-it-works) · [Skills](#skills-and-learning) · [How we built it](#how-we-built-it) · [Architecture](docs/ARCHITECTURE.md)

<br>

<img src="docs/images/terminal.svg" alt="ROSE loads a skill, reads the code, asks before editing, runs the tests and reports back" width="92%">

</div>

<br>

<p align="center"><img src="docs/images/demo.gif" alt="Asking ROSE to fix a failing test, approving the change, and seeing the tests pass" width="760"></p>
<p align="center"><sub>The real dashboard, recorded with scripted model replies. Your answers depend on the model you choose.</sub></p>

## Get started

### Windows: download and open

<p><a href="https://github.com/MSN-2007/ROSE/releases/latest/download/ROSE-Setup.exe"><img src="https://img.shields.io/badge/Download_ROSE_for_Windows-60_MB-ff7d9d?style=for-the-badge&labelColor=0f2a23" alt="Download ROSE for Windows, 60 MB"></a></p>

1. Open `ROSE-Setup.exe`. You don't need Python, Git or an administrator. It isn't signed yet, so Windows may show a blue warning: choose **More info**, then **Run anyway**.
2. ROSE opens and helps you get a language model.
3. Add voice and other large parts in **Settings** when you want them.

ROSE asks GitHub once a day whether there is a new version and shows it in the menu. You install it with one click, and can turn the daily look off in **Settings**.

**Already use ROSE from a folder?** Open **Settings**, then **Move from another ROSE**. It brings your chats, memory, settings and learned skills over, keeps a backup of what was there, and leaves the old folder as it is.

If you remove ROSE, your conversations and settings stay in `%LOCALAPPDATA%\Programs\ROSE` until you delete that folder.

### From the source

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

Setup downloads a small core of about 65 MB, then offers the language model, which is the big part:

| Choice | Good to know |
|---|---|
| **A local model** through [Ollama](https://ollama.com/download) | Private and free, a few gigabytes. You can start ROSE while it downloads |
| **A smaller local model** | A smaller download, but it makes more mistakes |
| **None** | Use Google Gemini or another online model with your own key. Add it in Settings |

You can skip this in setup. ROSE's chat page then helps you get a model and shows how far the download is.

Run setup again any time: finished steps are skipped.

**Which local model?** We compared three on a laptop with an 8 GB graphics card (RTX 4060), with 24 requests that need the right tool:

| Model | Right tool | Speed |
|---|---|---|
| `qwen3.5:4b`, the default | 23 of 24 | 55 tokens a second |
| `qwen3.5:9b` | 18 of 24 | 36 tokens a second |
| `qwen2.5:7b` | 18 of 24 | 39 tokens a second |

It is a small test, but here the bigger model wasn't better. Computers with less than 7 GB of memory get `qwen3.5:2b`, which we haven't measured.

**Games or video on the same computer?** The model stays on the graphics card, even after you close ROSE, so that answers start quickly. Choose **Free the graphics card** in Settings to release it after some quiet minutes. The next answer then takes longer.

**Add the rest when you want it**, in Settings under **Extra parts**:

| Part | Download | What for |
|---|---|---|
| Voice | 230 MB | Talking, dictation, meetings and the wake phrase |
| Natural voice | 125 MB | Spoken answers in English, Hindi and Hinglish, made on your computer |
| Browser control | 43 MB | Filling in pages and testing 3D pages, with the Edge or Chrome you have |
| Camera | 48 MB | Showing ROSE something |
| Desktop window | 85 MB | A separate window with live meters |

To get everything at once:

```bash
python setup.py --full
```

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

ROSE opens in a window of its own, and in any browser at **http://localhost:8000**. To use Google's live voice model instead of a local one, enter a Gemini API key in Settings.

In Settings, under **ROSE itself**, you can check for updates, start ROSE again, close it, or put an icon on the Windows desktop. Updates never overwrite files you changed.

### Without any window

This suits servers and small machines. Everything works from the dashboard.

```bash
python main.py --headless
```

You can also run one Python skill from the terminal, with no window or dashboard:

```bash
python main.py --skill ram_optimizer
```
```bash
python main.py --skill model_selector --args '{"action":"matrix"}'
```
```bash
python main.py --skill hardware_controller --args '{"action":"scan"}'
```

## Code with it

Say what you want built or fixed. ROSE reads the files, writes the change, runs it and works on the errors, one step at a time.

<p align="center"><img src="docs/images/chat.png" alt="ROSE listing the steps it took to fix a bug, then its summary" width="760"></p>

- It works in one folder, which you choose on the **Code** page. The default is `RoseProjects` in your home folder.
- New files are written straight away. Changes to existing files and every command wait for you, with the exact change shown.
- After you approve a step, it carries on by itself.

**3D pages.** Ask for a Three.js scene, page or game. ROSE writes the scene, opens it in a hidden browser and fixes errors before saving. The page needs internet to load Three.js.

**How good is it?** That depends on the model. The small models that run on a normal laptop can write scripts and simple pages, and they make mistakes. For the best results, connect a larger hosted model: in Settings, choose an OpenAI-style server, then enter its address, your own API key and a model name. That costs money per use and sends your requests to that service.

## Talk instead of typing

- **Dictate** (Ctrl+M) turns your voice into text in the message box. It appears each time you pause, so you can edit it before you send.
- **Talk** is a spoken conversation: ROSE listens, answers aloud and listens again.

Speech is recognised on your computer and isn't stored.

### Say "Hey Rose"

Turn on **Wait for a wake phrase** in Settings and ROSE listens for "Hey Rose" by itself. It recognises the sound of the phrase, so other talk is never written down. To use another phrase, record it five times under **Wake phrase**. It is most reliable for the voice that taught it.

### Give it your voice

ROSE can speak in a voice copied from a 30-second recording, on your own computer. Only use your own voice, or one you have permission for. This is an optional download of a few gigabytes, and the voice model's licence allows non-commercial use only:

```bash
python setup.py --voice-cloning
```

Then record under **Your own voice** in Settings, and choose **My cloned voice**. A graphics card makes it much faster.

## What it does

<table>
<tr>
<td width="50%" valign="top">

**🎙️ Talk or type**<br>
Speech is recognised on your computer. Dictate into the message box, or have a spoken conversation.

You can write or speak Hinglish and Hindi. "Awaaz kam karo", "Spotify kholo" and "मौसम कैसा है" work, and ROSE answers the way you wrote. If you mix languages when you speak, choose **English, Hindi and Hinglish** under Settings, Voice. Typed Hinglish works better than spoken Hinglish for now: in a small test on real recordings, the default speech model got more than half the words wrong.

</td>
<td width="50%" valign="top">

**💻 Writes and runs code**<br>
Works in a folder you choose: reads, edits, runs the tests and fixes what fails.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🖥️ Uses your computer**<br>
Opens apps, manages files, changes volume and brightness, controls the browser, reads text on screen.

</td>
<td width="50%" valign="top">

**🔎 Researches**<br>
Searches the web, reads the pages and answers with sources.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🧠 Remembers**<br>
Facts about you, past conversations, and answers from your own documents.

</td>
<td width="50%" valign="top">

**📚 Follows skills**<br>
Eighteen step-by-step guides are included. Add your own, or let it draft one from finished work.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**⏰ Automates**<br>
Say "every day at 8 am tell me the tech news" and it sets up a schedule. Also topic watching, reminders and a morning briefing. Long jobs can wait until you're away from the computer.

</td>
<td width="50%" valign="top">

**🔌 Connects**<br>
Gmail, calendar, Notion, Slack, Telegram, WhatsApp, RSS, Obsidian, Home Assistant and MCP tool servers.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🛡️ Asks first**<br>
Deleting, sending, overwriting, running code and spending all wait for you.

</td>
<td width="50%" valign="top">

**🧾 Shows its work**<br>
Every request is listed with each step, how long it took and what failed.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**✍️ Writes**<br>
Letters, essays, emails and documents, in your tone.

</td>
<td width="50%" valign="top">

**🔧 Controls hardware**<br>
Finds ESP32, ESP8266, Arduino and Raspberry Pi boards, writes starter code, sends commands you approve, and learns from your notes.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**📄 Works on your files**<br>
Reads PDFs and Word documents, sorts and filters spreadsheets, writes down what is said in a recording or video, and converts pictures. It saves a new copy and leaves your original alone.

</td>
<td width="50%" valign="top">

**🌙 Waits for a quiet moment**<br>
Queue a heavy job on the Automations page. It starts after ten minutes without anyone at the computer, if it is plugged in and not busy.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🧮 Fits your machine**<br>
Picks the best local model for each kind of task from your memory and graphics card, and learns from your ratings.

</td>
<td width="50%" valign="top">

**🧹 Frees memory**<br>
When memory passes 90%, suggests what is safe to close. System programs and ROSE itself are protected.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🎧 Remembers meetings**<br>
Say "record this meeting" and approve it. A red bar shows on every screen until you stop. ROSE writes down what was said, sums it up and deletes the recording. It hears your computer's microphone, so tell everyone first.

</td>
<td width="50%" valign="top">

**🗂️ Sorts your files**<br>
"Sort my Downloads" groups files by what they are about: invoices, tickets, study notes. You see the whole plan, approve it once, and can undo it.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🎓 Helps you study**<br>
Makes question cards from your own notes, or from general knowledge if you have none. Say "quiz me" and it asks each one again just before you would forget it.

</td>
<td width="50%" valign="top">

**💰 Shows where money goes**<br>
Reads a bank export (CSV or Excel) and adds it up by kind and month. It can't pay anything, and asks before a cloud model sees the totals.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**📅 Spots things to do**<br>
Ask it to check a ticket, a recipe or your screen. It offers a calendar file or a grocery list, and adds nothing until you agree.

</td>
<td width="50%" valign="top">

**🌙 Knows when to be quiet**<br>
Set quiet hours in Settings. Headlines wait and come together, and less often if you ignore them.

</td>
</tr>
</table>

## How it works

<p align="center"><img src="docs/images/flow.svg" alt="A request goes from you to the plan, the security broker, the tool and the answer. Risky steps wait for you, and results go back to ROSE until the task is done." width="100%"></p>

1. **You ask.** Simple commands such as "open Spotify" run at once, without the model.
2. **ROSE plans.** It gets your preferences, the conversation so far, the everyday tools and any others that fit. If a skill suits the request, it is pointed out.
3. **The broker checks.** Every tool call gets a risk level. Low risk runs. High risk waits for you.
4. **The tool runs,** and the result goes back to ROSE. Steps 2 to 4 repeat until the task is finished, for up to 16 rounds.
5. **ROSE answers.** The request and its steps are saved, so you can see what happened.

It also watches itself. If the model repeats the same call, ROSE stops it. If a call arrives garbled, it is sent back and never guessed at. **Stop** ends the answer and skips any steps still waiting to run.

### See what it did

<p align="center"><img src="docs/images/activity.gif" alt="The Activity page: opening a request, reading one of its steps, then searching past conversations and reopening one" width="760"></p>

The **Activity** page lists your requests with their steps, and lets you show only the ones with problems. You can search past conversations and pick one up again. ROSE remembers the chat after a restart.

### Old chats are kept, not lost

After 90 days without use, a chat moves to the archive. ROSE writes a full copy, checks that it reads back correctly, and removes the original a week later at the earliest. If the copy fails, the chat stays where it is, the Activity page tells you, and ROSE tries again.

- Each archived chat shows where it stopped: the last request, the last answer, files changed and anything unfinished.
- Search covers archived chats in full, and **Restore** brings one back. ROSE can look them up too: ask "what did we decide about the tip calculator?"
- **Pin** a chat to keep it in place. Deleting a chat deletes its copy.

Copies are in `memory/archive` on your computer, readable only by your account, with recognised passwords and keys masked. They are not encrypted. If ROSE's folder is inside OneDrive or similar, they are uploaded with it.

### The parts

<p align="center"><img src="docs/images/architecture.svg" alt="Five layers: where you talk, the agent, the single gate, the tools, and what ROSE keeps on your disk" width="100%"></p>

### What it stores

<p align="center"><img src="docs/images/database.svg" alt="Tables in rose.db: conversations hold messages, runs hold steps, sources hold chunks, and audit holds every security decision" width="100%"></p>

Everything that grows lives in one SQLite file, `memory/rose.db`. Files from earlier versions are imported the first time you start, and kept with `.imported` at the end of their name. Delete those once you are happy with the result. [ARCHITECTURE.md](docs/ARCHITECTURE.md) has the details.

## Skills and learning

A skill is a plain `SKILL.md` file: a name, when to use it, and the steps. ROSE sees the list, loads the one that matches your request, and gets the tools that skill needs.

| For code | For everything else |
|---|---|
| `build-app` `build-3d-scene` `debug-code` `write-tests` `review-code` `explain-code` `refactor-code` | `deep-research` `write-document` `summarize-document` `meeting-notes` `study-coach` `plan-my-day` `organize-files` `automate-routine` `vault-and-memory` `system-tune` `hardware-tinker` |

Add your own on the Skills page or in `skills/learned/<name>/SKILL.md`. Skills written for other assistants in the same format work too, if they don't rely on that assistant's own tools.

ROSE learns in four ways:

- **Your preferences.** Say "from now on, keep it short" and it saves a rule it follows in every later chat.
- **New skills.** After a task with several steps, it can draft a reusable skill. You approve it first.
- **What works.** When a tool keeps failing, ROSE is told to try another way.
- **Your hardware.** It keeps your board notes and your ratings of local models.

You can read and delete everything it has learned. This guides the model through its instructions; it does not retrain the model. To train one on your own good conversations, you need a graphics card and a few hundred examples: see `training/finetune.py`. That script has not been tried yet.

## Use several computers as one

[exo](https://github.com/exo-explore/exo) joins the computers on your network to run a model that is too large for one. Start it on each of them. ROSE finds it, and **Several computers as one** in Settings lets you pick a model.

## You stay in control

<p align="center"><img src="docs/images/approvals.png" alt="An approval request showing the exact code change, with Approve and Reject buttons" width="760"></p>

| Tier | Examples | What happens |
|---|---|---|
| 0 | Search, read, list | Runs |
| 1 | Open an app, create a file, turn on a light | Runs and is logged |
| 2 | Delete, overwrite, send, run code, unlock a door | Waits for you |
| 3 | Checkout | Waits for you, every time |

The model can't approve its own actions. Requests expire after 15 minutes.

**Privacy.** In local mode your voice, chats and files stay on your computer, unless you connect a hosted model. Deleting a conversation also deletes its requests and steps. The approval log is kept. Web search, weather, connected accounts and the optional Edge voice do contact their services. Gemini mode sends your voice and requests to Google.

## Use it from your phone

<img src="docs/images/phone.png" alt="ROSE on a phone in dark mode" width="240" align="right">

In Settings, choose **Connect a phone**. You get two codes: one opens ROSE in the phone's browser, the other is for the Android app. Each works once. Until you connect a phone, ROSE only listens on your own computer.

**In the browser.** Works on any phone on the same Wi-Fi. The first visit shows a certificate warning because your own computer made the certificate.

**The Android app.** Chat, dictate, and approve steps from a notification, without any cloud service in between. It connects only to the computer you paired it with. Build it with the [steps here](mobile/android/README.md).

**Away from home.** Install [Tailscale](https://tailscale.com/download) on both devices, sign in, then choose **Turn on** under **Away from home**. Only your own signed-in devices can reach it. It is never published to the internet.

<br clear="right">

## How we built it

<p align="center"><img src="docs/images/journey.svg" alt="How ROSE was built: idea, first build, teamwork, rebuild, coding, memory" width="100%"></p>

ROSE is built by people and several AI coding agents in one repository.

1. **Idea.** We wrote the vision, the safety tiers and the roadmap before any code.
2. **First build.** Voice, tools, a desktop window and the first dashboard.
3. **Teamwork.** Several agents were changing the same files, so we added [AGENTS.md](AGENTS.md) for the rules and [LOGS.md](LOGS.md) for claims and handoffs.
4. **Rebuild.** Some features turned out to be placeholders. We replaced them with working ones, sent every tool through one gate, and added real tests.
5. **Coding.** ROSE learned to write, edit and run code, take dictation, and install itself.
6. **Memory.** Scattered log files became one database, the agent loop learned to stop and recover, and the skills library grew.

Each change follows the same steps: read the logs, claim the files, build, run the tests, try it in the running app, then write down what was done and what wasn't tested. [PROGRESS.md](PROGRESS.md) has every session.

## For developers

```bash
pip install -r requirements-dev.txt
```
```bash
python run_tests.py
```

Before you edit, get the latest work so you don't overwrite anyone's:

```bash
git pull --rebase origin main
```

The tests use temporary files and mocked services. They do not cover microphones, speakers, a live model or real accounts. To measure a real model, run `python -m evals.run`. It asks about 60 requests with stand-in tools, so nothing on your computer changes.

```text
main.py          starts everything (--headless, --skill)
ui.py            desktop window, only loaded when it is used
core/            agent loop, tool dispatcher, skills, learning, speech, logs
actions/         the tools, and security_broker.py which gates them
connectors/      Slack, Telegram, WhatsApp, Obsidian, RSS and more
rose_platform/   Windows, Linux and macOS differences
dashboard/       web server and pages
memory/          database, conversations, facts about you, settings
skills/          SKILL.md library and Python skills
mobile/android/  the phone app
```

Every tool call goes through `ToolDispatcher` and then the security broker. To add a tool, declare it in `core/tool_declarations.py`, map it in `core/tool_dispatcher.py` and give it a tier in `actions/security_broker.py`. It must work without the desktop window. See [ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it fits together, [STANDARDS.md](STANDARDS.md) for the rules and [FEATURES.md](FEATURES.md) for the roadmap.

AI agents and people work on this repository together. Read [AGENTS.md](AGENTS.md) first, and claim files in [LOGS.md](LOGS.md) before editing them.

## Not built yet

An iPhone app (use the browser there), PaddleOCR and Google Drive. Image generation needs your own Stable Diffusion server. Converting or trimming audio and video needs [ffmpeg](https://ffmpeg.org/download.html).

## License

[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use. Built on Mark-L by FatihMakes and ideas from OpenJarvis. Fonts are under the SIL Open Font License; Three.js is under the MIT License.
