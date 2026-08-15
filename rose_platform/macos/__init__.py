"""
ROSE Platform Abstraction — macOS Adapter
Audio/power/windows via osascript, launchd startup
"""
from __future__ import annotations
import subprocess
from typing import Optional
from rose_platform.base import PlatformBase


def _osascript(script: str) -> str:
    r = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True,
    )
    return r.stdout.strip()


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


class MacOSPlatform(PlatformBase):
    """Concrete PlatformBase for macOS (Ventura / Sonoma / Sequoia)."""

    @property
    def os_name(self) -> str:
        return "macos"

    # ── Audio (osascript) ────────────────────────────────────────────────────
    def get_volume(self) -> int:
        try:
            out = _osascript("output volume of (get volume settings)")
            return int(out)
        except Exception:
            return -1

    def set_volume(self, level: int) -> str:
        level = max(0, min(100, int(level)))
        _osascript(f"set volume output volume {level}")
        return f"Volume set to {level}%."

    def volume_up(self, step: int = 10) -> str:
        current = self.get_volume()
        return self.set_volume(current + step)

    def volume_down(self, step: int = 10) -> str:
        current = self.get_volume()
        return self.set_volume(current - step)

    def mute(self) -> str:
        try:
            out = _osascript("output muted of (get volume settings)")
            muted = out.strip().lower() == "true"
            _osascript(f"set volume output muted {str(not muted).lower()}")
            return "Muted." if not muted else "Unmuted."
        except Exception as e:
            return f"Mute failed: {e}"

    # ── Brightness (osascript) ────────────────────────────────────────────────
    def get_brightness(self) -> int:
        return -1   # no reliable read without private frameworks

    def set_brightness(self, level: int) -> str:
        # Requires Accessibility permission — works on Intel Macs with built-in display
        level = max(0, min(100, int(level)))
        try:
            _run(["brightness", str(level / 100)])
            return f"Brightness set to {level}%."
        except Exception as e:
            return f"Brightness control requires 'brightness' CLI: brew install brightness. ({e})"

    # ── Power ────────────────────────────────────────────────────────────────
    def lock_screen(self) -> str:
        _osascript('tell application "System Events" to keystroke "q" using {command down, control down}')
        return "Screen locked."

    def sleep(self) -> str:
        _osascript('tell application "System Events" to sleep')
        return "System going to sleep."

    def shutdown(self, delay_sec: int = 0) -> str:
        _osascript('tell application "System Events" to shut down')
        return "Shutting down."

    def restart(self, delay_sec: int = 0) -> str:
        _osascript('tell application "System Events" to restart')
        return "Restarting."

    def cancel_shutdown(self) -> str:
        return "No scheduled shutdown to cancel on macOS."

    def toggle_dark_mode(self) -> str:
        _osascript(
            'tell application "System Events" to tell appearance preferences '
            'to set dark mode to not dark mode'
        )
        return "Dark mode toggled."

    # ── Applications ─────────────────────────────────────────────────────────
    def open_application(self, app_name: str) -> str:
        try:
            _osascript(f'tell application "{app_name}" to activate')
            return f"Opening {app_name}."
        except Exception:
            try:
                subprocess.Popen(["open", "-a", app_name])
                return f"Opening {app_name}."
            except Exception as e:
                return f"Could not open '{app_name}': {e}"

    def close_application(self, app_name: str) -> str:
        _osascript(f'tell application "{app_name}" to quit')
        return f"Closed {app_name}."

    # ── Windows (System Events / Accessibility) ───────────────────────────────
    def maximize_window(self, title: Optional[str] = None) -> str:
        try:
            import pyautogui
            pyautogui.hotkey("ctrl", "command", "f")
            return "Window maximized (fullscreen)."
        except Exception as e:
            return f"Maximize failed: {e}"

    def minimize_window(self, title: Optional[str] = None) -> str:
        try:
            import pyautogui
            pyautogui.hotkey("command", "m")
            return "Window minimized."
        except Exception as e:
            return f"Minimize failed: {e}"

    def restore_window(self, title: Optional[str] = None) -> str:
        return "Restore: activate the app from Dock."

    def snap_left(self) -> str:
        # macOS doesn't natively snap — requires Rectangle/Magnet app
        try:
            _run(["open", "-g", "rectangle://execute-action?name=left-half"])
            return "Window snapped left (requires Rectangle app)."
        except Exception:
            return "Window snap requires Rectangle app (rectangleapp.com)."

    def snap_right(self) -> str:
        try:
            _run(["open", "-g", "rectangle://execute-action?name=right-half"])
            return "Window snapped right (requires Rectangle app)."
        except Exception:
            return "Window snap requires Rectangle app."

    def list_windows(self) -> list[str]:
        try:
            out = _osascript(
                'tell application "System Events" to '
                'get name of every window of every process'
            )
            return [w.strip() for w in out.split(",") if w.strip()]
        except Exception:
            return []

    def switch_virtual_desktop(self, direction: str = "right") -> str:
        try:
            import pyautogui
            key = "right" if direction == "right" else "left"
            pyautogui.hotkey("ctrl", key)
            return f"Switched to {direction} Space."
        except Exception as e:
            return f"Mission Control switch failed: {e}"

    def set_wallpaper(self, path: str) -> str:
        _osascript(
            f'tell application "Finder" to set desktop picture to '
            f'POSIX file "{path}"'
        )
        return "Wallpaper set."

    # ── Startup (launchd) ────────────────────────────────────────────────────
    def register_startup(self, exe_path: str, name: str = "ROSE") -> str:
        from pathlib import Path
        plist_dir = Path.home() / "Library" / "LaunchAgents"
        plist_dir.mkdir(parents=True, exist_ok=True)
        plist = plist_dir / f"ai.rose.{name.lower()}.plist"
        plist.write_text(
            f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>ai.rose.{name.lower()}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{exe_path}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <false/>
</dict>
</plist>
"""
        )
        _run(["launchctl", "load", str(plist)])
        return f"'{name}' registered via launchd."

    def unregister_startup(self, name: str = "ROSE") -> str:
        from pathlib import Path
        plist = Path.home() / "Library" / "LaunchAgents" / f"ai.rose.{name.lower()}.plist"
        if plist.exists():
            _run(["launchctl", "unload", str(plist)])
            plist.unlink()
        return f"'{name}' removed from startup."

    def is_registered_startup(self, name: str = "ROSE") -> bool:
        from pathlib import Path
        return (Path.home() / "Library" / "LaunchAgents" / f"ai.rose.{name.lower()}.plist").exists()

    # ── Clipboard (pbcopy/pbpaste) ────────────────────────────────────────────
    def get_clipboard(self) -> str:
        try:
            return subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
        except Exception:
            return ""

    def set_clipboard(self, text: str) -> str:
        try:
            subprocess.run(["pbcopy"], input=text, text=True)
            return "Copied to clipboard."
        except Exception as e:
            return f"Clipboard failed: {e}"

    # ── Screenshot (screencapture) ────────────────────────────────────────────
    def take_screenshot(self, path: Optional[str] = None) -> str:
        import tempfile
        from pathlib import Path
        dest = path or str(Path(tempfile.gettempdir()) / "rose_screenshot.png")
        _run(["screencapture", "-x", dest])
        return dest

    # ── Keyboard ──────────────────────────────────────────────────────────────
    def type_text(self, text: str) -> str:
        try:
            import pyautogui
            pyautogui.typewrite(text, interval=0.03)
            return f"Typed: {text[:40]}"
        except Exception as e:
            return f"Type failed: {e}"

    def hotkey(self, *keys: str) -> str:
        try:
            import pyautogui
            pyautogui.hotkey(*keys)
            return f"Pressed {'+'.join(keys)}."
        except Exception as e:
            return f"Hotkey failed: {e}"

    # ── Network ───────────────────────────────────────────────────────────────
    def get_wifi_status(self) -> dict:
        try:
            r = _run(["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-I"])
            ssid = ""
            for line in r.stdout.splitlines():
                if " SSID:" in line:
                    ssid = line.split(":", 1)[-1].strip()
            return {"connected": bool(ssid), "ssid": ssid, "signal": -1}
        except Exception:
            return {"connected": False, "ssid": "", "signal": -1}

    def toggle_wifi(self) -> str:
        try:
            r = _run(["networksetup", "-getairportpower", "en0"])
            on = "on" in r.stdout.lower()
            _run(["networksetup", "-setairportpower", "en0", "off" if on else "on"])
            return f"Wi-Fi turned {'off' if on else 'on'}."
        except Exception as e:
            return f"Wi-Fi toggle failed: {e}"

    def capabilities(self) -> dict[str, bool]:
        base = super().capabilities()
        base["virtual_desktop"] = True   # Mission Control Spaces
        base["wifi_toggle"]     = True
        base["dark_mode"]       = True
        base["brightness"]      = False  # requires 'brightness' CLI
        return base
