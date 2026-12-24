"""
actions/sandbox_workspace.py — Project ROSE Isolated Sandbox Workspace

Manages isolated execution environments for autonomous skill testing and validation:
- sandboxes/temporary_files/
- sandboxes/test_projects/
- sandboxes/downloaded_examples/
- sandboxes/test_outputs/
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
SANDBOX_ROOT = BASE_DIR / "sandboxes"


@dataclass
class SandboxRunResult:
    ok: bool
    run_id: str
    stdout: str
    stderr: str
    exit_code: int
    duration_sec: float
    workspace_dir: str
    output_files: list[str] = field(default_factory=list)


class SandboxWorkspace:
    """Provides isolated staging directories and safe execution runners for autonomous agents."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = root or SANDBOX_ROOT
        self.temp_dir = self.root / "temporary_files"
        self.projects_dir = self.root / "test_projects"
        self.examples_dir = self.root / "downloaded_examples"
        self.outputs_dir = self.root / "test_outputs"

        for d in (self.temp_dir, self.projects_dir, self.examples_dir, self.outputs_dir):
            d.mkdir(parents=True, exist_ok=True)

    def create_session_workspace(self, session_name: str = "run") -> Path:
        """Create a dedicated unique subfolder for a sandboxed test session."""
        session_id = f"{session_name}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        ws = self.projects_dir / session_id
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def run_isolated_python(
        self,
        code: str,
        test_kwargs: Optional[dict] = None,
        timeout_sec: int = 15,
        session_name: str = "skill_test",
    ) -> SandboxRunResult:
        """
        Executes Python code in an isolated workspace session with environment containment and output capture.
        """
        ws = self.create_session_workspace(session_name)
        harness_file = ws / "main_test.py"
        output_log = ws / "execution.log"
        kwargs_repr = repr(test_kwargs or {})

        harness_content = f"""
import sys
import os

# Set current working directory to the isolated sandbox workspace
os.chdir(r"{ws}")

{code}

if __name__ == "__main__":
    try:
        assert 'SKILL_META' in globals(), "Missing SKILL_META definition"
        assert 'run' in globals(), "Missing run() entrypoint function"
        res = run(**{kwargs_repr})
        print("SANDBOX_SUCCESS_OUTPUT:", res)
    except Exception as e:
        import traceback
        print("SANDBOX_ERROR_TRACE:", traceback.format_exc(), file=sys.stderr)
        sys.exit(1)
"""
        harness_file.write_text(harness_content, encoding="utf-8")

        t0 = time.time()
        from core.code_check import check_python, refusal
        if why := refusal(check_python(code)):
            return SandboxRunResult(ok=False, run_id=ws.name, stdout="", stderr=why, exit_code=1, duration_sec=0.0,
                                    workspace_dir=str(ws), output_files=[])
        try:
            proc = subprocess.run(
                [sys.executable, str(harness_file)],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                cwd=str(ws),
            )
            duration = round(time.time() - t0, 3)

            # Log outputs into sandbox session
            log_content = f"--- STDOUT ---\n{proc.stdout}\n--- STDERR ---\n{proc.stderr}\n"
            output_log.write_text(log_content, encoding="utf-8")

            # Collect generated files in session
            output_files = [str(p.name) for p in ws.iterdir() if p.is_file() and p.name != "main_test.py"]

            return SandboxRunResult(
                ok=(proc.returncode == 0),
                run_id=ws.name,
                stdout=proc.stdout.strip(),
                stderr=proc.stderr.strip(),
                exit_code=proc.returncode,
                duration_sec=duration,
                workspace_dir=str(ws),
                output_files=output_files,
            )

        except subprocess.TimeoutExpired:
            duration = round(time.time() - t0, 3)
            return SandboxRunResult(
                ok=False,
                run_id=ws.name,
                stdout="",
                stderr=f"Sandbox execution timed out after {timeout_sec}s.",
                exit_code=-1,
                duration_sec=duration,
                workspace_dir=str(ws),
            )
        except Exception as e:
            duration = round(time.time() - t0, 3)
            return SandboxRunResult(
                ok=False,
                run_id=ws.name,
                stdout="",
                stderr=f"Sandbox invocation failure: {e}",
                exit_code=-1,
                duration_sec=duration,
                workspace_dir=str(ws),
            )

    def cleanup_old_sessions(self, max_age_hours: int = 24) -> int:
        """Purges test workspaces older than max_age_hours."""
        cleaned = 0
        now = time.time()
        for p in self.projects_dir.iterdir():
            if p.is_dir():
                age_hours = (now - p.stat().st_mtime) / 3600
                if age_hours > max_age_hours:
                    shutil.rmtree(p, ignore_errors=True)
                    cleaned += 1
        return cleaned


_workspace = SandboxWorkspace()


def get_sandbox_workspace() -> SandboxWorkspace:
    return _workspace
