"""
dashboard/server.py — ROSE's web dashboard and JSON API.

Two listeners share one app:
  http://localhost:8000    this computer only, signed in automatically
  https://<lan-ip>:8001    phones, only after Remote Control is turned on, paired
                           with a one-time key shown on this computer
Away from home, Tailscale can pass requests on to the first one. They are never
treated as local.

Every /api route needs a bearer token. Because the token travels in a header
rather than a cookie, other websites cannot forge requests. The local token is
random per run and only handed to pages opened as localhost, which also defeats
DNS rebinding. Anything Tier 2 or 3 still goes through the security broker.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import socket
import string
import time
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from core import cluster, tailscale
from dashboard.network import CERT_DIR, ensure_certificate, ensure_network_access, key_fingerprint, local_ip
from memory.config_manager import load_api_keys, update_config
from memory.conversations import Conversations
from memory.db import get_db, read_note

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).parent / "static"
UPLOADS_DIR = BASE_DIR / "uploads"
MAX_SPEECH_BYTES = 16_000 * 2 * 60   # one minute of 16 kHz speech
PORT = 8000
REMOTE_PORT = 8001
MAX_UPLOAD_MB = 500
LOGIN_ATTEMPTS, LOGIN_WINDOW = 8, 300

_KEY_CHARS = [c for c in string.ascii_uppercase + string.digits if c not in "OIL01"]
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
_STATIC = {"mic.js": "text/javascript", "fonts/bricolage.woff2": "font/woff2", "fonts/instrument.woff2": "font/woff2",
           "app.css": "text/css", "app.js": "text/javascript", "sw.js": "text/javascript",
           "manifest.webmanifest": "application/manifest+json", "icon.svg": "image/svg+xml", "scene.js": "text/javascript", "vendor/three.js": "text/javascript", "login.js": "text/javascript"}
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "connect-src 'self' ws: wss:; media-src 'self' blob:; worker-src 'self' blob:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
# Settings the dashboard may read and change, with their type. Secrets are handled apart.
_SETTINGS: dict[str, tuple[type, Any]] = {
    "chat_days": (int, 90), "assistant_name": (str, "ROSE"), "user_name": (str, ""), "city": (str, ""), "mode": (str, ""),
    "llm_provider": (str, "ollama"), "llm_url": (str, "http://localhost:11434"), "llm_model": (str, "qwen3.5:4b"),
    "llm_context": (int, 8192), "llm_thinking": (bool, False), "llm_keep_minutes": (int, 0), "embed_model": (str, ""), "image_url": (str, "http://127.0.0.1:7860"),
    "tts_engine": (str, "kokoro"), "kokoro_voice": (str, "af_heart"), "stt_model": (str, "base"), "stt_language": (str, ""), "wake_word_enabled": (bool, False),
    "morning_brief_enabled": (bool, True), "proactive_enabled": (bool, True), "learning_enabled": (bool, True),
    "update_check": (bool, True), "quiet_from": (str, ""), "quiet_to": (str, ""),
}
_CHOICES = {"mode": {"local", "gemini"}, "llm_provider": {"ollama", "openai"}, "tts_engine": {"kokoro", "edgetts", "xtts", "off"},
            "kokoro_voice": {"af_heart", "bf_emma", "am_michael", "bm_george"},
            "stt_language": {"", "en", "hi", "en+hi"}, "stt_model": {"tiny", "base", "small", "medium", "large-v3"}}


class DashboardServer:
    def __init__(self, dispatcher: Any = None) -> None:
        if dispatcher is None:
            from core.tool_dispatcher import ToolDispatcher
            dispatcher = ToolDispatcher()
        self._dispatcher = dispatcher
        self._ip = local_ip()
        self._local_token = secrets.token_urlsafe(32)
        self._tokens: set[str] = {self._local_token}
        # hash of a paired device's token -> its session tokens. Pairing survives a restart, sessions do not.
        self._devices: dict[str, set[str]] = {r["token_hash"]: set() for r in get_db().all("SELECT token_hash FROM devices")}
        self._pending_keys: dict[str, float] = {}
        self._failures: dict[str, list[float]] = {}
        self._clients: dict[WebSocket, str] = {}
        self.conversations = Conversations()
        self._thinking = False   # so a phone that joins mid-answer shows it
        self._command_queue: asyncio.Queue[str] = asyncio.Queue()
        self._phone_audio_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._connect_callback: Callable[[], None] | None = None
        self._reset_callback: Callable[[list | None], Awaitable[bool]] | None = None
        self._interrupt_callback: Callable[[], None] | None = None
        self._leave_callback: Callable[[bool], Any] | None = None
        self._remote: uvicorn.Server | None = None
        self._remote_task: asyncio.Task | None = None
        self._jobs: set[asyncio.Task] = set()
        self.app = self._build_app()

    # ── Used by main.py ──────────────────────────────────────────────────────

    def new_key(self, expiry_secs: int = 600) -> str:
        now = time.time()
        self._pending_keys = {k: v for k, v in self._pending_keys.items() if v > now}
        key = "".join(secrets.choice(_KEY_CHARS) for _ in range(8))
        self._pending_keys[key] = now + expiry_secs
        return key

    def get_url(self) -> str:
        return f"https://{self._ip}:{REMOTE_PORT}"

    def get_manual_url(self) -> str:
        return f"{self._ip}:{REMOTE_PORT}"

    def set_connect_callback(self, fn: Callable[[], None]) -> None:
        self._connect_callback = fn

    def set_reset_callback(self, fn: Callable[[list | None], Awaitable[bool]]) -> None:
        self._reset_callback = fn

    def set_interrupt_callback(self, fn: Callable[[], None]) -> None:
        self._interrupt_callback = fn

    def set_leave_callback(self, fn: Callable[[bool], Any]) -> None:
        """Called with True to start ROSE again, with False to close it."""
        self._leave_callback = fn

    async def _switch(self, change: Callable[[], bool]) -> bool:
        """Move to another conversation: finish the current answer, switch, then tell the engine and the pages."""
        if self._reset_callback and not await self._reset_callback(None):
            raise HTTPException(409, "ROSE is still busy with a step. Try again in a moment.")
        if not await asyncio.to_thread(change):
            return False
        items = self.conversations.items()
        if self._reset_callback:
            await self._reset_callback(items)
        await self.broadcast({"type": "history", "items": items})
        return True

    async def broadcast(self, msg: dict[str, Any]) -> None:
        if msg.get("type") == "thinking":
            self._thinking = bool(msg.get("on"))
        if msg.get("type") in ("log", "learned"):
            try:
                await asyncio.to_thread(self.conversations.add, msg)
            except Exception:   # a full disk must not stop the reply from showing
                logger.exception("The message could not be saved")
        for ws in list(self._clients):
            try:
                await ws.send_json(msg)
            except Exception:
                self._clients.pop(ws, None)

    # ── Sessions ─────────────────────────────────────────────────────────────

    @staticmethod
    def _is_local(req: Request) -> bool:
        host = req.headers.get("host", "").rsplit(":", 1)[0].lower()
        if any(h in req.headers for h in ("x-forwarded-for", "x-forwarded-host", "tailscale-user-login")):
            return False   # passed on by a proxy on this computer, so it came from somewhere else
        return bool(req.client) and req.client.host in ("127.0.0.1", "::1") and host in _LOCAL_HOSTS

    def _valid(self, token: str) -> bool:
        return bool(token) and any(secrets.compare_digest(token.encode(), t.encode()) for t in self._tokens)

    def _throttle(self, req: Request) -> None:
        who, now = req.client.host if req.client else "?", time.time()
        recent = [t for t in self._failures.get(who, []) if now - t < LOGIN_WINDOW]
        self._failures[who] = recent
        if len(recent) >= LOGIN_ATTEMPTS:
            raise HTTPException(429, "Too many attempts. Wait five minutes.")

    def _pair(self, req: Request, key: str) -> dict[str, str] | None:
        """Exchange a one-time key for a session and a device token."""
        self._throttle(req)
        if self._pending_keys.pop(key.strip().upper(), 0) <= time.time():
            self._failures.setdefault(req.client.host if req.client else "?", []).append(time.time())
            return None
        session, device = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._tokens.add(session)
        self._devices[_hash(device)] = {session}
        with get_db().write() as db:
            db.execute("INSERT INTO devices VALUES (?,?)", (_hash(device), time.time()))
        if self._connect_callback:
            self._connect_callback()
        return {"token": session, "device_token": device}

    # ── App ──────────────────────────────────────────────────────────────────

    def _build_app(self) -> FastAPI:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        dispatcher = self._dispatcher

        @app.middleware("http")
        async def _headers(req: Request, call_next: Callable) -> Any:
            res = await call_next(req)
            res.headers.update({"Content-Security-Policy": _CSP, "X-Content-Type-Options": "nosniff",
                                "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
            return res

        @app.exception_handler(HTTPException)
        async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
            return JSONResponse({"ok": False, "error": exc.detail}, status_code=exc.status_code)

        @app.exception_handler(Exception)
        async def _error(_: Request, exc: Exception) -> JSONResponse:
            logger.error("Request failed", exc_info=exc)
            return JSONResponse({"ok": False, "error": "Something went wrong. The app log on the Activity page has the details."}, status_code=500)

        def auth(req: Request) -> str:
            token = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not self._valid(token):
                raise HTTPException(401, "Please sign in again.")
            return token

        async def body(req: Request) -> dict[str, Any]:
            try:
                data = json.loads(await req.body() or b"{}")
            except ValueError:
                raise HTTPException(400, "The request was not valid JSON.") from None
            if not isinstance(data, dict):
                raise HTTPException(400, "Expected a JSON object.")
            return data

        async def tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
            """Run a tool for a button the user pressed: same tiers, same approvals as for the model."""
            def call() -> tuple[str, str]:
                return dispatcher.run(name, args, by_user=True), dispatcher.last_status
            message, status = await asyncio.to_thread(call)
            if status == "pending":
                message = "Waiting for your approval."
            return {"ok": status in ("ok", "pending"), "status": status, "message": message,
                    **({"error": message} if status == "error" else {})}

        api = [Depends(auth)]

        # Pages
        def page(name: str, **values: str) -> HTMLResponse:
            html = (STATIC_DIR / name).read_text(encoding="utf-8")
            for key, value in values.items():
                html = html.replace(f"__{key}__", value)
            return HTMLResponse(html)

        @app.get("/")
        async def index(req: Request) -> HTMLResponse:
            return page("app.html", LOCAL_TOKEN=self._local_token if self._is_local(req) else "")

        @app.get("/login")
        async def login_page() -> HTMLResponse:
            return page("login.html")

        @app.get("/auto-login")
        async def auto_login() -> HTMLResponse:
            return page("login.html")   # login.js reads the key from the address

        @app.get("/static/{name:path}")
        async def static_file(name: str) -> FileResponse:
            if name not in _STATIC:
                raise HTTPException(404, "Not found")
            return FileResponse(STATIC_DIR / name, media_type=_STATIC[name])

        @app.get("/sw.js")
        async def service_worker() -> FileResponse:
            return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript")

        # Signing in
        @app.post("/login")
        async def login(req: Request, data: dict = Depends(body)) -> dict:
            pair = self._pair(req, str(data.get("pin", "")))
            if not pair:
                raise HTTPException(401, "That key is wrong or has expired.")
            return {"ok": True, **pair}

        @app.post("/api/device-login")
        async def device_login(req: Request, data: dict = Depends(body)) -> dict:
            self._throttle(req)
            device = _hash(str(data.get("device_token", "")))
            if device not in self._devices:
                self._failures.setdefault(req.client.host if req.client else "?", []).append(time.time())
                raise HTTPException(401, "This device is not paired any more.")
            session = secrets.token_urlsafe(32)
            self._tokens.add(session)
            self._devices[device].add(session)
            return {"ok": True, "token": session}

        @app.post("/api/revoke-devices", dependencies=api)
        async def revoke_devices() -> dict:
            count = len(self._devices)
            gone = set().union(*self._devices.values()) if self._devices else set()
            self._tokens -= gone
            self._devices.clear()
            with get_db().write() as db:
                db.execute("DELETE FROM devices")
            update_config({"remote_enabled": None})
            if self._remote:
                self._remote.should_exit = True
                self._remote = None
            for ws, token in list(self._clients.items()):
                if token in gone:
                    self._clients.pop(ws, None)
                    await ws.close(code=4001)
            return {"ok": True, "revoked": count}

        @app.post("/api/remote", dependencies=api)
        async def remote(req: Request) -> dict:
            if not self._is_local(req):
                raise HTTPException(403, "Turn this on from the computer ROSE runs on.")
            await self.enable_remote()
            update_config({"remote_enabled": True})   # so a paired phone still connects after a restart
            return self._invite(self.get_url(), await asyncio.to_thread(key_fingerprint, CERT_DIR / "rose.crt"))

        @app.get("/api/away", dependencies=api)
        async def away_get() -> dict:
            return await asyncio.to_thread(tailscale.status, PORT)

        @app.post("/api/away", dependencies=api)
        async def away(req: Request, data: dict = Depends(body)) -> dict:
            """Reach ROSE from anywhere over the user's own Tailscale network."""
            if not self._is_local(req):
                raise HTTPException(403, "Change this on the computer ROSE runs on.")
            try:
                state = await asyncio.to_thread(tailscale.enable if data.get("on", True) else tailscale.disable, PORT)
            except RuntimeError as e:
                return {"ok": False, "error": str(e)}
            return {**state, **self._invite(state["url"])} if state["on"] else {"ok": True, **state}

        # Several computers as one
        @app.get("/api/cluster", dependencies=api)
        async def cluster_get() -> dict:
            return await asyncio.to_thread(cluster.status)

        @app.post("/api/cluster", dependencies=api)
        async def cluster_use(data: dict = Depends(body)) -> dict:
            try:
                return {"ok": True, **await asyncio.to_thread(cluster.use, str(data.get("model", "")))}
            except Exception as e:
                return {"ok": False, "error": str(e)}

        # Conversation
        @app.post("/api/command", dependencies=api)
        async def command(data: dict = Depends(body)) -> dict:
            text = str(data.get("text", "")).strip()
            if text:
                await self._command_queue.put(text[:20_000])
            return {"ok": bool(text)}

        @app.post("/api/conversation/reset", dependencies=api)
        async def reset() -> dict:
            return {"ok": await self._switch(lambda: self.conversations.start_new() or True)}

        @app.post("/api/interrupt", dependencies=api)
        async def interrupt() -> dict:
            if self._interrupt_callback:
                self._interrupt_callback()
            return {"ok": True}

        @app.get("/api/conversations", dependencies=api)
        async def conversations(q: str = "") -> dict:
            from memory import archive
            found, archived, last = await asyncio.to_thread(
                lambda: (self.conversations.search(q), archive.search(q), archive.last_report()))
            return {"conversations": found, "archived": archived, "archive": last, "chat_days": archive.chat_days()}

        @app.post("/api/conversations/{conversation_id}/pin", dependencies=api)
        async def conversation_pin(conversation_id: int, data: dict = Depends(body)) -> dict:
            return {"ok": await asyncio.to_thread(self.conversations.pin, conversation_id, bool(data.get("pinned")))}

        @app.post("/api/archives/{archive_id}/restore", dependencies=api)
        async def archive_restore(archive_id: int) -> dict:
            try:
                return {"ok": await self._switch(lambda: self.conversations.restore(archive_id))}
            except (OSError, ValueError) as e:
                raise HTTPException(409, f"That chat can't be restored: {e}.") from None

        @app.delete("/api/archives/{archive_id}", dependencies=api)
        async def archive_delete(archive_id: int) -> dict:
            from memory import archive
            return {"ok": await asyncio.to_thread(archive.delete, archive_id)}

        @app.post("/api/conversations/{conversation_id}/open", dependencies=api)
        async def conversation_open(conversation_id: int) -> dict:
            return {"ok": await self._switch(lambda: self.conversations.open(conversation_id))}

        @app.delete("/api/conversations/{conversation_id}", dependencies=api)
        async def conversation_delete(conversation_id: int) -> dict:
            if conversation_id == self.conversations.current:
                return {"ok": await self._switch(lambda: self.conversations.delete(conversation_id))}
            return {"ok": await asyncio.to_thread(self.conversations.delete, conversation_id)}

        @app.get("/api/activity", dependencies=api)
        async def activity(problems: bool = False) -> dict:
            from actions.trace_logger import get_trace_logger
            log = get_trace_logger()
            runs, report = await asyncio.to_thread(lambda: (log.get_runs(40, problems), log.report(7)))
            return {"runs": runs, "report": report}

        @app.delete("/api/activity", dependencies=api)
        async def activity_clear() -> dict:
            from actions.trace_logger import get_trace_logger
            await asyncio.to_thread(get_trace_logger().clear)
            return {"ok": True}

        @app.get("/api/logs", dependencies=api)
        async def app_log(problems: bool = False) -> dict:
            from core.logs import recent_lines
            return {"lines": await asyncio.to_thread(recent_lines, 200, problems)}

        @app.get("/api/overview", dependencies=api)
        async def overview() -> dict:
            from actions.security_broker import get_security_broker
            from core.llm_client import get_llm_provider, get_llm_settings, is_local_url, llm_headers
            from core.meeting import get_recorder
            from memory.config_manager import get_mode

            def collect() -> dict:
                import psutil
                import requests
                url, model = get_llm_settings()
                cloud = get_llm_provider() == "openai" and not is_local_url(url)
                path = "/api/tags" if get_llm_provider() == "ollama" else "/v1/models"
                try:
                    data = requests.get(url + path, timeout=4 if cloud else 2, headers=llm_headers()).json()
                    models = [m.get("name") or m.get("id") for m in data.get("models") or data.get("data") or []]
                    online = True
                except Exception:
                    models, online = [], False
                chat = [m for m in models if m and "embed" not in m]
                return {"needs_model": get_mode() == "local" and get_llm_provider() == "ollama" and not chat,
                        "mode": get_mode(), "model": model, "model_online": online, "models": models, "cloud": cloud,
                        "cpu": psutil.cpu_percent(interval=0.1), "ram": psutil.virtual_memory().percent,
                        "disk": psutil.disk_usage(str(BASE_DIR)).percent}
            return {**await asyncio.to_thread(collect), "pending": len(get_security_broker().get_pending_approvals()), "meeting": get_recorder().state(),
                    "assistant_name": load_api_keys().get("assistant_name") or "ROSE", "update": read_note("update", {}) if load_api_keys().get("update_check", True) else {}}

        # The language model on this computer
        @app.get("/api/models", dependencies=api)
        async def models_get() -> dict:
            from core.local_models import status
            return await asyncio.to_thread(status)

        @app.post("/api/models/wake", dependencies=api)
        async def models_wake() -> dict:
            """Start Ollama when it is installed but not running."""
            from core.llm_client import ensure_ollama_running
            return {"ok": True, "running": await asyncio.to_thread(ensure_ollama_running)}

        @app.post("/api/models/download", dependencies=api)
        async def models_download(data: dict = Depends(body)) -> dict:
            from core.local_models import get_download
            try:
                get_download().start(str(data.get("model") or ""))
            except (RuntimeError, ValueError) as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True}

        @app.delete("/api/models/download", dependencies=api)
        async def models_cancel() -> dict:
            from core.local_models import get_download
            get_download().cancel()
            return {"ok": True}

        # ROSE itself
        def here(req: Request) -> None:
            if not self._is_local(req):
                raise HTTPException(403, "Do this on the computer ROSE runs on.")

        def leave(again: bool) -> dict:
            if not self._leave_callback:
                raise HTTPException(409, "ROSE can't do that while it is still starting.")
            self._leave_callback(again)
            return {"ok": True}

        @app.post("/api/app/restart", dependencies=api)
        async def app_restart() -> dict:
            return leave(True)

        @app.post("/api/app/close", dependencies=[*api, Depends(here)])
        async def app_close() -> dict:
            return leave(False)

        @app.get("/api/app/move", dependencies=[*api, Depends(here)])
        async def move_get() -> dict:
            """Other ROSE folders on this computer, and how the last move went."""
            from core import move_in
            return {"ok": True, "found": await asyncio.to_thread(move_in.find_copies), "result": move_in.last_result()}

        @app.post("/api/app/move", dependencies=[*api, Depends(here)])
        async def move_post(data: dict = Depends(body)) -> dict:
            """Bring the data of another ROSE folder over. It happens while ROSE starts again."""
            from core import move_in
            try:
                await asyncio.to_thread(move_in.ask, str(data.get("folder") or ""))
            except (OSError, ValueError) as e:
                return {"ok": False, "error": str(e)}
            return leave(True)

        @app.post("/api/app/{action}", dependencies=[*api, Depends(here)])
        async def app_action(action: str) -> dict:
            from core import app_control
            try:
                if action == "check":
                    found = await asyncio.to_thread(app_control.check_update)
                    app_control.remember(found)
                    return {"ok": True, **found}
                if action == "update":
                    return {"ok": True, "message": await asyncio.to_thread(app_control.update)}
                if action == "shortcut":
                    return {"ok": True, "message": f"Saved {await asyncio.to_thread(app_control.make_shortcut)}."}
            except Exception as e:
                return {"ok": False, "error": str(e)}
            raise HTTPException(404, "Unknown action.")

        # Extra parts
        @app.get("/api/extras", dependencies=api)
        async def extras_get() -> dict:
            from core import extras
            return {"extras": await asyncio.to_thread(extras.status)}

        @app.post("/api/extras/{name}", dependencies=api)
        async def extras_add(name: str) -> dict:
            from core import extras
            try:   # a fixed list from this repository, chosen by the user, so no approval step
                await asyncio.to_thread(extras.install, name)
            except ValueError as e:
                raise HTTPException(404, str(e)) from None
            except RuntimeError as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True, "message": f"{extras.EXTRAS[name].title} is added. Start ROSE again to use it.", "restart": True}

        # Meetings
        @app.get("/api/meetings", dependencies=api)
        async def meetings() -> dict:
            from core.meeting import get_recorder, list_meetings
            return {**get_recorder().state(), "meetings": await asyncio.to_thread(list_meetings)}

        @app.get("/api/meetings/text", dependencies=api)
        async def meeting_text(name: str) -> dict:
            from core.meeting import read_meeting
            try:
                return {"ok": True, "text": await asyncio.to_thread(read_meeting, name)}
            except ValueError as e:
                raise HTTPException(404, str(e)) from None

        @app.delete("/api/meetings", dependencies=api)
        async def meeting_delete(name: str) -> dict:
            from core.meeting import delete_meeting
            try:
                return {"ok": await asyncio.to_thread(delete_meeting, name)}
            except ValueError as e:
                raise HTTPException(404, str(e)) from None

        @app.post("/api/meetings/{action}", dependencies=api)
        async def meeting_act(action: str, data: dict = Depends(body)) -> dict:
            if action not in ("start", "stop"):
                raise HTTPException(404, "Use start or stop.")
            return await tool("meeting", {"action": action, "title": str(data.get("title") or "")[:80]})

        # Study cards
        @app.get("/api/study", dependencies=api)
        async def study_get(deck: str = "") -> dict:
            from actions.study import decks, next_card
            return await asyncio.to_thread(lambda: {"decks": decks(), "card": next_card(deck)})

        @app.post("/api/study/make", dependencies=api)
        async def study_make(data: dict = Depends(body)) -> dict:
            return await tool("study", {"action": "make", "topic": str(data.get("topic") or "")[:200],
                                        "path": str(data.get("path") or ""), "count": data.get("count") or 8})

        @app.post("/api/study/answer", dependencies=api)
        async def study_answer(data: dict = Depends(body)) -> dict:
            from actions.study import answer_card
            try:
                return {"ok": True, "days": await asyncio.to_thread(answer_card, int(data.get("card") or 0), str(data.get("grade")))}
            except (TypeError, ValueError) as e:
                raise HTTPException(400, str(e)) from None

        @app.delete("/api/study", dependencies=api)
        async def study_delete(deck: str) -> dict:
            from actions.study import remove_deck
            return {"ok": await asyncio.to_thread(remove_deck, deck) > 0}

        # Voice to text
        @app.post("/api/transcribe", dependencies=api)
        async def transcribe_speech(req: Request) -> dict:
            """16 kHz mono int16 audio in, text out. Whisper runs on this computer and nothing is stored."""
            data = await req.body()
            if len(data) > MAX_SPEECH_BYTES:
                raise HTTPException(413, "Send at most a minute of speech at a time.")

            def work() -> str:
                from core.stt import transcribe
                audio = _pcm(data)
                return transcribe(audio, load_api_keys()) if len(audio) else ""
            try:
                return {"ok": True, "text": await asyncio.to_thread(work)}
            except Exception as e:
                return {"ok": False, "error": str(e)}

        @app.post("/api/voice/wake", dependencies=api)
        async def teach_wake(data: dict = Depends(body)) -> dict:
            """Learn a wake phrase from recordings (base64, 16 kHz int16). The recordings are not kept."""
            phrase, clips = str(data.get("phrase", "")).strip()[:40], data.get("recordings")
            if not re.search(r"\w{2}", phrase) or not isinstance(clips, list):
                raise HTTPException(400, "Give a phrase and some recordings of it.")

            def work() -> dict[str, Any]:
                import base64

                from core.wake_word import MAX_SAMPLES, teach
                result = teach(phrase, [_pcm(base64.b64decode(str(c))[:MAX_SPEECH_BYTES]) for c in clips[:MAX_SAMPLES]])
                update_config({"wake_phrases": [phrase], "wake_word_enabled": True})
                return result
            try:
                r = await asyncio.to_thread(work)
            except Exception as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True, **r, "message": f"Learned \u201c{phrase}\u201d. It recognised {r['recognised']} of {r['recordings']} recordings it had not seen. "
                    "Restart ROSE to use it."}

        @app.post("/api/voice/sample", dependencies=api)
        async def voice_sample(req: Request, consent: bool = False, licence: bool = False) -> dict:
            """Save the recording for a cloned voice (16 kHz int16)."""
            if not consent or not licence:
                raise HTTPException(400, "Confirm that the voice is yours or that you have permission, and accept the model's licence.")
            data = await req.body()
            if len(data) > MAX_SPEECH_BYTES:
                raise HTTPException(413, "Record at most a minute.")
            from core.tts import save_voice_sample
            try:
                seconds = await asyncio.to_thread(save_voice_sample, _pcm(data))
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            update_config({"xtts_licence_accepted": True})
            return {"ok": True, "seconds": round(seconds, 1), "message": "Voice saved. Choose \u201cMy cloned voice\u201d as the speaking voice."}

        @app.delete("/api/voice/sample", dependencies=api)
        async def voice_delete() -> dict:
            from core.tts import VOICE_SAMPLE
            VOICE_SAMPLE.unlink(missing_ok=True)
            if load_api_keys().get("tts_engine") == "xtts":
                update_config({"tts_engine": "kokoro"})
            return {"ok": True}

        # Code workspace
        @app.get("/api/workspace", dependencies=api)
        async def workspace_get() -> dict:
            from actions import coder
            return {"ok": True, "path": str(coder.workspace()),
                    "files": await asyncio.to_thread(lambda: [coder._name(p) for p in coder.files(500)])}

        @app.post("/api/workspace", dependencies=api)
        async def workspace_set(data: dict = Depends(body)) -> dict:
            from actions.coder import set_workspace
            try:
                return {"ok": True, "path": str(set_workspace(str(data.get("path", ""))))}
            except ValueError as e:
                return {"ok": False, "error": str(e)}

        @app.get("/api/workspace/file", dependencies=api)
        async def workspace_file(path: str = "") -> dict:
            from actions.coder import read_text, resolve
            try:
                return {"ok": True, "text": await asyncio.to_thread(lambda: read_text(resolve(path)))}
            except (ValueError, OSError) as e:
                return {"ok": False, "error": str(e)}

        # Files
        @app.post("/api/upload", dependencies=api)
        async def upload(file: UploadFile) -> dict:
            UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(file.filename or "upload").name).strip(". ") or "upload"
            dest, n = UPLOADS_DIR / safe, 1
            while dest.exists():
                dest, n = UPLOADS_DIR / f"{Path(safe).stem}_{n}{Path(safe).suffix}", n + 1
            size = 0
            with open(dest, "wb") as out:
                while chunk := await file.read(1 << 20):
                    size += len(chunk)
                    if size > MAX_UPLOAD_MB << 20:
                        break
                    await asyncio.to_thread(out.write, chunk)
            if size > MAX_UPLOAD_MB << 20:
                dest.unlink(missing_ok=True)
                raise HTTPException(413, f"Files can be up to {MAX_UPLOAD_MB} MB.")
            return {"ok": True, "name": dest.name, "size": size, "path": str(dest)}

        @app.get("/api/files", dependencies=api)
        async def files() -> dict:
            found = [p for p in UPLOADS_DIR.iterdir() if p.is_file()] if UPLOADS_DIR.is_dir() else []
            found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return {"files": [{"name": p.name, "size": p.stat().st_size} for p in found]}

        @app.get("/uploads/{name}", dependencies=api)
        async def download(name: str) -> FileResponse:
            path = (UPLOADS_DIR / name).resolve()
            if path.parent != UPLOADS_DIR.resolve() or not path.is_file():
                raise HTTPException(404, "Not found")
            return FileResponse(path, filename=path.name)

        # Approvals
        @app.get("/api/security/pending", dependencies=api)
        async def pending() -> dict:
            from actions.security_broker import get_security_broker
            return {"pending": get_security_broker().get_pending_approvals()}

        @app.get("/api/security/audit", dependencies=api)
        async def audit() -> dict:
            from actions.security_broker import get_security_broker
            return {"log": get_security_broker().get_audit_log(100)[::-1]}

        @app.post("/api/security/{decision}", dependencies=api)
        async def decide(decision: str, data: dict = Depends(body)) -> dict:
            from actions.security_broker import get_security_broker
            broker, action_id = get_security_broker(), str(data.get("action_id", ""))
            if decision == "reject":
                return broker.reject_action(action_id, "dashboard")
            if decision != "approve":
                raise HTTPException(404, "Not found")
            if not any(e["id"] == action_id for e in broker.get_pending_approvals()):
                return {"ok": False, "error": "That action expired or was already handled."}
            # It may run for minutes; the result arrives over the websocket.
            job = asyncio.create_task(asyncio.to_thread(broker.approve_action, action_id, "dashboard"))
            self._jobs.add(job)
            job.add_done_callback(self._jobs.discard)
            return {"ok": True, "message": "Approved. Running now."}

        # Skills and learning
        @app.get("/api/skills", dependencies=api)
        async def skills() -> dict:
            from core.agent_skills import list_agent_skills
            from actions.trace_logger import get_trace_logger
            from skills.manager import list_skills
            used = await asyncio.to_thread(get_trace_logger().skill_stats)
            return {"skills": await asyncio.to_thread(list_skills),
                    "agent_skills": [{**s, "usage": used.get(s["name"])} for s in list_agent_skills()]}

        @app.post("/api/skills/toggle", dependencies=api)
        async def skill_toggle(data: dict = Depends(body)) -> dict:
            from skills.manager import disable_skill, enable_skill
            fn = enable_skill if data.get("enabled", True) else disable_skill
            return {"ok": True, "message": fn(str(data.get("id", "")))}

        @app.post("/api/skills/execute", dependencies=api)
        async def skill_execute(data: dict = Depends(body)) -> dict:
            return await tool("run_skill", {"skill": str(data.get("id", "")), "arguments": data.get("params") or {}})

        @app.post("/api/skills/install", dependencies=api)
        async def skill_install(data: dict = Depends(body)) -> dict:
            if not str(data.get("source", "")).strip():
                raise HTTPException(400, "Enter a link or file path.")
            return await tool("install_skill", {"source": str(data["source"]).strip(), "name": data.get("name") or ""})

        @app.post("/api/skills/learn", dependencies=api)
        async def skill_learn(data: dict = Depends(body)) -> dict:
            if not str(data.get("task_description", "")).strip():
                raise HTTPException(400, "Describe what the skill should do.")
            return await tool("learn_skill", {k: str(data.get(k, "")) for k in ("task_name", "task_description")})

        @app.post("/api/agent-skills", dependencies=api)
        async def agent_skill_save(data: dict = Depends(body)) -> dict:
            from core.agent_skills import save_skill
            try:   # written by the user themselves, so no approval step
                return {"ok": True, "name": save_skill(data.get("name", ""), data.get("description", ""), data.get("instructions", ""))}
            except ValueError as e:
                raise HTTPException(400, f"Not saved: {e}.") from None

        @app.delete("/api/agent-skills/{name}", dependencies=api)
        async def agent_skill_delete(name: str) -> dict:
            from core.agent_skills import delete_skill
            return {"ok": delete_skill(name)}

        @app.get("/api/learning", dependencies=api)
        async def learning_get() -> dict:
            from core.learning import list_lessons, tool_experience
            return {"lessons": list_lessons()[::-1], "tools": tool_experience()}

        @app.post("/api/learning", dependencies=api)
        async def learning_add(data: dict = Depends(body)) -> dict:
            from core.learning import add_lesson
            return {"ok": add_lesson(str(data.get("text", ""))) is not None}

        @app.delete("/api/learning/{lesson_id}", dependencies=api)
        async def learning_delete(lesson_id: str) -> dict:
            from core.learning import delete_lesson
            return {"ok": delete_lesson(lesson_id)}

        # Automations
        @app.get("/api/scheduler/tasks", dependencies=api)
        async def tasks() -> dict:
            from actions.task_scheduler import get_scheduler
            return {"tasks": get_scheduler().list_tasks()}

        @app.post("/api/scheduler/tasks", dependencies=api)
        async def task_add(data: dict = Depends(body)) -> dict:
            from actions.task_scheduler import get_scheduler
            if not str(data.get("prompt", "")).strip():
                raise HTTPException(400, "Say what ROSE should do.")
            try:
                task = get_scheduler().add_task(str(data["prompt"]).strip(), str(data.get("schedule_type", "cron")),
                                                str(data.get("schedule_value", "")))
            except ValueError as e:
                raise HTTPException(400, f"That schedule isn't valid: {e}") from None
            return {"ok": True, "task": task}

        @app.post("/api/scheduler/tasks/{task_id}/toggle", dependencies=api)
        async def task_toggle(task_id: str, data: dict = Depends(body)) -> dict:
            from actions.task_scheduler import get_scheduler
            return {"ok": get_scheduler().toggle_task(task_id, bool(data.get("enabled")))}

        @app.delete("/api/scheduler/tasks/{task_id}", dependencies=api)
        async def task_delete(task_id: str) -> dict:
            from actions.task_scheduler import get_scheduler
            return {"ok": get_scheduler().remove_task(task_id)}

        @app.get("/api/monitors", dependencies=api)
        async def monitors() -> dict:
            from actions.background_monitor import list_monitors
            return {"monitors": list_monitors()}

        @app.post("/api/monitors", dependencies=api)
        async def monitor_change(data: dict = Depends(body)) -> dict:
            return await tool("manage_monitor", {"action": str(data.get("action", "add")), "topic": str(data.get("topic", ""))})

        # Connections
        @app.get("/api/connectors", dependencies=api)
        async def connectors() -> dict:
            from actions.mcp_client import get_mcp_client
            from connectors.connector_manager import get_connector_manager
            return {"connectors": get_connector_manager().list_connectors(), "mcp": get_mcp_client().list_servers()}

        @app.post("/api/connectors/{connector_id}/config", dependencies=api)
        async def connector_config(connector_id: str, data: dict = Depends(body)) -> dict:
            from connectors.connector_manager import get_connector_manager
            return await asyncio.to_thread(get_connector_manager().configure_connector, connector_id, data)

        @app.post("/api/connectors/{connector_id}/disconnect", dependencies=api)
        async def connector_disconnect(connector_id: str) -> dict:
            from connectors.connector_manager import get_connector_manager
            return get_connector_manager().disconnect_connector(connector_id)

        @app.get("/api/connectors/{connector_id}/items", dependencies=api)
        async def connector_items(connector_id: str) -> dict:
            from connectors.connector_manager import get_connector_manager
            return await asyncio.to_thread(get_connector_manager().fetch_data, connector_id, 10)

        @app.post("/api/mcp", dependencies=api)
        async def mcp_add(data: dict = Depends(body)) -> dict:
            import shlex
            try:
                parts = shlex.split(str(data.get("command", "")))
            except ValueError as e:
                raise HTTPException(400, f"That command isn't valid: {e}") from None
            if not parts or not str(data.get("name", "")).strip():
                raise HTTPException(400, "Enter a name and a command.")
            return await tool("mcp_add_server", {"name": str(data["name"]).strip(), "command": parts[0], "args": parts[1:]})

        @app.delete("/api/mcp/{name}", dependencies=api)
        async def mcp_remove(name: str) -> dict:
            from actions.mcp_client import get_mcp_client
            return {"ok": await asyncio.to_thread(get_mcp_client().remove_server, name)}

        # Home
        @app.get("/api/home", dependencies=api)
        async def home() -> dict:
            from actions.smart_home import list_entities
            try:
                return {"ok": True, "entities": await asyncio.to_thread(list_entities)}
            except Exception as e:
                return {"ok": False, "error": str(e), "entities": []}

        @app.post("/api/home", dependencies=api)
        async def home_control(data: dict = Depends(body)) -> dict:
            return await tool("smart_home", {k: data[k] for k in ("action", "entity", "value") if k in data})

        # Memory and knowledge
        @app.get("/api/memory", dependencies=api)
        async def memory_get() -> dict:
            from memory.memory_manager import load_memory
            return {"memory": load_memory()}

        @app.post("/api/memory", dependencies=api)
        async def memory_add(data: dict = Depends(body)) -> dict:
            from memory.memory_manager import remember
            if not str(data.get("key", "")).strip() or not str(data.get("value", "")).strip():
                raise HTTPException(400, "Enter a name and a value.")
            return {"ok": True, "message": remember(str(data["key"]).strip(), str(data["value"]), str(data.get("category", "notes")))}

        @app.delete("/api/memory/{category}/{key:path}", dependencies=api)
        async def memory_delete(category: str, key: str) -> dict:
            from memory.memory_manager import forget
            return {"ok": True, "message": forget(key, category)}

        @app.get("/api/knowledge", dependencies=api)
        async def knowledge(q: str = "") -> dict:
            from actions.local_rag import get_local_rag
            rag = await asyncio.to_thread(get_local_rag)
            return {"sources": rag.list_sources(), "results": await asyncio.to_thread(rag.query, q, 6) if q else []}

        @app.post("/api/knowledge", dependencies=api)
        async def knowledge_add(data: dict = Depends(body)) -> dict:
            from actions.local_rag import get_local_rag
            if not str(data.get("path", "")).strip():
                raise HTTPException(400, "Enter a file or folder path.")
            return await asyncio.to_thread(get_local_rag().index_path, str(data["path"]).strip())

        @app.post("/api/knowledge/remove", dependencies=api)
        async def knowledge_remove(data: dict = Depends(body)) -> dict:
            from actions.local_rag import get_local_rag
            return {"ok": get_local_rag().remove_source(str(data.get("source", "")))}

        # Activity and settings
        @app.get("/api/model_telemetry", dependencies=api)
        async def telemetry(timeframe: str = "ALL") -> dict:
            from core.model_telemetry import get_model_telemetry
            return await asyncio.to_thread(get_model_telemetry().get_telemetry_summary, timeframe)

        @app.get("/api/settings", dependencies=api)
        async def settings_get() -> dict:
            from core.tts import VOICE_SAMPLE
            from memory.config_manager import get_mode
            cfg = load_api_keys()
            out = {k: cfg.get(k, default) for k, (_, default) in _SETTINGS.items()}
            from actions.startup_manager import get_startup_manager
            return {**out, "mode": get_mode(), "autostart": get_startup_manager().is_autostart_enabled(), "gemini_key_set": bool(cfg.get("gemini_api_key")),
                    "llm_key_set": bool(cfg.get("llm_api_key")),
                    "wake_phrase": (cfg.get("wake_phrases") or [f"Hey {cfg.get('assistant_name') or 'ROSE'}"])[0],
                    "voice_sample": VOICE_SAMPLE.exists(), "remote_on": self._remote is not None, "devices": len(self._devices)}

        @app.post("/api/settings", dependencies=api)
        async def settings_post(data: dict = Depends(body)) -> dict:
            patch: dict[str, Any] = {}
            for key, value in data.items():
                if key in ("gemini_api_key", "llm_api_key"):
                    if str(value).strip():
                        patch[key] = str(value).strip()
                    continue
                if key not in _SETTINGS:
                    continue
                kind = _SETTINGS[key][0]
                try:
                    value = bool(value) if kind is bool else kind(value)
                except (TypeError, ValueError):
                    raise HTTPException(400, f"{key} has the wrong type.") from None
                if key in _CHOICES and value not in _CHOICES[key]:
                    raise HTTPException(400, f"{key} can't be '{value}'.")
                if key in ("quiet_from", "quiet_to") and value and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
                    raise HTTPException(400, "Times look like 22:30.")
                if key == "llm_keep_minutes" and not 0 <= value <= 1440:
                    raise HTTPException(400, "Choose between 0 and 1440 minutes.")
                if key == "chat_days" and not 8 <= value <= 3650:
                    raise HTTPException(400, "Choose between 8 and 3650 days.")
                if key in ("llm_url", "image_url") and not re.match(r"https?://", str(value)):
                    raise HTTPException(400, "Addresses must start with http:// or https://")
                patch[key] = value
            if patch.get("mode") == "gemini" and not (patch.get("gemini_api_key") or load_api_keys().get("gemini_api_key")):
                raise HTTPException(400, "Gemini mode needs an API key.")
            if patch.get("tts_engine") == "xtts":
                from core.tts import VOICE_SAMPLE
                if not VOICE_SAMPLE.exists():
                    raise HTTPException(400, "Record the voice to clone first, under Your own voice.")
            if "autostart" in data:
                from actions.startup_manager import get_startup_manager
                startup, on = get_startup_manager(), bool(data["autostart"])
                if on != startup.is_autostart_enabled():
                    done = startup.enable_autostart() if on else startup.disable_autostart()
                    if not done["ok"]:
                        raise HTTPException(500, done["error"])
            update_config(patch)
            restart = {"mode", "tts_engine", "kokoro_voice", "stt_model", "stt_language", "wake_word_enabled", "gemini_api_key", "assistant_name"} & patch.keys()
            return {"ok": True, "restart": bool(restart)}

        # Live connections. Browsers can't set headers here, so the token is the first message.
        async def ws_auth(ws: WebSocket) -> str | None:
            await ws.accept()
            try:
                token = str((await asyncio.wait_for(ws.receive_json(), 10)).get("token", ""))
            except Exception:
                token = ""
            if self._valid(token):
                return token
            try:
                await ws.close(code=4001)
            except RuntimeError:
                pass
            return None

        @app.websocket("/ws")
        async def ws_main(ws: WebSocket) -> None:
            token = await ws_auth(ws)
            if not token:
                return
            try:
                await ws.send_json({"type": "history", "items": self.conversations.items()})
                self._clients[ws] = token
                if self._thinking:
                    await ws.send_json({"type": "thinking", "on": True})
                while True:
                    data = await ws.receive_json()
                    text = str(data.get("text", "")).strip()
                    if data.get("type") == "command" and text:
                        await self._command_queue.put(text[:20_000])
            except (WebSocketDisconnect, ValueError, RuntimeError):
                pass
            finally:
                self._clients.pop(ws, None)

        @app.websocket("/ws/phone-audio")
        async def ws_audio(ws: WebSocket) -> None:
            if not await ws_auth(ws):
                return
            try:
                while True:
                    data = await ws.receive_bytes()
                    try:
                        self._phone_audio_queue.put_nowait({"data": data, "mime_type": "audio/pcm"})
                    except asyncio.QueueFull:
                        pass   # drop a frame rather than fall behind
            except (WebSocketDisconnect, KeyError, RuntimeError):
                pass

        return app

    # ── Serving ──────────────────────────────────────────────────────────────

    def _invite(self, url: str, fingerprint: str = "") -> dict[str, Any]:
        """A one-time key as a web link and as a link for the phone app, which also carries the key to trust."""
        key = self.new_key()
        app_link = f"rose://pair?url={quote(url, safe='')}&key={key}" + (f"&pin={fingerprint}" if fingerprint else "")
        return {"ok": True, "url": url, "key": key, "qr": _qr_svg(f"{url}/auto-login#{key}"),
                "app_link": app_link, "app_qr": _qr_svg(app_link)}

    async def enable_remote(self) -> None:
        """Start the encrypted listener for phones on the same network."""
        if self._remote_task and not self._remote_task.done():
            return
        self._ip = local_ip()
        cert, key = await asyncio.to_thread(ensure_certificate, self._ip)
        self._remote = uvicorn.Server(uvicorn.Config(
            self.app, host="0.0.0.0", port=REMOTE_PORT, log_level="warning", ssl_certfile=str(cert), ssl_keyfile=str(key)))
        self._remote_task = asyncio.create_task(self._guard(self._remote))
        asyncio.get_running_loop().run_in_executor(None, ensure_network_access, REMOTE_PORT)
        for _ in range(50):
            if self._remote.started:
                print(f"[Dashboard] Remote access: {self.get_url()}")
                return
            if self._remote_task.done():
                break
            await asyncio.sleep(0.1)
        self._remote = None
        raise RuntimeError(f"port {REMOTE_PORT} is not available")

    @staticmethod
    async def _guard(server: uvicorn.Server) -> None:
        """Open the port first: uvicorn would exit the whole process if it is taken."""
        server.install_signal_handlers = lambda: None   # type: ignore[method-assign]
        try:
            sock = socket.create_server((server.config.host, server.config.port))
        except OSError as e:
            print(f"[Dashboard] Port {server.config.port} is not available: {e}")
            return
        await server.serve(sockets=[sock])

    async def serve(self) -> None:
        print(f"[Dashboard] http://localhost:{PORT}")
        if self._devices and load_api_keys().get("remote_enabled"):
            try:
                await self.enable_remote()
            except RuntimeError as e:
                print(f"[Dashboard] Phones can't connect: {e}")
        await self._guard(uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=PORT, log_level="warning")))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _pcm(data: bytes) -> Any:
    import numpy as np
    return np.frombuffer(data[:len(data) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0


def _qr_svg(text: str) -> str:
    try:
        import qrcode
        import qrcode.image.svg
        return qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2).to_string(encoding="unicode")
    except Exception:
        return ""
