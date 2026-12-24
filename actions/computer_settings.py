#computer_settings.py
import json
import re
import sys
import time
import subprocess
import platform
from pathlib import Path

# Platform abstraction — ROSE core uses this for new OS-level features
try:
    from rose_platform import get_platform as _get_platform
    _PLATFORM = _get_platform()
except Exception:
    _PLATFORM = None

try:
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE    = 0.05
    _PYAUTOGUI = True
except Exception:  # also raised when there is no display
    _PYAUTOGUI = False

    class _NoKeyboard:
        def __getattr__(self, name: str):
            raise RuntimeError("I can't press keys here: there is no screen, or pyautogui is missing (run: python setup.py)")

    pyautogui = _NoKeyboard()

try:
    import pyperclip
    _PYPERCLIP = True
except ImportError:
    _PYPERCLIP = False

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

if _OS == "Windows":
    _WIN_HIDE: dict = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    _WIN_HIDE: dict = {}


def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

def _get_api_key() -> str:
    path = _get_base_dir() / "config" / "api_keys.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]

def _get_macos_wifi_interface() -> str:
    try:
        result = subprocess.run(
            ["networksetup", "-listallhardwareports"],
            capture_output=True, text=True, timeout=5
        )
        lines = result.stdout.splitlines()
        for i, line in enumerate(lines):
            if "Wi-Fi" in line or "AirPort" in line:
                for j in range(i, min(i + 4, len(lines))):
                    if lines[j].startswith("Device:"):
                        return lines[j].split(":", 1)[1].strip()
    except Exception:
        pass
    return "en0" 

def _must(cmd, **options) -> None:
    """Run a system command. Raises RuntimeError with its own message when it fails."""
    done = subprocess.run(cmd, **{**options, "capture_output": True, "text": True, "errors": "replace", "timeout": 10})
    if done.returncode:
        raise RuntimeError(((done.stderr or "").strip() or (done.stdout or "").strip() or "the system refused").splitlines()[0][:200])


def volume_up(step: int = 10):
    if _OS == "Windows":
        try:
            from pycaw.pycaw import AudioUtilities
            vol = AudioUtilities.GetSpeakers().EndpointVolume
            curr = vol.GetMasterVolumeLevelScalar()
            vol.SetMasterVolumeLevelScalar(min(1.0, curr + (step / 100.0)), None)
            return
        except Exception:
            for _ in range(5): pyautogui.press("volumeup")
    elif _OS == "Darwin":
        _must(["osascript", "-e",
            "set volume output volume (output volume of (get volume settings) + 10)"],
            capture_output=True)
    else:
        _must(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"],
            capture_output=True)

def volume_down(step: int = 10):
    if _OS == "Windows":
        try:
            from pycaw.pycaw import AudioUtilities
            vol = AudioUtilities.GetSpeakers().EndpointVolume
            curr = vol.GetMasterVolumeLevelScalar()
            vol.SetMasterVolumeLevelScalar(max(0.0, curr - (step / 100.0)), None)
            return
        except Exception:
            for _ in range(5): pyautogui.press("volumedown")
    elif _OS == "Darwin":
        _must(["osascript", "-e",
            "set volume output volume (output volume of (get volume settings) - 10)"],
            capture_output=True)
    else:
        _must(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"],
            capture_output=True)

def volume_mute(on: bool | None = True):
    """Mute, unmute, or with None switch between the two."""
    if _OS == "Windows":
        try:
            from pycaw.pycaw import AudioUtilities
            vol = AudioUtilities.GetSpeakers().EndpointVolume
            vol.SetMute(int(not vol.GetMute() if on is None else on), None)
            return
        except Exception:
            pyautogui.press("volumemute")
    elif _OS == "Darwin":
        wanted = "not (output muted of (get volume settings))" if on is None else str(on).lower()
        _must(["osascript", "-e", f"set volume output muted {wanted}"])
    else:
        _must(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle" if on is None else str(int(on))])


def volume_unmute():
    volume_mute(False)


def volume_toggle_mute():
    volume_mute(None)


def volume_set(value: int):
    value = max(0, min(100, int(value)))

    if _OS == "Windows":
        try:
            from pycaw.pycaw import AudioUtilities

            device = AudioUtilities.GetSpeakers()
            volume = device.EndpointVolume

            min_db, max_db, _ = volume.GetVolumeRange()

            if value == 0:
                volume.SetMute(1, None)
            else:
                volume.SetMute(0, None)

                # Convert 0-100% into the actual endpoint's dB range.
                db = min_db + (max_db - min_db) * (value / 100.0)

                volume.SetMasterVolumeLevel(db, None)

            print(f"[Settings] Windows volume set to {value}%")
            return

        except Exception as e:
            print(f"[Settings] Windows volume control failed: {e}")
            raise

    elif _OS == "Darwin":
        _must(
            ["osascript", "-e", f"set volume output volume {value}"],
            capture_output=True,
            check=False,
        )
        return

    else:
        _must(
            [
                "pactl",
                "set-sink-volume",
                "@DEFAULT_SINK@",
                f"{value}%",
            ],
            capture_output=True,
            check=False,
        )
        return


def app_volume_set(app_name: str, value: int) -> str:
    """Set volume for a specific application or active browser/tab session (0-100%)."""
    value = max(0, min(100, int(value)))
    if _OS != "Windows":
        return f"App-level volume control is currently only supported on Windows (detected: {_OS})."

    try:
        from pycaw.pycaw import AudioUtilities
        sessions = AudioUtilities.GetAllSessions()
        matched = []

        browser_exes = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe")
        target_lower = (app_name or "browser").lower().strip()
        is_browser_target = any(k in target_lower for k in ("tab", "browser", "chrome", "edge", "firefox", "current", "active", "web"))

        for s in sessions:
            if not s.Process:
                continue
            pname = s.Process.name().lower()
            if is_browser_target and pname in browser_exes:
                s.SimpleAudioVolume.SetMasterVolume(value / 100.0, None)
                matched.append(s.Process.name())
            elif target_lower in pname or target_lower in (s.DisplayName or "").lower():
                s.SimpleAudioVolume.SetMasterVolume(value / 100.0, None)
                matched.append(s.Process.name())

        if matched:
            unique_apps = list(set(matched))
            return f"Set volume for {', '.join(unique_apps)} to {value}%."
        return f"No active audio session found for '{app_name}'. Master volume was left unchanged."

    except Exception as e:
        return f"Could not set app volume: {e}"

def brightness_up():
    if _OS == "Darwin":
        _must(["osascript", "-e",
            'tell application "System Events" to key code 144'],
            capture_output=True)
    elif _OS == "Linux":
        if subprocess.run(["which", "brightnessctl"],
                capture_output=True).returncode == 0:
            _must(["brightnessctl", "set", "+10%"], capture_output=True)
        else:
            _must(
                'xrandr --output $(xrandr | grep " connected" | head -1 | cut -d " " -f1)'
                ' --brightness $(python3 -c "import subprocess; '
                'b=float(subprocess.check_output([\"xrandr\",\"--verbose\"]).decode()'
                '.split(\"Brightness:\")[1].split()[0]); print(min(1.0,b+0.1))")',
                shell=True, capture_output=True
            )
    else:
        try:
            _must(
                ["powershell", "-Command",
                 "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightnessMethods)"
                 ".WmiSetBrightness(1, [math]::Min(100, "
                 "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightness).CurrentBrightness + 10))"],
                capture_output=True, timeout=5, **_WIN_HIDE
            )
        except Exception as e:
            print(f"[Settings] Brightness up failed on Windows: {e}")
            raise

def brightness_down():
    if _OS == "Darwin":
        _must(["osascript", "-e",
            'tell application "System Events" to key code 145'],
            capture_output=True)
    elif _OS == "Linux":
        if subprocess.run(["which", "brightnessctl"],
                capture_output=True).returncode == 0:
            _must(["brightnessctl", "set", "10%-"], capture_output=True)
        else:
            _must(
                'xrandr --output $(xrandr | grep " connected" | head -1 | cut -d " " -f1)'
                ' --brightness $(python3 -c "import subprocess; '
                'b=float(subprocess.check_output([\"xrandr\",\"--verbose\"]).decode()'
                '.split(\"Brightness:\")[1].split()[0]); print(max(0.1,b-0.1))")',
                shell=True, capture_output=True
            )
    else:
        try:
            _must(
                ["powershell", "-Command",
                 "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightnessMethods)"
                 ".WmiSetBrightness(1, [math]::Max(0, "
                 "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightness).CurrentBrightness - 10))"],
                capture_output=True, timeout=5, **_WIN_HIDE
            )
        except Exception as e:
            print(f"[Settings] Brightness down failed on Windows: {e}")
            raise

def brightness_set(value: int):
    value = max(0, min(100, int(value)))
    if _OS == "Darwin":
        raise RuntimeError("macOS has no command for an exact level. I can turn it up or down instead.")
    elif _OS == "Linux":
        if subprocess.run(["which", "brightnessctl"], capture_output=True).returncode == 0:
            _must(["brightnessctl", "set", f"{value}%"], capture_output=True)
        else:
            scale = max(0.1, min(1.0, value / 100.0))
            _must(
                f'xrandr --output $(xrandr | grep " connected" | head -1 | cut -d " " -f1) --brightness {scale}',
                shell=True, capture_output=True
            )
    else:
        try:
            _must(
                ["powershell", "-Command",
                 f"(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {value})"],
                capture_output=True, timeout=5, **_WIN_HIDE
            )
            print(f"[Settings] Windows brightness set to {value}%")
        except Exception as e:
            print(f"[Settings] Brightness set failed on Windows: {e}")
            raise

def close_app():
    if _OS == "Darwin": pyautogui.hotkey("command", "q")
    else:               pyautogui.hotkey("alt", "f4")

def close_window():
    if _OS == "Darwin": pyautogui.hotkey("command", "w")
    else:               pyautogui.hotkey("ctrl", "w")

def full_screen():
    if _OS == "Darwin": pyautogui.hotkey("ctrl", "command", "f")
    else:               pyautogui.press("f11")

def minimize_window():
    if _OS == "Darwin": pyautogui.hotkey("command", "m")
    else:               pyautogui.hotkey("win", "down")

def maximize_window():
    if _OS == "Darwin":
        subprocess.run(["osascript", "-e",
            'tell application "System Events" to keystroke "f" '
            'using {control down, command down}'],
            capture_output=True)
    elif _OS == "Windows":
        pyautogui.hotkey("win", "up")
    else:
        try:
            subprocess.run(["wmctrl", "-r", ":ACTIVE:", "-b", "add,maximized_vert,maximized_horz"],
                capture_output=True)
        except Exception:
            pyautogui.hotkey("super", "up")

def snap_left():
    if _OS == "Windows":
        pyautogui.hotkey("win", "left")
    elif _OS == "Darwin":
        # macOS has no built-in snap; try Rectangle app shortcut if installed
        try:
            subprocess.run(["open", "-a", "Rectangle"], capture_output=True, timeout=1)
        except Exception:
            pass
        pyautogui.hotkey("ctrl", "option", "left")
    else:  # Linux
        try:
            subprocess.run(["wmctrl", "-r", ":ACTIVE:", "-e", "0,0,0,960,1080"],
                capture_output=True)
        except Exception:
            pass

def snap_right():
    if _OS == "Windows":
        pyautogui.hotkey("win", "right")
    elif _OS == "Darwin":
        try:
            subprocess.run(["open", "-a", "Rectangle"], capture_output=True, timeout=1)
        except Exception:
            pass
        pyautogui.hotkey("ctrl", "option", "right")
    else:  # Linux
        try:
            subprocess.run(["wmctrl", "-r", ":ACTIVE:", "-e", "0,960,0,960,1080"],
                capture_output=True)
        except Exception:
            pass

def switch_window():
    if _OS == "Darwin": pyautogui.hotkey("command", "tab")
    else:               pyautogui.hotkey("alt", "tab")

def show_desktop():
    if _OS == "Darwin":   pyautogui.hotkey("fn", "f11")
    elif _OS == "Windows": pyautogui.hotkey("win", "d")
    else:                  pyautogui.hotkey("super", "d")

def open_task_manager():
    if _OS == "Windows":
        pyautogui.hotkey("ctrl", "shift", "esc")
    elif _OS == "Darwin":
        subprocess.Popen(["open", "-a", "Activity Monitor"])
    else:
        for cmd in [["gnome-system-monitor"], ["xfce4-taskmanager"], ["htop"]]:
            if subprocess.run(["which", cmd[0]], capture_output=True).returncode == 0:
                subprocess.Popen(cmd)
                break


def focus_search():
    if _OS == "Darwin": pyautogui.hotkey("command", "l")
    else:               pyautogui.hotkey("ctrl", "l")

def pause_video():      pyautogui.press("space")

def refresh_page():
    if _OS == "Darwin": pyautogui.hotkey("command", "r")
    else:               pyautogui.press("f5")

def close_tab():
    if _OS == "Darwin": pyautogui.hotkey("command", "w")
    else:               pyautogui.hotkey("ctrl", "w")

def new_tab():
    if _OS == "Darwin": pyautogui.hotkey("command", "t")
    else:               pyautogui.hotkey("ctrl", "t")

def next_tab():
    if _OS == "Darwin": pyautogui.hotkey("command", "shift", "bracketright")
    else:               pyautogui.hotkey("ctrl", "tab")

def prev_tab():
    if _OS == "Darwin": pyautogui.hotkey("command", "shift", "bracketleft")
    else:               pyautogui.hotkey("ctrl", "shift", "tab")

def go_back():
    if _OS == "Darwin": pyautogui.hotkey("command", "left")
    else:               pyautogui.hotkey("alt", "left")

def go_forward():
    if _OS == "Darwin": pyautogui.hotkey("command", "right")
    else:               pyautogui.hotkey("alt", "right")

def zoom_in():
    if _OS == "Darwin": pyautogui.hotkey("command", "equal")
    else:               pyautogui.hotkey("ctrl", "equal")

def zoom_out():
    if _OS == "Darwin": pyautogui.hotkey("command", "minus")
    else:               pyautogui.hotkey("ctrl", "minus")

def zoom_reset():
    if _OS == "Darwin": pyautogui.hotkey("command", "0")
    else:               pyautogui.hotkey("ctrl", "0")

def find_on_page():
    if _OS == "Darwin": pyautogui.hotkey("command", "f")
    else:               pyautogui.hotkey("ctrl", "f")

def reload_page_n(n: int):
    for _ in range(max(1, n)):
        refresh_page()
        time.sleep(0.8)


def scroll_up(amount: int = 500):    pyautogui.scroll(amount)
def scroll_down(amount: int = 500):  pyautogui.scroll(-amount)

def scroll_top():
    if _OS == "Darwin": pyautogui.hotkey("command", "up")
    else:               pyautogui.hotkey("ctrl", "home")

def scroll_bottom():
    if _OS == "Darwin": pyautogui.hotkey("command", "down")
    else:               pyautogui.hotkey("ctrl", "end")

def page_up():   pyautogui.press("pageup")
def page_down(): pyautogui.press("pagedown")


def copy():
    if _OS == "Darwin": pyautogui.hotkey("command", "c")
    else:               pyautogui.hotkey("ctrl", "c")

def paste():
    if _OS == "Darwin": pyautogui.hotkey("command", "v")
    else:               pyautogui.hotkey("ctrl", "v")

def cut():
    if _OS == "Darwin": pyautogui.hotkey("command", "x")
    else:               pyautogui.hotkey("ctrl", "x")

def undo():
    if _OS == "Darwin": pyautogui.hotkey("command", "z")
    else:               pyautogui.hotkey("ctrl", "z")

def redo():
    if _OS == "Darwin": pyautogui.hotkey("command", "shift", "z")
    else:               pyautogui.hotkey("ctrl", "y")

def select_all():
    if _OS == "Darwin": pyautogui.hotkey("command", "a")
    else:               pyautogui.hotkey("ctrl", "a")

def save_file():
    if _OS == "Darwin": pyautogui.hotkey("command", "s")
    else:               pyautogui.hotkey("ctrl", "s")

def press_enter():   pyautogui.press("enter")
def press_escape():  pyautogui.press("escape")
def press_key(key: str): pyautogui.press(key)

def type_text(text: str, press_enter_after: bool = False):
    if not text:
        return
    if _PYPERCLIP:
        pyperclip.copy(str(text))
        time.sleep(0.15)
        paste()
    else:
        pyautogui.write(str(text), interval=0.03)
    if press_enter_after:
        time.sleep(0.1)
        pyautogui.press("enter")

def take_screenshot():
    if _OS == "Windows":
        pyautogui.hotkey("win", "shift", "s")
    elif _OS == "Darwin":
        pyautogui.hotkey("command", "shift", "3")
    else:
        for cmd in [["scrot"], ["gnome-screenshot"], ["import", "-window", "root", "screenshot.png"]]:
            if subprocess.run(["which", cmd[0]], capture_output=True).returncode == 0:
                subprocess.Popen(cmd)
                return
        pyautogui.hotkey("ctrl", "print_screen")

def lock_screen():
    if _OS == "Windows":
        pyautogui.hotkey("win", "l")
    elif _OS == "Darwin":
        subprocess.run(["pmset", "displaysleepnow"], capture_output=True)
    else:
        for cmd in [
            ["gnome-screensaver-command", "-l"],
            ["xdg-screensaver", "lock"],
            ["loginctl", "lock-session"],
        ]:
            if subprocess.run(["which", cmd[0]], capture_output=True).returncode == 0:
                subprocess.run(cmd, capture_output=True)
                return

def open_system_settings():
    if _OS == "Windows":
        pyautogui.hotkey("win", "i")
    elif _OS == "Darwin":
        subprocess.Popen(["open", "-a", "System Preferences"])
    else:
        for cmd in [["gnome-control-center"], ["xfce4-settings-manager"], ["kcmshell5"]]:
            if subprocess.run(["which", cmd[0]], capture_output=True).returncode == 0:
                subprocess.Popen(cmd)
                return

def open_file_explorer():
    if _OS == "Windows":
        pyautogui.hotkey("win", "e")
    elif _OS == "Darwin":
        subprocess.Popen(["open", str(Path.home())])
    else:
        for cmd in [["nautilus"], ["thunar"], ["dolphin"], ["nemo"]]:
            if subprocess.run(["which", cmd[0]], capture_output=True).returncode == 0:
                subprocess.Popen(cmd)
                return
        subprocess.Popen(["xdg-open", str(Path.home())])

def sleep_display():
    if _OS == "Windows":
        try:
            import ctypes
            ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
        except Exception as e:
            print(f"[Settings] sleep_display failed: {e}")
    elif _OS == "Darwin":
        subprocess.run(["pmset", "displaysleepnow"], capture_output=True)
    else:
        subprocess.run(["xset", "dpms", "force", "off"], capture_output=True)

def open_run():
    if _OS == "Windows":
        pyautogui.hotkey("win", "r")

def dark_mode():
    if _OS == "Darwin":
        subprocess.run(["osascript", "-e",
            'tell app "System Events" to tell appearance preferences '
            'to set dark mode to not dark mode'],
            capture_output=True)
    elif _OS == "Windows":
        try:
            import winreg
            key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS)
            current, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, 1 - current)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, 1 - current)
            winreg.CloseKey(key)
        except Exception as e:
            print(f"[Settings] dark_mode registry failed: {e}")
    else:
        try:
            result = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                capture_output=True, text=True
            )
            current = result.stdout.strip()
            new_scheme = "'default'" if "dark" in current else "'prefer-dark'"
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", new_scheme],
                capture_output=True
            )
        except Exception as e:
            print(f"[Settings] dark_mode Linux failed: {e}")

def toggle_wifi():
    if _OS == "Darwin":
        iface = _get_macos_wifi_interface()
        result = subprocess.run(
            ["networksetup", "-getairportpower", iface],
            capture_output=True, text=True
        )
        state = "off" if "On" in result.stdout else "on"
        subprocess.run(["networksetup", "-setairportpower", iface, state],
            capture_output=True)
    elif _OS == "Windows":
        try:
            subprocess.run(
                ["powershell", "-Command",
                 "$adapter = Get-NetAdapter | Where-Object {$_.PhysicalMediaType -eq 'Native 802.11'};"
                 "if ($adapter.Status -eq 'Up') { Disable-NetAdapter -Name $adapter.Name -Confirm:$false }"
                 "else { Enable-NetAdapter -Name $adapter.Name -Confirm:$false }"],
                capture_output=True, timeout=10, **_WIN_HIDE
            )
        except Exception as e:
            print(f"[Settings] toggle_wifi Windows failed: {e}")
    else:
        try:
            result = subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True)
            state  = "off" if "enabled" in result.stdout else "on"
            subprocess.run(["nmcli", "radio", "wifi", state], capture_output=True)
        except Exception as e:
            print(f"[Settings] toggle_wifi Linux failed: {e}")

def restart_computer():
    if _OS == "Windows":
        subprocess.run(["shutdown", "/r", "/t", "10"], capture_output=True, **_WIN_HIDE)
    elif _OS == "Darwin":
        subprocess.run(["osascript", "-e",
            'tell application "System Events" to restart'],
            capture_output=True)
    else:
        subprocess.run(["systemctl", "reboot"], capture_output=True)

def shutdown_computer():
    if _OS == "Windows":
        subprocess.run(["shutdown", "/s", "/t", "10"], capture_output=True)
    elif _OS == "Darwin":
        subprocess.run(["osascript", "-e",
            'tell application "System Events" to shut down'],
            capture_output=True)
    else:
        subprocess.run(["systemctl", "poweroff"], capture_output=True)

ACTION_MAP: dict[str, callable] = {
    "volume_up":           volume_up,
    "volume_down":         volume_down,
    "mute":                volume_mute,
    "unmute":              volume_unmute,
    "toggle_mute":         volume_toggle_mute,
    "brightness_up":       brightness_up,
    "brightness_down":     brightness_down,
    "sleep_display":       sleep_display,
    "screen_off":          sleep_display,
    "pause_video":         pause_video,
    "play_pause":          pause_video,
    "close_app":           close_app,
    "close_window":        close_window,
    "full_screen":         full_screen,
    "fullscreen":          full_screen,
    "minimize":            minimize_window,
    "maximize":            maximize_window,
    "snap_left":           snap_left,
    "snap_right":          snap_right,
    "switch_window":       switch_window,
    "show_desktop":        show_desktop,
    "task_manager":        open_task_manager,
    "focus_search":        focus_search,
    "refresh_page":        refresh_page,
    "reload":              refresh_page,
    "close_tab":           close_tab,
    "new_tab":             new_tab,
    "next_tab":            next_tab,
    "prev_tab":            prev_tab,
    "go_back":             go_back,
    "go_forward":          go_forward,
    "zoom_in":             zoom_in,
    "zoom_out":            zoom_out,
    "zoom_reset":          zoom_reset,
    "find_on_page":        find_on_page,
    "scroll_up":           scroll_up,
    "scroll_down":         scroll_down,
    "scroll_top":          scroll_top,
    "scroll_bottom":       scroll_bottom,
    "page_up":             page_up,
    "page_down":           page_down,
    "copy":                copy,
    "paste":               paste,
    "cut":                 cut,
    "undo":                undo,
    "redo":                redo,
    "select_all":          select_all,
    "save":                save_file,
    "enter":               press_enter,
    "escape":              press_escape,
    "screenshot":          take_screenshot,
    "lock_screen":         lock_screen,
    "open_settings":       open_system_settings,
    "file_explorer":       open_file_explorer,
    "open_run":            open_run,
    "dark_mode":           dark_mode,
    "toggle_wifi":         toggle_wifi,
    "restart":             restart_computer,
    "shutdown":            shutdown_computer,
}

_DANGEROUS_ACTIONS = {"restart", "shutdown"}



def _detect_action(description: str) -> dict:
    available = ", ".join(sorted(ACTION_MAP.keys())) + \
                ", volume_set, type_text, press_key, reload_n"

    prompt = (
        f"You are an intent detector for a computer control assistant.\n"
        f'The user issued a command: "{description}"\n'
        f"Available actions: {available}\n"
        f'Return ONLY valid JSON: {{"action": "action_name", "value": null_or_value}}\n'
        f"Rules: pick the single best matching action. "
        f"For volume_set value is int 0-100. For type_text value is the text. "
        f"Return ONLY the JSON."
    )

    # Try local LLM first (offline), fall back to Gemini if configured
    try:
        from core.llm_client import call_llm_text
        raw = call_llm_text(prompt, timeout=15)
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
        return json.loads(raw)
    except Exception:
        pass

    # Gemini fallback (requires internet + API key)
    try:
        from core.ai import generate_text
        text = re.sub(r"```(?:json)?", "", generate_text(prompt)).strip().rstrip("`").strip()
        return json.loads(text)
    except Exception as e:
        print(f"[Settings] Intent detection failed: {e}")
        return {"action": description.lower().replace(" ", "_"), "value": None}

def computer_settings(
    parameters: dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params      = parameters or {}
    raw_action  = params.get("action", "").strip()
    description = params.get("description", "").strip()
    value       = params.get("value", None)

    if not raw_action and description:
        detected   = _detect_action(description)
        raw_action = detected.get("action", "")
        if value is None:
            value = detected.get("value")

    action = raw_action.lower().strip().replace(" ", "_").replace("-", "_")
    description_lower = description.lower()

    # Check for App / Browser Tab Volume Control vs Master System Volume Control
    if (
        action in ("app_volume_set", "tab_volume_set", "browser_volume_set")
        or any(k in action for k in ("tab_volume", "browser_volume", "app_volume"))
        or (
            ("volume" in action or "volume" in description_lower or "sound" in description_lower)
            and any(w in description_lower or w in action for w in ("tab", "browser", "chrome", "edge", "firefox", "spotify", "active_app", "this_app"))
        )
    ):
        action = "app_volume_set"
    # Normalize LLM-generated aliases.
    elif (
        action in ("setvolume", "set_volume", "set_volume_to", "setsound", "set_sound")
        or action.startswith("set_volume")
        or action.startswith("set_sound")
        or ("volume" in action and "set" in action)
        or ("sound" in action and "set" in action)
    ):
        action = "volume_set"
    elif action in ("setbrightness", "set_brightness", "set_brightness_to") or action.startswith("set_brightness"):
        action = "brightness_set"
    elif action in ("volumeup", "increase_volume", "increasevolume", "volume_increase", "sound_up"):
        action = "volume_up"
    elif action in ("volumedown", "decrease_volume", "decreasevolume", "volume_decrease", "sound_down"):
        action = "volume_down"
    elif action in ("brightnessup", "increase_brightness", "increasebrightness", "brightness_increase"):
        action = "brightness_up"
    elif action in ("brightnessdown", "decrease_brightness", "decreasebrightness", "brightness_decrease"):
        action = "brightness_down"
    elif action in ("mute", "mute_volume", "mute_sound"):
        action = "mute"
    elif action in ("unmute", "unmute_volume", "unmute_sound"):
        action = "unmute"

    # Handle generic "volume" or "brightness" or "set" actions using context & description
    elif action in ("volume", "sound", "set"):
        if any(w in description_lower for w in ("tab", "browser", "chrome", "edge", "firefox", "spotify")):
            action = "app_volume_set"
        elif any(w in description_lower for w in ("up", "increase", "raise")):
            action = "volume_up"
        elif any(w in description_lower for w in ("down", "decrease", "lower")):
            action = "volume_down"
        elif "mute" in description_lower:
            action = "unmute" if "unmute" in description_lower else "mute"
        elif "brightness" in description_lower:
            if "up" in description_lower or "increase" in description_lower:
                action = "brightness_up"
            elif "down" in description_lower or "decrease" in description_lower:
                action = "brightness_down"
            else:
                action = "brightness_set"
        else:
            action = "volume_set"

    elif action == "brightness":
        if "up" in description_lower or "increase" in description_lower or "raise" in description_lower:
            action = "brightness_up"
        elif "down" in description_lower or "decrease" in description_lower or "lower" in description_lower:
            action = "brightness_down"
        else:
            action = "brightness_set"

    # Take the percentage from the value, or else from the description. 0 is a real answer.
    if action in ("volume_set", "brightness_set", "app_volume_set"):
        number = re.search(r"\d+(?:\.\d+)?", str(value if value is not None else "")) or re.search(r"\d{1,3}", description_lower)
        if not number:
            return "Which level, from 0 to 100?"
        value = max(0, min(100, round(float(number.group()))))

    if not action:
        return "No action could be determined."

    print(f"[Settings] Action: {action}  OS: {_OS}")
    if player:
        player.write_log(f"[Settings] {action}")

    if action in _DANGEROUS_ACTIONS:
        confirmed = str(params.get("confirmed", "")).lower()
        if confirmed not in ("yes", "true", "1", "confirm"):
            return (
                f"This will {action} the computer. "
                f"Please confirm by calling again with confirmed=yes."
            )

    if action == "app_volume_set":
        try:
            target_app = str(params.get("app", "") or params.get("target", "")).strip()
            if not target_app:
                for app_candidate in ("chrome", "edge", "firefox", "spotify", "brave", "opera", "tab", "browser"):
                    if app_candidate in description_lower:
                        target_app = app_candidate
                        break
            return app_volume_set(target_app or "browser", value)
        except Exception as e:
            return f"Could not set app volume: {e}"

    if action == "volume_set":
        try:
            volume_set(value)
            return f"Volume set to {value}%."
        except Exception as e:
            raise RuntimeError(f"Could not set the volume: {e}") from e

    if action == "brightness_set":
        try:
            brightness_set(value)
            return f"Brightness set to {value}%."
        except Exception as e:
            raise RuntimeError(f"Could not set the brightness: {e}") from e

    if action in ("open_app", "launch_app", "open_application"):
        target_name = str(value or params.get("app_name", "") or params.get("name", "")).strip()
        if not target_name:
            m = re.search(r"(?:open|start|launch|run)\s+([a-zA-Z0-9_\-\.\s]+)$", description_lower)
            if m:
                target_name = m.group(1).strip()
        from core.app_resolver import AppController
        res = AppController.launch(target_name or "Settings")
        return res.get("message", f"Opened {target_name}.")

    if action in ("close_app", "close_window", "close_application", "kill_app"):
        target_name = str(value or params.get("app_name", "") or params.get("name", "")).strip()
        if not target_name:
            m = re.search(r"(?:close|exit|shut|stop|kill)\s+(?:the\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+app|\s+application)?$", description_lower)
            if m:
                target_name = m.group(1).strip()
        from core.app_resolver import AppController
        res = AppController.close(target_name or "it")
        return res.get("message", f"Closed {target_name}.")

    if action in ("type_text", "write_on_screen", "type", "write"):
        text = str(value or params.get("text", "")).strip()
        if not text:
            return "No text provided to type."
        enter_after = str(params.get("press_enter", "false")).lower() in ("true", "1", "yes")
        type_text(text, press_enter_after=enter_after)
        return f"Typed: {text[:80]}"

    if action == "press_key":
        key = str(value or params.get("key", "")).strip()
        if not key:
            return "No key specified."
        press_key(key)
        return f"Pressed: {key}"

    if action in ("reload_n", "refresh_n", "reload_page_n"):
        try:
            reload_page_n(int(value or 1))
            return f"Reloaded {value or 1} time(s)."
        except Exception as e:
            return f"Reload failed: {e}"

    if action == "scroll_up":
        scroll_up(int(value or 500))
        return "Scrolled up."

    if action == "scroll_down":
        scroll_down(int(value or 500))
        return "Scrolled down."

    func = ACTION_MAP.get(action)
    if not func:
        return f"Unknown action: '{raw_action}'."

    try:
        func()
        return f"Done: {action}."
    except Exception as e:
        print(f"[Settings] Action failed ({action}): {e}")
        raise RuntimeError(f"{action.replace('_', ' ')} didn't work: {e}") from e