"""
connectors/slack_connector.py — Slack Workspace Connector

Connects ROSE to Slack via Bot Token (Web API) or Incoming Webhook.
Credentials are loaded from environment variables (`SLACK_BOT_TOKEN`, `SLACK_WEBHOOK_URL`)
or git-ignored `config/api_keys.json` under `connectors.slack`.

Security Tiers:
- Tier 0: list_channels, fetch_messages (read-only)
- Tier 1: draft_message (reversible local preview)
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
SLACK_API_BASE = "https://slack.com/api"


def _get_slack_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("slack", {})
        except Exception:
            cfg = {}
    return {
        "bot_token": os.environ.get("SLACK_BOT_TOKEN") or str(cfg.get("bot_token") or cfg.get("token") or ""),
        "webhook_url": os.environ.get("SLACK_WEBHOOK_URL") or str(cfg.get("webhook_url") or ""),
        "default_channel": os.environ.get("SLACK_DEFAULT_CHANNEL") or str(cfg.get("default_channel") or ""),
    }


def _slack_request(method: str, endpoint: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{SLACK_API_BASE}/{endpoint}"
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "ROSE-Assistant/1.0",
    }
    data = None
    if method.upper() == "GET" and payload:
        url = f"{url}?{urllib.parse.urlencode(payload)}"
    elif payload is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_channels(limit: int = 20) -> dict[str, Any]:
    """List Slack channels accessible to the bot token (Tier 0)."""
    cfg = _get_slack_config()
    if not cfg["bot_token"]:
        return {"ok": False, "error": "SLACK_BOT_TOKEN not configured (set env var or config/api_keys.json)."}
    try:
        res = _slack_request("GET", "conversations.list", cfg["bot_token"], {"limit": limit})
        channels = [
            {"id": c.get("id"), "name": c.get("name"), "is_private": c.get("is_private", False)}
            for c in res.get("channels", [])
        ]
        return {"ok": bool(res.get("ok")), "channels": channels, "error": res.get("error")}
    except Exception as e:
        return {"ok": False, "error": f"Slack API error: {e}"}


def fetch_messages(channel_id: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Fetch recent messages from a Slack channel (Tier 0)."""
    cfg = _get_slack_config()
    channel = channel_id or cfg["default_channel"]
    if not cfg["bot_token"]:
        return {"ok": False, "error": "SLACK_BOT_TOKEN not configured."}
    if not channel:
        return {"ok": False, "error": "No Slack channel_id provided or configured."}
    try:
        res = _slack_request("GET", "conversations.history", cfg["bot_token"], {"channel": channel, "limit": limit})
        messages = [
            {"ts": m.get("ts"), "user": m.get("user"), "text": m.get("text", "")}
            for m in res.get("messages", [])
        ]
        return {"ok": bool(res.get("ok")), "channel": channel, "messages": messages, "error": res.get("error")}
    except Exception as e:
        return {"ok": False, "error": f"Slack fetch error: {e}"}


def draft_message(channel_id: str, text: str) -> dict[str, Any]:
    """Prepare a staged Slack message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "slack",
        "tier": 1,
        "status": "draft",
        "channel_id": channel_id,
        "text": text,
    }


def send_message(channel_id: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a Slack message via Bot Token or Webhook (Tier 2 — SecurityBroker gated)."""
    cfg = _get_slack_config()
    channel = channel_id or cfg["default_channel"]

    def _exec_send() -> dict[str, Any]:
        if cfg["bot_token"] and channel:
            return _slack_request("POST", "chat.postMessage", cfg["bot_token"], {"channel": channel, "text": text})
        if cfg["webhook_url"]:
            req = urllib.request.Request(
                cfg["webhook_url"],
                data=json.dumps({"text": text}).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return {"ok": resp.status == 200, "body": resp.read().decode("utf-8", errors="ignore")}
        return {"ok": False, "error": "Slack credentials missing (configure SLACK_BOT_TOKEN or SLACK_WEBHOOK_URL)."}

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="slack_send",
        description=f"Send Slack message to '{channel or 'webhook'}'",
        parameters={"channel": channel, "text": text},
        execute_fn=_exec_send,
        dry_run=dry_run,
    )
