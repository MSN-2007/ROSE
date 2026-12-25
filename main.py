"""
main.py — starts ROSE and connects its parts.

RoseApp owns one engine at a time (local, or Gemini Live), one ToolDispatcher,
the dashboard, the scheduler and the background monitors. Run with --headless
to use only the web dashboard.
"""
import platform as _platform
import subprocess as _subprocess

# ── Nuclear: force CREATE_NO_WINDOW on EVERY subprocess call on Windows ───────
# This patches Popen itself, so no per-file flag is needed anywhere.
if _platform.system() == "Windows":
    _OrigPopen = _subprocess.Popen

    class _Popen(_OrigPopen):
        def __init__(self, args, **kw):
            kw["creationflags"] = kw.get("creationflags", 0) | _subprocess.CREATE_NO_WINDOW
            kw.pop("startupinfo", None)   # drop any stale/shared STARTUPINFO
            super().__init__(args, **kw)

    _subprocess.Popen = _Popen
# ─────────────────────────────────────────────────────────────────────────────


import argparse
import asyncio
import logging
import os
import re
import threading
import time
import traceback
from datetime import datetime
from typing import Any

from core.meeting import get_recorder
from core.notices import Notices, in_quiet_hours
from actions.background_monitor import check_all as monitor_check_all, list_monitors
from actions.proactive import ProactiveEngine
from actions.security_broker import get_security_broker
from actions.system_monitor import SystemMonitor
from core.prompting import build_system_prompt, turn_context
from core.tool_declarations import TOOL_DECLARATIONS
from core.tool_dispatcher import ToolDispatcher
from memory.config_manager import cloud_allowed, get_brief_enabled, get_gemini_key, get_mode, load_api_keys, update_config
from memory.memory_manager import load_memory, pop_last_session, save_session_summary

# Gemini Live model; override with "gemini_live_model" in config/api_keys.json.
DEFAULT_LIVE_MODEL  = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024

_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)


def _clean_transcript(text: str) -> str:
    text = _CTRL_RE.sub("", text)
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", text).strip()


def _user_language() -> str:
    entry = load_memory().get("identity", {}).get("language", {})
    return str(entry.get("value", "") if isinstance(entry, dict) else entry).strip()


class RoseApp:

    def __init__(self, ui: Any):
        self.ui             = ui
        self._asst_name     = str(load_api_keys().get("assistant_name") or "ROSE")
        self._loop: asyncio.AbstractEventLoop | None = None
        self._dashboard: Any = None
        self._local_orch: Any = None
        self._broker        = get_security_broker()
        self._dispatcher    = ToolDispatcher(ui=ui, speak=self.speak, overrides={
            "screen_process":  self._tool_screen,
            "close_camera":    self._tool_close_camera,
            "shutdown_jarvis": self._tool_shutdown,
        })
        # Gemini Live session state
        self.session              = None
        self.audio_in_queue       = None
        self.out_queue            = None
        self._is_speaking         = False
        self._speaking_lock       = threading.Lock()
        self._phone_active        = False   # phone mic is streaming, so the PC mic pauses
        self._pending_vision       = None   # (bytes, mime, question, angle) sent after the tool reply
        self._vision_cam_active    = False
        self._vision_close_pending = False
        self._vision_last_time     = 0.0
        self._vision_busy          = False
        self._interrupted          = False
        self._turn_done_event: asyncio.Event | None = None
        # Shared
        self._briefing_sent    = False
        self._sys_monitor      = SystemMonitor()
        self._proactive        = ProactiveEngine()
        self._last_user_speech = time.monotonic()
        self._session_log: list[str] = []
        self._tasks: set[asyncio.Task] = set()   # keeps background tasks from being collected
        self.ui.on_text_command   = self._on_text_command
        self.ui.on_remote_clicked = self._on_remote_clicked
        self.ui.on_interrupt      = self.interrupt
        self._notices             = Notices()
        get_recorder().on_change  = self._on_recording

    def _spawn(self, coro: Any) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _on_recording(self, state: dict[str, Any]) -> None:
        """Called from any thread when a meeting recording starts or stops."""
        self.ui.write_log("SYS: Recording a meeting." if state["recording"] else "SYS: Writing the meeting down." if state["busy"] else "SYS: Not recording.")
        self._post(self._broadcast({"type": "meeting", **state}))

    # ── Input: every text, voice, dashboard and scheduled request ────────────

    async def submit(self, text: str, source: str = "user", speak: bool = True) -> None:
        """Send a request to whichever engine is active. Handles approval replies first."""
        text = text.strip()
        if not text:
            return
        if source == "user":
            self._last_user_speech = time.monotonic()
            self._notices.heard_user()
            await self._broadcast({"type": "log", "speaker": "user", "text": text})
            decision = self._broker.match_reply(text)
            if decision and self._broker.get_pending_approvals():
                self.ui.write_log(f"You: {text}")
                await asyncio.to_thread(self._broker.answer_pending, decision, "user_reply")
                return   # the broker listener announces the outcome
        if self.session:
            (self._dispatcher.outside.add if source == "system" else self._dispatcher.outside.heard)(text)
            await self.session.send_client_content(turns={"parts": [{"text": text}]}, turn_complete=True)
            if source == "user":
                self.ui.write_log(f"You: {text}")
        elif self._local_orch:
            await self._local_orch.handle_text(text, source=source, speak=speak)
        else:
            self.ui.write_log("SYS: Still starting. Try again in a moment.")

    async def _broadcast(self, event: dict[str, Any]) -> None:
        if self._dashboard:
            event.setdefault("ts", datetime.now().isoformat())
            await self._dashboard.broadcast(event)

    def _post(self, coro: Any) -> None:
        """Run a coroutine on the main loop from any thread."""
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)
        else:
            coro.close()

    def _on_text_command(self, text: str) -> None:
        self._post(self.submit(text))

    def _on_remote_clicked(self) -> tuple[str, str, str, str] | None:
        if not self._dashboard or not self._loop:
            return None
        try:
            asyncio.run_coroutine_threadsafe(self._dashboard.enable_remote(), self._loop).result(timeout=15)
            update_config({"remote_enabled": True})
        except Exception as e:
            self.ui.write_log(f"ERR: Remote access could not start: {e}")
            return None
        url, key = self._dashboard.get_url(), self._dashboard.new_key()
        return url, key, f"{url}/auto-login#{key}", self._dashboard.get_manual_url()

    # ── Approvals ────────────────────────────────────────────────────────────

    def _on_broker_event(self, event: str, entry: dict[str, Any], result: Any) -> None:
        """Called by the security broker from any thread."""
        from actions.security_broker import redact
        shown = redact(entry)
        self._post(self._broadcast({"type": "approval", "event": event, "entry": shown,
                                    "result": None if result is None else str(result)[:4000]}))
        if event == "pending":
            self.ui.write_log(f"SYS: Approval needed: {shown['description']}")
            self.ui.show_approval(shown)
            return
        outcome = {"executed": f"Approved and done: {result}", "failed": f"Approved, but it failed: {result}",
                   "rejected": f"Rejected: {shown['description']}", "expired": f"Expired: {shown['description']}"}[event]
        self.ui.write_log(f"SYS: {outcome[:400]}")
        self._post(self._broadcast({"type": "log", "speaker": "rose", "text": outcome, "source": "approval"}))
        if self._local_orch and self._local_orch.settle(entry["id"], event) and event in ("executed", "failed"):
            self._post(self.submit(f"[APPROVAL RESULT] {outcome[:5000]}\nCarry on with the coding task from here. "
                                   "If it is finished, say what you changed and what you ran.", "system"))
        elif self._local_orch:
            self._loop.call_soon_threadsafe(self._local_orch.note, outcome[:2000])
            self._local_orch.announce({"executed": "Done.", "failed": "That didn't work."}.get(event, "Okay."))
        elif self.session and event in ("executed", "failed"):
            self._post(self.submit(f"[APPROVAL RESULT] {outcome[:2000]}\nTell the user in one short sentence.", "system"))

    # ── Tools that need the running app ──────────────────────────────────────

    def _tool_screen(self, args: dict[str, Any]) -> str:
        from actions.screen_processor import _capture_camera, _capture_screen
        angle = str(args.get("angle") or "screen").lower()
        question = str(args.get("text") or "What do you see?")
        now = time.monotonic()
        if self.session and (self._vision_busy or now - self._vision_last_time < 4.0):
            return "Vision is still processing the previous request. Do not call this again."
        if angle == "camera":
            data, mime = _capture_camera()
        else:
            data, mime = _capture_screen()
        if not self.session:
            from core.ai import generate_text
            return generate_text([data, question])
        self._vision_busy, self._vision_last_time = True, now
        if angle == "camera":
            self.ui.start_camera_stream()
            self._vision_cam_active = True
        self._pending_vision = (data, mime, question, angle)
        return (f"[VISION_ACTIVE] {angle.capitalize()} captured. Say one short sentence that you are looking at it. "
                "Do not describe it yet: the image arrives in the next message.")

    def _tool_close_camera(self, args: dict[str, Any]) -> str:
        self.ui.stop_camera_stream()
        return "Camera closed."

    def _tool_shutdown(self, args: dict[str, Any]) -> str:
        self.ui.write_log("SYS: Shutting down.")

        self._post(self._leave(again=False))
        return "Goodbye."

    async def _leave(self, again: bool) -> None:
        """Stop ROSE, and start it afresh when `again` is set. Waits for the reply to reach the page."""
        from core.meeting import get_recorder
        await asyncio.sleep(1)
        await asyncio.to_thread(get_recorder().halt)   # keeps what was recorded so far
        try:
            await asyncio.wait_for(self._save_session_summary(), 20)
        except asyncio.TimeoutError:
            pass
        if again:
            from core.app_control import start_again
            start_again()
        os._exit(0)

    # ── Speech state ─────────────────────────────────────────────────────────

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            self.ui.set_state("LISTENING")

    def interrupt(self) -> None:
        """Stop ROSE mid-speech: drain queued audio and open the mic immediately."""
        if self._local_orch:
            self._local_orch.interrupt()
            self.ui.write_log("SYS: Interrupted.")
            return
        self._interrupted = True
        q = self.audio_in_queue
        if q:
            drained = 0
            while True:
                try:
                    q.get_nowait()
                    drained += 1
                except Exception:
                    break
            if drained:
                print(f"[ROSE] ✋ Interrupted — {drained} audio chunks discarded")
        self.set_speaking(False)
        if self._turn_done_event:
            self._turn_done_event.clear()
        self.ui.write_log("SYS: Interrupted — listening...")

    def speak(self, text: str) -> None:
        """Say something outside a normal turn."""
        if self._local_orch:
            self._local_orch.announce(text)
        elif self.session:
            self._post(self.submit(text, "system"))

    # ── Gemini Live ────────────────────────────────────────────────────────────

    def _build_config(self) -> Any:
        from google.genai import types
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction=turn_context() + build_system_prompt(),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=load_api_keys().get("gemini_voice") or "Kore")
                )
            ),
        )

    async def _execute_tool(self, fc: Any) -> Any:
        """Answer one Gemini function call through the dispatcher."""
        from google.genai import types
        self.ui.set_state("THINKING")
        await self._broadcast({"type": "tool", "name": fc.name, "status": "running"})

        def _call() -> tuple[str, str]:
            text = self._dispatcher.run(fc.name, dict(fc.args or {}))
            return text, self._dispatcher.last_status
        result, status = await asyncio.to_thread(_call)
        await self._broadcast({"type": "tool", "name": fc.name, "status": status})
        self.ui.write_log(f"SYS: {fc.name}: {status}")
        if fc.name == "web_search" and status == "ok":
            self.ui.show_content("SEARCH", result)
        if not self.ui.muted:
            self.ui.set_state("LISTENING")
        return types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result})

    def _queue_audio(self, chunk: dict[str, Any]) -> None:
        try:
            self.out_queue.put_nowait(chunk)
        except asyncio.QueueFull:
            pass   # network is behind; dropping a frame beats crashing

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(media=msg)

    async def _listen_audio(self):
        print("[ROSE] 🎤 Mic started")
        import sounddevice as sd
        loop = asyncio.get_running_loop()

        def callback(indata, frames, time_info, status):
            with self._speaking_lock:
                jarvis_speaking = self._is_speaking
            if not jarvis_speaking and not self.ui.muted and not self._phone_active and not get_recorder().recording:
                data = indata.tobytes()
                loop.call_soon_threadsafe(self._queue_audio, {"data": data, "mime_type": "audio/pcm"})

        try:
            with sd.InputStream(
                samplerate=SEND_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=CHUNK_SIZE,
                callback=callback,
            ):
                print("[ROSE] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(0.1)
        except Exception as e:
            print(f"[ROSE] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        print("[ROSE] 👂 Recv started")
        out_buf, in_buf = [], []

        try:
            while True:
                async for response in self.session.receive():

                    if response.data:
                        if self._interrupted:
                            pass  # discard: interrupted
                        else:
                            if self._turn_done_event and self._turn_done_event.is_set():
                                self._turn_done_event.clear()
                            # Split into ~50 ms chunks so interrupt() stops audio within 50 ms
                            # (24000 Hz × 2 bytes/sample × 0.05 s = 2400 bytes per slice)
                            _audio_data = response.data
                            _SLICE = 2400
                            for _i in range(0, len(_audio_data), _SLICE):
                                self.audio_in_queue.put_nowait(_audio_data[_i : _i + _SLICE])

                    if response.server_content:
                        sc = response.server_content

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt and txt != (out_buf[-1] if out_buf else ""):
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                in_buf.append(txt)
                                self._dispatcher.outside.heard(txt)
                                self._last_user_speech = time.monotonic()

                        if sc.turn_complete:
                            if self._turn_done_event:
                                self._turn_done_event.set()

                            # If this turn_complete ends an interrupted response, clear the
                            # flag and skip all further processing for that turn.
                            if self._interrupted:
                                self._interrupted = False
                                in_buf  = []
                                out_buf = []
                                continue

                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                self.ui.write_log(f"You: {full_in}")
                                self._session_log.append(f"User: {full_in}")
                                self._spawn(self._after_gemini_speech(full_in))
                                self._spawn(self._broadcast({"type": "log", "speaker": "user", "text": full_in}))
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                self.ui.write_log(f"{self._asst_name}: {full_out}")
                                self._session_log.append(f"{self._asst_name}: {full_out}")
                                self._spawn(self._broadcast({"type": "log", "speaker": "rose", "text": full_out}))
                            out_buf = []

                            # Vision injection: model finished tool-response turn → now send the image
                            if self._pending_vision and self.session:
                                import base64 as _b64
                                img_b, mime_t, question, angle = self._pending_vision
                                self._pending_vision = None
                                b64 = _b64.b64encode(img_b).decode("ascii")
                                print(f"[Vision] 📤 {len(img_b):,} bytes (angle={angle}) → main session")
                                await self.session.send_client_content(
                                    turns={"parts": [
                                        {"inline_data": {"mime_type": mime_t, "data": b64}},
                                        {"text": question},
                                    ]},
                                    turn_complete=True,
                                )
                                # Mark next turn_complete behaviour depending on angle
                                if self._vision_cam_active:
                                    # Camera: keep busy until ROSE finishes speaking the answer
                                    self._vision_cam_active    = False
                                    self._vision_close_pending = True
                                else:
                                    # Screen-only: no camera to close; release busy flag now
                                    self._vision_busy = False
                            elif self._vision_close_pending:
                                # This turn_complete IS the vision answer — close camera + release busy flag
                                self._vision_close_pending = False
                                self._vision_busy = False
                                async def _cam_close():
                                    await asyncio.sleep(2.0)
                                    self.ui.stop_camera_stream()
                                self._spawn(_cam_close())

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[ROSE] 📞 {fc.name}")
                            fr = await self._execute_tool(fc)
                            fn_responses.append(fr)
                        await self.session.send_tool_response(
                            function_responses=fn_responses
                        )
        except Exception as e:
            print(f"[ROSE] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    async def _after_gemini_speech(self, text: str) -> None:
        """Spoken approvals and learning for what the user said in a Gemini session."""
        decision = self._broker.match_reply(text)
        if decision and self._broker.get_pending_approvals():
            await asyncio.to_thread(self._broker.answer_pending, decision, "voice")
            return
        from core import learning
        lesson = await asyncio.to_thread(learning.learn_from_message, text)
        if lesson:
            await self._broadcast({"type": "learned", "text": lesson["text"]})

    async def _play_audio(self):
        import sounddevice as sd
        print("[ROSE] 🔊 Play started")

        stream = sd.RawOutputStream(
            samplerate=RECEIVE_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        stream.start()

        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        self.audio_in_queue.get(),
                        timeout=0.1
                    )
                except asyncio.TimeoutError:
                    if (
                        self._turn_done_event
                        and self._turn_done_event.is_set()
                        and self.audio_in_queue.empty()
                    ):
                        self.set_speaking(False)
                        self._turn_done_event.clear()
                    continue

                self.set_speaking(True)

                # Batch all immediately-available chunks into one write to reduce
                # thread-pool round-trips (was one asyncio.to_thread per 50ms slice).
                # Cap at ~200 ms so interrupt() still stops audio within ~200 ms.
                batch = bytearray(chunk)
                while len(batch) < 9600:   # 9600 bytes ≈ 200 ms at 24 kHz / 16-bit mono
                    try:
                        batch.extend(self.audio_in_queue.get_nowait())
                    except asyncio.QueueEmpty:
                        break

                try:
                    await asyncio.to_thread(stream.write, bytes(batch))
                except (RuntimeError, asyncio.CancelledError):
                    break   # executor shutting down — exit cleanly
                except Exception:
                    # Non-fatal PortAudio error (e.g. driver missing or virtual output)
                    pass
        except Exception as e:
            print(f"[ROSE] ❌ Play: {e}")
        finally:
            self.set_speaking(False)
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    async def _send_startup_briefing(self) -> None:
        """
        Two-phase briefing optimized for speed:
          Phase 1 — instant greeting (no tools) → speech starts in <1s
          Phase 2 — news pre-fetched in a background thread while Phase 1 plays,
                    delivered as ready text (no Gemini tool-call round-trip) and
                    shown on the UI content panel. Waits for turn_complete event
                    instead of a fixed sleep so there is no unnecessary gap.
        """
        from actions.web_search import _news as _fetch_news
        memory   = load_memory()
        identity = memory.get("identity", {})

        def _val(k: str) -> str:
            e = identity.get(k, {})
            return (e.get("value", "") if isinstance(e, dict) else str(e)).strip()

        lang = _val("language")
        name = _val("name")
        time_str = datetime.now().strftime("%H:%M")

        # Start fetching news immediately — runs in parallel while phase 1 plays
        loop = asyncio.get_running_loop()
        news_future = loop.run_in_executor(None, _fetch_news, "top world news today")

        await asyncio.sleep(0.3)
        if not self.session:
            return

        # ── Phase 1: instant greeting ─────────────────────────────────────────
        lang_clause = f" Respond in {lang}." if lang else ""
        name_clause = f" Address the user as {name}." if name else ""

        # Inject last session context if available — pop removes it so it's never repeated
        last = await asyncio.to_thread(pop_last_session)
        session_clause = ""
        if last:
            try:
                _delta = (datetime.now() - datetime.strptime(last["date"], "%Y-%m-%d")).days
                _when  = "earlier today" if _delta == 0 else ("yesterday" if _delta == 1 else f"{_delta} days ago")
            except Exception:
                _when = "last time"
            session_clause = (
                f" Also briefly and naturally mention that {_when}: {last['summary']}"
            )

        p1 = (
            f"Greet the user warmly, mention it is {time_str}, and say you are fetching today's news now.{session_clause} "
            f"Keep it to 2 short sentences max. Do not call any tools.{lang_clause}{name_clause}"
        )

        # Clear the turn-done event so we can wait for Phase 1 to finish
        if self._turn_done_event:
            self._turn_done_event.clear()

        await self.session.send_client_content(
            turns={"parts": [{"text": p1}]},
            turn_complete=True,
        )
        self.ui.write_log("SYS: Briefing phase 1 (greeting) sent.")

        # ── Phase 2: fire as soon as Phase 1 audio is done ───────────────────
        async def _deliver_news():
            try:
                lang_str = f" Respond in {lang}." if lang else ""

                # Wait for news fetch (already running) and Phase 1 turn-complete
                # in parallel — whichever takes longer determines the wait time
                news_done   = asyncio.wrap_future(news_future)
                turn_waited = False
                if self._turn_done_event:
                    try:
                        await asyncio.wait_for(self._turn_done_event.wait(), timeout=6.0)
                        turn_waited = True
                    except asyncio.TimeoutError:
                        pass

                # Extra buffer: turn_complete fires when Gemini finishes *generating*
                # Phase 1, but audio may still be playing.  Waiting a beat here
                # prevents Phase 2 audio from arriving while Phase 1 is mid-sentence
                # (which sounds like a "repeated first response" to the user).
                if turn_waited:
                    await asyncio.sleep(0.8)
                else:
                    await asyncio.sleep(1.0)

                try:
                    news_text = await asyncio.wait_for(news_done, timeout=4.0)
                except Exception:
                    news_text = ""

                if not self.session:
                    return

                if news_text and len(news_text) > 60:
                    # Show on UI content panel immediately
                    self.ui.show_content("NEWS — top world news today", news_text)

                    p2 = (
                        f"[BRIEFING] Here are today's top news headlines:\n{news_text}\n\n"
                        "Pick ONE headline, summarise it in one sentence, then say the full list "
                        f"is displayed on screen. Do not call any tools.{lang_str}"
                    )
                else:
                    p2 = (
                        "News headlines could not be fetched right now. "
                        f"Let the user know briefly.{lang_str}"
                    )

                await self.session.send_client_content(
                    turns={"parts": [{"text": p2}]},
                    turn_complete=True,
                )
                self.ui.write_log("SYS: Briefing phase 2 (news) sent.")
            except Exception as e:
                print(f"[Briefing] Phase 2 error: {e}")
                self.ui.write_log(f"SYS: Briefing phase 2 failed: {e}")

        self._spawn(_deliver_news())

    async def _run_gemini(self):
        """Gemini Live loop. Reconnects after network errors; falls back to local on account errors."""
        from google import genai
        while True:
            try:
                print("[ROSE] Connecting...")
                self.ui.set_state("THINKING")
                config = self._build_config()

                # Fresh client on every reconnect — avoids stale HTTP session state
                client = genai.Client(
                    api_key=get_gemini_key(),
                    http_options={"api_version": "v1beta"}
                )

                async with (
                    client.aio.live.connect(model=load_api_keys().get("gemini_live_model") or DEFAULT_LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session          = session
                    self.audio_in_queue   = asyncio.Queue()
                    self.out_queue        = asyncio.Queue(maxsize=200)
                    self._turn_done_event = asyncio.Event()

                    # Reset transient state that must not carry over from a previous session
                    self._pending_vision       = None
                    self._vision_cam_active    = False
                    self._vision_close_pending = False
                    self._vision_busy          = False
                    self._vision_last_time     = 0.0
                    self._interrupted          = False

                    print("[ROSE] Connected.")
                    self.ui.set_state("LISTENING")
                    self.ui.write_log("SYS: ROSE online.")

                    await self._broadcast({"type": "status", "state": "active"})

                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    if self._dashboard:
                        tg.create_task(self._relay_phone_audio())

                    # Morning briefing — fires once per process launch (if enabled)
                    if not self._briefing_sent and get_brief_enabled():
                        self._briefing_sent = True
                        tg.create_task(self._send_startup_briefing())

            except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
                raise
            except BaseException as e:
                # Catches both Exception and BaseExceptionGroup (Python 3.11+
                # TaskGroup raises BaseExceptionGroup when tasks are cancelled
                # externally, which `except Exception` would miss, letting the
                # exception escape the while-loop and causing asyncio.run() to
                # start shutdown — resulting in "executor after shutdown" errors).
                # A TaskGroup hides the real errors one level down.
                err_str = " ".join(f"{type(x).__name__}: {x}" for x in getattr(e, "exceptions", [e]))
                print(f"[ROSE] Error ({type(e).__name__}): {e}")
                traceback.print_exc()

                # Model deprecated / unavailable / invalid API key -> Auto-fallback to Ollama
                if any(k in err_str for k in ("no longer available", "NOT_FOUND", "API key not valid", "1007", "1008", "bidiGenerateContent", "policy violation", "ResourceExhausted")):
                    self.ui.write_log("SYS: Gemini is unavailable. Switching to the local model.")
                    print("[ROSE] Cloud Gemini unavailable — falling back to local Ollama...")
                    self.session = None
                    await self._run_local()
                    return

                # Network / timeout errors — log clearly and back off
                is_net_err = any(k in err_str for k in (
                    "TimeoutError", "timed out", "getaddrinfo", "CancelledError",
                    "ConnectionRefusedError", "OSError", "Cannot connect",
                ))
                if is_net_err:
                    _conn_backoff = min(getattr(self, "_conn_backoff", 3) * 2, 60)
                    self._conn_backoff = _conn_backoff
                    self.ui.write_log(f"NET: No connection. Trying again in {_conn_backoff}s.")
                else:
                    self._conn_backoff = 3
            finally:
                self.session = None
                # Only save if there was a real conversation (≥3 turns)
                if len(self._session_log) >= 3:
                    self._spawn(self._save_session_summary())

            self.set_speaking(False)
            self.ui.set_state("SLEEPING")

            await self._broadcast({"type": "status", "state": "sleeping"})

            delay = getattr(self, "_conn_backoff", 3)
            print(f"[ROSE] Reconnecting in {delay}s...")
            await asyncio.sleep(delay)

    # ── Local engine ───────────────────────────────────────────────────────────

    async def _run_local(self) -> None:
        from core.local_orchestrator import LocalOrchestrator
        orch = LocalOrchestrator(load_api_keys(), self._dispatcher, self.ui,
                                 on_event=self._broadcast, on_turn=self._log_turn)
        orch.on_voice = self._voice_command
        if self._dashboard:
            orch.restore(self._dashboard.conversations.items())
        self._local_orch = orch
        await self._broadcast({"type": "status", "state": "active", "mode": "local"})
        if self._dashboard:
            self._spawn(self._relay_phone_audio())
        if not self._briefing_sent and get_brief_enabled():
            self._briefing_sent = True
            self._spawn(self._local_briefing())
        await orch.run()

    async def _voice_command(self, text: str) -> None:
        self._last_user_speech = time.monotonic()
        self._notices.heard_user()
        decision = self._broker.match_reply(text)
        if decision and self._broker.get_pending_approvals():
            await asyncio.to_thread(self._broker.answer_pending, decision, "voice")
            return
        await self._local_orch.handle_text(text)

    def _log_turn(self, user: str, reply: str) -> None:
        # Canonical full chat history lives in memory/rose.db via memory/conversations.py;
        # keep only the short in-memory buffer here for end-of-session summarization.
        self._session_log += [f"User: {user}", f"{self._asst_name}: {reply}"]

    async def _local_briefing(self) -> None:
        from actions.briefing_engine import get_briefing_engine
        brief = await asyncio.to_thread(get_briefing_engine().generate_morning_briefing)
        self.ui.show_content("BRIEFING", brief["text"])
        await self._broadcast({"type": "log", "speaker": "rose", "text": brief["text"], "source": "briefing"})
        self._local_orch.note(f"You gave this briefing: {brief['text'][:1500]}")
        self.speak(brief["text"].split("\n")[0])

    # ── Background work ────────────────────────────────────────────────────────

    async def _save_session_summary(self) -> None:
        """Summarise the conversation in 1-2 sentences for the next briefing."""
        log, self._session_log = self._session_log, []
        if len(log) < 3:
            return
        lang = _user_language() or "English"
        from core.ai import generate_text
        try:
            summary = await asyncio.to_thread(
                generate_text,
                f"Summarize this conversation in 1-2 sentences in {lang}. Focus on what the user did or discussed. "
                "Output only the summary:\n\n" + "\n".join(log[-40:]))
            if summary:
                save_session_summary(summary, lang)
        except Exception as e:
            print(f"[Memory] Session summary failed: {e}")

    async def _run_session_saver(self) -> None:
        """Save a summary once quiet; archive old chats and run daily 4-tier maintenance + skill audit."""
        from memory import archive
        last_maint = time.monotonic()
        while True:
            await asyncio.sleep(60)
            if len(self._session_log) >= 4 and self._quiet_for(600):
                await self._save_session_summary()
            try:
                if await asyncio.to_thread(archive.due):
                    for problem in (await asyncio.to_thread(archive.run))["problems"]:
                        self.ui.write_log(f"ERR: {problem}")
            except Exception:
                logging.getLogger(__name__).exception("The chat archive could not run. It will be tried again.")
            if time.monotonic() - last_maint >= 86400:
                await asyncio.to_thread(self._run_daily_maintenance)
                last_maint = time.monotonic()

    @staticmethod
    def _run_daily_maintenance() -> dict[str, Any]:
        """Run unified 4-tier memory pruning (`rose.db` runs/steps + JSON) and read-only skill audit."""
        from memory.memory_architecture import run_memory_maintenance
        from core.self_improvement import run_improvement_cycle

        maint = run_memory_maintenance(dry_run=False)
        audit = run_improvement_cycle(dry_run=True)
        return {"maintenance": maint, "skill_audit": audit}

    def _quiet_for(self, seconds: float) -> bool:
        """True when nobody is talking and the user has been silent for a while."""
        if self._is_speaking or get_recorder().recording or (self._local_orch and self._local_orch.is_busy):
            return False
        return (self.session or self._local_orch) is not None and time.monotonic() - self._last_user_speech >= seconds

    async def _safely(self, label: str, coro: Any) -> None:
        try:
            await coro
        except Exception as e:
            print(f"[{label}] {type(e).__name__}: {e}")

    async def _run_system_monitor(self) -> None:
        """Warn when CPU, memory, GPU or temperature stays high."""
        while True:
            await asyncio.sleep(10)
            alert = await asyncio.to_thread(self._sys_monitor.check)
            if alert and self._quiet_for(10):
                await self._safely("Monitor", self.submit(alert, "system", speak=not in_quiet_hours()))

    async def _run_background_monitor(self) -> None:
        """Check watched topics. New headlines wait and are told together, at a good moment."""
        await asyncio.sleep(300)
        next_check = 0.0
        while True:
            try:
                if time.monotonic() >= next_check:
                    next_check = time.monotonic() + 1800
                    for alert in await asyncio.to_thread(monitor_check_all):
                        self._notices.add(alert)
                if self._quiet_for(30) and (held := self._notices.take()):
                    await self.submit("\n\n".join(held) + f"\n\nTell the user about {'this' if len(held) == 1 else 'these together'} in "
                                      f"{len(held)} short sentence{'' if len(held) == 1 else 's'} in {_user_language() or 'English'}.", "system")
            except Exception as e:
                print(f"[Monitor] {e}")
            await asyncio.sleep(60)

    async def _run_update_check(self) -> None:
        """Once a day, see whether there is a newer ROSE. Only the question goes out, nothing about the user."""
        from core.app_control import look_for_update
        from memory.db import keep_note, read_note
        await asyncio.sleep(90)
        while True:
            if load_api_keys().get("update_check", True) and time.time() - read_note("update_looked", 0) > 86400:
                keep_note("update_looked", time.time())
                try:
                    if news := await asyncio.to_thread(look_for_update):
                        self._notices.add(news)
                except Exception as e:   # offline, or a copy that can't update itself
                    print(f"[Update] {e}")
            await asyncio.sleep(1800)

    async def _run_proactive_mode(self) -> None:
        """After a long silence, let the model decide whether to say something useful."""
        while True:
            await asyncio.sleep(60)
            if (not load_api_keys().get("proactive_enabled", True) or in_quiet_hours() or not self._quiet_for(0)
                    or not self._proactive.should_trigger(self._last_user_speech)):
                continue
            self._proactive.mark_triggered()
            memory, monitors = await asyncio.to_thread(lambda: (load_memory(), list_monitors()))
            prompt = self._proactive.build_prompt(memory=memory, monitors=monitors or None,
                                                  recent_turns=self._session_log[-8:] or None)
            await self._safely("Proactive", self.submit(prompt, "system"))

    def _free_for_heavy_work(self) -> bool:
        from actions.idle import IDLE_MINUTES, computer_is_idle
        return self._quiet_for(IDLE_MINUTES * 60) and computer_is_idle()

    def _on_task_due(self, prompt: str, task: Any) -> None:
        """Scheduler callback (scheduler thread)."""
        self.ui.write_log(f"SYS: Scheduled task: {prompt[:120]}")
        aloud = task.schedule_type != "idle"   # nobody is there to hear it
        self._post(self._safely("Scheduler", self.submit(
            f"[SCHEDULED TASK] The user asked for this to run now. Do it and report briefly: {prompt}", "schedule", speak=aloud)))

    # ── Dashboard and phone ────────────────────────────────────────────────────

    async def _relay_phone_audio(self) -> None:
        """Forward the phone microphone to the active engine; the PC mic pauses meanwhile."""
        while True:
            try:
                chunk = await asyncio.wait_for(self._dashboard._phone_audio_queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                self._phone_active = False
                if self._local_orch:
                    self._local_orch.phone_active = False
                continue
            self._phone_active = True
            if self._local_orch:
                self._local_orch.phone_active = True
                self._local_orch.feed_pcm16(chunk["data"])
            elif self.out_queue and not self._is_speaking and not self.ui.muted:
                self._queue_audio(chunk)

    def _on_phone_connected(self) -> None:
        self.ui.write_log("SYS: Phone connected via Remote Dashboard.")
        self.ui.notify_phone_connected()

    async def _process_dashboard_commands(self) -> None:
        while True:
            text = await self._dashboard._command_queue.get()
            for _ in range(80):   # the engine may still be starting
                if self.session or self._local_orch:
                    break
                await asyncio.sleep(0.1)
            await self._safely("Dashboard", self.submit(text))

    # ── Startup ────────────────────────────────────────────────────────────────

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._broker.add_listener(self._on_broker_event)
        try:
            from dashboard.server import DashboardServer
            self._dashboard = DashboardServer(self._dispatcher)
            self._dashboard.set_connect_callback(self._on_phone_connected)
            self._dashboard.set_reset_callback(self._switch_conversation)
            self._dashboard.set_interrupt_callback(self.interrupt)
            self._dashboard.set_leave_callback(lambda again: self._spawn(self._leave(again)))
            self._spawn(self._safely("Dashboard", self._dashboard.serve()))
            self._spawn(self._process_dashboard_commands())
        except Exception as e:
            print(f"[Dashboard] Disabled: {e}")
            self._dashboard = None

        # Run unified 4-tier memory maintenance (rose.db + JSON retention & compaction) on startup
        try:
            from memory.memory_architecture import run_memory_maintenance
            await asyncio.to_thread(run_memory_maintenance, None, False)
        except Exception as e:
            print(f"[Memory] Startup maintenance skipped: {e}")

        # Auto-detect or initialize the Obsidian vault so note search works out of the box
        try:
            from connectors.obsidian_connector import get_obsidian_connector
            await asyncio.to_thread(get_obsidian_connector().auto_setup_vault)
        except Exception as e:
            print(f"[Obsidian] Auto-setup skipped: {e}")

        from actions.task_scheduler import get_scheduler
        get_scheduler().set_callback(self._on_task_due)
        get_scheduler().set_idle_check(self._free_for_heavy_work)
        get_scheduler().start()
        for job in (self._run_system_monitor, self._run_background_monitor, self._run_proactive_mode,
                    self._run_session_saver, self._run_update_check):
            self._spawn(job())

        mode = get_mode()
        print(f"[ROSE] Mode: {mode}")
        if mode == "gemini" and cloud_allowed():
            await self._run_gemini()
        else:
            await self._run_local()

    async def _switch_conversation(self, events: list[dict[str, Any]] | None) -> bool:
        """Called with None before the conversation changes, then with its messages. False: still busy."""
        if not self._local_orch:
            return True
        if events is not None:
            self._local_orch.restore(events)
            return True
        self._local_orch.interrupt()
        for _ in range(50):   # a finishing answer must land in the old conversation
            if not self._local_orch.is_busy:
                return True
            await asyncio.sleep(0.1)
        return False


def _run_direct_skill(skill_id: str, args_json: str = "{}") -> int:
    """Execute a single catalog skill headlessly from the CLI and print its output."""
    import json
    from skills.manager import execute_skill

    try:
        kwargs = json.loads(args_json) if args_json else {}
        if not isinstance(kwargs, dict):
            print("[ROSE] --args must be a JSON object, e.g. '{\"action\":\"scan\"}'")
            return 2
    except json.JSONDecodeError as e:
        print(f"[ROSE] Invalid JSON in --args: {e}")
        return 2

    print(execute_skill(skill_id, **kwargs))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="ROSE — task-first local AI assistant")
    parser.add_argument("--headless", "--no-ui", action="store_true", dest="headless",
                        help="run without the desktop window; focus purely on task execution")
    parser.add_argument("--skill", type=str, default=None,
                        help="run one catalog skill directly from the CLI and exit (zero UI)")
    parser.add_argument("--args", type=str, default="{}",
                        help="JSON object of keyword arguments for --skill")
    parser.add_argument("--maintain", action="store_true",
                        help="run 4-tier memory maintenance + skill improvement audit and exit (zero UI)")
    parser.add_argument("--dry-run", action="store_true",
                        help="preview --maintain changes without deleting or modifying files")
    args = parser.parse_args()

    if args.skill:
        raise SystemExit(_run_direct_skill(args.skill, args.args))

    if args.maintain:
        import json
        from memory.memory_architecture import run_memory_maintenance
        from core.self_improvement import run_improvement_cycle

        report = {
            "maintenance": run_memory_maintenance(dry_run=args.dry_run),
            "skill_audit": run_improvement_cycle(dry_run=True),
        }
        print(json.dumps(report, indent=2))
        raise SystemExit(0)

    from actions.trace_logger import get_trace_logger
    from core.logs import setup_logging
    setup_logging()
    from core import extras
    from core.app_control import RESTARTED, already_running
    from core.headless_ui import HeadlessUI, open_dashboard
    restarted = RESTARTED in os.environ
    if already_running():
        print("ROSE is already running. Its dashboard is at http://localhost:8000")
        if not args.headless:
            open_dashboard(wait=5)
        return
    from core import move_in
    move_in.finish()   # before anything opens the database
    get_trace_logger().close_open_runs()
    if args.headless or not extras.have("desktop"):
        ui: Any = HeadlessUI()
        if not args.headless and not restarted:   # without the desktop window, the dashboard opens in one of its own
            threading.Thread(target=open_dashboard, daemon=True).start()
    else:
        from ui import JarvisUI
        ui = JarvisUI("face.png")

    def runner() -> None:
        ui.wait_for_api_key()
        try:
            asyncio.run(RoseApp(ui).run())
        except Exception as e:
            traceback.print_exc()
            ui.write_log(f"ERR: ROSE stopped: {e}")

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()


if __name__ == "__main__":
    main()
