"""
actions/dev_agent.py — builds and repairs code projects (Tier 2).

New project: a language model plans the files, ROSE writes them to a fresh
folder, runs the entry point and feeds errors back until it works.
Existing repository: the task goes to an installed coding CLI (Aider or Claude
Code). The security broker gates the whole tool before anything runs.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECTS_DIR = Path.home() / "RoseProjects"
MAX_FIXES = 3
_RUNNERS = {".py": [sys.executable], ".js": ["node"], ".sh": ["bash"]}
_CLI = {
    "aider": lambda task, files: ["aider", "--yes-always", "--no-auto-commits", "--message", task, *files],
    "claude": lambda task, files: ["claude", "-p", task, "--permission-mode", "acceptEdits"],
}


def _parse_files(reply: str) -> tuple[dict[str, str], str]:
    """Files and entry point from a model reply in the FILE / RUN format."""
    files = {m.group(1).strip().strip("`"): m.group(2).rstrip() + "\n" for m in
             re.finditer(r"^FILE:\s*(.+?)\s*\n```[^\n]*\n(.*?)^```", reply, re.S | re.M)}
    run = re.search(r"^RUN:\s*`?([^\n`]+)", reply, re.M)
    return files, run.group(1).strip() if run else ""


def _write_files(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError(f"refusing to write outside the project: {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _run_entry(root: Path, entry: str, timeout: int) -> tuple[bool, str]:
    runner = _RUNNERS.get(Path(entry).suffix)
    if not runner or not (root / entry).is_file():
        return True, "Not run: no runnable entry point."
    if not shutil.which(runner[0]):
        return True, f"Not run: {runner[0]} is not installed."
    from core.code_check import check_folder
    if why := check_folder(root):
        return False, why
    try:
        res = subprocess.run([*runner, entry], cwd=root, capture_output=True, text=True,
                             timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return True, f"Still running after {timeout}s, which is normal for a server or an app with a window."
    return res.returncode == 0, (res.stdout + res.stderr).strip()[-3000:]


class DevAgent:
    def __init__(self, workspace_path: Path | str | None = None) -> None:
        self.workspace = Path(workspace_path) if workspace_path else PROJECTS_DIR

    def build_project(self, description: str, language: str = "python", project_name: str = "",
                      timeout: int = 30) -> dict[str, Any]:
        from core.ai import generate_text

        slug = re.sub(r"[^a-z0-9]+", "-", (project_name or description).lower()).strip("-")[:40] or "project"
        root, n = self.workspace / slug, 2
        while root.exists():   # never write into an existing folder
            root, n = self.workspace / f"{slug}-{n}", n + 1

        prompt = (
            f"Create a small, complete {language} project: {description}\n\n"
            "Reply with every file in exactly this format:\n"
            "FILE: relative/path.ext\n```\n<full file content>\n```\n\n"
            "End with one line naming the file to start:\nRUN: relative/path.ext\n\n"
            "Prefer the standard library. Do not wait for keyboard input. Include a short README.md.")
        files, entry = _parse_files(generate_text(prompt, timeout=300))
        if not files:
            return {"ok": False, "error": "The model did not return any files. A larger coding model may be needed."}
        root.mkdir(parents=True)
        _write_files(root, files)

        ok, output = _run_entry(root, entry, timeout)
        fixes = 0
        while not ok and fixes < MAX_FIXES:
            fixes += 1
            listing = "\n\n".join(f"FILE: {k}\n```\n{v}```" for k, v in files.items())
            changed, new_entry = _parse_files(generate_text(
                f"This project fails when running {entry}.\n\nError:\n{output}\n\n{listing}\n\n"
                "Fix it. Reply only with the files that change, in the same FILE format.", timeout=300))
            if not changed:
                break
            _write_files(root, changed)
            files.update(changed)
            entry = new_entry or entry
            ok, output = _run_entry(root, entry, timeout)
        return {"ok": ok, "path": str(root), "files": sorted(files), "entry": entry, "fixes": fixes,
                "output": output, **({} if ok else {"error": "it still fails after the repair attempts"})}

    def edit_repo(self, task: str, repo: str, target_files: list[str] | None = None, agent: str = "") -> dict[str, Any]:
        root = Path(repo).expanduser()
        if not root.is_dir():
            return {"ok": False, "error": f"Folder not found: {repo}"}
        name = agent if agent in _CLI else next((c for c in _CLI if shutil.which(c)), "")
        if not name or not shutil.which(name):
            return {"ok": False, "error": "No coding CLI is installed. Run: pip install aider-chat"}
        try:
            res = subprocess.run(_CLI[name](task, target_files or []), cwd=root, capture_output=True, text=True,
                                 timeout=900, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"{name} did not finish within 15 minutes"}
        return {"ok": res.returncode == 0, "agent": name, "path": str(root),
                "output": (res.stdout + res.stderr).strip()[-2000:], "diff": self.git_diff(root)[:6000],
                **({} if res.returncode == 0 else {"error": f"{name} reported an error"})}

    def git_diff(self, repo: Path | str | None = None) -> str:
        try:
            res = subprocess.run(["git", "diff", "HEAD"], cwd=str(repo or self.workspace),
                                 capture_output=True, text=True, timeout=10)
            return res.stdout if res.returncode == 0 else f"Git diff error: {res.stderr}"
        except Exception as e:
            return f"Failed to get git diff: {e}"


_dev_agent_instance = DevAgent()


def dev_agent(parameters: dict, player=None, session_memory=None) -> str:
    task = str(parameters.get("description") or parameters.get("instruction") or "").strip()
    if not task:
        return "What should I build?"
    repo = str(parameters.get("repo_path") or "").strip()
    try:
        if repo:
            res = _dev_agent_instance.edit_repo(task, repo, parameters.get("target_files"), str(parameters.get("agent") or ""))
        else:
            res = _dev_agent_instance.build_project(
                task, str(parameters.get("language") or "python"), str(parameters.get("project_name") or ""),
                max(5, min(int(parameters.get("timeout") or 30), 300)))
    except Exception as e:
        return f"The coding task failed: {e}"
    where = f" Folder: {res['path']}." if res.get("path") else ""
    if not res["ok"]:
        return f"The coding task did not succeed: {res['error']}.{where}\n{res.get('output', '')[-600:]}".strip()
    if repo:
        return f"{res['agent']} finished. Review the changes before committing.{where}\n{res['diff'][:1500]}"
    return f"Built {len(res['files'])} files.{where} Start file: {res['entry'] or 'none'}.\n{res['output'][-600:]}".strip()
