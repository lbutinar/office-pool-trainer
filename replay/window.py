"""Minimise or close the screen's browser window, for the buttons on the screen page.

Edge in kiosk mode has no title bar, and a web page can't minimise or close its own window, so the page asks
the app (which runs on the same PC, in the same desktop session) to do it. Windows only: on other systems
`ScreenWindow.available` is False and the page says to use the keyboard instead.

The window is found by its title and its program. Edge titles a kiosk window "<page title> - [InPrivate] -
Microsoft Edge" (kiosk mode always browses InPrivate), so a normal Edge window that happens to show the screen
page, which may hold someone's other tabs, is never touched.
"""

from __future__ import annotations

import sys
from pathlib import PureWindowsPath

TITLE = "Pool trainer"  # the <title> of static/screen.html
BROWSERS = frozenset({"msedge.exe"})


def is_screen_window(title: str, program: str, screen_title: str = TITLE) -> bool:
    """True for the screen's kiosk window: Edge, InPrivate, showing the screen page."""
    # Read it as a Windows path everywhere: on Linux (CI) a backslash isn't a separator.
    if PureWindowsPath(program).name.lower() not in BROWSERS:
        return False
    return title.startswith(f"{screen_title} - ") and "[InPrivate]" in title


class ScreenWindow:
    """The browser window showing the screen page, on this PC's desktop."""

    def __init__(self, title: str = TITLE) -> None:
        self.title = title
        self.available = sys.platform == "win32"

    def minimise(self) -> int:
        """Minimise the screen window(s). Returns how many were found."""
        return self._each(_minimise)

    def close(self) -> int:
        """Close the screen window(s), as Alt+F4 does. Returns how many were found."""
        return self._each(_close)

    def _each(self, action) -> int:
        if not self.available:
            return 0
        windows = [
            hwnd for hwnd, title, program in _top_windows() if is_screen_window(title, program, self.title)
        ]
        for hwnd in windows:
            action(hwnd)
        return len(windows)


# --- Windows API (ctypes), only loaded on Windows -------------------------------------------------------

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    # The messages the window's own minimise and close buttons send. (ShowWindow from another program does
    # not stick: Edge's kiosk window comes straight back.)
    _WM_SYSCOMMAND = 0x0112
    _SC_MINIMIZE = 0xF020
    _SC_CLOSE = 0xF060

    def _program(hwnd) -> str:
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not process:
            return ""
        try:
            size = wintypes.DWORD(1024)
            path = ctypes.create_unicode_buffer(size.value)
            if _kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                return path.value
            return ""
        finally:
            _kernel32.CloseHandle(process)

    def _top_windows() -> list[tuple[int, str, str]]:
        """Visible top-level windows with a title: (handle, title, program path)."""
        found: list[tuple[int, str, str]] = []

        def visit(hwnd, _):
            if _user32.IsWindowVisible(hwnd):
                length = _user32.GetWindowTextLengthW(hwnd)
                if length:
                    title = ctypes.create_unicode_buffer(length + 1)
                    _user32.GetWindowTextW(hwnd, title, length + 1)
                    found.append((hwnd, title.value, _program(hwnd)))
            return True

        _user32.EnumWindows(_ENUM_PROC(visit), 0)
        return found

    def _minimise(hwnd) -> None:
        _user32.PostMessageW(hwnd, _WM_SYSCOMMAND, _SC_MINIMIZE, 0)

    def _close(hwnd) -> None:
        _user32.PostMessageW(hwnd, _WM_SYSCOMMAND, _SC_CLOSE, 0)

else:  # pragma: no cover - the table PC runs Windows

    def _top_windows() -> list[tuple[int, str, str]]:
        return []

    def _minimise(hwnd) -> None:
        pass

    def _close(hwnd) -> None:
        pass
