"""
connectors/signal_connector.py — Local Signal Connector (Hermes / OpenClaw style)

Connects ROSE to a self-hosted `signal-cli-rest-api` instance (local-first default).
Credentials load from env vars (`SIGNAL_API_URL`, `SIGNAL_SENDER_NUMBER`,
`SIGNAL_DEFAULT_RECIPIENT`) or git-ignored `config/api_keys.json` under `connectors.signal`.

Security Tiers:
- Tier 0: get_status, fetch_messages (read-only)
- Tier 1: draft_message (local preview)
- Tier 2: send_message (external message — gated via SecurityBroker, honors dry_run)
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"


def _get_signal_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("signal", {})
        except Exception:
            cfg = {}
    return {
        "api_url": (os.environ.get("SIGNAL_API_URL") or str(cfg.get("api_url") or "")).rstrip("/"),
        "sender_number": os.environ.get("SIGNAL_SENDER_NUMBER") or str(cfg.get("sender_number") or ""),
        "default_recipient": os.environ.get("SIGNAL_DEFAULT_RECIPIENT") or str(cfg.get("default_recipient") or ""),
    }


def get_status() -> dict[str, Any]:
    """Check Signal local bridge configuration without exposing secrets (Tier 0)."""
    cfg = _get_signal_config()
    ready = bool(cfg["api_url"] and cfg["sender_number"])
    return {
        "ok": ready,
        "api_url": cfg["api_url"],
        "has_sender_number": bool(cfg["sender_number"]),
        "has_default_recipient": bool(cfg["default_recipient"]),
    }


def fetch_messages(limit: int = 10) -> dict[str, Any]:
    """Poll incoming messages from local `signal-cli-rest-api` (Tier 0)."""
    cfg = _get_signal_config()
    if not cfg["api_url"] or not cfg["sender_number"]:
        return {"ok": False, "error": "SIGNAL_API_URL or SIGNAL_SENDER_NUMBER not configured."}
    try:
        encoded = urllib.parse.quote(cfg["sender_number"], safe="")
        url = f"{cfg['api_url']}/v1/receive/{encoded}"
        req = urllib.request.Request(url, headers={"User-Agent": "ROSE-Assistant/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            rows = json.loads(resp.read().decode("utf-8", errors="ignore") or "[]")
        messages = []
        for item in (rows if isinstance(rows, list) else [])[:limit]:
            env = item.get("envelope") or {}
            data_msg = env.get("dataMessage") or {}
            if data_msg.get("message"):
                messages.append({
                    "source": env.get("source", "unknown"),
                    "text": data_msg.get("message", ""),
                    "timestamp": data_msg.get("timestamp"),
                })
        return {"ok": True, "messages": messages}
    except Exception as e:
        return {"ok": False, "error": f"Signal bridge error: {e}"}


def draft_message(recipient: str, text: str) -> dict[str, Any]:
    """Prepare a staged Signal message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "signal",
        "tier": 1,
        "status": "draft",
        "recipient": recipient,
        "text": text,
    }


def _deliver_message(recipient: str | None, text: str) -> dict[str, Any]:
    """Deliver a Signal message directly. Call ONLY after SecurityBroker Tier 2 approval."""
    cfg = _get_signal_config()
    to_number = str(recipient or cfg["default_recipient"]).strip()
    if not cfg["api_url"] or not cfg["sender_number"]:
        return {"ok": False, "error": "SIGNAL_API_URL or SIGNAL_SENDER_NUMBER not configured."}
    if not to_number:
        return {"ok": False, "error": "No Signal recipient phone number provided."}
    payload = {
        "message": text,
        "number": cfg["sender_number"],
        "recipients": [to_number],
    }
    req = urllib.request.Request(
        f"{cfg['api_url']}/v2/send",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {"ok": 200 <= resp.status < 300, "body": resp.read().decode("utf-8", errors="ignore")}


def send_message(recipient: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a Signal message via local bridge (Tier 2 — SecurityBroker gated)."""
    cfg = _get_signal_config()
    to_number = str(recipient or cfg["default_recipient"]).strip()

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="signal_send",
        description=f"Send Signal message to '{to_number}'",
        parameters={"recipient": to_number, "text": text},
        execute_fn=lambda: _deliver_message(to_number, text),
        dry_run=dry_run,
    )
