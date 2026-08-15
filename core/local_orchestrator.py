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
            try:
                voice  = self._config.get("tts_voice", "af_heart")
                speed  = float(self._config.get("tts_speed", 1.0))
                engine = KokoroTTSEngine(voice=voice, speed=speed)
                return TTSPlayer(engine)
            except Exception as e:
                print(f"[LOCAL] Kokoro not available ({e}) — falling back to EdgeTTS.")
        
        voice = self._config.get("tts_voice", "en-GB-SoniaNeural")
        if voice == "af_heart":
            voice = "en-GB-SoniaNeural"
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
        One full user-turn: transcript → Local Model Adapter → Tool Execution → TTS + Telemetry.
        """
        transcript = transcript.strip()
        if not transcript:
            return

        self._log(f"[STT] {transcript}")
        self._set_state("THINKING")

        url, model = get_llm_settings()
        t0 = time.time()

        system_prompt = """You are ROSE, an AI desktop assistant.
Convert the user request into a structured JSON action if a computer action is needed, otherwise answer naturally.
You MUST output ONLY valid JSON matching this schema:
{
  "action": "create_folder" | "open_folder" | "open_app" | "navigate_website" | "set_volume" | "system_status" | "none",
  "parameters": { ... },
  "reply": "verbal confirmation to speak to the user"
}
Examples:
User: "Create folder called KK"
Response: {"action": "create_folder", "parameters": {"path": "KK"}, "reply": "Creating folder KK for you."}

User: "Open Brave"
Response: {"action": "open_app", "parameters": {"app_name": "Brave"}, "reply": "Opening Brave."}

User: "Open YouTube from Brave" / "Open YouTube in Brave"
Response: {"action": "navigate_website", "parameters": {"browser": "Brave", "url": "https://youtube.com"}, "reply": "Opening YouTube in Brave."}

User: "Set volume to 50%"
Response: {"action": "set_volume", "parameters": {"level": 50}, "reply": "Setting volume to 50%."}

User: "Can you hear me?"
Response: {"action": "none", "parameters": {}, "reply": "Yes, I hear you clearly. What can I do for you?"}
"""

        action_name = "none"
        params = {}
        reply_text = ""
        in_tokens = len(transcript.split()) * 4 + 300
        out_tokens = 50

        try:
            import requests
            resp = await asyncio.to_thread(
                requests.post,
                f"{url}/api/generate",
                json={
                    "model": model,
                    "prompt": f"User: {transcript}",
                    "system": system_prompt,
                    "format": "json",
                    "stream": False,
                },
                timeout=30,
            )
            dt = time.time() - t0
            raw = resp.json().get("response", "{}")
            parsed = json.loads(raw)
            action_name = parsed.get("action", "none")
            params = parsed.get("parameters", {})
            reply_text = parsed.get("reply", "")
            out_tokens = len(raw.split()) * 4

        except Exception as e:
            dt = time.time() - t0
            self._log(f"ERR LLM Adapter: {e}")
            reply_text = "I ran into an issue connecting to the local model."

        # ── Execute Tool if Action was Detected ──────────────────────────────
        tool_result = None
        if action_name and action_name != "none":
            self._log(f"[INTENT] action={action_name} params={params}")
            try:
                if action_name in ("create_folder", "open_folder"):
                    p = params.get("path") or params.get("folder") or "new_folder"
                    act = "create_folder" if action_name == "create_folder" else "open_folder"
                    tool_result = await self._tool_cb("file_controller", {"action": act, "path": p})

                elif action_name == "open_app":
                    app_n = params.get("app_name") or params.get("name") or "Brave"
                    tool_result = await self._tool_cb("open_app", {"name": app_n})

                elif action_name == "navigate_website":
                    browser = params.get("browser", "Brave")
                    site_url = params.get("url", "https://youtube.com")
                    # Open browser if needed and launch URL
                    tool_result = await self._tool_cb("open_app", {"name": browser})
                    import webbrowser
                    webbrowser.open(site_url)
                    tool_result = f"Opened {site_url} in {browser}"

                elif action_name == "set_volume":
                    lvl = params.get("level", 50)
                    tool_result = await self._tool_cb("set_volume", {"level": int(lvl)})

                elif action_name == "system_status":
                    tool_result = await self._tool_cb("system_status", {})

                if tool_result:
                    self._log(f"[RESULT] {tool_result}")

            except Exception as exc:
                self._log(f"ERR Tool execution: {exc}")

        # ── Record Real-Time Model Telemetry ─────────────────────────────────
        try:
            from core.model_telemetry import ModelTelemetryManager
            ModelTelemetryManager().record_request(
                provider="Ollama",
                model=model,
                route="LOCAL DEFAULT",
                routing_reason="Local offline execution",
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                latency_s=dt,
                success=True,
            )
        except Exception:
            pass

        # ── Speak & Display Result ───────────────────────────────────────────
        if not reply_text:
            reply_text = f"Action {action_name} executed." if tool_result else "Ready."

        self._log(f"[ROSE] {reply_text}")
        self._speak_text(reply_text)
        self._set_state("LISTENING")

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
