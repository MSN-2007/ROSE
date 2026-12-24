"""
connectors/webhook_connector.py — Generic Outbound Webhook Connector (OpenClaw / n8n style)

Lets ROSE trigger local or remote automation webhooks (n8n, Zapier, Make, custom REST
listeners) using a clean JSON payload. Credentials load from env vars
(`ROSE_WEBHOOK_URL`, `ROSE_WEBHOOK_SECRET`) or git-ignored `config/api_keys.json`
under `connectors.webhook`.

Security Tiers:
- Tier 0: get_status (read-only)
- Tier 1: draft_message (local preview)
- Tier 2: send_message (external/automation trigger — gated via SecurityBroker, honors dry_run)
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"


def _get_webhook_config() -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("connectors", {}).get("webhook", {})
        except Exception:
            cfg = {}
    return {
        "url": os.environ.get("ROSE_WEBHOOK_URL") or str(cfg.get("url") or ""),
        "secret": os.environ.get("ROSE_WEBHOOK_SECRET") or str(cfg.get("secret") or ""),
    }


def get_status() -> dict[str, Any]:
    """Check webhook connector configuration without exposing secrets (Tier 0)."""
    cfg = _get_webhook_config()
    return {
        "ok": bool(cfg["url"]),
        "has_url": bool(cfg["url"]),
        "has_secret": bool(cfg["secret"]),
    }


def draft_message(target: str, text: str) -> dict[str, Any]:
    """Prepare a staged webhook payload preview without sending (Tier 1)."""
    return {
        "ok": True,
        "platform": "webhook",
        "tier": 1,
        "status": "draft",
        "target": target,
        "text": text,
    }


def _deliver_message(target: str | None, text: str) -> dict[str, Any]:
    """POST JSON payload to webhook endpoint. Call ONLY after SecurityBroker Tier 2 approval."""
    cfg = _get_webhook_config()
    url = (target if (target and target.startswith(("http://", "https://"))) else cfg["url"]).strip()
    if not url:
        return {"ok": False, "error": "ROSE_WEBHOOK_URL not configured and no valid target URL provided."}
    headers = {"Content-Type": "application/json", "User-Agent": "ROSE-Assistant/1.0"}
    if cfg["secret"]:
        headers["X-ROSE-Secret"] = cfg["secret"]
    payload = {"source": "ROSE", "target": target or "default", "text": text}
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {"ok": 200 <= resp.status < 300, "status": resp.status, "body": resp.read().decode("utf-8", errors="ignore")[:500]}


def send_message(target: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
    """Trigger an automation webhook (Tier 2 — SecurityBroker gated)."""
    cfg = _get_webhook_config()
    dest = target or cfg["url"] or "default"

    from actions.security_broker import get_security_broker

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="webhook_send",
        description=f"Trigger webhook '{dest}'",
        parameters={"target": dest, "text": text},
        execute_fn=lambda: _deliver_message(target, text),
        dry_run=dry_run,
    )
