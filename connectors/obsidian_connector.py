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


def _default_obsidian_app_config() -> Path:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        return Path(appdata) / "obsidian" / "obsidian.json" if appdata else Path.home() / "AppData" / "Roaming" / "obsidian" / "obsidian.json"
    if os.uname().sysname == "Darwin":  # type: ignore[attr-defined]
        return Path.home() / "Library" / "Application Support" / "obsidian" / "obsidian.json"
    return Path.home() / ".config" / "obsidian" / "obsidian.json"


OBSIDIAN_APP_CONFIG = _default_obsidian_app_config()

_TEXT_EXTENSIONS = {".md", ".markdown", ".txt"}
_SKIP_DIRS = {".obsidian", ".git", ".trash", "__pycache__", "node_modules", ".venv"}


def discover_desktop_vaults() -> list[Path]:
    """Read Obsidian Desktop's obsidian.json to auto-detect existing user vaults (open vault first)."""
    if not OBSIDIAN_APP_CONFIG.exists():
        return []
    try:
        data = json.loads(OBSIDIAN_APP_CONFIG.read_text(encoding="utf-8"))
        vaults_map = data.get("vaults", {})
        if not isinstance(vaults_map, dict):
            return []
        entries = list(vaults_map.values())
        entries.sort(key=lambda v: (bool(v.get("open", False)), int(v.get("ts", 0))), reverse=True)
        found: list[Path] = []
        for v in entries:
            raw = v.get("path")
            if raw:
                p = Path(raw)
                if p.exists() and p.is_dir():
                    found.append(p)
        return found
    except Exception:
        return []


def _get_configured_vault_path() -> Path:
    """Detect or load configured Obsidian vault path (config -> Obsidian Desktop -> standard dirs -> local)."""
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            conn_cfg = cfg.get("connectors", {}).get("obsidian", {})
            if conn_cfg.get("vault_path"):
                p = Path(conn_cfg["vault_path"])
                if p.exists() and p.is_dir():
                    return p
        except Exception:
            pass

    desktop_vaults = discover_desktop_vaults()
    if desktop_vaults:
        return desktop_vaults[0]

    candidates = [
        BASE_DIR / "obsidian_vault",
        Path.home() / "Documents" / "Obsidian Vault",
        Path.home() / "Obsidian",
    ]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c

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
            self._persist_vault_config(p)
            return True
        return False

    def _persist_vault_config(self, path: Path) -> None:
        try:
            from memory.config_manager import write_json_atomic
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
            if not isinstance(cfg, dict):
                cfg = {}
            cfg.setdefault("connectors", {})
            cfg["connectors"]["obsidian"] = {"vault_path": str(path), "enabled": True}
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(CONFIG_FILE, cfg, private=True)
        except Exception:
            pass

    def auto_setup_vault(self, vault_path: Path | str | None = None, persist: bool = True) -> dict[str, Any]:
        """
        Automatically detect an existing Obsidian vault or initialize a ready-to-use local vault,
        create starter folders/note if empty, and persist configuration so search works immediately.
        """
        target = Path(vault_path) if vault_path else _get_configured_vault_path()
        created_new = not target.exists()
        target.mkdir(parents=True, exist_ok=True)
        self.vault_path = target

        (target / ".obsidian").mkdir(exist_ok=True)
        for sub in ("Daily Notes", "Projects", "Research"):
            (target / sub).mkdir(exist_ok=True)

        existing_notes = self.list_notes(max_results=1)
        if not existing_notes:
            welcome = target / "Welcome.md"
            welcome.write_text(
                "---\n"
                "title: \"ROSE Obsidian Vault\"\n"
                "tags: [\"rose\", \"index\", \"welcome\"]\n"
                "---\n\n"
                "# Welcome to Your ROSE Obsidian Vault\n\n"
                "This vault was auto-configured by **Project ROSE**.\n"
                "- Open this folder in Obsidian Desktop via **Open folder as vault**.\n"
                "- Ask ROSE to search, read, write notes, or append to `Daily Notes/`.\n",
                encoding="utf-8",
            )

        if persist:
            self._persist_vault_config(target)

        return {
            "ok": True,
            "vault_path": str(target),
            "created_new": created_new,
            "note_count": len(self.list_notes(max_results=500)),
        }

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
        """Search notes by exact phrase and multi-keyword relevance across title, tags, and body."""
        q_clean = (query or "").strip()
        if not q_clean:
            return []
        q_lower = q_clean.lower()
        tokens = [t for t in re.findall(r"[a-z0-9_+-]+", q_lower) if len(t) >= 2]
        if not tokens:
            tokens = [q_lower]
        results = []

        for root, dirs, files in os.walk(self.vault_path):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for file in files:
                if Path(file).suffix.lower() in _TEXT_EXTENSIONS:
                    fp = Path(root) / file
                    try:
                        text = fp.read_text(encoding="utf-8", errors="ignore")
                        meta, body = _parse_frontmatter(text)
                        title_low = fp.stem.lower()
                        body_low = body.lower()
                        tags_raw = meta.get("tags", [])
                        if isinstance(tags_raw, str):
                            tags_raw = [tags_raw]
                        tags_low = " ".join(str(t).lower() for t in tags_raw)

                        score = 0
                        if q_lower in title_low:
                            score += 5
                        if q_lower in tags_low:
                            score += 4
                        if q_lower in body_low:
                            score += 3

                        matched_tokens = 0
                        first_body_idx = -1
                        for tok in tokens:
                            hit = False
                            if tok in title_low:
                                score += 2
                                hit = True
                            if tok in tags_low:
                                score += 2
                                hit = True
                            idx = body_low.find(tok)
                            if idx != -1:
                                score += 1
                                hit = True
                                if first_body_idx == -1 or idx < first_body_idx:
                                    first_body_idx = idx
                            if hit:
                                matched_tokens += 1

                        if score > 0 and matched_tokens > 0:
                            if matched_tokens == len(tokens) and len(tokens) > 1:
                                score += 3

                            anchor = body_low.find(q_lower)
                            if anchor == -1:
                                anchor = first_body_idx

                            if anchor != -1:
                                start = max(0, anchor - 60)
                                end = min(len(body), anchor + 140)
                                snippet = ("..." if start > 0 else "") + body[start:end].strip() + ("..." if end < len(body) else "")
                            else:
                                snippet = body[:160].strip() + ("..." if len(body) > 160 else "")

                            wikilinks = re.findall(r"\[\[(.*?)\]\]", body)

                            results.append({
                                "title": fp.stem,
                                "path": str(fp.relative_to(self.vault_path)),
                                "snippet": snippet,
                                "tags": tags_raw,
                                "wikilinks": wikilinks[:5],
                                "score": score,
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
