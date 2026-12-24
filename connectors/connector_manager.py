"""
connectors/connector_manager.py — personal data sources (Tier 0, read-only).

Each connector reads with credentials the user entered. Credentials live in
config/api_keys.json (git-ignored) and are never returned by list_connectors().
Nothing here sends, edits or deletes anything on a remote service.
"""
from __future__ import annotations

import email
import email.header
import imaplib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from memory.config_manager import load_api_keys, update_config

from .rss_connector import fetch_rss

_TIMEOUT = 15


def _field(key: str, label: str, secret: bool = False, required: bool = True, hint: str = "") -> dict[str, Any]:
    return {"key": key, "label": label, "secret": secret, "required": required, "hint": hint}


def _header(raw: str | None) -> str:
    try:
        return str(email.header.make_header(email.header.decode_header(raw or "")))
    except Exception:
        return raw or ""


def _fetch_gmail(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Unread mail headers. The mailbox is opened read-only, so nothing is marked as read."""
    box = imaplib.IMAP4_SSL(cfg.get("host") or "imap.gmail.com", timeout=_TIMEOUT)
    try:
        box.login(cfg["address"], cfg["app_password"].replace(" ", ""))
        box.select("INBOX", readonly=True)
        _, found = box.search(None, "UNSEEN")
        items = []
        for num in reversed(found[0].split()[-limit:]):
            _, data = box.fetch(num, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            msg = email.message_from_bytes(data[0][1])
            items.append({"title": _header(msg["Subject"]) or "(no subject)",
                          "summary": f"From {_header(msg['From'])}", "published": msg["Date"] or ""})
        return items
    finally:
        try:
            box.logout()
        except Exception:
            pass


def _fetch_calendar(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    import icalendar
    import recurring_ical_events

    url = re.sub(r"^webcal://", "https://", cfg["ics_url"].strip())
    if not url.startswith("https://"):
        raise ValueError("the calendar address must start with https:// or webcal://")
    resp = requests.get(url, timeout=_TIMEOUT)
    resp.raise_for_status()
    now = datetime.now().astimezone()
    events = recurring_ical_events.of(icalendar.Calendar.from_ical(resp.text)).between(now, now + timedelta(days=7))

    def start(ev: Any) -> datetime:
        dt = ev["DTSTART"].dt
        if not isinstance(dt, datetime):
            dt = datetime(dt.year, dt.month, dt.day)
        return dt.astimezone()

    return [{"title": str(ev.get("SUMMARY", "Untitled event")), "published": start(ev).strftime("%a %d %b, %H:%M"),
             "summary": str(ev.get("LOCATION", "")), "start": start(ev).isoformat()}
            for ev in sorted(events, key=start)[:limit]]


def _fetch_notion(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    resp = requests.post(
        "https://api.notion.com/v1/search", timeout=_TIMEOUT,
        headers={"Authorization": f"Bearer {cfg['api_key']}", "Notion-Version": "2022-06-28"},
        json={"page_size": limit, "sort": {"direction": "descending", "timestamp": "last_edited_time"}})
    resp.raise_for_status()
    items = []
    for page in resp.json().get("results", []):
        parts = page.get("title") or next(
            (p["title"] for p in page.get("properties", {}).values() if p.get("type") == "title"), [])
        items.append({"title": "".join(t.get("plain_text", "") for t in parts) or "Untitled",
                      "link": page.get("url", ""), "published": page.get("last_edited_time", ""), "summary": ""})
    return items


def _fetch_slack(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    resp = requests.get("https://slack.com/api/conversations.history", timeout=_TIMEOUT,
                        headers={"Authorization": f"Bearer {cfg['token']}"},
                        params={"channel": cfg["channel"], "limit": limit})
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack said: {data.get('error', 'unknown error')}")
    return [{"title": m.get("text", "")[:200], "summary": m.get("user", ""),
             "published": datetime.fromtimestamp(float(m["ts"]), timezone.utc).astimezone().strftime("%d %b %H:%M")}
            for m in data.get("messages", [])]


def _fetch_telegram(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.telegram_connector import fetch_updates
    res = fetch_updates(limit)
    if not res["ok"]:
        raise RuntimeError(res.get("error") or "Telegram refused the request")
    return [{"title": m["text"], "summary": str(m["from"] or ""),
             "published": datetime.fromtimestamp(m["date"], timezone.utc).astimezone().strftime("%d %b %H:%M")}
            for m in res["messages"] if m["text"] and m["date"]]


def _fetch_whatsapp(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """WhatsApp's API can't read messages, so this reports how sending is set up."""
    from connectors.whatsapp_connector import get_status
    status = get_status()
    if not status["ok"]:
        raise RuntimeError("add a bridge address, or an access token and phone number ID")
    way = "your local bridge" if status["mode"] == "local_bridge" else "the Meta Cloud API"
    return [{"title": f"Ready to send through {way}", "summary": "", "published": ""}]


def _fetch_rss(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    urls = [u for u in re.split(r"[\s,]+", cfg.get("url") or "") if u] or ["https://news.ycombinator.com/rss"]
    for url in urls:
        items += fetch_rss(url, max_items=limit)
    if items and all("error" in i for i in items):
        raise RuntimeError(items[0]["error"])
    return [i for i in items if "error" not in i]


def _fetch_obsidian(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.obsidian_connector import get_obsidian_connector
    return [{"title": n["title"], "summary": n["path"], "published": n["modified"]}
            for n in get_obsidian_connector().list_notes(max_results=limit)]


def _fetch_discord(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.discord_connector import fetch_messages
    res = fetch_messages(cfg.get("channel_id") or cfg.get("default_channel"), limit=limit)
    if not res["ok"]:
        raise RuntimeError(res.get("error") or "Discord refused the request")
    return [{"title": m["text"][:200], "summary": m["author"], "published": m.get("timestamp", "")}
            for m in res["messages"]]


def _fetch_matrix(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.matrix_connector import fetch_messages
    res = fetch_messages(cfg.get("room_id") or cfg.get("default_room"), limit=limit)
    if not res["ok"]:
        raise RuntimeError(res.get("error") or "Matrix refused the request")
    return [{"title": m["text"][:200], "summary": m["sender"], "published": str(m.get("origin_server_ts", ""))}
            for m in res["messages"]]


def _fetch_signal(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.signal_connector import fetch_messages
    res = fetch_messages(limit=limit)
    if not res["ok"]:
        raise RuntimeError(res.get("error") or "Signal bridge refused the request")
    return [{"title": m["text"][:200], "summary": m["source"], "published": str(m.get("timestamp", ""))}
            for m in res["messages"]]


def _fetch_webhook(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from connectors.webhook_connector import get_status
    status = get_status()
    if not status["ok"]:
        raise RuntimeError("add a webhook URL in Connectors or ROSE_WEBHOOK_URL")
    return [{"title": "Webhook endpoint ready for Tier-2 gated triggers", "summary": "", "published": ""}]


def _fetch_home(cfg: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    from actions.smart_home import list_entities
    return [{"title": e["name"], "summary": e["state"], "published": e["entity"]} for e in list_entities()[:limit]]


class ConnectorManager:
    CONNECTORS: list[dict[str, Any]] = [
        {"id": "rss", "name": "RSS feeds", "category": "News", "description": "Headlines from feeds you choose.",
         "fields": [_field("url", "Feed addresses", hint="One or more, separated by spaces", required=False)]},
        {"id": "gmail", "name": "Gmail", "category": "Email",
         "description": "Unread subjects and senders. Reads only, and never marks mail as read.",
         "fields": [_field("address", "Email address"),
                    _field("app_password", "App password", True,
                           hint="Create one at myaccount.google.com/apppasswords. Your normal password won't work.")]},
        {"id": "gcalendar", "name": "Calendar", "category": "Planning",
         "description": "The next seven days from Google, Outlook or Apple Calendar.",
         "fields": [_field("ics_url", "Private iCal address", True,
                           hint="Google Calendar: Settings, your calendar, Secret address in iCal format")]},
        {"id": "notion", "name": "Notion", "category": "Notes", "description": "Your recently edited pages.",
         "fields": [_field("api_key", "Integration secret", True,
                           hint="From notion.so/my-integrations. Share pages with the integration.")]},
        {"id": "slack", "name": "Slack", "category": "Chat", "description": "Recent messages from one channel.",
         "fields": [_field("token", "Bot token", True, hint="Needs the channels:history scope"),
                    _field("channel", "Channel ID"),
                    _field("webhook_url", "Webhook address", True, required=False, hint="Only for sending without a bot")]},
        {"id": "telegram", "name": "Telegram", "category": "Chat", "description": "Messages people send to your bot.",
         "fields": [_field("bot_token", "Bot token", True, hint="From @BotFather in Telegram"),
                    _field("chat_id", "Your chat ID", required=False)]},
        {"id": "whatsapp", "name": "WhatsApp", "category": "Chat",
         "description": "Sending only, through your own bridge or the Meta Cloud API.",
         "fields": [_field("bridge_url", "Local bridge address", required=False),
                    _field("access_token", "Cloud API access token", True, required=False),
                    _field("phone_number_id", "Cloud API phone number ID", required=False)]},
        {"id": "discord", "name": "Discord", "category": "Chat",
         "description": "Read channel messages and send Tier-2 gated replies via Bot Token or Webhook.",
         "fields": [_field("bot_token", "Bot token", True, required=False),
                    _field("channel_id", "Default channel ID", required=False),
                    _field("webhook_url", "Webhook URL", True, required=False)]},
        {"id": "matrix", "name": "Matrix", "category": "Chat",
         "description": "Self-hosted/federated Matrix rooms (Element, Synapse, Conduit).",
         "fields": [_field("homeserver", "Homeserver URL", hint="For example https://matrix.org"),
                    _field("access_token", "Access token", True),
                    _field("room_id", "Default room ID", required=False)]},
        {"id": "signal", "name": "Signal", "category": "Chat",
         "description": "Local-first Signal messaging via signal-cli-rest-api bridge.",
         "fields": [_field("api_url", "Bridge URL", hint="For example http://localhost:8080"),
                    _field("sender_number", "Sender phone number"),
                    _field("default_recipient", "Default recipient", required=False)]},
        {"id": "webhook", "name": "Webhook (n8n / Automation)", "category": "Automation",
         "description": "OpenClaw-style outbound JSON triggers for n8n, Zapier, Make, or local APIs.",
         "fields": [_field("url", "Webhook URL"),
                    _field("secret", "Shared secret header", True, required=False)]},
        {"id": "obsidian", "name": "Obsidian", "category": "Notes",
         "description": "Search and write notes in your local vault.",
         "fields": [_field("vault_path", "Vault folder", hint="Full path on this computer")]},
        {"id": "home_assistant", "name": "Home Assistant", "category": "Smart home",
         "description": "See and control lights, switches, scenes and locks.",
         "fields": [_field("url", "Address", hint="For example http://homeassistant.local:8123"),
                    _field("token", "Long-lived access token", True, hint="From your Home Assistant profile page")]},
    ]
    _FETCHERS: dict[str, Callable[[dict[str, Any], int], list[dict[str, Any]]]] = {
        "rss": _fetch_rss, "gmail": _fetch_gmail, "gcalendar": _fetch_calendar, "notion": _fetch_notion,
        "slack": _fetch_slack, "telegram": _fetch_telegram, "whatsapp": _fetch_whatsapp,
        "discord": _fetch_discord, "matrix": _fetch_matrix, "signal": _fetch_signal, "webhook": _fetch_webhook,
        "obsidian": _fetch_obsidian, "home_assistant": _fetch_home,
    }

    @classmethod
    def _spec(cls, connector_id: str) -> dict[str, Any] | None:
        return next((c for c in cls.CONNECTORS if c["id"] == connector_id), None)

    @staticmethod
    def _saved() -> dict[str, dict[str, Any]]:
        saved = load_api_keys().get("connectors", {})
        return saved if isinstance(saved, dict) else {}

    def get_settings(self, connector_id: str) -> dict[str, Any]:
        """Raw settings, for use inside ROSE only. Never send these to a client."""
        return dict(self._saved().get(connector_id, {}))

    def is_connected(self, connector_id: str) -> bool:
        cfg = self._saved().get(connector_id)
        return bool(cfg and cfg.get("enabled", True))

    def list_connectors(self) -> list[dict[str, Any]]:
        saved = self._saved()
        out = []
        for spec in self.CONNECTORS:
            cfg = saved.get(spec["id"], {})
            shown = {f["key"]: ("••••••" if f["secret"] else cfg[f["key"]])
                     for f in spec["fields"] if cfg.get(f["key"])}
            out.append({**spec, "connected": self.is_connected(spec["id"]), "config": shown})
        return out

    def configure_connector(self, connector_id: str, settings: dict[str, Any]) -> dict[str, Any]:
        spec = self._spec(connector_id)
        if not spec:
            return {"ok": False, "error": f"Unknown connector '{connector_id}'"}
        cfg = self.get_settings(connector_id)
        for f in spec["fields"]:
            value = str(settings.get(f["key"], "")).strip()
            if value and value != "••••••":   # an untouched masked field keeps its saved value
                cfg[f["key"]] = value
        missing = [f["label"] for f in spec["fields"] if f["required"] and not cfg.get(f["key"])]
        if missing:
            return {"ok": False, "error": f"Missing: {', '.join(missing)}"}
        if connector_id == "obsidian":
            from connectors.obsidian_connector import get_obsidian_connector
            if not Path(cfg["vault_path"]).expanduser().is_dir():
                return {"ok": False, "error": "That folder does not exist on this computer"}
            get_obsidian_connector().set_vault_path(cfg["vault_path"])
        update_config({"connectors": {**self._saved(), connector_id: {**cfg, "enabled": True}}})
        return {"ok": True, "connector_id": connector_id, "status": "configured"}

    def disconnect_connector(self, connector_id: str) -> dict[str, Any]:
        saved = self._saved()
        if saved.pop(connector_id, None) is not None:
            update_config({"connectors": saved})
        return {"ok": True, "connector_id": connector_id, "status": "disconnected"}

    def fetch_data(self, connector_id: str, limit: int = 10, **_: Any) -> dict[str, Any]:
        """Read a connector: {"ok": True, "items": [...]} or {"ok": False, "error": ...}."""
        if connector_id not in self._FETCHERS:
            return {"ok": False, "error": f"Unknown connector '{connector_id}'"}
        if not self.is_connected(connector_id) and connector_id not in ("rss", "obsidian"):
            return {"ok": False, "error": f"{self._spec(connector_id)['name']} is not connected. Add it in Connectors."}
        try:
            return {"ok": True, "items": self._FETCHERS[connector_id](self.get_settings(connector_id), limit)}
        except Exception as e:
            return {"ok": False, "error": f"{self._spec(connector_id)['name']}: {e}"}

    def send_message(self, connector_id: str, target: str | None, text: str, dry_run: bool = True) -> dict[str, Any]:
        """Send through Slack, Telegram, WhatsApp, Discord, Matrix, Signal or Webhook (Tier 2 broker-gated)."""
        from connectors import (
            discord_connector,
            matrix_connector,
            signal_connector,
            slack_connector,
            telegram_connector,
            webhook_connector,
            whatsapp_connector,
        )
        senders = {
            "slack": slack_connector,
            "telegram": telegram_connector,
            "whatsapp": whatsapp_connector,
            "discord": discord_connector,
            "matrix": matrix_connector,
            "signal": signal_connector,
            "webhook": webhook_connector,
        }
        module = senders.get(connector_id.strip().lower())
        if not module:
            return {"ok": False, "error": f"Connector '{connector_id}' does not support send_message."}
        return module.send_message(target, text, dry_run=dry_run)


_mgr = ConnectorManager()


def get_connector_manager() -> ConnectorManager:
    return _mgr


def read_connector(parameters: dict, player=None) -> str:
    """Tool wrapper: read recent items from one connected source."""
    source = str(parameters.get("source", "")).lower().strip()
    source = {"email": "gmail", "mail": "gmail", "calendar": "gcalendar", "news": "rss"}.get(source, source)
    res = _mgr.fetch_data(source, limit=int(parameters.get("limit") or 8))
    if not res["ok"]:
        return res["error"]
    if not res["items"]:
        return "Nothing new there."
    return "\n".join(f"- {i['title']}" + (f" ({i['published']})" if i.get("published") else "")
                     + (f": {i['summary']}" if i.get("summary") else "") for i in res["items"])


def send_connector_message(parameters: dict, player=None) -> str:
    """
    Tool wrapper: deliver a Slack, Telegram, or WhatsApp message via ToolDispatcher.
    Tier 2 gated by `ToolDispatcher` + `SecurityBroker` (requires `confirmed='yes'` set
    only after explicit user approval, avoiding double-gating).
    """
    if str(parameters.get("confirmed", "")).lower() != "yes":
        return "Blocked: send_connector_message requires Security Broker Tier 2 confirmation."

    platform = str(parameters.get("platform") or parameters.get("source") or "").lower().strip()
    target = str(parameters.get("target") or "").strip() or None
    text = str(parameters.get("text") or "").strip()
    if not platform or not text:
        return "Provide both platform (slack | telegram | whatsapp) and text."

    from connectors import (
        discord_connector,
        matrix_connector,
        signal_connector,
        slack_connector,
        telegram_connector,
        webhook_connector,
        whatsapp_connector,
    )
    senders = {
        "slack": slack_connector,
        "telegram": telegram_connector,
        "whatsapp": whatsapp_connector,
        "discord": discord_connector,
        "matrix": matrix_connector,
        "signal": signal_connector,
        "webhook": webhook_connector,
    }
    module = senders.get(platform)
    if not module:
        return (
            f"Unsupported messaging connector '{platform}'. "
            "Use: slack, telegram, whatsapp, discord, matrix, signal, webhook."
        )

    res = module._deliver_message(target, text)
    if res.get("ok"):
        return f"Sent {platform} message to {target or 'default target'}."
    return f"Failed to send {platform} message: {res.get('error', res)}"
