"""
skills/catalog/messaging_hub.py — Headless Messaging Hub Skill (Slack / Telegram / WhatsApp)

Wraps `connectors.connector_manager.get_connector_manager()` for Slack, Telegram, and
WhatsApp so ROSE can inspect connector status, fetch recent messages, prepare Tier 1
drafts, and send outbound messages with Tier 2 Security Broker gating (`dry_run=True` default).

Security Tiers:
- Tier 0: status, fetch (read-only)
- Tier 1: draft (reversible local message preview)
- Tier 2: send (delegates to ConnectorManager.send_message -> SecurityBroker gated)
"""

from __future__ import annotations

import json
from typing import Any

from connectors.connector_manager import get_connector_manager

SKILL_META: dict[str, Any] = {
    "name": "messaging_hub",
    "description": (
        "Check status, fetch recent messages, draft previews, and safely send messages "
        "across Slack, Telegram, WhatsApp, Discord, Matrix, Signal, and Webhook with Tier 2 gating."
    ),
    "version": "1.1.0",
    "author": "ROSE",
    "tags": ["messaging", "slack", "telegram", "whatsapp", "discord", "matrix", "signal", "webhook", "connectors", "headless"],
    "tier": 0,
}

SUPPORTED_PLATFORMS: tuple[str, ...] = (
    "slack", "telegram", "whatsapp", "discord", "matrix", "signal", "webhook",
)


def run(
    action: str = "status",
    platform: str = "slack",
    target: str = "",
    text: str = "",
    dry_run: bool = True,
    limit: int = 10,
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - status: Show connection status for Slack, Telegram, and WhatsApp (secrets masked).
    - fetch: Fetch recent messages from `platform` (slack | telegram | whatsapp).
    - draft: Prepare a local Tier 1 preview of a message without sending.
    - send: Send a message via `ConnectorManager.send_message(..., dry_run=dry_run)`
            (Tier 2 Security Broker gated; defaults to `dry_run=True`).
    """
    act = (action or "status").strip().lower()
    plat = (platform or "slack").strip().lower()
    mgr = get_connector_manager()

    if act == "status":
        connectors = [
            {
                "id": c["id"],
                "name": c["name"],
                "connected": c["connected"],
                "config": c["config"],
            }
            for c in mgr.list_connectors()
            if c["id"] in SUPPORTED_PLATFORMS
        ]
        return json.dumps({"ok": True, "platforms": connectors}, indent=2)

    if plat not in SUPPORTED_PLATFORMS:
        return json.dumps(
            {
                "ok": False,
                "error": (
                    f"Unsupported messaging platform '{platform}'. "
                    f"Available: {', '.join(SUPPORTED_PLATFORMS)}."
                ),
            },
            indent=2,
        )

    if act == "fetch":
        res = mgr.fetch_data(plat, limit=max(1, int(limit)))
        return json.dumps(res, indent=2)

    if act == "draft":
        if not (text or "").strip():
            return json.dumps({"ok": False, "error": "Provide 'text' to draft a message."}, indent=2)
        return json.dumps(
            {
                "ok": True,
                "platform": plat,
                "tier": 1,
                "status": "draft",
                "target": target,
                "text": text,
            },
            indent=2,
        )

    if act == "send":
        if not (text or "").strip():
            return json.dumps({"ok": False, "error": "Provide 'text' to send a message."}, indent=2)
        res = mgr.send_message(plat, target or None, text, dry_run=dry_run)
        return json.dumps(res, indent=2)

    return f"Unknown messaging_hub action '{action}'. Available: status, fetch, draft, send."
