"""
connectors/whatsapp_connector.py — WhatsApp Cloud API / Local Bridge Connector

Connects ROSE to WhatsApp using Meta WhatsApp Cloud API (or a local self-hosted webhook bridge).
Credentials are loaded from environment variables (`WHATSAPP_ACCESS_TOKEN`,
`WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BRIDGE_URL`) or git-ignored `config/api_keys.json`
under `connectors.whatsapp`.

Security Tiers:
- Tier 0: get_status (read-only)
- Tier 1: draft_message (reversible local preview)
- Tier 2: send_message (external message — gated via SecurityBroker, honors dry_run)
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"
GRAPH_API_VERSION = "v19.0"


def _get_whatsapp_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("whatsapp", {})
        except Exception:
            cfg = {}
    return {
        "access_token": os.environ.get("WHATSAPP_ACCESS_TOKEN") or str(cfg.get("access_token") or cfg.get("token") or ""),
        "phone_number_id": os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or str(cfg.get("phone_number_id") or ""),
        "bridge_url": os.environ.get("WHATSAPP_BRIDGE_URL") or str(cfg.get("bridge_url") or ""),
        "default_to": os.environ.get("WHATSAPP_DEFAULT_TO") or str(cfg.get("default_to") or ""),
    }


def get_status() -> dict[str, Any]:
    """Check WhatsApp connector configuration status without exposing secrets (Tier 0)."""
    cfg = _get_whatsapp_config()
    mode = "local_bridge" if cfg["bridge_url"] else ("cloud_api" if (cfg["access_token"] and cfg["phone_number_id"]) else "unconfigured")
    return {
        "ok": mode != "unconfigured",
        "mode": mode,
        "has_access_token": bool(cfg["access_token"]),
        "has_phone_number_id": bool(cfg["phone_number_id"]),
        "has_bridge_url": bool(cfg["bridge_url"]),
    }


def draft_message(to: str, text: str) -> dict[str, Any]:
    """Prepare a staged WhatsApp message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "whatsapp",
        "tier": 1,
        "status": "draft",
        "to": to,
        "text": text,
    }


def send_message(to: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a WhatsApp text message via Cloud API or local bridge (Tier 2 — SecurityBroker gated)."""
    cfg = _get_whatsapp_config()
    recipient = str(to or cfg["default_to"]).strip()

    def _exec_send() -> dict[str, Any]:
        if not recipient:
            return {"ok": False, "error": "No WhatsApp recipient phone number provided."}

        # Prefer local self-hosted bridge if configured (local-first default)
        if cfg["bridge_url"]:
            req = urllib.request.Request(
                cfg["bridge_url"],
                data=json.dumps({"to": recipient, "text": text}).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return {"ok": 200 <= resp.status < 300, "body": resp.read().decode("utf-8", errors="ignore")}

        if not cfg["access_token"] or not cfg["phone_number_id"]:
            return {
                "ok": False,
                "error": "WhatsApp credentials missing (set WHATSAPP_BRIDGE_URL or WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID).",
            }

        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{cfg['phone_number_id']}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": recipient,
            "type": "text",
            "text": {"body": text},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {cfg['access_token']}",
                "Content-Type": "application/json",
                "User-Agent": "ROSE-Assistant/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return {"ok": True, "response": json.loads(resp.read().decode("utf-8"))}

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="whatsapp_send",
        description=f"Send WhatsApp message to '{recipient}'",
        parameters={"to": recipient, "text": text},
        execute_fn=_exec_send,
        dry_run=dry_run,
    )
