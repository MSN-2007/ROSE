"""
connectors/matrix_connector.py — Matrix / Element Connector (Hermes / OpenClaw style)

Connects ROSE to any self-hosted or federated Matrix homeserver (Synapse, Conduit, etc.)
using standard Client-Server API v3. Credentials load from env vars
(`MATRIX_HOMESERVER`, `MATRIX_ACCESS_TOKEN`, `MATRIX_DEFAULT_ROOM`) or git-ignored
`config/api_keys.json` under `connectors.matrix`.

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
import uuid
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"


def _get_matrix_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("matrix", {})
        except Exception:
            cfg = {}
    homeserver = (os.environ.get("MATRIX_HOMESERVER") or str(cfg.get("homeserver") or "")).rstrip("/")
    return {
        "homeserver": homeserver,
        "access_token": os.environ.get("MATRIX_ACCESS_TOKEN") or str(cfg.get("access_token") or cfg.get("token") or ""),
        "default_room": os.environ.get("MATRIX_DEFAULT_ROOM") or str(cfg.get("room_id") or cfg.get("default_room") or ""),
    }


def _matrix_request(method: str, url: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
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
    """Check Matrix connector configuration without exposing secrets (Tier 0)."""
    cfg = _get_matrix_config()
    ready = bool(cfg["homeserver"] and cfg["access_token"])
    return {
        "ok": ready,
        "homeserver": cfg["homeserver"],
        "has_access_token": bool(cfg["access_token"]),
        "default_room": cfg["default_room"],
    }


def fetch_messages(room_id: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Fetch recent text messages from a Matrix room (Tier 0)."""
    cfg = _get_matrix_config()
    room = room_id or cfg["default_room"]
    if not cfg["homeserver"] or not cfg["access_token"]:
        return {"ok": False, "error": "MATRIX_HOMESERVER or MATRIX_ACCESS_TOKEN not configured."}
    if not room:
        return {"ok": False, "error": "No Matrix room_id provided or configured."}
    try:
        encoded = urllib.parse.quote(room, safe="")
        url = f"{cfg['homeserver']}/_matrix/client/v3/rooms/{encoded}/messages?dir=b&limit={max(1, min(100, limit))}"
        res = _matrix_request("GET", url, cfg["access_token"])
        messages = []
        for ev in res.get("chunk", []):
            if ev.get("type") == "m.room.message":
                content = ev.get("content") or {}
                if content.get("body"):
                    messages.append({
                        "event_id": ev.get("event_id"),
                        "sender": ev.get("sender", "unknown"),
                        "text": content.get("body", ""),
                        "origin_server_ts": ev.get("origin_server_ts"),
                    })
        return {"ok": True, "room_id": room, "messages": messages}
    except Exception as e:
        return {"ok": False, "error": f"Matrix API error: {e}"}


def draft_message(room_id: str, text: str) -> dict[str, Any]:
    """Prepare a staged Matrix message preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "matrix",
        "tier": 1,
        "status": "draft",
        "room_id": room_id,
        "text": text,
    }


def _deliver_message(room_id: str | None, text: str) -> dict[str, Any]:
    """Deliver a Matrix room message directly. Call ONLY after SecurityBroker Tier 2 approval."""
    cfg = _get_matrix_config()
    room = room_id or cfg["default_room"]
    if not cfg["homeserver"] or not cfg["access_token"]:
        return {"ok": False, "error": "MATRIX_HOMESERVER or MATRIX_ACCESS_TOKEN not configured."}
    if not room:
        return {"ok": False, "error": "No Matrix room_id provided or configured."}
    encoded = urllib.parse.quote(room, safe="")
    txn_id = uuid.uuid4().hex
    url = f"{cfg['homeserver']}/_matrix/client/v3/rooms/{encoded}/send/m.room.message/{txn_id}"
    res = _matrix_request("PUT", url, cfg["access_token"], {"msgtype": "m.text", "body": text})
    return {"ok": bool(res.get("event_id")), "response": res}


def send_message(room_id: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Send a Matrix message (Tier 2 — SecurityBroker gated)."""
    cfg = _get_matrix_config()
    room = room_id or cfg["default_room"]

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="matrix_send",
        description=f"Send Matrix message to room '{room}'",
        parameters={"room_id": room, "text": text},
        execute_fn=lambda: _deliver_message(room, text),
        dry_run=dry_run,
    )
