"""
ROSE Platform Abstraction Layer
================================
Abstract base class defining the cross-platform OS interface.

Every OS adapter (Windows, Linux, macOS) must implement all abstract
methods.  ROSE core code interacts exclusively through this interface —
never through platform-specific APIs directly.

Usage:
    from platform import get_platform
    p = get_platform()
    p.set_volume(50)
    p.lock_screen()
"""
from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from typing import Optional


class PlatformBase(ABC):
    """Cross-platform OS interface.  Subclassed per OS."""

    # ── Audio ────────────────────────────────────────────────────────────────

    @abstractmethod
    def get_volume(self) -> int:
        """Return current system volume 0-100."""

    @abstractmethod
    def set_volume(self, level: int) -> str:
        """Set system volume to level (0-100). Returns confirmation string."""

    @abstractmethod
    def volume_up(self, step: int = 10) -> str:
        """Increase volume by step. Returns new level string."""

    @abstractmethod
    def volume_down(self, step: int = 10) -> str:
        """Decrease volume by step. Returns new level string."""

    @abstractmethod
    def mute(self) -> str:
        """Toggle mute. Returns status string."""

    # ── Brightness ───────────────────────────────────────────────────────────

    @abstractmethod
    def get_brightness(self) -> int:
        """Return current screen brightness 0-100. -1 if unsupported."""

    @abstractmethod
    def set_brightness(self, level: int) -> str:
        """Set screen brightness 0-100. Returns confirmation string."""

    # ── Power ────────────────────────────────────────────────────────────────

    @abstractmethod
    def lock_screen(self) -> str:
        """Lock the screen immediately."""

    @abstractmethod
    def sleep(self) -> str:
        """Put the system to sleep/suspend."""

    @abstractmethod
    def shutdown(self, delay_sec: int = 0) -> str:
        """Shut down the system. delay_sec=0 means immediate."""

    @abstractmethod
    def restart(self, delay_sec: int = 0) -> str:
        """Restart the system."""

    @abstractmethod
    def cancel_shutdown(self) -> str:
        """Cancel a scheduled shutdown."""

    # ── Applications ─────────────────────────────────────────────────────────

    @abstractmethod
    def open_application(self, app_name: str) -> str:
        """Open an application by name.  Resolves alias → system executable."""

    @abstractmethod
    def close_application(self, app_name: str) -> str:
        """Close a running application by name."""

    # ── Window management ────────────────────────────────────────────────────

    @abstractmethod
    def maximize_window(self, title: Optional[str] = None) -> str:
        """Maximize the active window, or window matching title."""

    @abstractmethod
    def minimize_window(self, title: Optional[str] = None) -> str:
        """Minimize the active window, or window matching title."""

    @abstractmethod
    def restore_window(self, title: Optional[str] = None) -> str:
        """Restore a minimized window."""

    @abstractmethod
    def snap_left(self) -> str:
        """Snap active window to left half of screen."""

    @abstractmethod
    def snap_right(self) -> str:
        """Snap active window to right half of screen."""

    @abstractmethod
    def list_windows(self) -> list[str]:
        """Return list of open window titles."""

    # ── Desktop / virtual desktops ───────────────────────────────────────────

    @abstractmethod
    def switch_virtual_desktop(self, direction: str) -> str:
        """Switch to next/previous virtual desktop. direction='left'|'right'."""

    @abstractmethod
    def set_wallpaper(self, path: str) -> str:
        """Set the desktop wallpaper to the given image path."""

    # ── Startup ──────────────────────────────────────────────────────────────

    @abstractmethod
    def register_startup(self, exe_path: str, name: str = "ROSE") -> str:
        """Register exe_path to auto-start on OS boot."""

    @abstractmethod
    def unregister_startup(self, name: str = "ROSE") -> str:
        """Remove the startup registration."""

    @abstractmethod
    def is_registered_startup(self, name: str = "ROSE") -> bool:
        """Return True if currently registered for startup."""

    # ── Clipboard ────────────────────────────────────────────────────────────

    @abstractmethod
    def get_clipboard(self) -> str:
        """Return current clipboard text."""

    @abstractmethod
    def set_clipboard(self, text: str) -> str:
        """Set clipboard to text."""

    # ── Screen ───────────────────────────────────────────────────────────────

    @abstractmethod
    def take_screenshot(self, path: Optional[str] = None) -> str:
        """Capture screen to path (or temp file). Returns saved path."""

    # ── Keyboard / Input ─────────────────────────────────────────────────────

    @abstractmethod
    def type_text(self, text: str) -> str:
        """Type text at the current cursor position."""

    @abstractmethod
    def hotkey(self, *keys: str) -> str:
        """Press a keyboard shortcut, e.g. hotkey('ctrl', 'c')."""

    # ── Network ──────────────────────────────────────────────────────────────

    @abstractmethod
    def get_wifi_status(self) -> dict:
        """Return {'connected': bool, 'ssid': str, 'signal': int}."""

    @abstractmethod
    def toggle_wifi(self) -> str:
        """Enable or disable Wi-Fi adapter."""

    # ── Dark mode ────────────────────────────────────────────────────────────

    @abstractmethod
    def toggle_dark_mode(self) -> str:
        """Toggle OS-level dark/light theme."""

    # ── Capabilities ─────────────────────────────────────────────────────────

    @property
    def os_name(self) -> str:
        """Return 'windows' | 'linux' | 'macos'."""
        return sys.platform

    def capabilities(self) -> dict[str, bool]:
        """
        Return a dict of feature → supported.
        Subclasses may override individual entries.
        """
        return {
            "volume":           True,
            "brightness":       True,
            "lock_screen":      True,
            "sleep":            True,
            "shutdown":         True,
            "restart":          True,
            "open_app":         True,
            "window_mgmt":      True,
            "virtual_desktop":  False,   # override per OS
            "startup":          True,
            "clipboard":        True,
            "screenshot":       True,
            "wifi_toggle":      False,   # override per OS
            "dark_mode":        False,   # override per OS
        }
