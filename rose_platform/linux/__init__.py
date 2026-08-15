"""
ROSE Platform Abstraction — Linux Adapter
Audio via amixer/pactl, power via systemctl, windows via wmctrl/xdotool
"""
from __future__ import annotations
import subprocess
from typing import Optional
from rose_platform.base import PlatformBase


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


class LinuxPlatform(PlatformBase):
    """Concrete PlatformBase for Linux (X11/Wayland + systemd)."""

    @property
    def os_name(self) -> str:
        return "linux"

    # ── Audio (amixer primary, pactl fallback) ───────────────────────────────
    def get_volume(self) -> int:
        try:
            r = _run(["amixer", "sget", "Master"])
            import re
            m = re.search(r"\[(\d+)%\]", r.stdout)
            return int(m.group(1)) if m else -1
        except Exception:
            return -1

    def set_volume(self, level: int) -> str:
        level = max(0, min(100, int(level)))
        try:
            _run(["amixer", "sset", "Master", f"{level}%"])
            return f"Volume set to {level}%."
        except Exception:
            try:
                _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])
                return f"Volume set to {level}%."
            except Exception as e:
                return f"Volume control failed: {e}"

    def volume_up(self, step: int = 10) -> str:
        try:
            _run(["amixer", "sset", "Master", f"{step}%+"])
            return f"Volume increased by {step}%."
        except Exception as e:
            return f"Volume up failed: {e}"

    def volume_down(self, step: int = 10) -> str:
        try:
            _run(["amixer", "sset", "Master", f"{step}%-"])
            return f"Volume decreased by {step}%."
        except Exception as e:
            return f"Volume down failed: {e}"

    def mute(self) -> str:
        try:
            _run(["amixer", "sset", "Master", "toggle"])
            return "Volume mute toggled."
        except Exception as e:
            return f"Mute toggle failed: {e}"

    # ── Brightness (via brightnessctl or xbacklight) ─────────────────────────
    def get_brightness(self) -> int:
        try:
            r = _run(["brightnessctl", "get"])
            max_r = _run(["brightnessctl", "max"])
            cur = int(r.stdout.strip())
            mx  = int(max_r.stdout.strip())
            return int(cur / mx * 100) if mx else -1
        except Exception:
            return -1

    def set_brightness(self, level: int) -> str:
        level = max(0, min(100, int(level)))
        try:
            _run(["brightnessctl", "set", f"{level}%"])
            return f"Brightness set to {level}%."
        except Exception:
            try:
                _run(["xbacklight", "-set", str(level)])
                return f"Brightness set to {level}%."
            except Exception as e:
                return f"Brightness control failed: {e}"

    # ── Power (systemctl) ────────────────────────────────────────────────────
    def lock_screen(self) -> str:
        for cmd in [["loginctl", "lock-session"], ["xdg-screensaver", "lock"], ["gnome-screensaver-command", "--lock"]]:
            try:
                _run(cmd)
                return "Screen locked."
            except Exception:
                continue
        return "Lock screen: no supported locker found."

    def sleep(self) -> str:
        try:
            _run(["systemctl", "suspend"])
            return "System suspending."
        except Exception as e:
            return f"Sleep failed: {e}"

    def shutdown(self, delay_sec: int = 0) -> str:
        try:
            if delay_sec:
                _run(["shutdown", f"+{delay_sec // 60}"])
            else:
                _run(["systemctl", "poweroff"])
            return "Shutting down."
        except Exception as e:
            return f"Shutdown failed: {e}"

    def restart(self, delay_sec: int = 0) -> str:
        try:
            _run(["systemctl", "reboot"])
            return "Restarting."
        except Exception as e:
            return f"Restart failed: {e}"

    def cancel_shutdown(self) -> str:
        try:
            _run(["shutdown", "-c"])
            return "Scheduled shutdown cancelled."
        except Exception as e:
            return f"Cancel failed: {e}"

    def toggle_dark_mode(self) -> str:
        # GNOME
        try:
            r = _run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"])
            current = r.stdout.strip().strip("'")
            new = "default" if "dark" in current else "prefer-dark"
            _run(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", new])
            return f"Dark mode: {new}."
        except Exception as e:
            return f"Dark mode toggle failed: {e}"

    # ── Applications ─────────────────────────────────────────────────────────
    def open_application(self, app_name: str) -> str:
        try:
            subprocess.Popen([app_name], start_new_session=True)
            return f"Opening {app_name}."
        except FileNotFoundError:
            try:
                subprocess.Popen(["xdg-open", app_name], start_new_session=True)
                return f"Opening {app_name} via xdg-open."
            except Exception as e:
                return f"Could not open '{app_name}': {e}"

    def close_application(self, app_name: str) -> str:
        try:
            _run(["pkill", "-f", app_name])
            return f"Closed {app_name}."
        except Exception as e:
            return f"Could not close '{app_name}': {e}"

    # ── Windows (wmctrl / xdotool) ────────────────────────────────────────────
    def maximize_window(self, title: Optional[str] = None) -> str:
        try:
            if title:
                _run(["wmctrl", "-r", title, "-b", "add,maximized_vert,maximized_horz"])
            else:
                _run(["xdotool", "getactivewindow", "windowmaximize"])
            return "Window maximized."
        except Exception as e:
            return f"Maximize failed: {e}"

    def minimize_window(self, title: Optional[str] = None) -> str:
        try:
            _run(["xdotool", "getactivewindow", "windowminimize"])
            return "Window minimized."
        except Exception as e:
            return f"Minimize failed: {e}"

    def restore_window(self, title: Optional[str] = None) -> str:
        try:
            if title:
                _run(["wmctrl", "-r", title, "-b", "remove,hidden"])
            return "Window restored."
        except Exception as e:
            return f"Restore failed: {e}"

    def snap_left(self) -> str:
        try:
            _run(["xdotool", "key", "super+Left"])
            return "Window snapped left."
        except Exception as e:
            return f"Snap left failed: {e}"

    def snap_right(self) -> str:
        try:
            _run(["xdotool", "key", "super+Right"])
            return "Window snapped right."
        except Exception as e:
            return f"Snap right failed: {e}"

    def list_windows(self) -> list[str]:
        try:
            r = _run(["wmctrl", "-l"])
            return [line.split(None, 3)[-1] for line in r.stdout.splitlines() if line.strip()]
        except Exception:
            return []

    def switch_virtual_desktop(self, direction: str = "right") -> str:
        try:
            key = "ctrl+alt+Right" if direction == "right" else "ctrl+alt+Left"
            _run(["xdotool", "key", key])
            return f"Switched desktop to the {direction}."
        except Exception as e:
            return f"Virtual desktop switch failed: {e}"

    def set_wallpaper(self, path: str) -> str:
        for cmd in [
            ["gsettings", "set", "org.gnome.desktop.background", "picture-uri", f"file://{path}"],
            ["feh", "--bg-scale", path],
            ["nitrogen", "--set-scaled", path],
        ]:
            try:
                _run(cmd)
                return "Wallpaper set."
            except Exception:
                continue
        return "Wallpaper: no supported setter found."

    # ── Startup (XDG autostart) ───────────────────────────────────────────────
    def register_startup(self, exe_path: str, name: str = "ROSE") -> str:
        from pathlib import Path
        autostart = Path.home() / ".config" / "autostart"
        autostart.mkdir(parents=True, exist_ok=True)
        desktop = autostart / f"{name}.desktop"
        desktop.write_text(
            f"[Desktop Entry]\n"
            f"Type=Application\n"
            f"Name={name}\n"
            f"Exec={exe_path}\n"
            f"Hidden=false\n"
            f"NoDisplay=false\n"
            f"X-GNOME-Autostart-enabled=true\n"
        )
        return f"'{name}' registered to start on login."

    def unregister_startup(self, name: str = "ROSE") -> str:
        from pathlib import Path
        f = Path.home() / ".config" / "autostart" / f"{name}.desktop"
        if f.exists():
            f.unlink()
        return f"'{name}' removed from startup."

    def is_registered_startup(self, name: str = "ROSE") -> bool:
        from pathlib import Path
        return (Path.home() / ".config" / "autostart" / f"{name}.desktop").exists()

    # ── Clipboard (xclip / xsel / wl-clipboard) ───────────────────────────────
    def get_clipboard(self) -> str:
        for cmd in [["xclip", "-o", "-selection", "clipboard"], ["xsel", "--clipboard", "--output"], ["wl-paste"]]:
            try:
                r = _run(cmd)
                if r.returncode == 0:
                    return r.stdout
            except Exception:
                continue
        return ""

    def set_clipboard(self, text: str) -> str:
        for cmd in [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["wl-copy"]]:
            try:
                subprocess.run(cmd, input=text, text=True, check=True)
                return "Copied to clipboard."
            except Exception:
                continue
        return "Clipboard: no supported tool found."

    # ── Screenshot (scrot / gnome-screenshot / grim) ─────────────────────────
    def take_screenshot(self, path: Optional[str] = None) -> str:
        import tempfile
        from pathlib import Path
        dest = path or str(Path(tempfile.gettempdir()) / "rose_screenshot.png")
        for cmd in [["scrot", dest], ["gnome-screenshot", "-f", dest], ["grim", dest]]:
            try:
                r = _run(cmd)
                if r.returncode == 0:
                    return dest
            except Exception:
                continue
        return "Screenshot: no supported tool found."

    # ── Keyboard ──────────────────────────────────────────────────────────────
    def type_text(self, text: str) -> str:
        try:
            _run(["xdotool", "type", "--clearmodifiers", text])
            return f"Typed: {text[:40]}"
        except Exception as e:
            return f"Type failed: {e}"

    def hotkey(self, *keys: str) -> str:
        try:
            _run(["xdotool", "key", "+".join(keys)])
            return f"Pressed {'+'.join(keys)}."
        except Exception as e:
            return f"Hotkey failed: {e}"

    # ── Network ───────────────────────────────────────────────────────────────
    def get_wifi_status(self) -> dict:
        try:
            r = _run(["nmcli", "-t", "-f", "NAME,TYPE,STATE", "connection", "show", "--active"])
            connected = "wifi" in r.stdout.lower() and "activated" in r.stdout.lower()
            ssid = ""
            for line in r.stdout.splitlines():
                if "wifi" in line.lower():
                    ssid = line.split(":")[0]
            return {"connected": connected, "ssid": ssid, "signal": -1}
        except Exception:
            return {"connected": False, "ssid": "", "signal": -1}

    def toggle_wifi(self) -> str:
        try:
            status = self.get_wifi_status()
            action = "off" if status["connected"] else "on"
            _run(["nmcli", "radio", "wifi", action])
            return f"Wi-Fi turned {action}."
        except Exception as e:
            return f"Wi-Fi toggle failed: {e}"

    def capabilities(self) -> dict[str, bool]:
        base = super().capabilities()
        base["virtual_desktop"] = True
        base["wifi_toggle"]     = True
        base["dark_mode"]       = True
        return base
