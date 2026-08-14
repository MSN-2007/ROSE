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
    status: str  # "executed" | "pending" | "approved" | "rejected"
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    confirmed_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SecurityBroker:
    """Classifies actions by Tier and manages confirmations and audit logs."""

    # Default tool tier mappings
    TOOL_TIERS = {
        "read_file": 0,
        "search_web": 0,
        "get_system_status": 0,
        "list_skills": 0,
        "weather_action": 0,
        "flight_finder": 0,
        "create_file": 1,
        "save_memory": 1,
        "schedule_task": 1,
        "delete_file": 2,
        "run_shell": 2,
        "system_power": 2,
        "execute_script": 2,
        "send_message": 2,
        "purchase_item": 3,
        "submit_otp": 3,
        "payment_action": 3,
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

    def classify_tier(self, tool_name: str, parameters: dict[str, Any] | None = None) -> int:
        return self.TOOL_TIERS.get(tool_name, 2)  # default to Tier 2 for safety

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

        # Tier 2 & 3 require explicit confirmation
        entry = ActionLogEntry(
            id=action_id,
            tool_name=tool_name,
            tier=tier,
            description=description,
            parameters=parameters,
            status="pending",
        )
        self._pending_approvals[action_id] = entry
        self._append_log(entry)
        return {
            "status": "pending_approval",
            "action_id": action_id,
            "tier": tier,
            "message": f"Action requires Tier {tier} user confirmation: {description}",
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
