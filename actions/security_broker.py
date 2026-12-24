"""
actions/security_broker.py — ROSE Security Broker

Enforces Tier 0-3 security policies per STANDARDS.md.
Logs all actions and manages pending confirmation approvals.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_FILE = BASE_DIR / "memory" / "security_audit.json"
_lock = threading.RLock()


@dataclass
class ActionLogEntry:
    id: str
    tool_name: str
    tier: int  # 0, 1, 2, 3
    description: str
    parameters: dict[str, Any]
    status: str  # "executed" | "pending" | "approved" | "rejected" | "staged"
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
        "system_status":          0,
        "get_system_status":      0,
        "list_skills":            0,
        "weather_action":         0,
        "weather_report":         0,
        "web_search":             0,
        "screen_process":         0,   # read-only capture
        "youtube_video":          0,   # info/trending/summarise modes
        "flight_finder":          0,
        "file_processor":         0,   # read/analyse only
        "manage_monitor":         0,   # list only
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

        # ── TIER 1: Reversible writes ────────────────────────────────────────
        "create_file":            1,
        "save_memory":            1,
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
        "run_shell":              2,
        "system_power":           2,
        "execute_script":         2,
        "file_controller":        2,   # delete/move/overwrite actions
        "send_message":           2,   # external communication
        "computer_control":       2,   # mouse/keyboard automation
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

        # ── TIER 3: Critical / irreversible / external consequences ──────────
        "purchase_item":          3,
        "submit_otp":             3,
        "payment_action":         3,
        "shutdown_jarvis":        3,   # terminates the process
        "delete_permanent":       3,   # bypass trash, permanent delete
    }

    # ── Tier-2/3 actions within multi-action tools ───────────────────────────
    # Used by get_tier() to inspect action parameters for finer-grained control
    _COMPUTER_SETTINGS_TIER2 = {
        "restart", "shutdown", "toggle_wifi", "lock_screen",
    }
    _FILE_CONTROLLER_TIER2 = {
        "delete", "move", "copy", "organize_desktop",
    }
    _BROWSER_TIER2 = {
        "fill_form", "type", "smart_type", "click", "smart_click",
    }

    def __init__(self) -> None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        self._pending_approvals: dict[str, ActionLogEntry] = {}

    def _load_log(self) -> list[dict[str, Any]]:
        with _lock:
            if not LOG_FILE.exists():
                return []
            try:
                return json.loads(LOG_FILE.read_text(encoding="utf-8"))
            except Exception:
                return []

    def _append_log(self, entry: ActionLogEntry) -> None:
        with _lock:
            entries = self._load_log()
            entries.append(entry.to_dict())
            if len(entries) > 500:
                entries = entries[-500:]
            LOG_FILE.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")

    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        entries = self._load_log()
        return entries[-limit:]

    def get_pending_approvals(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self._pending_approvals.values()]

    def get_tier(self, tool_name: str, parameters: dict[str, Any] | None = None) -> int:
        """
        Return the security tier for a tool call, considering parameters
        for multi-action tools (computer_settings, file_controller, browser_control).
        """
        params = parameters or {}
        action = str(params.get("action", "")).lower().strip()

        if tool_name == "computer_settings":
            if action in self._COMPUTER_SETTINGS_TIER2:
                return 2
            return self.TOOL_TIERS.get("computer_settings", 1)

        if tool_name == "file_controller":
            if action in self._FILE_CONTROLLER_TIER2:
                return 2
            return 1   # create, read, list, find → Tier 1

        if tool_name == "browser_control":
            if action in self._BROWSER_TIER2:
                return 2
            return 1

        if tool_name == "manage_monitor":
            if action in ("add", "remove"):
                return 2
            return 0   # list → Tier 0

        if tool_name == "github_manager":
            if action in ("create_pr", "commit", "push", "delete"):
                return 2
            return 0

        return self.TOOL_TIERS.get(tool_name, 2)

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
    ) -> dict[str, Any]:
        """
        Processes a tool execution request through the security broker.
        Returns result dict with status: 'executed', 'blocked_pending_confirmation', or 'dry_run'.
        """
        tier = self.classify_tier(tool_name, parameters)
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
                return {"status": "error", "error": str(e)}

        # Generate interactive preview payload
        preview = self.generate_preview(tool_name, parameters, description)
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
        self._pending_approvals[action_id] = entry
        self._append_log(entry)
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
                "spoken_summary": f"I have filled the form fields on {url}. Ready for your review before final submission.",
            }

        # 3. Code Diff / Git PR Preview
        if tool_name in ("dev_agent", "code_helper", "github_manager"):
            files = params.get("files") or [params.get("file_path") or params.get("output_path") or "source"]
            desc = params.get("description") or description
            diff = params.get("diff") or params.get("code") or f"// Staged modifications for: {desc}"
            return {
                "type": "git_diff",
                "title": f"Code Staging: {desc[:45]}",
                "files": files if isinstance(files, list) else [files],
                "diff": diff,
                "spoken_summary": f"I've prepared the code modifications for {desc[:35]}. The unified diff is ready for review on your dashboard.",
            }

        # 4. Shopping / Cart Checkout Preview
        if tool_name in ("purchase_item", "payment_action"):
            item = params.get("item") or params.get("product") or "Item"
            amount = params.get("amount") or params.get("price") or "$0.00"
            return {
                "type": "cart_checkout",
                "title": f"Purchase Authorization: {item}",
                "item": item,
                "amount": str(amount),
                "otp_required": True,
                "spoken_summary": f"I've prepared the checkout for {item} totaling {amount}. This requires your explicit OTP confirmation to commit.",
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

        # Generic System Command Preview
        return {
            "type": "system_command",
            "title": f"System Command: {tool_name}",
            "description": description or f"Execute {tool_name}({parameters})",
            "parameters": parameters,
            "spoken_summary": f"I have staged the action {tool_name}. Please confirm to execute.",
        }

    def stage_action(
        self,
        tool_name: str,
        preview_type: str,
        preview_data: dict[str, Any],
        description: str,
        parameters: dict[str, Any] | None = None,
        execute_fn: Callable[[], Any] | None = None,
    ) -> dict[str, Any]:
        """
        Explicitly stage an action into Phase 2 (PREPARE) for interactive user review.
        """
        action_id = str(uuid.uuid4())[:8]
        tier = self.classify_tier(tool_name, parameters)
        preview_data["type"] = preview_type
        spoken_summary = preview_data.get("spoken_summary") or f"I've staged {description} on your dashboard."

        entry = ActionLogEntry(
            id=action_id,
            tool_name=tool_name,
            tier=tier,
            description=description,
            parameters=parameters or {},
            status="pending",
            preview=preview_data,
            spoken_summary=spoken_summary,
        )
        self._pending_approvals[action_id] = entry
        self._append_log(entry)
        return {
            "ok": True,
            "action_id": action_id,
            "tier": tier,
            "preview": preview_data,
            "spoken_summary": spoken_summary,
        }

    def approve_action(self, action_id: str, approver: str = "user_ui") -> dict[str, Any]:
        entry = self._pending_approvals.pop(action_id, None)
        if not entry:
            return {"ok": False, "error": "Action not found or already processed"}
        entry.status = "approved"
        entry.confirmed_by = approver
        self._append_log(entry)
        return {"ok": True, "action": entry.to_dict()}

    def reject_action(self, action_id: str, rejector: str = "user_ui") -> dict[str, Any]:
        entry = self._pending_approvals.pop(action_id, None)
        if not entry:
            return {"ok": False, "error": "Action not found or already processed"}
        entry.status = "rejected"
        entry.confirmed_by = rejector
        self._append_log(entry)
        return {"ok": True, "action": entry.to_dict()}


_broker = SecurityBroker()

def get_security_broker() -> SecurityBroker:
    return _broker
