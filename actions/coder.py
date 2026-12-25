"""
actions/coder.py — the tools ROSE codes with: find, read, search, write, edit, run.

Everything happens inside one workspace folder the user picks. The language
model calls these step by step, sees each result and decides what to do next.
Reading is Tier 0, a new file Tier 1; overwriting, editing and running commands
are Tier 2 and wait for approval. The broker gates every call.
"""
from __future__ import annotations

import difflib
import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

from actions.local_rag import SKIP_NAMES
from memory.config_manager import load_api_keys, update_config

DEFAULT_WORKSPACE = Path.home() / "RoseProjects"
TOOLS = {"list_code", "read_code", "search_code", "write_code", "edit_code", "run_command"}
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", ".next", ".idea",
              ".vscode", ".pytest_cache", "target"}
MAX_FILE_BYTES = 400_000
READ_LINES = 160
OUTPUT_CHARS = 5_000


def workspace() -> Path:
    folder = str(load_api_keys().get("workspace") or "").strip()
    return Path(folder).expanduser().resolve() if folder else DEFAULT_WORKSPACE.resolve()


def set_workspace(folder: str) -> Path:
    path = Path(folder.strip()).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("That folder doesn't exist. Give its full path.")
    path = path.resolve()
    if path == Path(path.anchor) or path == Path.home().resolve():
        raise ValueError("Pick a project folder, not the whole drive or home folder.")
    update_config({"workspace": str(path)})
    return path


def resolve(name: Any) -> Path:
    """A path inside the workspace. Links and '..' that lead out are refused, and so are files that hold secrets."""
    root = workspace()
    path = (root / str(name or "").strip()).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"{name} is outside the workspace {root}")
    if any(SKIP_NAMES.search(part) for part in path.relative_to(root).parts):
        raise ValueError(f"{name} looks like it holds passwords or keys, so ROSE leaves it alone")
    if ".git" in path.relative_to(root).parts:
        raise ValueError("Files inside .git are off limits. Use a git command instead.")
    return path


def files(limit: int = 2_000) -> Iterator[Path]:
    root, count = workspace(), 0
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not SKIP_NAMES.search(d))
        for name in sorted(names):
            path = Path(folder) / name
            if SKIP_NAMES.search(name) or path.is_symlink():
                continue
            yield path
            count += 1
            if count >= limit:
                return


def _name(path: Path) -> str:
    return path.relative_to(workspace()).as_posix()


def read_text(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"There is no file called {_name(path)}. Use list_code to see what exists.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{_name(path)} is too large to open.")
    data = path.read_bytes()
    if b"\0" in data[:4096]:
        raise ValueError(f"{_name(path)} is not a text file.")
    return data.decode("utf-8", errors="replace")


def _write(path: Path, text: str, like: str = "") -> None:
    """Write text, keeping the line endings the file already had."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = text.replace("\r\n", "\n")
    path.write_bytes((text.replace("\n", "\r\n") if "\r\n" in like else text).encode("utf-8"))


def _edited(path: Path, old: str, new: str, everywhere: bool) -> tuple[str, str]:
    """(before, after) for an exact replacement, or an error the model can act on."""
    before = read_text(path)
    text, old, new = (s.replace("\r\n", "\n") for s in (before, old, new))
    found = text.count(old) if old else 0
    if not found:
        raise ValueError(f"The old text was not found in {_name(path)}. Read the file again and copy it exactly.")
    if found > 1 and not everywhere:
        raise ValueError(f"The old text appears {found} times in {_name(path)}. Include more lines around it.")
    return before, text.replace(old, new)


def _diff(path: Path, before: str, after: str) -> str:
    lines = difflib.unified_diff(before.replace("\r\n", "\n").splitlines(), after.replace("\r\n", "\n").splitlines(),
                                 _name(path), _name(path), lineterm="", n=2)
    return "\n".join(lines)


def _all(args: dict[str, Any]) -> bool:
    return str(args.get("replace_all", "")).lower() in ("true", "1", "yes")


def preview(tool: str, args: dict[str, Any]) -> str:
    """What the user is about to approve: a diff, or the command. Raises when the call can't work."""
    if tool == "run_command":
        if not str(args.get("command") or "").strip():
            raise ValueError("Give a command to run.")
        return f"{workspace()}\n$ {args['command']}"
    path = resolve(args.get("path"))
    if tool == "edit_code":
        before, after = _edited(path, str(args.get("old") or ""), str(args.get("new") or ""), _all(args))
        return _diff(path, before, after)
    return _diff(path, read_text(path) if path.exists() else "", str(args.get("content") or ""))


def tier(tool: str, args: dict[str, Any]) -> int:
    if tool in ("list_code", "read_code", "search_code"):
        return 0
    if tool == "write_code":
        try:
            return 2 if resolve(args.get("path")).exists() else 1
        except (ValueError, OSError):
            return 2
    return 2


# ── Tools ────────────────────────────────────────────────────────────────────

def list_code(parameters: dict, player: Any = None) -> str:
    pattern = str(parameters.get("pattern") or "").strip()
    names = [_name(p) for p in files() if not pattern or p.match(pattern) or pattern.lower() in _name(p).lower()]
    head = f"Workspace: {workspace()}\n"
    if not names:
        return head + ("Nothing matches." if pattern else "It is empty.")
    return head + "\n".join(names[:200]) + (f"\n… and {len(names) - 200} more" if len(names) > 200 else "")


def read_code(parameters: dict, player: Any = None) -> str:
    path = resolve(parameters.get("path"))
    lines = read_text(path).splitlines()
    start = max(1, int(parameters.get("start_line") or 1))
    shown = lines[start - 1:start - 1 + READ_LINES]
    more = len(lines) - (start - 1 + len(shown))
    body = "\n".join(f"{n}\t{line[:400]}" for n, line in enumerate(shown, start))
    return f"{_name(path)} ({len(lines)} lines)\n{body}" + (
        f"\n… {more} more lines. Read on with start_line={start + len(shown)}." if more > 0 else "")


def search_code(parameters: dict, player: Any = None) -> str:
    query = str(parameters.get("query") or "")
    if not query:
        raise ValueError("Give some text to search for.")
    hits: list[str] = []
    for path in files():
        try:
            text = read_text(path)
        except (ValueError, OSError):
            continue
        hits += [f"{_name(path)}:{n}: {line.strip()[:200]}" for n, line in enumerate(text.splitlines(), 1)
                 if query.lower() in line.lower()]
        if len(hits) >= 60:
            return "\n".join(hits[:60]) + "\n… more matches. Search for something narrower."
    return "\n".join(hits) or "No matches."


def write_code(parameters: dict, player: Any = None) -> str:
    path, content = resolve(parameters.get("path")), str(parameters.get("content") or "")
    existed = path.exists()
    _write(path, content if content.endswith("\n") or not content else content + "\n", read_text(path) if existed else "")
    return f"{'Rewrote' if existed else 'Created'} {_name(path)} ({len(content.splitlines())} lines)."


def edit_code(parameters: dict, player: Any = None) -> str:
    path = resolve(parameters.get("path"))
    before, after = _edited(path, str(parameters.get("old") or ""), str(parameters.get("new") or ""), _all(parameters))
    _write(path, after, before)
    return f"Edited {_name(path)}.\n{_diff(path, before, after)[:3000]}"


def run_command(parameters: dict, player: Any = None) -> str:
    """Run one shell command in the workspace. Only ever reached after the user approved it."""
    command = str(parameters.get("command") or "").strip()
    if not command:
        raise ValueError("Give a command to run.")
    timeout = max(5, min(600, int(parameters.get("timeout") or 120)))
    root = workspace()
    root.mkdir(parents=True, exist_ok=True)
    windows = os.name == "nt"
    shell = ["powershell", "-NoProfile", "-Command", command] if windows else ["/bin/sh", "-c", command]
    # Commands the model writes as "python x.py" should find the Python that runs ROSE.
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    proc = subprocess.Popen(shell, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=not windows)
    try:
        out, _ = proc.communicate(timeout=timeout)
        status = "finished" if proc.returncode == 0 else f"failed with exit code {proc.returncode}"
    except subprocess.TimeoutExpired:
        _stop(proc)
        out, _ = proc.communicate()
        status = f"was stopped after {timeout} seconds"
    out = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", out or "").strip()
    if len(out) > OUTPUT_CHARS:
        out = f"{out[:1000]}\n…\n{out[-(OUTPUT_CHARS - 1000):]}"
    # A pytest file run on its own only defines its tests. A model reads the silence as "all tests passed".
    if not out and proc.returncode == 0 and re.search(r"\bpy(?:thon)?[\d.]*(?:\.exe)?\s+\S*(?:\btest_\w+|\w+_test)\.py\b", command):
        out = "(no output) No tests ran: this file only defines them. Run them with: python -m pytest -q"
    return f"`{command}` {status}.\n{out or '(no output)'}"


def _stop(proc: subprocess.Popen) -> None:
    """End a command and everything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
