"""
core/capability_router.py — ROSE Semantic Intent Interpreter & Capability Router

Transforms user natural language in any language (English, Hindi, Turkish, Telugu, etc.)
into structured semantic intents:
    (Intent, TargetType, Target, Params)
and dispatches them to concrete underlying OS, file, browser, or hardware capabilities.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


@dataclass
class SemanticRequest:
    intent: str               # "launch" | "open" | "close" | "create" | "delete" | "list" | "read" | "write" | "set" | "increase" | "decrease" | "mute" | "unmute" | "screenshot" | "lock" | "restart" | "shutdown" | "search"
    target_type: str          # "application" | "folder" | "file" | "system_volume" | "app_volume" | "browser_tab_volume" | "brightness" | "network_wifi" | "network_bluetooth" | "browser_url" | "window" | "unknown"
    target: str = ""          # Name, path, or key value (e.g. "Brave", "MSN", "chrome.exe")
    params: dict[str, Any] = field(default_factory=dict)
    raw_utterance: str = ""
    language: str = "en"

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "target_type": self.target_type,
            "target": self.target,
            "params": self.params,
            "raw_utterance": self.raw_utterance,
        }


class CapabilityRouter:
    """Semantic Interpreter and Dispatched Capability Engine for Project ROSE."""

    def __init__(self) -> None:
        self._handlers: dict[tuple[str, str], Callable[..., str]] = {}
        self._register_default_capabilities()

    def register(self, intent: str, target_type: str, handler: Callable[..., str]) -> None:
        """Register a concrete capability handler for (intent, target_type)."""
        self._handlers[(intent.lower(), target_type.lower())] = handler

    def _register_default_capabilities(self) -> None:
        """Wires up core ROSE capabilities."""
        # 1. Applications & Self
        self.register("launch", "application", self._exec_open_app)
        self.register("open", "application", self._exec_open_app)
        self.register("close", "application", self._exec_close_app)
        self.register("shutdown", "ROSE_self", self._exec_shutdown_rose)

        # 2. Folders & Files
        self.register("open", "folder", self._exec_open_folder)
        self.register("close", "folder", self._exec_close_folder)
        self.register("list", "folder", self._exec_list_folder)
        self.register("create", "folder", self._exec_create_folder)
        self.register("create", "file", self._exec_create_file)
        self.register("delete", "folder", self._exec_delete_path)
        self.register("delete", "file", self._exec_delete_path)
        self.register("read", "file", self._exec_read_file)

        # 3. Audio & Volume
        self.register("set", "system_volume", self._exec_volume_set)
        self.register("increase", "system_volume", self._exec_volume_up)
        self.register("decrease", "system_volume", self._exec_volume_down)
        self.register("mute", "system_volume", self._exec_volume_mute)
        self.register("unmute", "system_volume", self._exec_volume_mute)
        self.register("set", "app_volume", self._exec_app_volume_set)
        self.register("set", "browser_tab_volume", self._exec_app_volume_set)

        # 4. Display & Brightness
        self.register("set", "brightness", self._exec_brightness_set)
        self.register("increase", "brightness", self._exec_brightness_up)
        self.register("decrease", "brightness", self._exec_brightness_down)

        # 5. System Controls & Browser
        self.register("close", "browser_tab", self._exec_close_tab)
        self.register("screenshot", "screen", self._exec_screenshot)
        self.register("lock", "screen", self._exec_lock_screen)
        self.register("restart", "computer", self._exec_restart)
        self.register("shutdown", "computer", self._exec_shutdown)

        # 6. Web & News Search
        self.register("search_news", "topic", self._exec_search_news)
        self.register("search_news", "unknown", self._exec_search_news)
        self.register("search", "web", self._exec_search_web)

    # ── Fast-path Rule-Based Semantic Extraction ──────────────────────────────

    def interpret_rule_based(self, utterance: str) -> Optional[SemanticRequest]:
        """Ultra-fast regex & keyword extraction for common multilingual phrases."""
        text = str(utterance or "").strip().rstrip(".!?").strip()
        lower = text.lower()

        # Extract percentage/numbers if present
        val_match = re.search(r"(\d{1,3})\s*(?:%|percent)?", lower)
        val = int(val_match.group(1)) if val_match else 50

        # --- Audio & Volume ---
        # "Set current tab volume to 50%", "tab volume 80%", "make tab quieter"
        if any(w in lower for w in ("tab", "browser", "chrome", "edge", "firefox", "spotify")) and any(w in lower for w in ("volume", "sound", "awaz", "aawaz")):
            if any(w in lower for w in ("down", "decrease", "lower", "quieter", "kam karo", "kam")):
                return SemanticRequest("decrease", "browser_tab_volume", target="browser", params={"value": val}, raw_utterance=text)
            elif any(w in lower for w in ("up", "increase", "raise", "louder", "tez karo", "badhao")):
                return SemanticRequest("increase", "browser_tab_volume", target="browser", params={"value": val}, raw_utterance=text)
            return SemanticRequest("set", "browser_tab_volume", target="browser", params={"value": val}, raw_utterance=text)

        # Master volume
        if any(w in lower for w in ("volume", "sound", "awaz", "aawaz", "ses")):
            if any(w in lower for w in ("mute", "silent", "shant", "band karo", "sessiz")):
                return SemanticRequest("mute", "system_volume", raw_utterance=text)
            if any(w in lower for w in ("unmute", "un-mute")):
                return SemanticRequest("unmute", "system_volume", raw_utterance=text)
            if any(w in lower for w in ("up", "increase", "raise", "louder", "tez", "badhao", "arttir", "yukselt")):
                return SemanticRequest("increase", "system_volume", params={"step": 10}, raw_utterance=text)
            if any(w in lower for w in ("down", "decrease", "lower", "quieter", "kam", "ghatao", "azalt", "dusur")):
                return SemanticRequest("decrease", "system_volume", params={"step": 10}, raw_utterance=text)
            return SemanticRequest("set", "system_volume", params={"value": val}, raw_utterance=text)

        # --- Brightness ---
        if any(w in lower for w in ("brightness", "parlaklik", "roshni")):
            if any(w in lower for w in ("up", "increase", "raise", "brighter", "tez", "badhao", "arttir")):
                return SemanticRequest("increase", "brightness", params={"step": 10}, raw_utterance=text)
            if any(w in lower for w in ("down", "decrease", "lower", "dim", "kam", "azalt")):
                return SemanticRequest("decrease", "brightness", params={"step": 10}, raw_utterance=text)
            return SemanticRequest("set", "brightness", params={"value": val}, raw_utterance=text)

        # --- Contextual Pronouns: "Close it", "Open it", "Close this", "Open that" ---
        from core.app_resolver import get_execution_context, ROSEIdentity
        ctx = get_execution_context()

        # Check for explicit ROSE self-shutdown
        if any(w in lower for w in ("exit rose", "close rose", "quit rose", "stop rose", "quit yourself", "exit yourself")):
            return SemanticRequest("shutdown", "ROSE_self", target="ROSE", raw_utterance=text)

        # Contextual close: "Close it", "Close this", "Close that"
        if lower in ("close it", "close this", "close that", "band karo ise", "ise band karo", "kapat"):
            resolved_target, resolved_type = ctx.resolve_pronoun("it")
            if resolved_type == "folder":
                return SemanticRequest("close", "folder", target=resolved_target, raw_utterance=text)
            return SemanticRequest("close", "application", target=resolved_target, raw_utterance=text)

        # Contextual open: "Open it", "Open this", "Open that", "Launch it"
        if lower in ("open it", "open this", "open that", "launch it", "ise kholo", "ac bunu"):
            resolved_target, resolved_type = ctx.resolve_pronoun("it")
            if resolved_type == "folder":
                return SemanticRequest("open", "folder", target=resolved_target, raw_utterance=text)
            return SemanticRequest("launch", "application", target=resolved_target, raw_utterance=text)

        # --- Browser Tab Operations ---
        if any(w in lower for w in ("close this tab", "close tab", "close current tab", "tab band karo", "sekmeyi kapat")):
            return SemanticRequest("close", "browser_tab", target="current", raw_utterance=text)

        # --- Applications & Folders Close ---
        # "Close the MSN folder", "Close folder XYZ"
        close_folder_match = re.search(r"^(?:close|shut|exit|band karo|kapat)\s+(?:the\s+)?(?:folder\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+folder|\s+klasoru|\s+directory)?$", lower)
        if "folder" in lower or "klasor" in lower or "directory" in lower:
            if any(w in lower for w in ("close", "shut", "exit", "band karo", "kapat")):
                target = close_folder_match.group(1).strip() if close_folder_match else "desktop"
                target = re.sub(r"^(?:the\s+|folder\s+)", "", target).strip()
                return SemanticRequest("close", "folder", target=target, raw_utterance=text)

        # "Close Settings", "Close Brave", "Close Chrome", "Close Calculator", "Settings band karo", "Chrome kapat"
        close_app_match = re.search(r"^(?:close|shut|exit|stop|terminate|kill|band karo|kapat)\s+(?:the\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+app|\s+application)?$", lower)
        if close_app_match:
            app_target = close_app_match.group(1).strip()
            if ROSEIdentity.is_rose_target_name(app_target):
                return SemanticRequest("shutdown", "ROSE_self", target="ROSE", raw_utterance=text)
            return SemanticRequest("close", "application", target=app_target, raw_utterance=text)

        # Reverse close format: "Settings band karo", "Chrome close karo", "Calculator kapat"
        close_rev = re.search(r"^([a-zA-Z0-9_\-\.\s]+)\s+(?:band karo|close karo|kapat|shut karo)$", lower)
        if close_rev:
            app_target = close_rev.group(1).strip()
            if ROSEIdentity.is_rose_target_name(app_target):
                return SemanticRequest("shutdown", "ROSE_self", target="ROSE", raw_utterance=text)
            return SemanticRequest("close", "application", target=app_target, raw_utterance=text)

        # --- Folder & Directory Operations ---
        # 1. Listing folder contents: "Show what's inside MSN", "What's in MSN?", "List MSN", "Show files in MSN"
        if any(w in lower for w in ("inside", "contents", "what's in", "whats in", "files in", "kya hai", "listele")) or lower.startswith("list "):
            m = re.search(r"(?:inside|in|list)\s+(?:the\s+)?(?:folder\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+folder)?$", lower)
            target = m.group(1).strip() if m else "desktop"
            target = re.sub(r"^(?:the\s+|folder\s+)", "", target).strip()
            return SemanticRequest("list", "folder", target=target, raw_utterance=text)

        # 2. Creating folder: "Make me a folder called ROSE", "create a folder called MSN", "create folder XYZ"
        if any(w in lower for w in ("create folder", "make folder", "new folder", "folder banao", "klasor olustur", "folder called")):
            m = re.search(r"(?:called|named|folder)\s+([a-zA-Z0-9_\-\.\s]+)$", lower)
            raw_t = m.group(1).strip() if m else "New_Folder"
            raw_t = re.sub(r"^(?:a\s+)?(?:folder\s+)?(?:called\s+|named\s+)", "", raw_t).strip()
            return SemanticRequest("create", "folder", target=raw_t.capitalize(), raw_utterance=text)

        # 3. Opening folder: "Open the MSN folder", "Bring up the ROSE folder", "open desktop"
        if "folder" in lower or "klasor" in lower or "directory" in lower or any(lower.endswith(w) for w in ("desktop", "downloads", "documents", "pictures", "music", "videos")):
            folder_match = re.search(r"(?:open|start|launch|bring up|go to|show|dikhao|kholo|ac)\s+(?:the\s+)?(?:folder\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+folder|\s+klasoru|\s+directory)?$", lower)
            target = folder_match.group(1).strip() if folder_match else "desktop"
            target = re.sub(r"^(?:the\s+|folder\s+)", "", target).strip()
            return SemanticRequest("open", "folder", target=target, raw_utterance=text)

        # --- Applications Launch ---
        # "Start Brave", "Run Chrome", "Launch VS Code", "Chrome kholo", "Brave chalao", "Spotify baslat"
        app_match = re.search(r"^(?:open|start|launch|run|begin|fire up|bring up|kholo|chalao|baslat|ac)\s+([a-zA-Z0-9_\-\.\s]+)$", lower)
        if app_match:
            app_target = app_match.group(1).strip()
            return SemanticRequest("launch", "application", target=app_target, raw_utterance=text)

        # Reverse order: "Chrome kholo", "Spotify open karo"
        app_rev = re.search(r"^([a-zA-Z0-9_\-\.\s]+)\s+(?:kholo|chalao|baslat|start karo|open karo)$", lower)
        if app_rev:
            return SemanticRequest("launch", "application", target=app_rev.group(1).strip(), raw_utterance=text)

        # --- News & Web Search ---
        # "Search the latest news about AI", "What's the latest NVIDIA news?", "Find today's NVIDIA updates", "Search today's agriculture news"
        if "news" in lower or "haber" in lower or any(w in lower for w in ("latest developments", "updates on", "happening with")):
            clean_topic = lower
            for prefix in ("search the latest news about", "search latest news about", "search news about", "search news on", "search today's news about", "what's the latest news about", "whats the latest news about", "find today's updates on", "find latest news on", "look up recent news about", "search", "find", "what's the latest", "whats the latest", "what is the latest"):
                if clean_topic.startswith(prefix):
                    clean_topic = clean_topic[len(prefix):].strip()
            clean_topic = re.sub(r"\s+(?:news|updates|developments|haberleri)$", "", clean_topic).strip()
            clean_topic = re.sub(r"^(?:about|on|for|the|todays|today's)\s+", "", clean_topic).strip()
            return SemanticRequest("search_news", "topic", target=clean_topic or "top world news", params={"time_range": "latest"}, raw_utterance=text)

        # --- Screen / System Actions ---
        if any(w in lower for w in ("screenshot", "screen capture", "ekran goruntusu")):
            return SemanticRequest("screenshot", "screen", raw_utterance=text)
        if any(w in lower for w in ("lock screen", "lock computer", "ekrani kilitle")):
            return SemanticRequest("lock", "screen", raw_utterance=text)

        return None

    # ── LLM-Powered Semantic Interpretation Fallback ──────────────────────────

    def interpret(self, utterance_or_dict: Any) -> SemanticRequest:
        """Interprets raw utterance or parameter dict into a normalized SemanticRequest."""
        if isinstance(utterance_or_dict, dict):
            # Already structured params passed in
            action = utterance_or_dict.get("action", "")
            desc = utterance_or_dict.get("description", "")
            val = utterance_or_dict.get("value")
            raw = desc or action
            req = self.interpret_rule_based(raw)
            if req:
                if val is not None:
                    req.params["value"] = val
                return req
            return SemanticRequest(
                intent=action or "unknown",
                target_type=utterance_or_dict.get("target_type", "unknown"),
                target=str(utterance_or_dict.get("target", utterance_or_dict.get("name", ""))),
                params=utterance_or_dict,
                raw_utterance=str(raw),
            )

        utterance = str(utterance_or_dict).strip()

        # 1. Fast rule-based semantic parser
        req = self.interpret_rule_based(utterance)
        if req:
            return req

        # 2. LLM Semantic Decomposition
        prompt = f"""You are the ROSE Semantic Intent Interpreter.
Decompose the user's natural language request (in ANY language) into a semantic capability representation.

USER UTTERANCE: "{utterance}"

ALLOWED INTENTS:
launch, open, close, create, delete, list, read, write, set, increase, decrease, mute, unmute, screenshot, lock, restart, shutdown, search_news, search, unknown

ALLOWED TARGET TYPES:
application, folder, file, system_volume, app_volume, browser_tab_volume, brightness, network_wifi, network_bluetooth, browser_url, screen, computer, topic, unknown

Respond ONLY with valid JSON:
{{
  "intent": "<intent>",
  "target_type": "<target_type>",
  "target": "<target_name_or_path>",
  "value": <numeric_value_or_null>
}}"""

        try:
            from core.llm_client import call_llm_text
            raw_json = call_llm_text(prompt, timeout=10)
            raw_json = re.sub(r"```(?:json)?", "", raw_json).strip().rstrip("`").strip()
            data = json.loads(raw_json)
            return SemanticRequest(
                intent=data.get("intent", "unknown"),
                target_type=data.get("target_type", "unknown"),
                target=data.get("target", ""),
                params={"value": data.get("value")} if data.get("value") is not None else {},
                raw_utterance=utterance,
            )
        except Exception as e:
            logger.warning(f"Semantic LLM interpretation fallback: {e}")
            return SemanticRequest(intent="unknown", target_type="unknown", target=utterance, raw_utterance=utterance)

    # ── Dispatcher & Execution ────────────────────────────────────────────────

    def execute(self, req: SemanticRequest) -> str:
        """Routes a SemanticRequest to its concrete capability handler."""
        key = (req.intent.lower(), req.target_type.lower())
        logger.info(f"[CapabilityRouter] Routing semantic request: {key} (target='{req.target}', params={req.params})")

        handler = self._handlers.get(key)
        if handler:
            return self._gated(handler, req)

        # Fallback intent matching
        for (i, t), h in self._handlers.items():
            if i == req.intent.lower() and (t == req.target_type.lower() or req.target_type in ("unknown", "topic")):
                return self._gated(h, req)

        # Unknown capability: Hand off to Autonomous Skill Synthesizer / User Prompt
        return f"ROSE does not currently have a capability for '{req.intent} {req.target_type}'. Would you like me to research and learn this skill?"

    _READ_ONLY = {"list", "read", "search", "search_news"}
    _REVERSIBLE = {"launch", "open", "set", "increase", "decrease", "mute", "unmute", "screenshot", "lock"}

    def _gated(self, handler: Callable[..., str], req: SemanticRequest) -> str:
        """Run a handler through the security broker; anything not known to be harmless waits for approval."""
        from actions.security_broker import get_security_broker
        intent = req.intent.lower()
        # tool names the broker already ranks: Tier 0, Tier 1, and Tier 2 for the rest
        tool = "web_search" if intent in self._READ_ONLY else "open_app" if intent in self._REVERSIBLE else "delete_file"
        res = get_security_broker().request_execution(
            tool, f"{req.intent} {req.target or req.target_type}", {"target": req.target}, lambda: handler(req))
        if res["status"] == "pending_approval":
            return f"Waiting for your approval: {req.intent} {req.target or req.target_type}."
        return str(res.get("result") or res.get("error") or "Done.")

    # ── Concrete Capability Executions ────────────────────────────────────────

    def _exec_open_app(self, req: SemanticRequest) -> str:
        from core.app_resolver import AppController
        res = AppController.launch(req.target)
        return res.get("message", f"Opened {req.target}.")

    def _exec_close_app(self, req: SemanticRequest) -> str:
        from core.app_resolver import AppController
        res = AppController.close(req.target)
        return res.get("message", f"Closed {req.target}.")

    def _exec_open_folder(self, req: SemanticRequest) -> str:
        from actions.file_controller import open_folder
        from core.app_resolver import get_execution_context
        get_execution_context().record(action="open", target=req.target, target_type="folder")
        return open_folder(req.target or "desktop")

    def _exec_close_folder(self, req: SemanticRequest) -> str:
        from core.app_resolver import AppController
        res = AppController.close_folder(req.target or "desktop")
        return res.get("message", f"Closed {req.target} folder.")

    def _exec_close_tab(self, req: SemanticRequest) -> str:
        from actions.computer_settings import close_tab
        close_tab()
        return "Closed active browser tab."

    def _exec_shutdown_rose(self, req: SemanticRequest) -> str:
        from core.app_resolver import AppController
        return AppController.exit_rose()

    def _exec_list_folder(self, req: SemanticRequest) -> str:
        from actions.file_controller import list_files
        return list_files(req.target or "desktop")

    def _exec_create_folder(self, req: SemanticRequest) -> str:
        from actions.file_controller import create_folder
        return create_folder(path="desktop", name=req.target)

    def _exec_create_file(self, req: SemanticRequest) -> str:
        from actions.file_controller import create_file
        content = req.params.get("content", "")
        return create_file(path="desktop", name=req.target, content=content)

    def _exec_delete_path(self, req: SemanticRequest) -> str:
        from actions.file_controller import delete_file
        return delete_file(path="desktop", name=req.target)

    def _exec_read_file(self, req: SemanticRequest) -> str:
        from actions.file_controller import read_file
        return read_file(path="desktop", name=req.target)

    def _exec_volume_set(self, req: SemanticRequest) -> str:
        from actions.computer_settings import volume_set
        val = int(req.params.get("value", 50))
        volume_set(val)
        return f"Volume set to {val}%."

    def _exec_volume_up(self, req: SemanticRequest) -> str:
        from actions.computer_settings import volume_up
        step = int(req.params.get("step", 10))
        volume_up(step)
        return "Volume increased."

    def _exec_volume_down(self, req: SemanticRequest) -> str:
        from actions.computer_settings import volume_down
        step = int(req.params.get("step", 10))
        volume_down(step)
        return "Volume decreased."

    def _exec_volume_mute(self, req: SemanticRequest) -> str:
        from actions.computer_settings import volume_mute
        volume_mute()
        return "Mute toggled."

    def _exec_app_volume_set(self, req: SemanticRequest) -> str:
        from actions.computer_settings import app_volume_set
        val = int(req.params.get("value", 50))
        return app_volume_set(req.target or "browser", val)

    def _exec_brightness_set(self, req: SemanticRequest) -> str:
        from actions.computer_settings import brightness_set
        val = int(req.params.get("value", 50))
        brightness_set(val)
        return f"Brightness set to {val}%."

    def _exec_brightness_up(self, req: SemanticRequest) -> str:
        from actions.computer_settings import brightness_up
        brightness_up()
        return "Brightness increased."

    def _exec_brightness_down(self, req: SemanticRequest) -> str:
        from actions.computer_settings import brightness_down
        brightness_down()
        return "Brightness decreased."

    def _exec_screenshot(self, req: SemanticRequest) -> str:
        from actions.computer_settings import take_screenshot
        return take_screenshot()

    def _exec_lock_screen(self, req: SemanticRequest) -> str:
        from actions.computer_settings import lock_screen
        return lock_screen()

    def _exec_restart(self, req: SemanticRequest) -> str:
        from actions.computer_settings import restart_computer
        return restart_computer()

    def _exec_shutdown(self, req: SemanticRequest) -> str:
        from actions.computer_settings import shutdown_computer
        return shutdown_computer()

    def _exec_search_news(self, req: SemanticRequest) -> str:
        from actions.web_search import web_search
        return web_search({"mode": "news", "query": req.target})

    def _exec_search_web(self, req: SemanticRequest) -> str:
        from actions.web_search import web_search
        return web_search({"mode": "search", "query": req.target})


_router = CapabilityRouter()


def get_capability_router() -> CapabilityRouter:
    """Singleton getter for the ROSE Capability Router."""
    return _router


def route_user_request(utterance_or_params: Any) -> str:
    """Main entrypoint for evaluating and executing a natural language request."""
    router = get_capability_router()

    if isinstance(utterance_or_params, str):
        text = utterance_or_params.strip()
        # Check for multi-step chained requests
        if any(sep in text.lower() for sep in (", and then ", ", and ", " and then ", " then ", "; ")):
            parts = re.split(r",\s*and\s+then\s+|,?\s*and\s+then\s+|,?\s*then\s+|,\s*and\s+|;\s*", text, flags=re.IGNORECASE)
            results = []
            for part in parts:
                p_clean = part.strip()
                if p_clean:
                    sem_req = router.interpret(p_clean)
                    res = router.execute(sem_req)
                    results.append(res)
            return " ".join(results)

    semantic_req = router.interpret(utterance_or_params)
    return router.execute(semantic_req)
