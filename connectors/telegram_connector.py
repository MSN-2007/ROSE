"""
connectors/telegram_connector.py — Telegram Bot Connector

Connects ROSE to Telegram via the official Telegram Bot API.
Credentials are loaded from environment variables (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)
or git-ignored `config/api_keys.json` under `connectors.telegram`.

Security Tiers:
- Tier 0: get_me, fetch_updates (read-only)
- Tier 1: draft_message (reversible local preview)
- Tier 2: send_message (external message — gated via SecurityBroker, honors dry_run)
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any



def _get_telegram_config() -> dict[str, str]:
    from memory.config_manager import load_api_keys
    cfg: dict[str, Any] = (load_api_keys().get("connectors") or {}).get("telegram") or {}
    return {
        "bot_token": os.environ.get("TELEGRAM_BOT_TOKEN") or str(cfg.get("bot_token") or cfg.get("token") or ""),
        "default_chat_id": os.environ.get("TELEGRAM_CHAT_ID") or str(cfg.get("chat_id") or cfg.get("default_chat_id") or ""),
    }


def _tg_request(method_name: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/{method_name}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_me() -> dict[str, Any]:
    """Verify bot identity and connection status (Tier 0)."""
    cfg = _get_telegram_config()
    if not cfg["bot_token"]:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN not configured."}
    try:
        return _tg_request("getMe", cfg["bot_token"])
    except Exception as e:
        return {"ok": False, "error": f"Telegram API error: {e}"}


def fetch_updates(limit: int = 10, offset: int | None = None) -> dict[str, Any]:
    """Fetch recent incoming Telegram messages (Tier 0)."""
    cfg = _get_telegram_config()
    if not cfg["bot_token"]:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN not configured."}
    try:
        params: dict[str, Any] = {"limit": limit}
        if offset is not None:
            params["offset"] = offset
        res = _tg_request("getUpdates", cfg["bot_token"], params)
        messages = []
        for upd in res.get("result", []):
            msg = upd.get("message") or upd.get("edited_message") or {}
            if msg:
                messages.append({
                    "update_id": upd.get("update_id"),
                    "chat_id": msg.get("chat", {}).get("id"),
                    "from": msg.get("from", {}).get("username") or msg.get("from", {}).get("first_name"),
                    "text": msg.get("text", ""),
                    "date": msg.get("date"),
                })
        return {"ok": bool(res.get("ok")), "messages": messages}
    except Exception as e:
        return {"ok": False, "error": f"Telegram fetch_updates error: {e}"}


def draft_message(chat_id: str, text: str) -> dict[str, Any]:
    """Prepare a staged Telegram message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "telegram",
        "tier": 1,
        "status": "draft",
        "chat_id": chat_id,
        "text": text,
    }


def _deliver_message(chat_id: str | None, text: str) -> dict[str, Any]:
    """Send a Telegram message directly. Call ONLY after SecurityBroker Tier 2 approval."""
    cfg = _get_telegram_config()
    target_chat = str(chat_id or cfg["default_chat_id"])
    if not cfg["bot_token"]:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN not configured."}
    if not target_chat:
        return {"ok": False, "error": "No Telegram chat_id provided or configured."}
    return _tg_request("sendMessage", cfg["bot_token"], {"chat_id": target_chat, "text": text})


def send_message(chat_id: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a Telegram message (Tier 2 — SecurityBroker gated)."""
    cfg = _get_telegram_config()
    target_chat = str(chat_id or cfg["default_chat_id"])

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="telegram_send",
        description=f"Send Telegram message to chat '{target_chat}'",
        parameters={"chat_id": target_chat, "text": text},
        execute_fn=lambda: _deliver_message(target_chat, text),
        dry_run=dry_run,
    )
