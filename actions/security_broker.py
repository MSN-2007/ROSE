"""
actions/security_broker.py — ROSE Security Broker

Enforces Tier 0-3 security policies per STANDARDS.md.
Logs all actions and manages pending confirmation approvals.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Callable

from memory.db import get_db

logger = logging.getLogger(__name__)

_lock = threading.RLock()

PENDING_TTL_SEC = 900   # an approval nobody answers expires instead of lingering
_SECRET_KEY = re.compile(r"(?:pass(?:word)?|secret|token|api_?key|otp|cvv|card_?number)|(?:pin$)", re.I)


def redact(value: Any) -> Any:
    """Copy of `value` with credential-looking fields masked, for logs and previews."""
    if isinstance(value, dict):
        return {k: "•••" if _SECRET_KEY.search(str(k)) and v else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


@dataclass
class ActionLogEntry:
    id: str
    tool_name: str
    tier: int  # 0, 1, 2, 3
    description: str
    parameters: dict[str, Any]
    status: str  # "executed" | "pending" | "approved" | "failed" | "rejected" | "expired" | "dry_run"
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    confirmed_by: str | None = None
    preview: dict[str, Any] | None = None  # Interactive Preview payload for Web HUD
    spoken_summary: str | None = None      # Natural voice synopsis for audio review

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SecurityBroker:
    """Classifies actions by Tier and manages confirmations and audit logs."""

    # ── Complete ROSE tool tier registry ────────────────────────────────────
    # TIER 0 — Read-only, instant, no side effects
    # TIER 1 — Reversible writes, no confirmation needed
    # TIER 2 — Meaningful system changes, requires user confirmation
    # TIER 3 — Critical/external/financial, requires explicit OTP + approval
    TOOL_TIERS: dict[str, int] = {
        # ── TIER 0: Read-only ────────────────────────────────────────────────
        "read_file":              0,
        "list_code":              0,
        "read_code":              0,
        "search_code":            0,
        "system_status":          0,
        "get_system_status":      0,
        "weather_action":         0,
        "weather_report":         0,
        "web_search":             0,
        "screen_process":         0,   # read-only capture
        "youtube_video":          0,   # info/trending/summarise modes
        "flight_finder":          0,
        "file_processor":         0,   # read/analyse only
        "manage_monitor":         0,   # list only
        "list_skills":            0,
        "use_skill":              0,
        "list_mcp_tools":         0,
        "deep_research":          0,
        "knowledge_search":       0,
        "recall_chats":           0,
        "ocr":                    0,
        "daily_briefing":         0,
        "activity_report":        0,
        "read_connector":         0,
        # Skills (all read-only)
        "calculator":             0,
        "unit_converter":         0,
        "arxiv_search":           0,
        "crypto_tracker":         0,
        "datasheet_reader":       0,
        "mckinsey_report_analyzer": 0,
        "paper_analyzer":         0,
        "speedtest_runner":       0,
        "pdf_summarizer":         0,
        "github_manager":         0,   # read mode; write mode → Tier 2
        "hardware_controller":    0,   # scan/inspect/generate_code; command → Tier 2
        "ram_optimizer":          0,   # analyze/prioritize/kill_plan; kill → Tier 2
        "model_selector":         0,   # probe/select/matrix (read-only)
        "memory_maintenance":     0,   # policy/dry-run default; pruning is Tier 1 local maintenance
        "skill_evolver":          0,   # health/cycle/dry-run; live promotion → Tier 2
        "obsidian_search":        0,   # local vault search/read/list/setup/daily
        "messaging_hub":          0,   # status/fetch/draft; send → Tier 2 via connector broker

        # ── TIER 1: Reversible writes ────────────────────────────────────────
        "create_file":            1,
        "save_memory":            1,
        "forget_memory":          1,
        "learn_lesson":           1,
        "knowledge_index":        1,
        "generate_image":         1,
        "reminder":               1,
        "schedule_task":          1,
        "open_app":               1,
        "close_camera":           1,
        "youtube_video_play":     1,   # plays video (reversible)
        "browser_control":        1,   # navigation/search; form submission → Tier 2
        "desktop_control":        1,   # wallpaper / organize (reversible)
        "file_controller_read":   1,   # create/read actions
        "system_backup":          1,   # writes to backups/ only
        "computer_settings":      1,   # volume / brightness (non-destructive)

        # ── TIER 2: System changes — confirmation required ────────────────────
        "delete_file":            2,
        "install_skill":          2,   # third-party code
        "learn_skill":            2,   # generated code
        "create_skill":           2,   # saved instructions steer later behaviour
        "mcp_tool":               2,   # arbitrary external tool
        "mcp_add_server":         2,   # registers a command to run
        "run_shell":              2,
        "system_power":           2,
        "execute_script":         2,
        "file_controller":        2,   # delete/move/overwrite actions
        "send_message":           2,   # external communication
        "send_connector_message": 2,   # external Slack/Telegram/WhatsApp message
        "computer_control":       2,   # mouse/keyboard automation
        "write_code":             2,   # a new file inside the workspace → Tier 1
        "write_3d_page":          2,   # the same rule as write_code
        "edit_code":              2,
        "sort_files":             2,   # moves files; planning → Tier 0
        "meeting":                2,   # records people; stop, status and list → lower
        "money":                  2,   # Tier 0 while the model runs on this computer
        "study":                  2,   # deletes cards; the rest → lower
        "spot_tasks":             2,   # find and saving a new file → lower
        "run_command":            2,   # shell command in the workspace
        "code_helper":            2,   # write/run code
        "dev_agent":              2,   # sandboxed coding agent
        "game_updater":           2,   # modifies game files
        "manage_monitor_add":     2,   # background task modification
        "manage_monitor_remove":  2,
        "startup_register":       2,   # modifies boot behaviour
        "computer_settings_power":2,   # WiFi toggle, restart, shutdown
        "obsidian_write":         2,   # vault modification
        "local_rag_index":        2,   # index update
        "hardware_command":       2,   # serial/hardware write or flash
        "ram_kill_process":       2,   # terminate OS process for RAM relief
        "slack_send":             2,   # external Slack message
        "telegram_send":          2,   # external Telegram message
        "whatsapp_send":          2,   # external WhatsApp message
        "discord_send":           2,   # external Discord message
        "matrix_send":            2,   # external Matrix message
        "signal_send":            2,   # external Signal message
        "webhook_send":           2,   # external/automation webhook trigger

        # ── TIER 3: Critical / irreversible / external consequences ──────────
        "purchase_item":          3,
        "submit_otp":             3,
        "payment_action":         3,
        "shutdown_jarvis":        3,   # terminates the process
        "delete_permanent":       3,   # bypass trash, permanent delete
    }

    # ── Per-action rules for multi-action tools ──────────────────────────────
    # Anything not listed as safe falls through to the tool's TOOL_TIERS entry.
    _SETTINGS_POWER = re.compile(
        r"shut ?down|power ?off|turn off (the |my )?(computer|pc|machine|laptop)|restart|reboot|"
        r"wi-?fi|bluetooth|airplane|lock|sleep|hibernate|log ?(off|out)|sign ?out", re.I)
    _SETTINGS_INPUT = re.compile(
        r"^(type|write|press|enter|paste|cut|undo|redo|save|select all|open run)\b", re.I)
    _BROWSER_TIER2 = {"fill_form", "type", "smart_type", "click", "smart_click", "press"}
    _CONTROL_READ  = {"screenshot", "wait", "screen_find", "copy", "random_data", "user_data"}
    _CONTROL_LIGHT = {"scroll", "move", "focus_window"}
    _HOME_READ     = {"", "list", "state", "status"}
    _HOME_SAFE_DOMAINS = {"light", "switch", "fan", "scene", "media_player", "climate",
                          "input_boolean", "humidifier"}

    def __init__(self) -> None:
        self._pending_approvals: dict[str, ActionLogEntry] = {}
        self._executors: dict[str, Callable[[], Any]] = {}
        self._listeners: list[Callable[[str, dict[str, Any], Any], None]] = []

    # ── Events ───────────────────────────────────────────────────────────────

    def add_listener(self, fn: Callable[[str, dict[str, Any], Any], None]) -> None:
        """fn(event, entry, result); event is pending|executed|failed|rejected|expired."""
        if fn not in self._listeners:
            self._listeners.append(fn)

    def _emit(self, event: str, entry: ActionLogEntry, result: Any = None) -> None:
        for fn in list(self._listeners):
            try:
                fn(event, entry.to_dict(), result)
            except Exception as e:
                logger.exception("Security broker listener failed: %s", e)

    def _add_pending(self, entry: ActionLogEntry, execute_fn: Callable[[], Any] | None) -> None:
        self._expire_stale()
        with _lock:
            self._pending_approvals[entry.id] = entry
            if execute_fn is not None:
                self._executors[entry.id] = execute_fn
        self._append_log(entry)
        self._emit("pending", entry)

    def _take(self, action_id: str) -> tuple[ActionLogEntry | None, Callable[[], Any] | None]:
        """Remove a pending action exactly once, so two clicks cannot run it twice."""
        with _lock:
            return self._pending_approvals.pop(action_id, None), self._executors.pop(action_id, None)

    def _expire_stale(self) -> None:
        now = datetime.now(timezone.utc)
        with _lock:
            stale = [e.id for e in self._pending_approvals.values()
                     if (now - datetime.fromisoformat(e.timestamp)).total_seconds() > PENDING_TTL_SEC]
        for action_id in stale:
            entry, _ = self._take(action_id)
            if entry:
                entry.status = "expired"
                self._append_log(entry)
                self._emit("expired", entry)

    def _append_log(self, entry: ActionLogEntry) -> None:
        record = {**redact(entry.to_dict()), "logged_at": datetime.now(timezone.utc).isoformat()}
        with get_db().write() as db:
            db.execute("INSERT INTO audit(action_id, entry) VALUES (?,?)",
                       (entry.id, json.dumps(record, ensure_ascii=False, default=str)))

    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        """The newest entries, oldest first."""
        rows = get_db().all("SELECT entry FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [json.loads(r["entry"]) for r in reversed(rows)]

    def get_pending_approvals(self) -> list[dict[str, Any]]:
        self._expire_stale()
        with _lock:
            return [redact(entry.to_dict()) for entry in self._pending_approvals.values()]

    def get_tier(self, tool_name: str, parameters: dict[str, Any] | None = None) -> int:
        """
        Return the security tier for a tool call, considering parameters
        for multi-action tools (computer_settings, file_controller, browser_control).
        """
        params = parameters or {}
        action = str(params.get("action", "")).lower().strip()

        if tool_name == "computer_settings":
            # The action may arrive as free text in `description`, so both are checked.
            verb = action.replace("_", " ").replace("-", " ")
            desc = str(params.get("description", "")).strip()
            if self._SETTINGS_POWER.search(verb) or self._SETTINGS_POWER.search(desc):
                return 2
            if self._SETTINGS_INPUT.search(verb) or (not verb and self._SETTINGS_INPUT.search(desc)):
                return 2
            return 1

        if tool_name == "file_controller":
            return self._file_tier(action, params)

        if tool_name == "file_processor":
            return 2 if action in ("run", "test") else 1

        if tool_name == "desktop_control":
            if action in ("list", "stats", "current_wallpaper"):
                return 0
            if action in ("wallpaper", "wallpaper_url") and not params.get("task"):
                return 1
            return 2   # organise/clean move files; `task` runs generated code

        if tool_name == "browser_control":
            return 2 if action in self._BROWSER_TIER2 else 1

        if tool_name == "computer_control":
            if action in self._CONTROL_READ:
                return 0
            return 1 if action in self._CONTROL_LIGHT else 2

        if tool_name in ("write_code", "write_3d_page"):
            from actions.coder import tier
            if tool_name == "write_3d_page":
                from actions.page_3d import target
                params = {"path": target(params)}
            return tier("write_code", params)

        if tool_name == "code_helper":
            return 0 if action == "explain" else 2

        if tool_name == "game_updater":
            return 0 if action in ("list", "download_status", "schedule_status") else 2

        if tool_name == "manage_monitor":
            return 1 if action in ("add", "remove") else 0

        if tool_name == "schedule_task":
            return 0 if action == "list" else 1

        if tool_name == "sort_files":
            return 0 if action in ("plan", "") else 2

        if tool_name == "meeting":
            return {"status": 0, "list": 0, "": 0, "stop": 1}.get(action, 2)

        if tool_name == "money":
            from actions.money import is_private
            return 0 if is_private() else 2

        if tool_name == "study":
            return {"next": 0, "list": 0, "": 0, "make": 1, "answer": 1}.get(action, 2)

        if tool_name == "spot_tasks":
            return {"find": 0, "groceries": 0, "": 0, "add_event": 1, "add_groceries": 1}.get(action, 2)

        if tool_name == "obsidian":
            return 0 if action in ("search", "read", "list", "") else 1

        if tool_name == "smart_home":
            if action in self._HOME_READ:
                return 0
            domain = str(params.get("entity", "")).split(".")[0].lower()
            return 1 if domain in self._HOME_SAFE_DOMAINS else 2   # locks, covers, alarms, unknown

        if tool_name == "shopping_cart":
            return 3 if action == "checkout" else 1

        if tool_name == "run_skill":
            from skills.manager import get_skill_tier
            return get_skill_tier(str(params.get("skill", "")), params.get("arguments"))

        if tool_name == "github_manager":
            return 2 if action in ("create_pr", "commit", "push", "delete") else 0

        return self.TOOL_TIERS.get(tool_name, 2)

    @staticmethod
    def _file_tier(action: str, params: dict[str, Any]) -> int:
        """Reads are 0, new files are 1, anything that can lose data is 2."""
        if action in ("list", "read", "find", "info", "largest", "disk_usage"):
            return 0
        if action in ("open", "open_folder", "create_folder"):
            return 1
        if action in ("create_file", "write"):
            try:
                from actions.file_controller import _resolve_path
                base = _resolve_path(params.get("path", "desktop"))
                target = base / params["name"] if params.get("name") else base
                return 2 if target.exists() else 1
            except Exception:
                return 2
        return 2   # delete, move, copy, rename, organise, unknown

    def classify_tier(self, tool_name: str, parameters: dict[str, Any] | None = None) -> int:
        """Alias for get_tier() — used by existing code."""
        return self.get_tier(tool_name, parameters)

    def request_execution(
        self,
        tool_name: str,
        description: str,
        parameters: dict[str, Any],
        execute_fn: Callable[[], Any],
        dry_run: bool = False,
        concern: str = "",
    ) -> dict[str, Any]:
        """
        Processes a tool execution request through the security broker.
        `concern` is a reason to ask first even when the tool normally runs at once.
        Returns result dict with status: 'executed', 'pending_approval', 'dry_run' or 'error'.
        """
        tier = self.classify_tier(tool_name, parameters)
        if concern:
            tier = max(tier, 2)
        action_id = str(uuid.uuid4())[:8]

        if dry_run:
            entry = ActionLogEntry(
                id=action_id,
                tool_name=tool_name,
                tier=tier,
                description=f"[DRY RUN] {description}",
                parameters=parameters,
                status="dry_run",
            )
            self._append_log(entry)
            return {"status": "dry_run", "action_id": action_id, "tier": tier, "result": "Dry run previewed."}

        # Tier 0 & 1 execute immediately
        if tier in (0, 1):
            try:
                result = execute_fn()
                entry = ActionLogEntry(
                    id=action_id,
                    tool_name=tool_name,
                    tier=tier,
                    description=description,
                    parameters=parameters,
                    status="executed",
                )
                self._append_log(entry)
                return {"status": "executed", "action_id": action_id, "tier": tier, "result": result}
            except Exception as e:
                logger.error(f"Error executing {tool_name}: {e}")
                self._append_log(ActionLogEntry(
                    id=action_id, tool_name=tool_name, tier=tier, description=description,
                    parameters=parameters, status="failed",
                ))
                return {"status": "error", "error": str(e)}

        # Generate interactive preview payload. A call that can't work is refused before it reaches the user.
        try:
            preview = self.generate_preview(tool_name, parameters, description)
        except (ValueError, OSError) as e:
            return {"status": "error", "error": str(e)}
        if concern:
            preview = {**preview, "concern": concern}
        spoken_summary = preview.get("spoken_summary") or f"I have prepared {description}. Please review and approve."

        # Tier 2 & 3 require explicit confirmation
        entry = ActionLogEntry(
            id=action_id,
            tool_name=tool_name,
            tier=tier,
            description=description,
            parameters=parameters,
            status="pending",
            preview=preview,
            spoken_summary=spoken_summary,
        )
        self._add_pending(entry, execute_fn)
        return {
            "status": "pending_approval",
            "action_id": action_id,
            "tier": tier,
            "preview": preview,
            "spoken_summary": spoken_summary,
            "message": f"Action requires Tier {tier} user confirmation: {description}",
        }

    def generate_preview(
        self,
        tool_name: str,
        parameters: dict[str, Any],
        description: str = "",
    ) -> dict[str, Any]:
        """Synthesizes structured Interactive Preview metadata for Web HUD and voice review."""
        params = parameters or {}
        action = str(params.get("action", "")).lower().strip()

        # 1. Email / Messaging Preview
        if tool_name in ("send_message", "email_draft"):
            receiver = params.get("receiver") or params.get("to") or "Unknown"
            platform = params.get("platform") or "Email"
            msg = params.get("message_text") or params.get("body") or ""
            return {
                "type": "email_draft",
                "title": f"Message to {receiver} ({platform})",
                "recipient": receiver,
                "platform": platform,
                "subject": params.get("subject", "No subject"),
                "body": msg,
                "spoken_summary": f"I've drafted a message to {receiver} on {platform}. I have staged it on your dashboard for review.",
            }

        # 2. Browser Form / Web Automation Preview
        if tool_name == "browser_control" or "form" in action:
            url = params.get("url") or "Current Web Page"
            fields = {k: v for k, v in params.items() if k not in ("action", "browser")}
            return {
                "type": "browser_form",
                "title": f"Browser Staging on {url[:40]}",
                "url": url,
                "action": action or "form_submit",
                "fields": fields,
                "spoken_summary": f"I'd like to {action or 'interact'} on {url}. Please review it first.",
            }

        if tool_name == "write_3d_page":
            from actions.page_3d import render, target as page_path
            tool_name, params = "write_code", {"path": page_path(params), "content": render(params)}

        if tool_name in ("write_code", "edit_code", "run_command"):
            from actions.coder import preview
            target = params.get("path") or "a command"
            return {
                "type": "git_diff",
                "title": description or tool_name,
                "files": [str(params["path"])] if params.get("path") else [],
                "diff": preview(tool_name, params)[:20_000],
                "spoken_summary": f"I'd like to {'run' if tool_name == 'run_command' else 'change'} {target}. Please check it first.",
            }

        # 3. Code Diff / Git PR Preview
        if tool_name in ("dev_agent", "code_helper", "github_manager"):
            files = params.get("files") or [params.get("file_path") or params.get("output_path") or "source"]
            desc = params.get("description") or description
            diff = params.get("diff") or params.get("code") or ""
            return {
                "type": "git_diff",
                "title": f"Code Staging: {desc[:45]}",
                "files": files if isinstance(files, list) else [files],
                "diff": diff,
                "spoken_summary": f"I'm ready to run the coding task: {desc[:60]}. Please approve it.",
            }

        # 4. Shopping / Cart Checkout Preview
        if tool_name in ("purchase_item", "payment_action", "shopping_cart"):
            item = params.get("item") or params.get("product") or "Item"
            amount = params.get("amount") or params.get("price") or "$0.00"
            return {
                "type": "cart_checkout",
                "title": f"Purchase Authorization: {item}",
                "item": item,
                "amount": str(amount),
                "items": params.get("items") or [],
                "spoken_summary": f"I've prepared the checkout for {item} totaling {amount}. Nothing is bought until you approve, and you complete payment yourself.",
            }

        # 5. File Deletion / Destructive Storage Preview
        if tool_name == "file_controller" and action in ("delete", "move"):
            path = params.get("path") or "File"
            return {
                "type": "file_deletion",
                "title": f"File System Modification: {action.upper()} {path}",
                "path": path,
                "action": action,
                "spoken_summary": f"I have staged the {action} of {path}. Please confirm to commit this change.",
            }

        if tool_name == "sort_files":
            from actions.sort_files import preview
            plan = preview(params)
            return {"type": "file_plan", "title": description, "diff": plan[:20_000],
                    "spoken_summary": "I have a plan for sorting your files. Please check it first."}

        # Generic System Command Preview
        return {
            "type": "system_command",
            "title": f"System Command: {tool_name}",
            "description": description or f"Execute {tool_name}",
            "parameters": redact(parameters),
            "spoken_summary": f"I have staged the action {tool_name}. Please confirm to execute.",
        }

    def approve_action(self, action_id: str, approver: str = "user_ui") -> dict[str, Any]:
        """Approve a pending action and run it. Blocks until the action finishes."""
        self._expire_stale()
        entry, execute_fn = self._take(action_id)
        if not entry:
            return {"ok": False, "error": "Action not found, expired or already processed"}
        entry.confirmed_by = approver
        entry.status = "approved"
        self._append_log(entry)
        if execute_fn is None:
            return {"ok": True, "action": entry.to_dict(), "result": None}
        try:
            result = execute_fn()
        except Exception as e:
            entry.status = "failed"
            self._append_log(entry)
            self._emit("failed", entry, str(e))
            return {"ok": False, "error": str(e), "action": entry.to_dict()}
        entry.status = "executed"
        self._append_log(entry)
        self._emit("executed", entry, result)
        return {"ok": True, "action": entry.to_dict(), "result": result}

    def reject_action(self, action_id: str, rejector: str = "user_ui") -> dict[str, Any]:
        entry, _ = self._take(action_id)
        if not entry:
            return {"ok": False, "error": "Action not found, expired or already processed"}
        entry.status = "rejected"
        entry.confirmed_by = rejector
        self._append_log(entry)
        self._emit("rejected", entry)
        return {"ok": True, "action": entry.to_dict()}

    # ── Spoken / typed confirmation ──────────────────────────────────────────

    _APPROVE = re.compile(r"(yes )?(approve|approved|confirm|confirmed)( (it|that|this|the action))?", re.I)
    _REJECT  = re.compile(r"(no )?(reject|rejected|deny|cancel)( (it|that|this|the action))", re.I)

    def match_reply(self, text: str) -> str | None:
        """'approve' / 'reject' when the whole utterance is a confirmation phrase, else None."""
        from core.hinglish import is_hindi, usual
        if is_hindi(str(text)):
            said = usual(str(text))
            if re.fullmatch(r"(haan )?(approve|confirm) (karo|kar do)", said):
                return "approve"
            return "reject" if re.fullmatch(r"(nahi )?(reject|cancel) (karo|kar do)|(nahi )?mat karo", said) else None
        clean = re.sub(r"[^a-z ]", "", str(text).lower()).strip()
        if self._APPROVE.fullmatch(clean):
            return "approve"
        if self._REJECT.fullmatch(clean) or clean in ("reject", "deny"):
            return "reject"
        return None

    def answer_pending(self, decision: str, by: str = "voice") -> str | None:
        """Apply a spoken decision. Refuses to guess when several actions wait."""
        pending = self.get_pending_approvals()
        if not pending:
            return None
        if len(pending) > 1:
            return f"{len(pending)} actions are waiting. Please pick one in the Approvals view."
        action_id, desc = pending[0]["id"], pending[0]["description"]
        if decision == "reject":
            self.reject_action(action_id, rejector=by)
            return f"Cancelled: {desc}"
        res = self.approve_action(action_id, approver=by)
        return str(res.get("result") or "Done.") if res["ok"] else f"That failed: {res['error']}"


_broker = SecurityBroker()

def get_security_broker() -> SecurityBroker:
    return _broker
