"""
connectors/rss_connector.py — RSS Feed Connector

Fetches and parses RSS/Atom feeds for real-time news digestion.
"""

from __future__ import annotations

import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def fetch_rss(url: str, max_items: int = 5) -> list[dict[str, Any]]:
    """Fetches articles from an RSS feed URL."""
    try:
        if not url.startswith(("http://", "https://")):   # urlopen would also read file://
            raise ValueError("feed address must start with http:// or https://")
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ROSE-Assistant/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read(5_000_000)

        root = ET.fromstring(content)
        items = []

        # RSS 2.0
        for item in root.findall(".//item")[:max_items]:
            title = item.findtext("title", "").strip()
            link = item.findtext("link", "").strip()
            desc = _plain(item.findtext("description", ""))
            pub_date = item.findtext("pubDate", "").strip()
            items.append({
                "title": title,
                "link": link,
                "summary": desc[:250] + "…" if len(desc) > 250 else desc,
                "published": pub_date,
            })

        # Atom fallback
        if not items:
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns)[:max_items]:
                title = entry.findtext("atom:title", "", ns).strip()
                link_elem = entry.find("atom:link", ns)
                link = link_elem.attrib.get("href", "") if link_elem is not None else ""
                summary = _plain(entry.findtext("atom:summary", "", ns))
                pub_date = entry.findtext("atom:updated", "", ns).strip()
                items.append({
                    "title": title,
                    "link": link,
                    "summary": summary[:250] + "…" if len(summary) > 250 else summary,
                    "published": pub_date,
                })

        return items
    except Exception as e:
        return [{"error": f"Failed to fetch RSS: {e}"}]
