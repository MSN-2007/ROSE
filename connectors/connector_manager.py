"""
connectors/connector_manager.py — ROSE Data Source Connector Manager

Manages configuration and connection status for personal data sources
such as Gmail, Google Calendar, Notion, RSS, Slack, and Obsidian.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from .rss_connector import fetch_rss

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"


class ConnectorManager:
    CONNECTORS = [
        {
            "id": "rss",
            "name": "RSS Feeds",
            "category": "News & Web",
            "description": "Real-time news digestion and topic tracking via RSS/Atom feeds",
            "auth_type": "url",
            "icon": "rss",
        },
        {
            "id": "gmail",
            "name": "Gmail",
            "category": "Email & Messages",
            "description": "Read unread emails and synthesize morning briefings",
            "auth_type": "oauth2",
            "icon": "mail",
        },
        {
            "id": "gcalendar",
            "name": "Google Calendar",
            "category": "Productivity",
            "description": "Check upcoming events, meetings, and daily agenda",
            "auth_type": "oauth2",
            "icon": "calendar",
        },
        {
            "id": "notion",
            "name": "Notion",
            "category": "Notes & Knowledge",
            "description": "Sync personal notes, databases, and project tasks",
            "auth_type": "api_key",
            "icon": "book-open",
        },
        {
            "id": "slack",
            "name": "Slack",
            "category": "Chat & Teams",
            "description": "Monitor workspace channels and draft contextual replies",
            "auth_type": "token",
            "icon": "message-square",
        },
        {
            "id": "obsidian",
            "name": "Obsidian Vault",
            "category": "Local Knowledge",
            "description": "Digest web research and voice notes directly into Markdown vault",
            "auth_type": "path",
            "icon": "folder",
        },
    ]

    def __init__(self) -> None:
        pass

    def _load_config(self) -> dict[str, Any]:
        if not CONFIG_FILE.exists():
            return {}
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_config(self, cfg: dict[str, Any]) -> None:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")

    def list_connectors(self) -> list[dict[str, Any]]:
        cfg = self._load_config()
        active_connectors = cfg.get("connectors", {})

        result = []
        for conn in self.CONNECTORS:
            c_id = conn["id"]
            is_connected = c_id in active_connectors and bool(active_connectors[c_id].get("enabled", True))
            result.append({
                **conn,
                "connected": is_connected,
                "config": active_connectors.get(c_id, {}),
            })
        return result

    def configure_connector(self, connector_id: str, settings: dict[str, Any]) -> dict[str, Any]:
        cfg = self._load_config()
        if "connectors" not in cfg:
            cfg["connectors"] = {}

        cfg["connectors"][connector_id] = {
            **settings,
            "enabled": True,
        }
        self._save_config(cfg)
        return {"ok": True, "connector_id": connector_id, "status": "configured"}

    def disconnect_connector(self, connector_id: str) -> dict[str, Any]:
        cfg = self._load_config()
        if "connectors" in cfg and connector_id in cfg["connectors"]:
            del cfg["connectors"][connector_id]
            self._save_config(cfg)
        return {"ok": True, "connector_id": connector_id, "status": "disconnected"}

    def fetch_data(self, connector_id: str, **kwargs: Any) -> Any:
        if connector_id == "rss":
            url = kwargs.get("url") or "https://news.ycombinator.com/rss"
            return fetch_rss(url)
        return {"message": f"Connector '{connector_id}' ready for syncing."}


_mgr = ConnectorManager()

def get_connector_manager() -> ConnectorManager:
    return _mgr
