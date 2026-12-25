"""
core/local_orchestrator.py — ROSE's local engine: Whisper → Ollama → TTS.

A turn is: instant command if one matches, otherwise the language model with
tools, for up to MAX_TOOL_ROUNDS rounds. Every tool goes through ToolDispatcher
and therefore the security broker. Each turn is recorded as a run with its steps
(actions/trace_logger.py); a turn that waits for approval continues the same run.
Each part is optional: without a microphone,
speech model or language model ROSE keeps running and says what is missing.
"""
from __future__ import annotations

import asyncio
import json
import logging
import queue
import re
import threading
import time
from typing import Any, Awaitable, Callable

import numpy as np

from actions.coder import TOOLS as CODE_TOOLS
from core import extras
from core.meeting import get_recorder
from actions.trace_logger import current_run, get_trace_logger
from core import learning
from core.fast_intents import match_fast_intent
from core.hinglish import is_hindi
from core.llm_client import call_llm_stream, context_tokens, ensure_ollama_running, get_llm_settings, warmup_model
from core.agent_skills import load_skill, skill_tools, slugify
from core.prompting import build_system_prompt, select_tools, tools_named, turn_context
from core.tool_dispatcher import ToolDispatcher
from core.wake_word import WakeGate, open_listener

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
CHUNK_FRAMES = 1_024
MAX_TOOL_ROUNDS = 16
MAX_HISTORY = 24
MAX_SAME_CALL = 2      # the same call with the same arguments, back to back
TOOL_RESULT_CHARS = 6_000

EventFn = Callable[[dict[str, Any]], Awaitable[None]]


class UtteranceDetector:
    """Energy-based end-of-speech detection over 16 kHz mono float32 audio."""

    SILENCE_SEC, MIN_SPEECH_SEC, MAX_SEC, THRESHOLD = 0.8, 0.3, 30.0, 0.004

    def __init__(self, on_utterance: Callable[[np.ndarray], None]) -> None:
        self._emit = on_utterance
        self.reset()

    def reset(self) -> None:
        self._buf: list[np.ndarray] = []
        self._speech = self._silence = 0

    def feed(self, chunk: np.ndarray) -> None:
        if float(np.sqrt(np.mean(chunk ** 2) + 1e-12)) > self.THRESHOLD:
            self._speech += len(chunk)
            self._silence = 0
        elif self._speech:
            self._silence += len(chunk)
        else:
            return
        self._buf.append(chunk)
        total = self._speech + self._silence
        if self._silence >= self.SILENCE_SEC * SAMPLE_RATE or total >= self.MAX_SEC * SAMPLE_RATE:
            audio, enough = np.concatenate(self._buf), self._speech >= self.MIN_SPEECH_SEC * SAMPLE_RATE
            self.reset()
            if enough:
                self._emit(audio)


class Speaker:
    """Speaks queued sentences one after another on a single thread."""

    def __init__(self, config: dict[str, Any], on_speaking: Callable[[bool], None]) -> None:
        self._config = config
        self._on_speaking = on_speaking
        self._queue: queue.Queue[tuple[str, bool]] = queue.Queue()
        self._player: Any = None
        self.hindi = False     # the user is speaking Hindi or Hinglish, so one voice reads the whole reply
        self.enabled = str(config.get("tts_engine", "kokoro")).lower() != "off"
        self.speaking = False
        if self.enabled:
            threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str) -> None:
        clean = re.sub(r"```.*?```|https?://\S+|\[\d+\]|[*_#`>|]", " ", text, flags=re.S).strip()
        if self.enabled and re.search(r"\w", clean):
            self._queue.put((clean, self.hindi or is_hindi(clean)))

    def stop(self) -> None:
        with self._queue.mutex:
            self._queue.queue.clear()
        if self._player:
            try:
                self._player.stop()
            except Exception:
                pass

    def _load(self) -> Any:
        from core.tts import EdgeTTSEngine, TTSPlayer, create_tts_player
        cfg = {"tts_engine": "kokoro", **self._config}
        # Edge TTS sends text to Microsoft, so it is only used when chosen.
        if str(cfg["tts_engine"]).lower() == "kokoro":
            if not extras.have("speech"):
                import sys
                if sys.platform != "win32":
                    raise RuntimeError(extras.missing("speech"))
                class _Offline(EdgeTTSEngine):   # Windows has a built-in offline voice
                    def speak(self, text: str, hindi: bool = False) -> None:
                        import pythoncom
                        import win32com.client
                        pythoncom.CoInitialize()   # this is not the main thread
                        win32com.client.Dispatch("SAPI.SpVoice").Speak(text)
                return TTSPlayer(_Offline())
        return create_tts_player(cfg)

    def _run(self) -> None:
        while True:
            text, hindi = self._queue.get()
            if self._player is None:
                try:
                    import sounddevice
                    sounddevice.query_devices(kind="output")   # fail early when there is no speaker
                    self._player = self._load()
                except Exception as e:
                    print(f"[Voice] Speech output is off: {e}")
                    self.enabled = False
                    self.stop()
                    return
            self.speaking = True
            self._on_speaking(True)
            self._player.speak(text, hindi=hindi)
            if self._queue.empty():
                self.speaking = False
                self._on_speaking(False)


def _make_room(messages: list[dict[str, Any]], characters: int, full: int = 3) -> None:
    """Cut old tool results, once the conversation outgrows the model's memory.

    All but the newest are cut together and for good. Cutting a little on every step would make
    the model server read the whole conversation again each time.
    """
    if sum(len(m["content"] or "") for m in messages) <= characters:
        return
    for m in [m for m in messages if m["role"] == "tool"][:-full]:
        if len(m["content"]) > 400:
            m["content"] = m["content"][:300] + " … [shortened; call the tool again if you need it]"


class LocalOrchestrator:
    def __init__(self, config: dict[str, Any], dispatcher: ToolDispatcher, ui: Any = None,
                 on_event: EventFn | None = None, on_turn: Callable[[str, str], None] | None = None) -> None:
        self._config = config
        self._dispatcher = dispatcher
        self._ui = ui
        self._on_event = on_event
        self._on_turn = on_turn
        self._name = str(config.get("assistant_name") or "ROSE")
        self._history: list[dict[str, Any]] = []
        self._turn_lock = asyncio.Lock()
        self._cancel = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._audio: asyncio.Queue[tuple[np.ndarray, bool]] = asyncio.Queue()
        self._mic = UtteranceDetector(self._mic_utterance)
        self._phone = UtteranceDetector(self._utterance)
        self._wake = WakeGate(config)
        self._listener: Any = None     # hears the wake phrase itself, once run() has loaded it
        self._woken = False
        self._speaker = Speaker(config, self._speaking_changed)
        self._waiting: dict[str, tuple[str, bool]] = {}   # action id -> (run id, carry on afterwards?)
        self._resume = ""   # run that the next system turn continues
        self._last_reply = ""
        self._offered: list[str] = []   # tools shown to the model in this conversation
        self.last_user_activity = time.monotonic()
        self.phone_active = False

    # ── State ────────────────────────────────────────────────────────────────

    def _state(self, state: str) -> None:
        if self._ui:
            self._ui.set_state(state)

    def _speaking_changed(self, speaking: bool) -> None:
        self._state("SPEAKING" if speaking else "LISTENING")
        if not speaking:
            self._wake.keep_open()

    @property
    def is_busy(self) -> bool:
        return self._turn_lock.locked() or self._speaker.speaking

    def interrupt(self) -> None:
        self._cancel.set()
        self._speaker.stop()

    async def _event(self, event: dict[str, Any]) -> None:
        if self._on_event:
            await self._on_event(event)

    # ── Turns ────────────────────────────────────────────────────────────────

    async def handle_text(self, text: str, *, source: str = "user", speak: bool = True) -> str:
        """Run one turn. `source` is user, schedule or system; only user turns are learned from."""
        text = text.strip()
        if not text:
            return ""
        self._loop = asyncio.get_running_loop()
        async with self._turn_lock:
            self._cancel.clear()
            if source == "user":
                self.last_user_activity = time.monotonic()
                if self._ui:
                    self._ui.write_log(f"You: {text}")
            self._state("THINKING")
            await self._event({"type": "thinking", "on": True})
            previous, steps = self._last_reply, []
            run_id = await asyncio.to_thread(self._begin_run, text, source)
            current_run.set(run_id)   # copied into the worker thread, so its steps belong to this run
            started, failed = time.monotonic(), False
            try:
                reply = await asyncio.to_thread(self._turn, text, source, speak, steps)
            except Exception as e:
                logger.exception("The turn failed")
                reply, failed = f"Something went wrong: {e}", True
                if speak:
                    self._speaker.say("Something went wrong.")
            await asyncio.to_thread(self._end_run, run_id, reply, failed, time.monotonic() - started, steps)
            self._last_reply = reply
            if self._ui and reply:
                self._ui.write_log(f"{self._name}: {reply}")
            await self._event({"type": "thinking", "on": False})
            if reply:
                await self._event({"type": "log", "speaker": "rose", "text": reply, "source": source})
            if not self._speaker.speaking:
                self._state("LISTENING")
        if self._on_turn and source == "user":
            self._on_turn(text, reply)
        if source == "user":
            threading.Thread(target=self._learn, args=(text, previous, steps), daemon=True).start()
        return reply

    def _begin_run(self, text: str, source: str) -> str:
        run_id = self._resume if source == "system" else ""
        self._resume = ""
        return run_id or get_trace_logger().start_run(text, source)

    def _end_run(self, run_id: str, reply: str, failed: bool, seconds: float, steps: list[dict[str, Any]]) -> None:
        if failed:
            status = "failed"
        elif self._cancel.is_set():
            status = "stopped"
        else:
            status = "waiting" if any(run == run_id for run, _ in self._waiting.values()) else "done"
        skill = next((s["skill"] for s in steps if s.get("skill")), "")
        get_trace_logger().finish_run(run_id, status, reply, seconds, skill)

    def _emit(self, event: dict[str, Any]) -> None:
        if self._loop and self._on_event:
            asyncio.run_coroutine_threadsafe(self._on_event(event), self._loop)

    def _learn(self, text: str, previous: str, steps: list[dict[str, Any]]) -> None:
        if not any(s["name"] in ("learn_lesson", "save_memory") for s in steps):
            lesson = learning.learn_from_message(text, previous)
            if lesson:
                self._emit({"type": "learned", "text": lesson["text"]})
        learning.propose_skill(text, steps)

    def _turn(self, text: str, source: str, speak: bool, steps: list[dict[str, Any]]) -> str:
        """Blocking part of a turn; runs in a worker thread."""
        self._speaker.hindi = is_hindi(text) if source == "user" else self._speaker.hindi
        # Monitor alerts carry text from the web. Requests and schedules are the user's own words.
        (self._dispatcher.outside.add if source == "system" else self._dispatcher.outside.heard)(text)
        if source == "user" and (intent := match_fast_intent(text)):
            return self._instant(text, intent, speak, steps)

        recent = [m.get("said") or m["content"] for m in self._history if m["role"] == "user"][-2:]
        tools: list | None = select_tools(text, recent, keep=self._offered)
        self._offered = [t["function"]["name"] for t in tools]
        # The context stays in the history as sent, so the model server can reuse everything it has read.
        context = turn_context(text if source != "system" else "")
        new: list[dict[str, Any]] = [{"role": "user", "content": context + text, "said": text}]
        system = {"role": "system", "content": build_system_prompt()}
        room = 3 * context_tokens() - len(system["content"]) - len(json.dumps(tools))   # about 3 characters a token, to be safe
        for round_no in range(MAX_TOOL_ROUNDS + 1):
            if round_no == MAX_TOOL_ROUNDS or self._stuck(steps):
                tools = None   # force a final answer
            _make_room([*self._history, *new], room)
            content, calls, tools = self._ask([system, *self._history, *new], tools, speak)
            if self._cancel.is_set():
                self._remember(*new, {"role": "assistant", "content": (content or "") + " [interrupted]"})
                return content or "Stopped."
            if not calls or tools is None:
                self._remember(*new, {"role": "assistant", "content": content})
                return content or "Done."
            new.append({"role": "assistant", "content": content, "tool_calls": calls})
            for call in calls:
                new.append(self._answer_call(call, steps))
            tools = self._with_skill_tools(tools, steps)
        return "I stopped after several steps without finishing."

    def _instant(self, text: str, intent: tuple, speak: bool, steps: list[dict[str, Any]]) -> str:
        """A command simple enough to skip the model, such as opening an app."""
        tool, args, reply = intent
        if tool:
            result = self._run_tool(tool, args, steps)
            if not reply or self._dispatcher.last_status != "ok":
                reply = result
        self._remember({"role": "user", "content": text}, {"role": "assistant", "content": reply})
        if speak:
            self._speaker.say(reply)
        return reply

    def _ask(self, messages: list, tools: list | None, speak: bool) -> tuple[str, list, list | None]:
        """One model call. A model without tool support is asked again without tools."""
        try:
            return *self._stream(messages, tools, speak), tools
        except RuntimeError as e:
            if not tools or "does not support tools" not in str(e):
                raise
            return *self._stream(messages, None, speak), None

    def _answer_call(self, call: dict[str, Any], steps: list[dict[str, Any]]) -> dict[str, Any]:
        """Run one requested tool call and wrap the result for the model. Every call gets an answer."""
        fn = call.get("function", {})
        name, args = str(fn.get("name", "")), fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = None
        if self._cancel.is_set():
            result = "Not run: the user pressed stop."
        elif not isinstance(args, dict):
            steps.append({"name": name, "args": [], "ok": False, "key": f"{name}:unreadable"})
            result = f"{name} was not run: its arguments were not valid JSON. Send the call again with valid JSON."
        elif self._repeated(name, args, steps):
            steps.append({"name": name, "args": sorted(args), "ok": False, "key": self._key(name, args), "refused": True})
            result = ("Not run again: you just made this exact call. Use the result you already have, "
                      "try something different, or tell the user what is blocking you.")
        else:
            result = self._run_tool(name, args, steps)
        message = {"role": "tool", "tool_name": name, "content": result[:TOOL_RESULT_CHARS]}
        if call.get("id"):
            message["tool_call_id"] = call["id"]
        return message

    @staticmethod
    def _key(name: str, args: dict[str, Any]) -> str:
        return f"{name}:{json.dumps(args, sort_keys=True, default=str)}"

    def _repeated(self, name: str, args: dict[str, Any], steps: list[dict[str, Any]]) -> bool:
        last = [s["key"] for s in steps[-MAX_SAME_CALL:]]
        return len(last) == MAX_SAME_CALL and set(last) == {self._key(name, args)}

    @staticmethod
    def _stuck(steps: list[dict[str, Any]]) -> bool:
        """The model kept repeating a call after being told not to."""
        return len(steps) >= 2 and all(s.get("refused") for s in steps[-2:])

    @staticmethod
    def _with_skill_tools(tools: list, steps: list[dict[str, Any]]) -> list:
        """A loaded skill names the tools it needs. Offer them even if the request did not hint at them."""
        wanted = set().union(*(skill_tools(s["skill"]) for s in steps if s.get("skill")))
        have = {t["function"]["name"] for t in tools}
        return tools + tools_named(wanted - have) if wanted - have else tools

    def _stream(self, messages: list, tools: list | None, speak: bool) -> tuple[str, list]:
        content, calls, said = "", [], ""
        from core.llm_client import get_llm_provider
        messages = [{k: v for k, v in m.items() if k != "said"} for m in messages]
        if get_llm_provider() == "openai":   # that API wants arguments as a JSON string
            messages = [
                {**m, "tool_calls": [{"type": "function", "id": c.get("id", ""), "function": {
                    "name": c["function"]["name"], "arguments": json.dumps(c["function"].get("arguments") or {})
                    if not isinstance(c["function"].get("arguments"), str) else c["function"]["arguments"]}}
                    for c in m["tool_calls"]]} if m.get("tool_calls") else m for m in messages]
        for event in call_llm_stream(messages, tools):
            if self._cancel.is_set():
                break
            if event["type"] == "sentence":
                said += event["text"] + " "
                self._emit({"type": "delta", "text": event["text"]})
                if speak:
                    self._speaker.say(event["text"])
            elif event["type"] == "done":
                content, calls = event["content"], event["tool_calls"]
        return re.sub(r"<think>.*?</think>", "", content or said, flags=re.S).strip(), calls

    def _run_tool(self, name: str, args: dict[str, Any], steps: list[dict[str, Any]]) -> str:
        detail = self._dispatcher._describe(name, dict(args))[:160]
        self._emit({"type": "tool", "name": name, "detail": detail, "status": "running"})
        result = self._dispatcher.run(name, args)
        status = self._dispatcher.last_status
        if status == "pending":
            self._waiting[self._dispatcher.last_action_id] = (current_run.get() or "", name in CODE_TOOLS)
        step = {"name": name, "args": sorted(args), "ok": status == "ok", "key": self._key(name, args)}
        if name == "use_skill" and status == "ok" and load_skill(str(args.get("name", ""))):
            step["skill"] = slugify(str(args["name"]))
        steps.append(step)
        self._emit({"type": "tool", "name": name, "detail": detail, "status": status})
        if self._ui:
            self._ui.write_log(f"SYS: {name}: {status}")
        return result

    def _remember(self, *messages: dict[str, Any]) -> None:
        """Keep whole turns, so history never starts on a stray tool result. The latest turn always stays."""
        self._history += messages
        starts = [i for i, m in enumerate(self._history) if m["role"] == "user"]
        keep = next((i for i in starts if len(self._history) - i <= MAX_HISTORY), starts[-1] if starts else 0)
        del self._history[:keep]

    def settle(self, action_id: str, event: str = "executed") -> bool:
        """An approval was answered. True when the coding task it belongs to should carry on now."""
        if action_id not in self._waiting:
            return False
        run_id, carry_on = self._waiting.pop(action_id)
        if any(run == run_id for run, _ in self._waiting.values()):
            return False   # other steps of this request still wait
        if run_id:
            get_trace_logger().finish_run(run_id, {"executed": "done", "failed": "failed"}.get(event, "stopped"))
        self._resume = run_id if carry_on and event in ("executed", "failed") else ""
        return carry_on

    def restore(self, events: list[dict[str, Any]]) -> None:
        """Pick up a saved conversation: the text of recent messages, not old tool output."""
        self.reset()
        for e in events:
            text = str(e.get("text") or "")[:2000]
            if e.get("type") == "log" and text and e.get("source") != "briefing":
                self._history.append({"role": "user" if e.get("speaker") == "user" else "assistant", "content": text})
        self._remember()
        if self._history and self._history[0]["role"] != "user":
            self._history.clear()

    def note(self, text: str) -> None:
        """Tell the model about something that happened outside a turn, such as an approved action."""
        self._dispatcher.outside.add(text)
        self._remember({"role": "user", "content": f"[System note, not from the user] {text}"},
                       {"role": "assistant", "content": "Noted."})

    def reset(self) -> None:
        self._waiting.clear()
        self._resume = ""
        self._history.clear()
        self._dispatcher.outside.clear()
        self._offered = []
        self._last_reply = ""

    def announce(self, text: str) -> None:
        self._speaker.say(text)

    # ── Audio ────────────────────────────────────────────────────────────────

    def _utterance(self, audio: np.ndarray, woken: bool = False) -> None:
        if self._loop:
            self._loop.call_soon_threadsafe(self._audio.put_nowait, (audio, woken))

    def _mic_utterance(self, audio: np.ndarray) -> None:
        woken, self._woken = self._woken, False
        if self._listener is None or woken or self._wake.is_open:   # other speech is dropped, not transcribed
            self._utterance(audio, woken)

    def _mic_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        # During a recorded meeting, what people say is for the notes and not for ROSE.
        if self._speaker.speaking or self.phone_active or get_recorder().recording or (self._ui and self._ui.muted):
            self._mic.reset()
            self._woken = False
            if self._listener:
                self._listener.reset()
            return
        sound = indata[:, 0].copy()
        if self._listener and self._listener.feed(sound):
            self._woken = True
        self._mic.feed(sound)

    def feed_pcm16(self, data: bytes) -> None:
        """Audio from the phone: 16 kHz mono little-endian int16."""
        if not self._speaker.speaking:
            usable = data[:len(data) // 2 * 2]
            self._phone.feed(np.frombuffer(usable, dtype="<i2").astype(np.float32) / 32768.0)

    def _transcribe(self, audio: np.ndarray) -> str:
        from core.stt import transcribe
        return transcribe(audio, self._config)

    async def run(self) -> None:
        """Listen until cancelled. Text turns keep working whatever is missing here."""
        self._loop = asyncio.get_running_loop()
        self._state("LISTENING")
        url, model = await asyncio.to_thread(get_llm_settings)
        if await asyncio.to_thread(ensure_ollama_running):
            self._log(f"SYS: Local model ready ({model}).")
            # Load it and let it read the instructions now, so the first answer doesn't have to wait for that.
            threading.Thread(target=warmup_model, args=(build_system_prompt(), select_tools("")), daemon=True).start()
        else:
            self._log(f"SYS: No language model at {url}. Instant commands still work. The chat page helps you get one. Or install Ollama from "
                      f"https://ollama.com, then run: ollama pull {model}")
        stream = None
        try:
            if not extras.have("voice"):
                raise RuntimeError(extras.missing("voice"))
            self._listener = await asyncio.to_thread(open_listener, self._config)
            import sounddevice as sd
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                    blocksize=CHUNK_FRAMES, callback=self._mic_callback)
            stream.start()
            self._log("SYS: Microphone on.")
        except Exception as e:
            self._log(f"SYS: The microphone is off. {str(e).splitlines()[0].rstrip('.')}. Type here or use the dashboard.")
        try:
            while True:
                audio, woken = await self._audio.get()
                try:
                    heard = (await asyncio.to_thread(self._transcribe, audio)).strip()
                except Exception as e:
                    self._log(f"ERR: Speech recognition failed: {e}")
                    continue
                command = self._wake.filter(heard, woken) if heard or woken else None
                if command == "":
                    self._speaker.say("Yes?")
                elif command:
                    await self._event({"type": "log", "speaker": "user", "text": command, "source": "voice"})
                    await self.on_voice(command)
        finally:
            if stream:
                stream.close()

    async def on_voice(self, command: str) -> None:
        """Replaced by the app so spoken approvals are handled before the model sees them."""
        await self.handle_text(command)

    def _log(self, text: str) -> None:
        if self._ui:
            self._ui.write_log(text)
