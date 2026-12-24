"""
core/local_orchestrator.py — ROSE's local engine: Whisper → Ollama → TTS.

A turn is: instant command if one matches, otherwise the language model with
tools, for up to MAX_TOOL_ROUNDS rounds. Every tool goes through ToolDispatcher
and therefore the security broker. Each part is optional: without a microphone,
speech model or language model ROSE keeps running and says what is missing.
"""
from __future__ import annotations

import asyncio
import json
import queue
import re
import threading
import time
from typing import Any, Awaitable, Callable

import numpy as np

from actions.coder import TOOLS as CODE_TOOLS
from core import learning
from core.fast_intents import match_fast_intent
from core.llm_client import call_llm_stream, ensure_ollama_running, get_llm_settings
from core.prompting import build_system_prompt, select_tools
from core.tool_dispatcher import ToolDispatcher
from core.wake_word import WakeGate

SAMPLE_RATE = 16_000
CHUNK_FRAMES = 1_024
MAX_TOOL_ROUNDS = 16
MAX_HISTORY = 24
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
        self._queue: queue.Queue[str] = queue.Queue()
        self._player: Any = None
        self.enabled = str(config.get("tts_engine", "kokoro")).lower() != "off"
        self.speaking = False
        if self.enabled:
            threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str) -> None:
        clean = re.sub(r"```.*?```|https?://\S+|\[\d+\]|[*_#`>|]", " ", text, flags=re.S).strip()
        if self.enabled and re.search(r"\w", clean):
            self._queue.put(clean)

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
            try:
                import kokoro  # noqa: F401
            except Exception:
                import sys
                if sys.platform != "win32":
                    raise RuntimeError("Kokoro is not installed. Run: pip install kokoro, or pick Edge in Settings") from None
                class _Offline(EdgeTTSEngine):   # Windows has a built-in offline voice
                    def speak(self, text: str) -> None:
                        import win32com.client
                        win32com.client.Dispatch("SAPI.SpVoice").Speak(text)
                return TTSPlayer(_Offline())
        return create_tts_player(cfg)

    def _run(self) -> None:
        while True:
            text = self._queue.get()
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
            self._player.speak(text)
            if self._queue.empty():
                self.speaking = False
                self._on_speaking(False)


def _shorten(messages: list[dict[str, Any]], full: int = 5) -> list[dict[str, Any]]:
    """Cut all but the newest tool results, so a long coding task still fits the model's memory."""
    old = [i for i, m in enumerate(messages) if m["role"] == "tool"][:-full]
    return [{**m, "content": m["content"][:300] + " … [shortened; call the tool again if you need it]"}
            if i in old and len(m["content"]) > 400 else m for i, m in enumerate(messages)]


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
        self._audio: asyncio.Queue[np.ndarray] = asyncio.Queue()
        self._mic = UtteranceDetector(self._utterance)
        self._phone = UtteranceDetector(self._utterance)
        self._wake = WakeGate(config)
        self._speaker = Speaker(config, self._speaking_changed)
        self._waiting: set[str] = set()   # coding steps the user has yet to approve
        self._last_reply = ""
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
            try:
                reply = await asyncio.to_thread(self._turn, text, source, speak, steps)
            except Exception as e:
                reply = f"Something went wrong: {e}"
                if speak:
                    self._speaker.say("Something went wrong.")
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
        if source == "user" and (intent := match_fast_intent(text)):
            tool, args, reply = intent
            if tool:
                result = self._run_tool(tool, args, steps)
                if not reply or self._dispatcher.last_status != "ok":
                    reply = result
            self._remember({"role": "user", "content": text}, {"role": "assistant", "content": reply})
            if speak:
                self._speaker.say(reply)
            return reply

        recent = [m["content"] for m in self._history if m["role"] == "user"][-2:]
        tools: list | None = select_tools(text, recent)
        new: list[dict[str, Any]] = [{"role": "user", "content": text}]
        system = {"role": "system", "content": build_system_prompt()}
        for round_no in range(MAX_TOOL_ROUNDS + 1):
            if round_no == MAX_TOOL_ROUNDS:
                tools = None   # force a final answer
            messages = [system, *_shorten([*self._history, *new])]
            try:
                content, calls = self._stream(messages, tools, speak)
            except RuntimeError as e:
                if tools and "does not support tools" in str(e):
                    tools = None
                    content, calls = self._stream(messages, None, speak)
                else:
                    raise
            if self._cancel.is_set():
                self._remember(*new, {"role": "assistant", "content": (content or "") + " [interrupted]"})
                return content or "Stopped."
            if not calls:
                self._remember(*new, {"role": "assistant", "content": content})
                return content or "Done."
            new.append({"role": "assistant", "content": content, "tool_calls": calls})
            for call in calls:
                fn = call.get("function", {})
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                name = str(fn.get("name", ""))
                result = self._run_tool(name, args, steps)
                reply_msg = {"role": "tool", "tool_name": name, "content": result[:TOOL_RESULT_CHARS]}
                if call.get("id"):
                    reply_msg["tool_call_id"] = call["id"]
                new.append(reply_msg)
        return "I stopped after several steps without finishing."

    def _stream(self, messages: list, tools: list | None, speak: bool) -> tuple[str, list]:
        content, calls, said = "", [], ""
        from core.llm_client import get_llm_provider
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
        if status == "pending" and name in CODE_TOOLS:
            self._waiting.add(self._dispatcher.last_action_id)
        steps.append({"name": name, "args": sorted(args), "ok": status == "ok"})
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

    def settle(self, action_id: str) -> bool:
        """An approval was answered. True when the coding task it belongs to should carry on now."""
        if action_id not in self._waiting:
            return False
        self._waiting.discard(action_id)
        return not self._waiting

    def note(self, text: str) -> None:
        """Tell the model about something that happened outside a turn, such as an approved action."""
        self._remember({"role": "user", "content": f"[System note, not from the user] {text}"},
                       {"role": "assistant", "content": "Noted."})

    def reset(self) -> None:
        self._waiting.clear()
        self._history.clear()
        self._last_reply = ""

    def announce(self, text: str) -> None:
        self._speaker.say(text)

    # ── Audio ────────────────────────────────────────────────────────────────

    def _utterance(self, audio: np.ndarray) -> None:
        if self._loop:
            self._loop.call_soon_threadsafe(self._audio.put_nowait, audio)

    def _mic_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if self._speaker.speaking or self.phone_active or (self._ui and self._ui.muted):
            self._mic.reset()
            return
        self._mic.feed(indata[:, 0].copy())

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
        else:
            self._log(f"SYS: No language model at {url}. Instant commands still work. Install Ollama from "
                      f"https://ollama.com, then run: ollama pull {model}")
        stream = None
        try:
            import sounddevice as sd
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                    blocksize=CHUNK_FRAMES, callback=self._mic_callback)
            stream.start()
            self._log("SYS: Microphone on.")
        except Exception as e:
            self._log(f"SYS: No microphone ({str(e).splitlines()[0]}). Type here or use the dashboard.")
        try:
            while True:
                audio = await self._audio.get()
                try:
                    heard = (await asyncio.to_thread(self._transcribe, audio)).strip()
                except Exception as e:
                    self._log(f"ERR: Speech recognition failed: {e}")
                    continue
                command = self._wake.filter(heard) if heard else None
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
