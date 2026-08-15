"""
ROSE Platform Abstraction — Windows Adapter
Startup registration via HKCU Registry Run key
"""
from __future__ import annotations


_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def register_startup(exe_path: str, name: str = "ROSE") -> str:
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _REG_PATH,
            0, winreg.KEY_SET_VALUE,
        )
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f'"{exe_path}"')
        winreg.CloseKey(key)
        return f"'{name}' registered to start on boot."
    except Exception as e:
        return f"Startup registration failed: {e}"


def unregister_startup(name: str = "ROSE") -> str:
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _REG_PATH,
            0, winreg.KEY_SET_VALUE,
        )
        try:
            winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
        winreg.CloseKey(key)
        return f"'{name}' removed from startup."
    except Exception as e:
        return f"Startup removal failed: {e}"


def is_registered_startup(name: str = "ROSE") -> bool:
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _REG_PATH,
            0, winreg.KEY_READ,
        )
        try:
            winreg.QueryValueEx(key, name)
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(key)
    except Exception:
        return False
