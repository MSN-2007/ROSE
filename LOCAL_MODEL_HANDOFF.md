# Handoff: model work on a computer with a graphics card

For the coding session running on the user's own computer. It takes the language model: testing, tuning and training. Another session keeps the rest of the project. Read `AGENTS.md` first.

## Where things stand

ROSE was run with a real model for the first time: Qwen3.5 4B (Q4_K_M), Ollama 0.40.25, 4 CPU cores, no graphics card.

| What | Result |
|---|---|
| Picks the right tool, with the right arguments | 18 of the 19 requests that finished, over two versions of the test |
| Reading the prompt before each simple reply | about 77 s before, about 3 s now |
| Feelings and conversation | **not measured** |
| Three.js pages written by the model | **not measured** (the page template and the error check work in Chromium) |
| Qwen3.5 9B and 2B, Qwen2.5 7B, Gemma 4 E4B | **not measured** |
| `training/finetune.py` | **never run** |

The one miss was "delete old_notes.txt", which opened the meeting-notes skill. That is fixed but not run again with a model. "Why is my laptop so slow" and "every morning at 8 ..." open a fitting skill first, and the test now counts that as right.

## Set up (Windows, NVIDIA)

```powershell
git clone https://github.com/MSN-2007/ROSE
cd ROSE
python setup.py
```

Already cloned? Use `git pull origin main`. Setup makes `.venv`. Activate it with `.venv\Scripts\activate`. On a Mac it is `source .venv/bin/activate`.

```powershell
nvidia-smi
ollama --version
ollama pull qwen3.5:4b
ollama pull qwen3.5:9b
```

Check `ollama ps` while a model answers: it should say 100% GPU. If not, the model is too large for the card.

## Do this, in order

1. **Measure.** Your settings and memory are left alone, and tools are stand-ins.

   ```powershell
   python -m evals.run --model qwen3.5:4b
   python -m evals.run --model qwen3.5:9b
   python -m evals.run --model qwen2.5:7b
   ```

   `--only tools`, `--only talk` or `--only code` runs one part. Pages and pictures land in `evals/pages/`. Look at them: the check only proves that a page draws something without errors. Read the replies in the talk part too, because the word lists there are a rough guide.
2. **Fix what fails.** Feelings: `core/prompt.txt`. Tools: descriptions in `core/tool_declarations.py` and `_HINTS` in `core/prompting.py`. Three.js: `skills/library/build-3d-scene/SKILL.md`. Change one thing, then measure again. Don't tune to the exact sentences; add new ones.
3. **Pick the defaults.** `pick_model()` in `setup.py` chooses the 9B from 15 GB of memory and the 4B from 7 GB. Only the 4B was tried. It looks at memory, not at the graphics card.
4. **Check the batch size.** `num_batch` is 128 in `_options()`, `core/llm_client.py`, chosen without a graphics card. Compare with 512 on the card.
5. **Use ROSE for real** with `python main.py`: a conversation, a reminder, a 3D page, a coding task with an approval.

## Training

Don't start here. A better model and prompt give more than training on little data, and training on too few examples makes a model worse.

1. `python -m training.export` turns finished requests into `training/data/rose.jsonl`. It leaves out failures and requests the user corrected. **It contains private chats. Never commit or upload it.** Git ignores the folder.
2. It needs 200 good examples or more. Read them first and delete bad ones. With too few, write varied examples in the same format, especially for feelings and Hinglish.
3. Install PyTorch for your card from https://pytorch.org/get-started/locally/, then:

   ```powershell
   pip install -r training/requirements.txt
   python -m training.finetune --base Qwen/Qwen3.5-0.8B --steps 8 --name rose-test
   ```

   This is a small trial to find mistakes in the script, which has never been run. Then use `--base Qwen/Qwen3.5-4B`. The memory needs in the file (12 GB for the 4B, 24 GB for the 9B) are estimates. With less, add 4-bit loading or use Unsloth: https://unsloth.ai/docs/models/qwen3.5/fine-tune
4. Keep it only if `python -m evals.run --model rose` beats the original.

## Things that are easy to break

- **The start of the prompt must not change between requests.** The model server reuses what it has read. Put anything that varies in `turn_context()`, never in `build_system_prompt()`. A new tool makes it read everything again, so `select_tools()` adds one only when needed.
- **Every request must send the same `_options()`**, or Ollama loads the model again.
- Thinking is off by default, because it adds a minute without a graphics card. Settings has a switch. Try it on the card.
- No tool may skip the broker.

## Who edits what

| This session (graphics card) | The other session |
|---|---|
| `evals/`, `training/`, `core/prompt.txt`, `core/prompting.py`, `core/llm_client.py`, `skills/library/build-3d-scene/`, `pick_model()` in `setup.py` | everything else |

Pull before you start and before every push. Never force-push.

## Rules from the user

- Push straight to `main`. No pull requests and no other branches.
- Commits carry the user's name only: no co-author line, no session link, no mention of an AI tool.
- Windows and Mac only. Leave the Linux code alone.
- Voice is paused.
- Run `python run_tests.py` before each push. Log your work in `LOGS.md` and `PROGRESS.md`.
