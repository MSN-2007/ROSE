"""
connectors/discord_connector.py — Discord Connector (Hermes / OpenClaw style)

Connects ROSE to Discord via Bot Token (REST API) or Incoming Webhook URL.
Credentials load from env vars (`DISCORD_BOT_TOKEN`, `DISCORD_WEBHOOK_URL`,
`DISCORD_DEFAULT_CHANNEL`) or git-ignored `config/api_keys.json` under `connectors.discord`.

Security Tiers:
- Tier 0: fetch_messages, get_status (read-only)
- Tier 1: draft_message (local preview)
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
DISCORD_API_BASE = "https://discord.com/api/v10"


def _get_discord_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("discord", {})
        except Exception:
            cfg = {}
    return {
        "bot_token": os.environ.get("DISCORD_BOT_TOKEN") or str(cfg.get("bot_token") or cfg.get("token") or ""),
        "webhook_url": os.environ.get("DISCORD_WEBHOOK_URL") or str(cfg.get("webhook_url") or ""),
        "default_channel": os.environ.get("DISCORD_DEFAULT_CHANNEL") or str(cfg.get("channel_id") or cfg.get("default_channel") or ""),
    }


def _discord_request(method: str, endpoint: str, token: str, payload: dict[str, Any] | None = None) -> Any:
    url = f"{DISCORD_API_BASE}/{endpoint}"
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "ROSE-Assistant/1.0",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
        return json.loads(raw) if raw else {}


def get_status() -> dict[str, Any]:
    """Check Discord connector configuration without exposing secrets (Tier 0)."""
    cfg = _get_discord_config()
    mode = "bot_api" if cfg["bot_token"] else ("webhook" if cfg["webhook_url"] else "unconfigured")
    return {
        "ok": mode != "unconfigured",
        "mode": mode,
        "has_bot_token": bool(cfg["bot_token"]),
        "has_webhook_url": bool(cfg["webhook_url"]),
        "default_channel": cfg["default_channel"],
    }


def fetch_messages(channel_id: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Fetch recent messages from a Discord channel via Bot Token (Tier 0)."""
    cfg = _get_discord_config()
    channel = channel_id or cfg["default_channel"]
    if not cfg["bot_token"]:
        return {"ok": False, "error": "DISCORD_BOT_TOKEN not configured."}
    if not channel:
        return {"ok": False, "error": "No Discord channel_id provided or configured."}
    try:
        rows = _discord_request("GET", f"channels/{channel}/messages?limit={max(1, min(100, limit))}", cfg["bot_token"])
        messages = [
            {
                "id": m.get("id"),
                "author": (m.get("author") or {}).get("username", "unknown"),
                "text": m.get("content", ""),
                "timestamp": m.get("timestamp", ""),
            }
            for m in (rows if isinstance(rows, list) else [])
        ]
        return {"ok": True, "channel": channel, "messages": messages}
    except Exception as e:
        return {"ok": False, "error": f"Discord API error: {e}"}


def draft_message(channel_id: str, text: str) -> dict[str, Any]:
    """Prepare a staged Discord message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "discord",
        "tier": 1,
        "status": "draft",
        "channel_id": channel_id,
        "text": text,
    }


def _deliver_message(channel_id: str | None, text: str) -> dict[str, Any]:
    """Deliver a Discord message directly. Call ONLY after SecurityBroker Tier 2 approval."""
    cfg = _get_discord_config()
    channel = channel_id or cfg["default_channel"]
    if cfg["bot_token"] and channel:
        res = _discord_request("POST", f"channels/{channel}/messages", cfg["bot_token"], {"content": text[:2000]})
        return {"ok": bool(res.get("id")), "response": res}
    if cfg["webhook_url"]:
        req = urllib.request.Request(
            cfg["webhook_url"],
            data=json.dumps({"content": text[:2000]}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return {"ok": 200 <= resp.status < 300}
    return {"ok": False, "error": "Discord credentials missing (set DISCORD_BOT_TOKEN + channel_id or DISCORD_WEBHOOK_URL)."}


def send_message(channel_id: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a Discord message via Bot Token or Webhook (Tier 2 — SecurityBroker gated)."""
    cfg = _get_discord_config()
    channel = channel_id or cfg["default_channel"]

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="discord_send",
        description=f"Send Discord message to '{channel or 'webhook'}'",
        parameters={"channel": channel, "text": text},
        execute_fn=lambda: _deliver_message(channel, text),
        dry_run=dry_run,
    )
