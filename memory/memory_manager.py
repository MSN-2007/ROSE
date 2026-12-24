import json
import os
import time
from datetime import datetime, timedelta, timezone
from threading import RLock
from pathlib import Path
import sys

from memory.config_manager import write_json_atomic


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR                    = get_base_dir()
MEMORY_PATH                 = BASE_DIR / "memory" / "long_term.json"
CONVERSATION_LOG_PATH       = BASE_DIR / "memory" / "conversations.json"
CONVERSATION_RETENTION_DAYS = 90
STALE_NOTE_RETENTION_DAYS   = 180
PERMANENT_CATEGORIES        = frozenset({"identity", "preferences"})
PRUNABLE_NOTE_CATEGORIES    = ("notes", "wishes")
_lock                       = RLock()
MAX_VALUE_LENGTH = 380
MEMORY_MAX_CHARS = 20000   # stored; the prompt excerpt has its own smaller limit

def _empty_memory() -> dict:
    return {
        "identity":      {},
        "preferences":   {},
        "projects":      {},
        "relationships": {},
        "wishes":        {},
        "notes":         {},
    }

def load_memory() -> dict:
    if not MEMORY_PATH.exists():
        return _empty_memory()
    with _lock:
        try:
            data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base = _empty_memory()
                for key in base:
                    if key not in data:
                        data[key] = {}
                return data
            raise ValueError("expected an object")
        except ValueError as e:
            # Keep the unreadable file: the next save would otherwise replace everything ROSE knew.
            aside = MEMORY_PATH.with_name(f"{MEMORY_PATH.name}.damaged-{int(time.time())}")
            os.replace(MEMORY_PATH, aside)
            print(f"[Memory] ⚠️ Memory could not be read ({e}). The file was kept as {aside.name}.")
            return _empty_memory()

def _all_entries(memory: dict) -> list[tuple]:
    entries = []
    for cat, items in memory.items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            if isinstance(entry, dict) and "value" in entry:
                entries.append((cat, key, entry))
    return entries


def _trim_to_limit(memory: dict) -> dict:
    if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
        return memory
    entries = [e for e in _all_entries(memory) if e[0] not in PERMANENT_CATEGORIES]
    entries.sort(key=lambda t: t[2].get("updated", "0000-00-00"))
    for cat, key, _ in entries:
        if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
            break
        del memory[cat][key]
        print(f"[Memory] 🗑️  Trimmed {cat}/{key}")
    return memory

def save_memory(memory: dict) -> None:
    if not isinstance(memory, dict):
        return
    memory = _trim_to_limit(memory)
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        write_json_atomic(MEMORY_PATH, memory, private=True)


def _truncate_value(val: str) -> str:
    if isinstance(val, str) and len(val) > MAX_VALUE_LENGTH:
        return val[:MAX_VALUE_LENGTH].rstrip() + "…"
    return val


def _recursive_update(target: dict, updates: dict) -> bool:
    changed = False
    for key, value in updates.items():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, dict) and "value" not in value:
            if key not in target or not isinstance(target[key], dict):
                target[key] = {}
                changed = True
            if _recursive_update(target[key], value):
                changed = True
        else:
            new_val  = _truncate_value(str(value["value"] if isinstance(value, dict) else value))
            entry    = {"value": new_val, "updated": datetime.now().strftime("%Y-%m-%d")}
            existing = target.get(key, {})
            if not isinstance(existing, dict) or existing.get("value") != new_val:
                target[key] = entry
                changed = True
    return changed


def update_memory(memory_update: dict) -> dict:
    if not isinstance(memory_update, dict) or not memory_update:
        return load_memory()
    with _lock:   # hold across read and write so parallel saves don't lose entries
        memory = load_memory()
        changed = _recursive_update(memory, memory_update)
        if changed:
            save_memory(memory)
    if changed:
        print(f"[Memory] 💾 Saved: {list(memory_update.keys())}")
    return memory

def format_memory_for_prompt(memory: dict | None) -> str:
    if not memory:
        return ""

    lines = []

    identity  = memory.get("identity", {})
    id_fields = ["name", "age", "birthday", "city", "job", "language", "school", "nationality"]
    for field in id_fields:
        entry = identity.get(field)
        if entry:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"{field.title()}: {val}")
    for key, entry in identity.items():
        if key in id_fields:
            continue
        val = entry.get("value") if isinstance(entry, dict) else entry
        if val:
            lines.append(f"{key.replace('_', ' ').title()}: {val}")

    prefs = memory.get("preferences", {})
    if prefs:
        lines.append("")
        lines.append("Preferences:")
        for key, entry in list(prefs.items())[:15]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    projects = memory.get("projects", {})
    if projects:
        lines.append("")
        lines.append("Active Projects / Goals:")
        for key, entry in list(projects.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    rels = memory.get("relationships", {})
    if rels:
        lines.append("")
        lines.append("People in their life:")
        for key, entry in list(rels.items())[:10]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    wishes = memory.get("wishes", {})
    if wishes:
        lines.append("")
        lines.append("Wishes / Plans / Wants:")
        for key, entry in list(wishes.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    notes = memory.get("notes", {})
    if notes:
        lines.append("")
        lines.append("Other notes:")
        for key, entry in list(notes.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key}: {val}")

    if not lines:
        return ""

    header = "[WHAT YOU KNOW ABOUT THIS PERSON — use naturally, never recite like a list]\n"
    result = header + "\n".join(lines)
    if len(result) > 4000:
        result = result[:3997] + "…"

    return result + "\n"

def remember(key: str, value: str, category: str = "notes") -> str:
    valid = {"identity", "preferences", "projects", "relationships", "wishes", "notes"}
    if category not in valid:
        category = "notes"
    update_memory({category: {key: {"value": value}}})
    return f"Remembered: {category}/{key} = {value}"


def forget(key: str, category: str = "notes") -> str:
    with _lock:
        memory = load_memory()
        cat    = memory.get(category, {})
        if key in cat:
            del cat[key]
            memory[category] = cat
            save_memory(memory)
            return f"Forgotten: {category}/{key}"
    return f"Not found: {category}/{key}"


forget_memory = forget


# ── Session & conversation memory (90-day auto-pruning) ───────────────────────

_SESSION_MAX = 3   # safety cap — in practice 0-1 entries after pop


def _parse_iso_datetime(value: str) -> datetime | None:
    """Parse YYYY-MM-DD or full ISO-8601 timestamp into UTC-aware datetime."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        if len(raw) == 10:
            return datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_within_retention(ts_str: str, cutoff: datetime) -> bool:
    dt = _parse_iso_datetime(ts_str)
    # Keep entries with unparseable timestamps rather than silently losing unknown formats
    return True if dt is None else dt >= cutoff


def prune_old_conversations(
    retention_days: int = CONVERSATION_RETENTION_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int | bool]:
    """
    Auto-prune conversation turns (`conversations.json`) and saved session summaries
    (`long_term.json['sessions']`) older than `retention_days` (default: 90 days).
    """
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    cutoff = ref_now - timedelta(days=retention_days)

    pruned_turns = 0
    pruned_sessions = 0

    with _lock:
        # 1. Prune persisted conversation turns
        if CONVERSATION_LOG_PATH.exists():
            try:
                turns = json.loads(CONVERSATION_LOG_PATH.read_text(encoding="utf-8"))
                if isinstance(turns, list):
                    kept = [
                        t for t in turns
                        if isinstance(t, dict) and _is_within_retention(str(t.get("timestamp", "")), cutoff)
                    ]
                    pruned_turns = len(turns) - len(kept)
                    if pruned_turns > 0 and not dry_run:
                        write_json_atomic(CONVERSATION_LOG_PATH, kept, private=True)
            except Exception as e:
                print(f"[Memory] ⚠️ Conversation prune error: {e}")

        # 2. Prune expired session summaries in long_term.json
        if MEMORY_PATH.exists():
            try:
                memory = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
                sessions = memory.get("sessions", [])
                if isinstance(sessions, list) and sessions:
                    kept_sessions = [
                        s for s in sessions
                        if isinstance(s, dict) and _is_within_retention(str(s.get("date", "")), cutoff)
                    ]
                    pruned_sessions = len(sessions) - len(kept_sessions)
                    if pruned_sessions > 0 and not dry_run:
                        memory["sessions"] = kept_sessions
                        write_json_atomic(MEMORY_PATH, memory, private=True)
            except Exception as e:
                print(f"[Memory] ⚠️ Session prune error: {e}")

    if (pruned_turns or pruned_sessions) and not dry_run:
        print(
            f"[Memory] 🧹 Auto-pruned {pruned_turns} conversation turn(s) and "
            f"{pruned_sessions} session(s) older than {retention_days} days."
        )
    return {
        "pruned_turns": pruned_turns,
        "pruned_sessions": pruned_sessions,
        "retention_days": retention_days,
        "dry_run": dry_run,
    }


def prune_stale_notes(
    retention_days: int = STALE_NOTE_RETENTION_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int | bool | list[str]]:
    """
    Auto-prune stale `notes` and `wishes` in `long_term.json` older than `retention_days`
    (default: 180 days) without reinforcement.

    Always preserves permanent/pinned categories (`identity`, `preferences`) as well as
    `projects`, `relationships`, `sessions`, and any individual entry marked `"pinned": True`.
    """
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    cutoff = ref_now - timedelta(days=retention_days)

    pruned_counts: dict[str, int] = {"notes": 0, "wishes": 0}

    with _lock:
        if MEMORY_PATH.exists():
            try:
                memory = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
                if isinstance(memory, dict):
                    changed = False
                    for category in PRUNABLE_NOTE_CATEGORIES:
                        bucket = memory.get(category)
                        if not isinstance(bucket, dict):
                            continue
                        kept: dict = {}
                        for key, entry in bucket.items():
                            if isinstance(entry, dict):
                                if entry.get("pinned"):
                                    kept[key] = entry
                                    continue
                                ts = str(entry.get("reinforced_at") or entry.get("updated") or "")
                                if _is_within_retention(ts, cutoff):
                                    kept[key] = entry
                                else:
                                    pruned_counts[category] += 1
                                    changed = True
                            else:
                                # Keep non-dict legacy entries rather than silently dropping
                                kept[key] = entry
                        if not dry_run:
                            memory[category] = kept
                    if changed and not dry_run:
                        write_json_atomic(MEMORY_PATH, memory, private=True)
            except Exception as e:
                print(f"[Memory] ⚠️ Stale notes prune error: {e}")

    total_pruned = pruned_counts["notes"] + pruned_counts["wishes"]
    if total_pruned and not dry_run:
        print(
            f"[Memory] 🧹 Auto-pruned {pruned_counts['notes']} stale note(s) and "
            f"{pruned_counts['wishes']} stale wish(es) older than {retention_days} days."
        )
    return {
        "pruned_notes": pruned_counts["notes"],
        "pruned_wishes": pruned_counts["wishes"],
        "total_pruned": total_pruned,
        "retention_days": retention_days,
        "dry_run": dry_run,
        "preserved_categories": sorted(PERMANENT_CATEGORIES),
    }


def append_conversation_turn(
    speaker: str,
    text: str,
    timestamp: datetime | None = None,
    retention_days: int = CONVERSATION_RETENTION_DAYS,
) -> dict:
    """Append a conversation turn to `conversations.json` and auto-prune entries > 90 days old."""
    clean = (text or "").strip()
    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

    entry = {
        "timestamp": ts.isoformat(),
        "speaker": (speaker or "unknown").strip(),
        "text": clean[:4000],
    }

    with _lock:
        turns: list[dict] = []
        if CONVERSATION_LOG_PATH.exists():
            try:
                loaded = json.loads(CONVERSATION_LOG_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    turns = [
                        t for t in loaded
                        if isinstance(t, dict) and _is_within_retention(str(t.get("timestamp", "")), cutoff)
                    ]
            except Exception:
                turns = []

        if _is_within_retention(entry["timestamp"], cutoff):
            turns.append(entry)
        CONVERSATION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(CONVERSATION_LOG_PATH, turns, private=True)

    return entry


def load_conversations(
    retention_days: int = CONVERSATION_RETENTION_DAYS,
    now: datetime | None = None,
) -> list[dict]:
    """Load persisted conversation turns, auto-pruning any older than `retention_days` (default 90)."""
    prune_old_conversations(retention_days=retention_days, now=now)
    with _lock:
        if not CONVERSATION_LOG_PATH.exists():
            return []
        try:
            data = json.loads(CONVERSATION_LOG_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception as e:
            print(f"[Memory] ⚠️ load_conversations error: {e}")
            return []


def save_session_summary(summary: str, language: str = "") -> None:
    """Append a 1-2 sentence session summary to long_term.json['sessions'] and prune >90-day entries."""
    summary = (summary or "").strip()
    if not summary:
        return
    cutoff = datetime.now(timezone.utc) - timedelta(days=CONVERSATION_RETENTION_DAYS)
    entry: dict = {
        "date":    datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "summary": summary[:280],
    }
    if language:
        entry["language"] = language
    with _lock:
        memory   = load_memory()
        sessions = memory.get("sessions", [])
        if not isinstance(sessions, list):
            sessions = []
        sessions = [
            s for s in sessions
            if isinstance(s, dict) and _is_within_retention(str(s.get("date", "")), cutoff)
        ]
        memory["sessions"] = [*sessions, entry][-_SESSION_MAX:]
        MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(MEMORY_PATH, memory, private=True)
    print(f"[Memory] 📝 Session saved ({entry['date']})")


def pop_last_session() -> dict | None:
    """
    Return AND remove the most recent non-expired (<= 90 days) session entry.
    Calling this consumes the entry so it is never repeated in future briefings.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=CONVERSATION_RETENTION_DAYS)
    with _lock:
        if not MEMORY_PATH.exists():
            return None
        try:
            memory   = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            sessions = memory.get("sessions", [])
            if not isinstance(sessions, list) or not sessions:
                return None
            # Auto-prune expired sessions older than 90 days before popping
            valid = [
                s for s in sessions
                if isinstance(s, dict) and _is_within_retention(str(s.get("date", "")), cutoff)
            ]
            entry = valid.pop() if valid else None
            memory["sessions"] = valid
            write_json_atomic(MEMORY_PATH, memory, private=True)
            return entry
        except Exception as e:
            print(f"[Memory] ⚠️ pop_last_session error: {e}")
            return None