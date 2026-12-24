"""
actions/sort_files.py — sort a folder by what the files are about.

`plan` reads names and the start of each document and changes nothing. `apply` moves exactly
what the plan showed, after approval. `undo` puts everything back. Nothing is ever deleted
or overwritten, and folders are left alone.
"""
from __future__ import annotations

import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from actions.file_controller import _is_safe_path, _resolve_path
from memory.db import keep_note, read_note

MAX_FILES = 300
_READABLE = {".pdf", ".docx", ".txt", ".md", ".csv", ".html", ".rtf", ".json", ".xml"}
_LEAVE = {".lnk", ".url", ".ini", ".tmp", ".part", ".crdownload", ".download", ".partial"}
# First match wins. The words are looked for in the name and in the start of the text.
_TOPICS = [(name, re.compile(words, re.I)) for name, words in (
    ("Tickets and travel", r"boarding ?pass|e-?ticket|itinerary|\bPNR\b|flight (no|number)|hotel booking|booking (reference|confirmation)|\bIRCTC\b|\bvisa application"),
    ("Payslips and tax", r"pay ?slip|salary slip|form ?16\b|income tax|tax return|\bITR\b|\bW-?2\b|\bP60\b|\bTDS\b"),
    ("Bank", r"bank statement|account statement|statement of account|opening balance|closing balance|credit card statement"),
    ("Invoices and receipts", r"\binvoice|\breceipt|tax invoice|\bGSTIN\b|amount (due|paid)|order (summary|confirmation)|\bbill (no|number|date)"),
    ("Contracts", r"\bagreement\b|\bcontract\b|terms and conditions|hereinafter|\blease\b|\bNDA\b"),
    ("CVs and applications", r"\bresume\b|\bcurriculum vitae\b|\bCV\b|cover letter|work experience"),
    ("Health", r"prescription|\bdiagnosis\b|lab report|blood test|\bpatient (name|id)|vaccin"),
    ("Certificates and IDs", r"\bcertificate\b|\bpassport\b|\baadhaar\b|driving licen[cs]e|\bmark ?sheet\b|\btranscript of records\b"),
    ("Study", r"\bassignment\b|\blecture\b|\bsyllabus\b|question paper|\bsemester\b|lab (manual|record)|\bchapter \d|\bexam\b|\bunit[- ]\d"),
    ("Research papers", r"\babstract\b[\s\S]{0,3000}\b(introduction|keywords)\b|\barxiv\b|\bdoi\.org\b"),
)]
_KINDS = {
    "Pictures": "jpg jpeg png gif webp bmp svg heic tiff", "Videos": "mp4 mkv mov avi webm m4v wmv", "Music and audio": "mp3 wav flac aac ogg m4a",
    "Installers": "exe msi msix appx dmg pkg deb iso apk", "Archives": "zip rar 7z tar gz bz2 xz",
    "Spreadsheets": "xls xlsx ods csv", "Presentations": "ppt pptx odp key",
    "Code": "py js ts java c cpp cs go rs html css json xml ipynb sql sh ps1", "Books": "epub mobi azw3",
    "Documents": "pdf doc docx txt md rtf odt",
}
_BY_EXT = {f".{ext}": kind for kind, exts in _KINDS.items() for ext in exts.split()}


def _beginning(path: Path) -> str:
    """The first part of a document. '' when it can't be read."""
    try:
        if path.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages[:2])[:6000]
        if path.suffix.lower() == ".docx":
            from docx import Document
            return "\n".join(p.text for p in Document(str(path)).paragraphs[:60])[:6000]
        with path.open(encoding="utf-8", errors="ignore") as f:
            return f.read(6000)
    except Exception:
        return ""


def _topic(path: Path) -> tuple[str, str]:
    """(folder, reason) for one file."""
    ext, name = path.suffix.lower(), re.sub(r"[_\-.]+", " ", path.stem)
    code = _BY_EXT.get(ext) in ("Code", "Installers", "Archives")
    for topic, words in [] if code else _TOPICS:
        if m := words.search(name):
            return topic, f"the name says “{m[0].strip()}”"
    if not code and ext in _READABLE:
        text = _beginning(path)
        for topic, words in _TOPICS:
            if m := words.search(text):
                return topic, f"it mentions “{' '.join(m[0].split())[:40]}”"
    return _BY_EXT.get(ext, "Other"), f"{ext or 'no'} file type"


def _root(raw: str) -> Path:
    root = _resolve_path(raw or "downloads").resolve()
    if not root.is_dir():
        raise ValueError(f"There is no folder {root}.")
    if root in (Path.home().resolve(), Path(root.anchor)) or not _is_safe_path(root):
        raise ValueError("Pick a folder such as Downloads. A whole drive, your home folder and system folders are off limits.")
    return root


def _free(target: Path, taken: set[Path]) -> Path:
    out, n = target, 2
    while out.exists() or out in taken:
        out, n = target.with_name(f"{target.stem} ({n}){target.suffix}"), n + 1
    return out


def make_plan(folder: str) -> dict[str, Any]:
    root, now = _root(folder), time.time()
    files = sorted(p for p in root.iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith((".", "~$"))
                   and p.suffix.lower() not in _LEAVE and now - p.stat().st_mtime > 60)   # younger ones may still be downloading
    moves, taken = [], set()
    for path in files[:MAX_FILES]:
        topic, why = _topic(path)
        target = _free(root / topic / path.name, taken)
        taken.add(target)
        moves.append({"from": str(path), "to": str(target), "why": why})
    plan = {"id": uuid.uuid4().hex[:6], "folder": str(root), "moves": moves, "left": max(0, len(files) - MAX_FILES)}
    keep_note("sort_plan", plan)
    return plan


def latest_plan(plan_id: str = "") -> dict[str, Any]:
    plan = read_note("sort_plan", {})
    if not plan.get("moves") or (plan_id and plan["id"] != plan_id):
        raise ValueError("There is no such plan. Make a new one with action plan first.")
    return plan


def describe(plan: dict[str, Any]) -> str:
    groups: dict[str, list[str]] = {}
    for m in plan["moves"]:
        groups.setdefault(Path(m["to"]).parent.name, []).append(f"  {Path(m['from']).name}  ({m['why']})")
    more = f"\n{plan['left']} more files are left for the next round." if plan["left"] else ""
    return f"In {plan['folder']}:\n" + "\n".join(f"{k}/ ({len(v)})\n" + "\n".join(v) for k, v in sorted(groups.items())) + more


def preview(args: dict[str, Any]) -> str:
    """What an approval shows. Raises ValueError when there is nothing to do."""
    if str(args.get("action")).lower() == "undo":
        last = read_note("sort_undo", {})
        if not last.get("moves"):
            raise ValueError("There is nothing to undo.")
        return "Move back:\n" + "\n".join(f"  {Path(m['to']).name}  →  {Path(m['from']).parent}" for m in last["moves"])
    return describe(latest_plan(str(args.get("plan") or "")))


def _move(pairs: list[tuple[Path, Path]]) -> tuple[list[tuple[Path, Path]], list[str]]:
    done, skipped = [], []
    for source, target in pairs:
        try:
            if not source.is_file():
                raise OSError("it is no longer there")
            target.parent.mkdir(exist_ok=True)
            target = _free(target, set())
            shutil.move(str(source), str(target))
            done.append((source, target))
        except OSError as e:   # one open file must not stop the rest
            skipped.append(f"{source.name}: {e}")
    return done, skipped


def sort_files(parameters: dict, player: Any = None) -> str:
    action = str(parameters.get("action") or "plan").lower()
    if action == "plan":
        plan = make_plan(str(parameters.get("folder") or ""))
        if not plan["moves"]:
            return f"There is nothing to sort in {plan['folder']}."
        return f"Plan {plan['id']}, nothing has moved yet.\n{describe(plan)}\nTo carry it out, use action apply with plan {plan['id']}."
    if action == "apply":
        plan = latest_plan(str(parameters.get("plan") or ""))
        done, skipped = _move([(Path(m["from"]), Path(m["to"])) for m in plan["moves"]])
        keep_note("sort_plan", {})
        keep_note("sort_undo", {"moves": [{"from": str(a), "to": str(b)} for a, b in done]})
        verb = "Sorted"
    elif action == "undo":
        last = read_note("sort_undo", {})
        if not last.get("moves"):
            raise ValueError("There is nothing to undo.")
        done, skipped = _move([(Path(m["to"]), Path(m["from"])) for m in last["moves"]])
        for source, _ in done:
            try:
                source.parent.rmdir()   # only succeeds when the folder is empty
            except OSError:
                pass
        back = {str(a) for a, _ in done}
        keep_note("sort_undo", {"moves": [m for m in last["moves"] if m["to"] not in back]})
        verb = "Put back"
    else:
        raise ValueError(f"Unknown action {action}. Use plan, apply or undo.")
    note = f" {len(skipped)} stayed where they were: " + "; ".join(skipped[:5]) if skipped else ""
    return f"{verb} {len(done)} file{'' if len(done) == 1 else 's'}.{note}" + (" Say undo to put them back." if verb == "Sorted" and done else "")
