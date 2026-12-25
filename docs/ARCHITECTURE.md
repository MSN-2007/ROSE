# How ROSE is put together

<p align="center"><img src="images/architecture.svg" alt="Five layers: where you talk, the agent, the single gate, the tools, and what ROSE keeps on your disk" width="100%"></p>

ROSE is one Python program. `main.py` starts it and connects the parts. The language model runs separately, in Ollama or on a server you choose.

## One request, start to finish

<p align="center"><img src="images/flow.svg" alt="The path of a request: you ask, ROSE plans, the broker checks, the tool runs, ROSE answers" width="100%"></p>

```mermaid
sequenceDiagram
    actor You
    participant ROSE as Agent loop
    participant Model
    participant Gate as Dispatcher and broker
    participant Tool
    participant DB as rose.db
    You->>ROSE: Fix the failing test
    ROSE->>DB: start a run
    ROSE->>Model: prompt, history, matching tools
    Model->>ROSE: read calc.py
    ROSE->>Gate: read_code (tier 0)
    Gate->>Tool: runs at once
    Tool-->>Model: file contents
    Tool->>DB: save the step
    Model->>ROSE: edit calc.py
    ROSE->>Gate: edit_code (tier 2)
    Gate-->>You: shows the exact change
    Note over ROSE,DB: the run is marked waiting
    You->>Gate: Approve
    Gate->>Tool: runs once
    Tool->>DB: save the step in the same run
    ROSE->>Model: here is the result, carry on
    Model-->>You: what changed and what was tested
    ROSE->>DB: finish the run
```

| Step | File | What happens |
|---|---|---|
| Input | `main.py`, `submit()` | Text, voice, dashboard and scheduled requests all arrive here |
| Quick commands | `core/fast_intents.py` | "Open Spotify" or "volume 40" skip the model |
| Prompt | `core/prompting.py` | A fixed part (rules, facts about you, skills) that the model reads once, and a short note per request with the time and a fitting skill |
| Tool choice | `core/prompting.py`, `select_tools()` | Offers 16 everyday tools and adds others only when they fit better. A changed tool list makes the model read the whole prompt again |
| Agent loop | `core/local_orchestrator.py` | Asks the model, runs its tool calls, returns the results, up to 16 rounds |
| Gate | `core/tool_dispatcher.py`, `actions/security_broker.py` | Every call gets a tier. Tiers 2 and 3 wait for you |
| Record | `actions/trace_logger.py` | Saves the request and each step |

In Gemini mode, Google's live model replaces the agent loop. Tools still go through the same gate.

### What the loop guards against

| Problem | What ROSE does |
|---|---|
| The model repeats one call | The third identical call in a row is refused. If it insists, it has to answer without tools |
| Tool arguments are not valid JSON | Nothing runs. The model is told to send them again |
| You press Stop | Remaining calls are skipped and the run is marked stopped |
| A skill needs a tool that wasn't offered | Loading the skill adds the tools it names |
| A long task fills the model's memory | Older tool results are shortened together, once, and your request always stays |
| ROSE closes while a step waits | The step is dropped, never run later. The run is marked stopped |

## The gate

Models never call a tool directly. `ToolDispatcher.run()` is the only way in, and it always asks the security broker.

| Tier | Examples | What happens |
|---|---|---|
| 0 | Search, read, list | Runs |
| 1 | Open an app, create a file | Runs |
| 2 | Overwrite, delete, send, run a command | Waits for you, with a preview |
| 3 | Checkout | Waits for you, every time |

Every decision goes in the audit log. Approvals expire after 15 minutes. A tool without a tier counts as tier 2.

## The database

<p align="center"><img src="images/database.svg" alt="Tables in rose.db and how they relate" width="100%"></p>

`memory/db.py` owns `memory/rose.db`, a SQLite file.

```mermaid
erDiagram
    conversations ||--o{ messages : holds
    conversations ||--o{ runs : "asked in"
    runs ||--o{ steps : takes
    sources ||--o{ chunks : "split into"
    chunks ||--|| chunks_fts : "indexed by"
    audit {
        text action_id
        json entry
    }
    runs {
        text request
        text status
        text skill
        real seconds
    }
    steps {
        text tool_name
        json parameters
        text result
        text status
    }
```

**Why it changed.** The step log and the approval log were JSON files that were read and rewritten in full for every tool call. The document index was one large JSON file held in memory. Conversations were lost when ROSE closed.

- **Safe writes.** Each change is a transaction: it is saved completely or not at all.
- **Fast document search.** SQLite's full-text index ranks results and matches word endings, so "rose" finds "roses". With an `embed_model` set, ROSE also searches by meaning.
- **Indexing again is quick.** Only files that changed are read. Deleted files drop out.
- **Damage is contained.** A database that can't be read is moved aside and a new one is started.
- **Deleting means deleting.** Removing a conversation also removes its requests and steps, and the space is overwritten. The audit log is kept separately.
- **It doesn't grow for ever.** The newest 3,000 requests, 15,000 steps and 5,000 audit entries are kept. Old conversations go to the archive.
- **Schema changes** are numbered steps in `_MIGRATIONS`. Add a step at the end; never edit an old one.

These stay as separate files:

| File | Why |
|---|---|
| `config/api_keys.json` | Settings and keys. Never leaves your computer through Git |
| `memory/long_term.json` | Facts about you, small enough to read yourself |
| `memory/lessons.json` | Rules it has learned |
| `memory/scheduled_tasks.json` | Your automations |
| `memory/model_telemetry.db` | Token counts and speed, without any text |
| `logs/rose.log` | Errors and events, 3 MB at most, with keys masked. Descriptions and output of steps you approved can appear here. Chat messages are not copied to it |

## The chat archive

`memory/archive.py` removes old chats from the database, and nothing else may.

```mermaid
flowchart LR
    A[Untouched for 83 days] --> B[Write a full copy]
    B --> C{Reads back the same?}
    C -- no --> D[Keep the chat, report it, try again in an hour]
    C -- yes --> E[Wait at least 7 days]
    E --> F{Copy still intact?}
    F -- no --> B
    F -- yes --> G[Remove the chat, keep the copy]
    G --> H[Search, look back or restore]
```

| Risk | What ROSE does |
|---|---|
| A summary loses detail | The full chat is kept. The note only points to it, and leads with the latest request |
| A job fails, or the computer is off | Work is due by the last run, not by the clock. A failure removes nothing and is shown |
| Storage and cost | Copies are compressed. Notes are built from the record, without a model |
| Privacy | Copies are readable only by your account, with recognised credentials masked. Deleting a chat deletes its copy |
| Bulky tool logs | Results are cut to 500 characters before they are stored |
| Nobody can find it again | The usual chat search reads the full copies, and the `recall_chats` tool lets ROSE do it |
| A stale summary is trusted | `recall_chats` tells the model to check the current files first |
| "Important" is a guess | Nothing is guessed. Every old chat is archived, and you pin what should stay |
| Files break or formats change | Each file has a format number and a checksum, checked daily |
| Too many moving parts | One file, no extra service. Tests cover failure, damage, a year offline and restoring |

Masking finds common patterns and can miss a secret. The files are not encrypted, and there is one copy, so include `memory/` in your own backups.

## Voice, phones and other computers

**Text from outside** (`core/outside_text.py`). An email or a web page can hide instructions, and a model may follow them. ROSE marks such text for the model, and the dispatcher doesn't rely on the model noticing. After ROSE has read outside text, two kinds of action that normally run at once wait for approval: opening an address the user didn't mention, unless that exact address was in what ROSE read, and saving a memory, lesson, schedule or watched topic in words the user didn't use. A new chat starts clean. This lowers the risk but doesn't remove it: a web search still sends its query to the search engine, and lights and other safe devices still respond at once.

**Opening apps** (`core/app_resolver.py`). App names are limited to letters, digits and a few signs, and start without a shell, so a name can't carry a command or a path.

**Hindi and Hinglish** (`core/hinglish.py`). A word list maps every spelling, in either script, to one usual spelling, to Devanagari for the voice, and to the English words that tool matching already knows. Instant commands, tool choice, skills, spoken approvals and the reply language all use it. Approving an action still needs a clear phrase such as "approve karo"; "haan" alone does nothing.

**The wake phrase** (`core/wake_word.py`). Every 80 ms of microphone sound becomes a list of 96 numbers, using two small speech models that download once. A small network looks at the last two seconds of them. If it hears the phrase, the sentence goes to speech recognition. If not, the sound is dropped. For "Hey Rose", the transcript has to look like the phrase too. Teaching a phrase trains the same kind of network on your recordings against bundled ordinary speech, and keeps only the network.

**The phone** (`dashboard/server.py`, `mobile/android/`).

```mermaid
sequenceDiagram
    participant PC as ROSE on your computer
    participant Phone
    PC-->>Phone: code with address, one-time key and the computer's key fingerprint
    Phone->>PC: connect, and check the fingerprint
    Phone->>PC: one-time key
    PC-->>Phone: token for this phone
    Note over PC: keeps only a hash of the token
    PC-->>Phone: chat and approvals while connected
```

- A paired phone reconnects after ROSE restarts. **Disconnect all** removes every phone and stops listening on the network.
- The app has no cloud service behind it. It holds its own connection, which is why Android shows a small permanent notification.

**Away from home** (`core/tailscale.py`). `tailscale serve` passes requests to ROSE on this computer. Requests that arrive this way are never treated as local, so they still need a paired phone. ROSE never uses Tailscale Funnel, which would make it public.

**Several computers** (`core/cluster.py`). ROSE asks exo which computers and models it has, loads the one you pick, then uses it like any OpenAI-style server.

## Skills and learning

```mermaid
flowchart LR
    A[Request] --> B{Does a skill fit?}
    B -- yes --> C[Load its steps and tools]
    B -- no --> D[Plan from scratch]
    C --> E[Do the work]
    D --> E
    E --> F{Three or more steps, all worked?}
    F -- yes --> G[Draft a skill]
    G --> H{You approve?}
    H -- yes --> I[(skills/learned)]
    I --> B
```

- `core/local_models.py` downloads a language model through Ollama. `core/app_control.py` restarts and updates ROSE, makes the shortcut and keeps a second copy from starting.
- `core/move_in.py` brings personal data over from another ROSE folder. It runs at the start, before the database opens. New places for personal data outside `memory/` have to be added to its `_PLACES`.
- `packaging/` builds the Windows installer: ROSE's files and a Python of its own, for one user. An installed copy has `installed.json` instead of git, and updates from one published release to the next by downloading the files that changed.
- `core/extras.py` lists the large parts (`requirements/*.txt`) that are not in the core install. Import such a package only where it is used; a missing one is then reported by name.
- `core/code_check.py` reads code a model wrote before ROSE runs it, and refuses hidden code, saved keys and disk wiping. It catches obvious cases only, so approval stays.
- `core/meeting.py` writes microphone sound straight to disk, then transcribes it. While it records, the voice engines get no sound.
- `core/notices.py` decides when ROSE may speak up unasked.
- `core/agent_skills.py` reads `SKILL.md` files. Only names and descriptions go in the prompt. The full text loads when it is needed.
- `core/learning.py` turns corrections into rules. It reads only your own words, never web pages or files, so those can't plant instructions.
- Tools that failed in most of their recent calls are named in the prompt until they work again.

## Where to change things

| To | Do this |
|---|---|
| Add a tool | Declare it in `core/tool_declarations.py`, map it in `core/tool_dispatcher.py`, give it a tier in `actions/security_broker.py`, and test that it waits when it should |
| Add a skill | Create `skills/library/<name>/SKILL.md`. Write tool names in backticks so they are offered with it |
| Store something new | Add a migration in `memory/db.py`, and use `get_db().write()` |
| Log something | `logging.getLogger(__name__)`. It reaches `logs/rose.log` by itself |
| Add a page | Add a view in `dashboard/static/app.js` and its API in `dashboard/server.py` |

## What the tests don't cover

`python run_tests.py` uses temporary files and stand-ins for every outside service. `python -m evals.run` measures a real language model. The tests do not cover microphones, speakers, accounts, Tailscale, exo or phones. They run on Windows after every push.
