"""
core/headless_ui.py — a console stand-in for the desktop window.

Used by `python main.py --headless`, for servers and for machines without a
display. It has the same members as ui.JarvisUI; the web dashboard is the screen.
"""
from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any, Callable


def open_dashboard(port: int = 8000, wait: float = 60) -> bool:
    """Show the dashboard once it answers, as a window of its own where Edge or Chrome is installed."""
    from core.extras import installed_browser
    url, end = f"http://localhost:{port}", time.monotonic() + wait
    while time.monotonic() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            break
        except OSError:
            time.sleep(0.3)
    else:
        return False
    if browser := installed_browser():
        subprocess.Popen([str(browser), f"--app={url}"])
        return True
    return webbrowser.open(url)


class _Root:
    def __init__(self) -> None:
        self._stop = threading.Event()

    def mainloop(self) -> None:
        try:
            while not self._stop.wait(1):
                pass
        except KeyboardInterrupt:
            print("\n[ROSE] Stopped.")


class HeadlessUI:
    def __init__(self) -> None:
        self.muted = False
        self.current_file: str | None = None
        self.assistant_name = "ROSE"
        self.state = "INITIALISING"
        self.on_text_command: Callable[[str], None] | None = None
        self.on_remote_clicked: Callable[[], Any] | None = None
        self.on_interrupt: Callable[[], None] | None = None
        self.on_content: Callable[[str, str], None] | None = None
        self.root = _Root()

    def wait_for_api_key(self) -> None: ...
    def notify_phone_connected(self) -> None: ...
    def prompt_reconfig(self) -> None: ...
    def show_camera_frame(self, img_bytes: bytes) -> None: ...
    def start_camera_stream(self) -> None: ...
    def stop_camera_stream(self) -> None: ...
    def show_approval(self, entry: dict[str, Any]) -> None: ...

    def set_state(self, state: str) -> None:
        self.state = state

    def write_log(self, text: str) -> None:
        # Chat goes to the console only; the log file keeps system lines and errors.
        out = sys.stdout if text.startswith(("SYS:", "ERR:")) else sys.__stdout__
        if out:
            print(text, file=out, flush=True)

    def show_content(self, title: str, text: str) -> None:
        if sys.__stdout__:
            print(f"── {title} ──\n{text}", file=sys.__stdout__, flush=True)
