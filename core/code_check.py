"""
core/code_check.py — look over code a model wrote before ROSE runs it.

It stops things no helper script needs: reading saved passwords, wiping a drive, running
hidden or downloaded code, switching off protection. This catches the obvious cases. It is
not a sandbox, so generated code still waits for the user's approval.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

_SECRETS = re.compile(r"api_keys\.json|[/\\]\.ssh\b|\bid_(rsa|ed25519)\b|\bLogin Data\b|\.aws[/\\]+credentials|wallet\.dat|"
                      r"\brose\.db\b|[/\\]Microsoft[/\\]+(Credentials|Protect)\b|logins\.json", re.I)
_COMMANDS = [(re.compile(p, re.I), why) for p, why in (
    (r"\bformat(\.com)?\s+[a-z]:|\bdiskpart\b|\bmkfs|\bdd\s+.*of=/dev/|\bcipher\s+/w", "erases a drive"),
    (r"\brm\s+(-\w+\s+)*-\w*[rf]\w*\s+(-\w+\s+)*[\"']?(/|~|\$HOME|[a-z]:)[/\\]?[\"'*]?(\s|$)|"
     r"\b(del|erase|rd|rmdir)\b[^\n&|]*\s/s\b|Remove-Item\b[^\n;|]*-Recurse", "deletes whole folders"),
    (r"vssadmin\b.*\bdelete|wbadmin\b.*\bdelete|\bbcdedit\b", "removes backups or start-up settings"),
    (r"(curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)\b[^\n]*\|\s*(sh|bash|iex|Invoke-Expression|python)\b|"
     r"\biex\b[^\n]*(iwr|irm|DownloadString)|powershell[^\n]*\s-e(nc|ncodedcommand)?\s+[\w+/=]{16,}", "runs hidden or downloaded code"),
    (r"Set-MpPreference|Add-MpPreference|netsh\s+advfirewall\s+set\s+\w+\s+state\s+off|\bufw\s+disable", "switches off protection"),
    (r"CurrentVersion\\+Run\b|\bschtasks\b[^\n]*/create|\bcrontab\s+-", "makes itself start with the computer"),
    (r"\bshutdown\s+[/-][a-z]", "shuts the computer down"),
)]
_HIDING = {"b64decode", "b32decode", "a85decode", "b85decode", "unhexlify", "fromhex", "decompress", "urlopen", "loads"}
_RUNS = {"system", "popen", "run", "call", "check_call", "check_output", "Popen", "create_subprocess_shell", "create_subprocess_exec",
         "getoutput", "startfile"}


def _name(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _strings(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _command_problems(command: str) -> list[str]:
    return [why for pattern, why in _COMMANDS if pattern.search(command)]


def _whole_home(node: ast.AST) -> bool:
    """The home folder or a drive itself, rather than something inside it."""
    if isinstance(node, ast.Call):
        if _name(node.func) == "home":
            return True
        if _name(node.func) in ("expanduser", "Path", "str", "abspath", "resolve"):
            return any(_whole_home(a) for a in node.args) or (isinstance(node.func, ast.Attribute) and _whole_home(node.func.value))
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(re.fullmatch(r"/|~[/\\]?|[A-Za-z]:[/\\]*", node.value))


def check_python(code: str) -> list[str]:
    """Reasons not to run this Python code. Empty when nothing was found."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []   # it can't run either, and Python's own message is better
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _SECRETS.search(node.value) and len(node.value) < 400:
                found.append("reads saved passwords, keys or ROSE's own data")
            if re.search(r"CurrentVersion\\+Run\b", node.value, re.I):
                found.append("makes itself start with the computer")
        if not isinstance(node, ast.Call):
            continue
        name = _name(node.func)
        if name in ("exec", "eval") and isinstance(node.func, ast.Name):
            inner = {_name(c.func) for a in node.args for c in ast.walk(a) if isinstance(c, ast.Call)}
            if inner & _HIDING or any(isinstance(a, ast.Attribute) and a.attr in ("text", "content") for a in node.args):
                found.append("runs hidden or downloaded code")
        elif name in _RUNS:
            found += _command_problems(" ".join(s for a in node.args for s in _strings(a)))
        elif name in ("rmtree", "removedirs") and any(_whole_home(a) for a in node.args):
            found.append("deletes whole folders")
    return list(dict.fromkeys(found))


def check_code(code: str, suffix: str = ".py") -> list[str]:
    if suffix.lower() in (".py", ".pyw"):
        return check_python(code)
    found = _command_problems(code)
    if _SECRETS.search(code):
        found.append("reads saved passwords, keys or ROSE's own data")
    return list(dict.fromkeys(found))


def refusal(problems: list[str]) -> str:
    return f"Error: this code was not run, because it {' and '.join(problems)}. Write it without that." if problems else ""


def check_folder(root: Path) -> str:
    """refusal() for the first unsafe script in a project, or ''."""
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in (".py", ".pyw", ".js", ".ts", ".sh", ".ps1", ".bat", ".cmd") and path.is_file() and "node_modules" not in path.parts:
            if problems := check_code(path.read_text(encoding="utf-8", errors="ignore"), path.suffix):
                return f"{path.name}: {refusal(problems)}"
    return ""
