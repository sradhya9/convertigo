"""Win32 helper functions for cursor, foreground window inspection, and single-instance mutex."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys

EXPLORER_WINDOW_CLASSES = frozenset({"CabinetWClass", "ExploreWClass", "Progman", "WorkerW"})


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", _RECT),
    ]


class SingleInstanceGuard:
    """Prevents multiple Convertigo tray instances via a Win32 named mutex."""

    def __init__(self, mutex_name: str) -> None:
        self.mutex_name = mutex_name
        self._handle: int | None = None

    def acquire(self) -> bool:
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            return True
        last_error = kernel32.GetLastError()
        self._handle = handle
        # ERROR_ALREADY_EXISTS == 183
        return last_error != 183

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None


def get_cursor_pos() -> tuple[int, int]:
    """Return current screen cursor coordinates (x, y)."""
    if sys.platform != "win32":
        return (0, 0)
    pt = _POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def is_ctrl_pressed() -> bool:
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)


def is_mouse_button_down() -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    left = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    right = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
    return left or right


def get_window_class_name(hwnd: int) -> str:
    if sys.platform != "win32" or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def is_sys_drag_image_present() -> bool:
    """Check whether Windows OLE Shell has an active SysDragImage layered window."""
    if sys.platform != "win32":
        return False
    hwnd = ctypes.windll.user32.FindWindowW("SysDragImage", None)
    return bool(hwnd)


def is_explorer_drag_active() -> bool:
    """Heuristic check for an active file drag originating from Windows File Explorer."""
    if sys.platform != "win32" or not is_mouse_button_down():
        return False

    if is_sys_drag_image_present():
        return True

    user32 = ctypes.windll.user32
    fg_hwnd = user32.GetForegroundWindow()
    if not fg_hwnd:
        return False

    cls_name = get_window_class_name(fg_hwnd)
    if cls_name not in EXPLORER_WINDOW_CLASSES:
        return False

    tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
    gui_info = _GUITHREADINFO()
    gui_info.cbSize = ctypes.sizeof(_GUITHREADINFO)
    if user32.GetGUIThreadInfo(tid, ctypes.byref(gui_info)):
        return bool(gui_info.hwndCapture)
    return False


def reveal_in_explorer(target_path: Path) -> None:
    """Open Windows Explorer with target_path selected (or its parent directory)."""
    if sys.platform != "win32":
        return
    try:
        resolved = target_path.resolve()
        if resolved.is_file():
            subprocess.Popen(["explorer.exe", f"/select,{resolved}"])
        elif resolved.is_dir():
            os.startfile(str(resolved))  # type: ignore[attr-defined]
    except OSError:
        pass


def set_windows_app_user_model_id(app_id: str = "Convertigo.Desktop.App.1") -> None:
    """Register AppUserModelID so Windows taskbar and notifications identify Convertigo cleanly."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


_RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE_NAME = "Convertigo"


def get_startup_command() -> str:
    """Return the command string registered for Windows auto-start."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    main_py = Path(__file__).resolve().parent.parent.parent / "main.py"
    python_exe = Path(sys.executable).resolve()
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else python_exe
    return f'"{launcher}" "{main_py}"'


def is_autostart_enabled() -> bool:
    """Check whether Convertigo is registered under HKCU Run."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> bool:
    """Enable or disable Convertigo auto-start in HKCU Run."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, _RUN_VALUE_NAME, 0, winreg.REG_SZ, get_startup_command())
            else:
                try:
                    winreg.DeleteValue(key, _RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
