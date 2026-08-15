"""
LocalOrchestrator — Fully offline ROSE execution loop.

Pipeline:
    Microphone (sounddevice 16 kHz PCM)
        → VAD-buffered audio accumulation
        → faster-whisper STT  (core/stt.py :: WhisperSTT)
        → Ollama / OpenAI-compatible LLM  (core/llm_client.py :: call_llm_stream)
        → sentence-streaming Kokoro TTS  (core/tts.py :: KokoroTTSEngine)

Tool calls are dispatched through the same callback used by the Gemini path,
so every existing action (file_controller, computer_settings, web_search, etc.)
works identically in both modes.

Usage (called from main.py):
    orch = LocalOrchestrator(config, system_prompt, tool_execute_cb, ui)
    await orch.run()
"""
from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Awaitable

import numpy as np
import sounddevice as sd

# ── internal ────────────────────────────────────────────────────────────────
from core.stt        import WhisperSTT
from core.tts        import KokoroTTSEngine, EdgeTTSEngine, TTSPlayer
from core.llm_client import call_llm_stream, ensure_ollama_running, get_llm_settings

# ── constants ────────────────────────────────────────────────────────────────
SAMPLE_RATE  = 16_000
CHANNELS     = 1
DTYPE        = "float32"
CHUNK_FRAMES = 1_024          # ~64 ms per callback

# VAD tuning
VAD_SILENCE_SEC   = 0.8       # seconds of silence → end of utterance
VAD_MIN_SPEECH_SEC = 0.3      # discard very short blips
VAD_ENERGY_THRESH  = 0.002    # RMS threshold for "speech vs silence"


def _rms(arr: np.ndarray) -> float:
    return float(np.sqrt(np.mean(arr ** 2) + 1e-12))


def _build_tool_schema() -> list[dict]:
    """
    Minimal OpenAI-style tool schema passed to the local LLM.
    Mirrors the Gemini TOOL_DECLARATIONS from main.py, converted to
    OpenAI function-calling format (type: function / parameters).
    """
    # Import lazily to avoid circular dependency at module load
    try:
        from main import TOOL_DECLARATIONS  # type: ignore
    except Exception:
        return []

    tools: list[dict] = []
    for td in TOOL_DECLARATIONS:
        tools.append({
            "type": "function",
            "function": {
                "name":        td["name"],
                "description": td.get("description", ""),
                "parameters":  td.get("parameters", {"type": "object", "properties": {}}),
            },
        })
    return tools


class LocalOrchestrator:
    """
    Drop-in replacement for the Gemini Live session when mode='local'.

    Parameters
    ----------
    config : dict
        Contents of config/api_keys.json.
    system_prompt : str
        The full system prompt from core/prompt.txt.
    tool_execute_cb : async callable
        ``async def cb(tool_name: str, args: dict) -> str``
        Implemented by JarvisLive._execute_tool_local() — same logic
        as the Gemini dispatcher, minus the FunctionResponse wrapper.
    ui : JarvisUI | None
        Reference to the UI for state/log updates.  May be None when
        running headless.
    """

    def __init__(
        self,
        config:          dict,
        system_prompt:   str,
        tool_execute_cb: Callable[[str, dict], Awaitable[str]],
        ui=None,
    ) -> None:
        self._config       = config
        self._system_prompt = system_prompt
        self._tool_cb      = tool_execute_cb
        self._ui           = ui

        # conversation history (system prompt injected fresh each call)
        self._history: list[dict] = []

        # audio capture state
        self._audio_buf: list[np.ndarray] = []
        self._silence_frames = 0
        self._speech_frames  = 0
        self._utterance_ready = asyncio.Event()
        self._pending_audio: np.ndarray | None = None
        self._muted = False

        # TTS player (blocking, runs in its own thread)
        self._tts_player = self._build_tts_player()
        self._tts_thread: threading.Thread | None = None
        self._speaking    = False

        # STT
        stt_model = config.get("stt_model", "base")
        print(f"[LOCAL] Loading STT (whisper/{stt_model})…")
        self._stt = WhisperSTT(model_name=stt_model)

        # Tool schema
        self._tools = _build_tool_schema()

        print("[LOCAL] LocalOrchestrator ready.")

    # ── TTS factory ─────────────────────────────────────────────────────────

    def _build_tts_player(self) -> TTSPlayer:
        engine_name = self._config.get("tts_engine", "kokoro").lower()
        if engine_name == "kokoro":
            voice  = self._config.get("tts_voice", "af_heart")
            speed  = float(self._config.get("tts_speed", 1.0))
            engine = KokoroTTSEngine(voice=voice, speed=speed)
        else:  # edgetts fallback
            voice  = self._config.get("tts_voice", "en-GB-SoniaNeural")
            engine = EdgeTTSEngine(voice=voice)
        return TTSPlayer(engine)

    # ── UI helpers ───────────────────────────────────────────────────────────

    def _set_state(self, state: str) -> None:
        if self._ui:
            try:
                self._ui.set_state(state)
            except Exception:
                pass

    def _log(self, msg: str) -> None:
        if self._ui:
            try:
                self._ui.write_log(msg)
            except Exception:
                pass
        print(f"[LOCAL] {msg}")

    # ── Audio capture ────────────────────────────────────────────────────────

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: Any,
    ) -> None:
        """sounddevice InputStream callback — runs in a C thread, must be fast."""
        if self._muted or self._speaking:
            return

        chunk = indata[:, 0].copy()   # mono float32
        energy = _rms(chunk)

        if energy > VAD_ENERGY_THRESH:
            self._audio_buf.append(chunk)
            self._speech_frames  += frames
            self._silence_frames  = 0
        elif self._speech_frames > 0:
            # Collect trailing silence
            self._audio_buf.append(chunk)
            self._silence_frames += frames
            silence_sec = self._silence_frames / SAMPLE_RATE
            if silence_sec >= VAD_SILENCE_SEC:
                # End of utterance detected — hand off to async loop
                speech_sec = self._speech_frames / SAMPLE_RATE
                if speech_sec >= VAD_MIN_SPEECH_SEC and not self._utterance_ready.is_set():
                    self._pending_audio  = np.concatenate(self._audio_buf)
                    # Signal the async event from the C thread safely
                    try:
                        self._loop.call_soon_threadsafe(self._utterance_ready.set)
                    except Exception:
                        pass
                self._audio_buf      = []
                self._speech_frames  = 0
                self._silence_frames = 0

    # ── TTS playback ─────────────────────────────────────────────────────────

    def _speak_text(self, text: str) -> None:
        """Enqueue a sentence to the TTS player thread (non-blocking)."""
        if not text.strip():
            return

        def _play():
            self._speaking = True
            self._set_state("SPEAKING")
            self._tts_player.speak(
                text,
                on_done=lambda: (
                    setattr(self, "_speaking", False),
                    self._set_state("LISTENING"),
                ),
            )

        # Each sentence gets its own daemon thread so they queue naturally
        t = threading.Thread(target=_play, daemon=True)
        t.start()

    # ── Core turn loop ───────────────────────────────────────────────────────

    async def _handle_turn(self, transcript: str) -> None:
        """
        One full user-turn:  transcript → LLM (streaming) → TTS + tool calls.
        """
        self._log(f"[STT] {transcript}")
        self._set_state("THINKING")

        # Build message list
        messages: list[dict] = [
            {"role": "system", "content": self._system_prompt},
            *self._history,
            {"role": "user", "content": transcript},
        ]

        assistant_reply = ""
        tool_calls_done: list[dict] = []

        try:
            for chunk in call_llm_stream(messages, tools=self._tools or None):
                if chunk["type"] == "sentence":
                    sentence = chunk["text"]
                    assistant_reply += " " + sentence
                    self._speak_text(sentence)

                elif chunk["type"] == "done":
                    assistant_reply = chunk.get("content", assistant_reply).strip()
                    tool_calls_done = chunk.get("tool_calls", [])

        except Exception as e:
            err_msg = f"LLM error: {e}"
            self._log(f"ERR: {err_msg}")
            self._speak_text("I ran into a problem with the local model. Please check Ollama.")
            return

        # ── Execute any tool calls ────────────────────────────────────────
        for tc in tool_calls_done:
            fn   = tc.get("function", {})
            name = fn.get("name", "")
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}

            if not name:
                continue

            self._log(f"[TOOL] {name}({args})")
            self._set_state("THINKING")
            try:
                result = await self._tool_cb(name, args)
            except Exception as exc:
                result = f"Tool '{name}' failed: {exc}"

            # Feed result back to LLM for a natural-language follow-up
            follow_messages = [
                {"role": "system",    "content": self._system_prompt},
                *self._history,
                {"role": "user",      "content": transcript},
                {"role": "assistant", "content": assistant_reply or f"[called {name}]"},
                {"role": "tool",      "content": str(result), "name": name},
            ]
            try:
                for chunk in call_llm_stream(follow_messages):
                    if chunk["type"] == "sentence":
                        self._speak_text(chunk["text"])
                        assistant_reply += " " + chunk["text"]
                    elif chunk["type"] == "done":
                        assistant_reply = (chunk.get("content") or assistant_reply).strip()
            except Exception as e:
                self._log(f"ERR follow-up LLM: {e}")

        # ── Update conversation history (keep last 20 turns to avoid bloat) ──
        self._history.append({"role": "user",      "content": transcript})
        self._history.append({"role": "assistant", "content": assistant_reply.strip()})
        if len(self._history) > 40:
            self._history = self._history[-40:]

    # ── Main run loop ────────────────────────────────────────────────────────

    async def run(self) -> None:
        """
        Start the local orchestrator.  Runs until cancelled.

        Internally:
        1. Verifies Ollama is reachable (auto-starts if needed).
        2. Opens the microphone stream.
        3. Waits for VAD-detected utterances and processes each one.
        """
        self._loop = asyncio.get_event_loop()

        # 1. Verify Ollama
        url, model = get_llm_settings()
        self._log(f"Checking Ollama at {url} (model: {model})…")
        if not ensure_ollama_running():
            self._log("ERR: Cannot reach Ollama. Install from https://ollama.com and run: ollama serve")
            self._speak_text(
                "I cannot connect to the local model. "
                "Please make sure Ollama is installed and running, then restart."
            )
            return

        self._log("Local mode active — Whisper + Ollama + Kokoro.")
        self._set_state("LISTENING")
        self._speak_text("Local mode active. I am listening.")

        # 2. Open microphone
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype=DTYPE,
            blocksize=CHUNK_FRAMES,
            callback=self._audio_callback,
        ):
            while True:
                # 3. Wait for a completed utterance
                await self._utterance_ready.wait()
                self._utterance_ready.clear()

                audio = self._pending_audio
                self._pending_audio = None
                if audio is None or audio.size == 0:
                    continue

                # 4. Transcribe
                self._set_state("THINKING")
                try:
                    transcript = await asyncio.to_thread(self._stt.transcribe, audio)
                except Exception as e:
                    self._log(f"ERR STT: {e}")
                    self._set_state("LISTENING")
                    continue

                transcript = transcript.strip()
                if not transcript:
                    self._set_state("LISTENING")
                    continue

                # 5. Process the turn
                await self._handle_turn(transcript)
                self._set_state("LISTENING")
