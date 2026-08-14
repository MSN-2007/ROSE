"""
connectors/obsidian_connector.py — ROSE Obsidian Vault Connector

Integrates local Obsidian / Markdown vaults with ROSE for bi-directional knowledge:
- Search and retrieve personal notes, ideas, and knowledge graph links [[WikiLink]].
- Parse YAML frontmatter metadata and tags.
- Write research digests, voice notes, and daily summaries directly to the vault.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"

_TEXT_EXTENSIONS = {".md", ".markdown", ".txt"}
_SKIP_DIRS = {".obsidian", ".git", ".trash", "__pycache__", "node_modules", ".venv"}


def _get_configured_vault_path() -> Path:
    """Detect or load configured Obsidian vault path."""
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            conn_cfg = cfg.get("connectors", {}).get("obsidian", {})
            if conn_cfg.get("vault_path"):
                p = Path(conn_cfg["vault_path"])
                if p.exists():
                    return p
        except Exception:
            pass

    # Default to local vault in BASE_DIR, or user-configured path
    candidates = [
        BASE_DIR / "obsidian_vault",
        Path.home() / "Documents" / "Obsidian Vault",
        Path.home() / "Obsidian",
    ]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c

    # Fallback to local folder in BASE_DIR
    fallback = BASE_DIR / "obsidian_vault"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract YAML frontmatter and body."""
    if not text.startswith("---"):
        return {}, text

    rest = text[3:]
    end_marker = "\n---"
    end_idx = rest.find(end_marker)
    if end_idx == -1:
        return {}, text

    raw_fm = rest[:end_idx]
    body_start = end_idx + len(end_marker)
    if body_start < len(rest) and rest[body_start] == "\n":
        body_start += 1
    body = rest[body_start:]

    metadata: dict[str, Any] = {}
    for line in raw_fm.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, raw_value = line.partition(":")
        key = key.strip()
        raw_value = raw_value.strip()
        if not key:
            continue

        if raw_value.startswith("[") and raw_value.endswith("]"):
            inner = raw_value[1:-1]
            items = [v.strip().strip("'\"") for v in inner.split(",") if v.strip()]
            metadata[key] = items
        else:
            metadata[key] = raw_value.strip("'\"")

    return metadata, body


class ObsidianConnector:
    """Interacts with a local Obsidian markdown vault."""

    def __init__(self, vault_path: Path | str | None = None) -> None:
        self.vault_path = Path(vault_path) if vault_path else _get_configured_vault_path()
        self.vault_path.mkdir(parents=True, exist_ok=True)

    def set_vault_path(self, path: str | Path) -> bool:
        p = Path(path)
        if p.exists() and p.is_dir():
            self.vault_path = p
            # Persist to config
            if CONFIG_FILE.exists():
                try:
                    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                    if "connectors" not in cfg:
                        cfg["connectors"] = {}
                    cfg["connectors"]["obsidian"] = {"vault_path": str(p), "enabled": True}
                    CONFIG_FILE.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
                except Exception:
                    pass
            return True
        return False

    def list_notes(self, max_results: int = 50) -> list[dict[str, Any]]:
        """List all markdown notes in vault with timestamps."""
        notes = []
        for root, dirs, files in os.walk(self.vault_path):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for file in files:
                ext = Path(file).suffix.lower()
                if ext in _TEXT_EXTENSIONS:
                    fp = Path(root) / file
                    rel = fp.relative_to(self.vault_path)
                    try:
                        st = fp.stat()
                        notes.append({
                            "title": fp.stem,
                            "path": str(rel),
                            "size": st.st_size,
                            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                        })
                    except Exception:
                        pass
        notes.sort(key=lambda x: x["modified"], reverse=True)
        return notes[:max_results]

    def search_notes(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        """Search notes by content and title keywords."""
        q_lower = query.lower()
        results = []

        for root, dirs, files in os.walk(self.vault_path):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for file in files:
                if Path(file).suffix.lower() in _TEXT_EXTENSIONS:
                    fp = Path(root) / file
                    try:
                        text = fp.read_text(encoding="utf-8", errors="ignore")
                        meta, body = _parse_frontmatter(text)

                        # Match in title, body, or tags
                        title_match = q_lower in fp.stem.lower()
                        body_match = q_lower in body.lower()
                        tags_match = any(q_lower in str(t).lower() for t in meta.get("tags", []))

                        if title_match or body_match or tags_match:
                            # Extract snippet
                            snippet = ""
                            if body_match:
                                idx = body.lower().find(q_lower)
                                start = max(0, idx - 60)
                                end = min(len(body), idx + 140)
                                snippet = ("..." if start > 0 else "") + body[start:end].strip() + ("..." if end < len(body) else "")
                            else:
                                snippet = body[:160].strip() + "..."

                            # Extract wikilinks [[Link]]
                            wikilinks = re.findall(r"\[\[(.*?)\]\]", body)

                            results.append({
                                "title": fp.stem,
                                "path": str(fp.relative_to(self.vault_path)),
                                "snippet": snippet,
                                "tags": meta.get("tags", []),
                                "wikilinks": wikilinks[:5],
                                "score": 2 if title_match else 1,
                            })
                    except Exception:
                        continue

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:max_results]

    def read_note(self, note_name: str) -> dict[str, Any]:
        """Read a note by title or relative path."""
        target = self.vault_path / note_name
        if not target.exists() and not target.suffix:
            target = self.vault_path / f"{note_name}.md"

        # Search recursively if not in root
        if not target.exists():
            for root, _, files in os.walk(self.vault_path):
                for f in files:
                    if Path(f).stem.lower() == note_name.lower() or f.lower() == note_name.lower():
                        target = Path(root) / f
                        break
                if target.exists():
                    break

        if not target.exists():
            return {"error": f"Note '{note_name}' not found in vault."}

        try:
            content = target.read_text(encoding="utf-8", errors="ignore")
            meta, body = _parse_frontmatter(content)
            wikilinks = re.findall(r"\[\[(.*?)\]\]", body)
            return {
                "title": target.stem,
                "path": str(target.relative_to(self.vault_path)),
                "metadata": meta,
                "content": body,
                "wikilinks": wikilinks,
            }
        except Exception as e:
            return {"error": f"Error reading note: {e}"}

    def write_note(self, title: str, content: str, folder: str = "", tags: list[str] | None = None) -> dict[str, Any]:
        """Create or overwrite a note in the vault."""
        target_dir = self.vault_path / folder if folder else self.vault_path
        target_dir.mkdir(parents=True, exist_ok=True)

        clean_title = re.sub(r'[<>:"/\\|?*]', '_', title).strip(". ")
        target_file = target_dir / f"{clean_title}.md"

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        frontmatter_lines = [
            "---",
            f"title: \"{title}\"",
            f"created: \"{now}\"",
            f"tags: {json.dumps(tags or ['rose', 'ai-digest'])}",
            "---\n",
        ]
        full_text = "\n".join(frontmatter_lines) + content

        target_file.write_text(full_text, encoding="utf-8")
        return {
            "ok": True,
            "title": clean_title,
            "path": str(target_file.relative_to(self.vault_path)),
            "message": f"Note '{clean_title}' saved to Obsidian vault.",
        }

    def append_to_daily_note(self, content: str) -> dict[str, Any]:
        """Append content with a timestamp to today's daily note (Daily Notes/YYYY-MM-DD.md)."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        now_time = datetime.now().strftime("%H:%M")
        daily_dir = self.vault_path / "Daily Notes"
        daily_dir.mkdir(parents=True, exist_ok=True)
        daily_file = daily_dir / f"{today_str}.md"

        entry = f"\n\n### {now_time} — ROSE Digest / Voice Note\n{content}"

        if not daily_file.exists():
            header = f"# Daily Note — {today_str}\n\nTags: #daily #rose\n"
            daily_file.write_text(header + entry, encoding="utf-8")
        else:
            with open(daily_file, "a", encoding="utf-8") as f:
                f.write(entry)

        return {
            "ok": True,
            "path": f"Daily Notes/{today_str}.md",
            "message": f"Appended update to daily note for {today_str}.",
        }


_obsidian_instance = ObsidianConnector()

def get_obsidian_connector() -> ObsidianConnector:
    return _obsidian_instance
