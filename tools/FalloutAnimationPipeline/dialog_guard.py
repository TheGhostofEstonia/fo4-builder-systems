"""Answer "No" to modal prompts raised by a launched game, so unattended tests keep focus.

Only top-level dialogs (class #32770) owned by a process in the supplied PID set are
touched, and only through a button whose control ID is IDNO or whose caption is No.
Every dialog seen is recorded, acted on or not, so a test run can report what it hid.
"""
import ctypes
import os
import threading
import time
from ctypes import wintypes

IDNO = 7
WM_COMMAND = 0x0111
BN_CLICKED = 0
STATIC_TEXT_ID = 0xFFFF  # MessageBox message text


def _api():
    user = ctypes.WinDLL('user32', use_last_error=True)
    enum = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [enum, wintypes.LPARAM]
    user.EnumChildWindows.argtypes = [wintypes.HWND, enum, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    for name in ('GetClassNameW', 'GetWindowTextW'):
        getattr(user, name).argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetDlgItem.restype = wintypes.HWND
    user.GetDlgCtrlID.argtypes = [wintypes.HWND]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    return user, enum


def _text(user, hwnd, getter='GetWindowTextW'):
    buffer = ctypes.create_unicode_buffer(1024)
    getattr(user, getter)(hwnd, buffer, len(buffer))
    return buffer.value


def _no_button(user, enum, dialog):
    button = user.GetDlgItem(dialog, IDNO)
    if button:
        return button
    found = []
    def visit(child, _):
        caption = _text(user, child).replace('&', '').strip().lower()
        if _text(user, child, 'GetClassNameW') == 'Button' and caption == 'no':
            found.append(child)
            return False
        return True
    user.EnumChildWindows(dialog, enum(visit), 0)
    return found[0] if found else None


def scan(pids, handled, user=None, enum=None):
    """Answer each new No-capable dialog of `pids` once; return newly seen dialog records."""
    if user is None:
        user, enum = _api()
    records = []
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids or hwnd in handled or not user.IsWindowVisible(hwnd):
            return True
        if _text(user, hwnd, 'GetClassNameW') != '#32770':
            return True
        handled.add(hwnd)
        message = user.GetDlgItem(hwnd, STATIC_TEXT_ID)
        record = {'pid': pid.value, 'title': _text(user, hwnd), 'text': _text(user, message) if message else '',
                  'answered': None, 'time': time.time()}
        button = _no_button(user, enum, hwnd)
        if button:
            control = user.GetDlgCtrlID(button)
            user.PostMessageW(hwnd, WM_COMMAND, (BN_CLICKED << 16) | (control & 0xFFFF), button)
            record['answered'] = 'No'
        records.append(record)
        return True
    user.EnumWindows(enum(visit), 0)
    return records


class NoAnswerer(threading.Thread):
    """Background watcher for one launched process tree. `pids()` returns its live PIDs."""
    def __init__(self, pids, interval=.25, report=print):
        super().__init__(name='dialog-guard', daemon=True)
        self.pids, self.interval, self.report = pids, interval, report
        self.dialogs, self._stop = [], threading.Event()

    def run(self):
        if os.name != 'nt':
            return
        user, enum = _api()
        handled = set()
        while not self._stop.wait(self.interval):
            try:
                pids = set(self.pids())
            except RuntimeError:  # the owner's PID map changed size mid-copy; retry next tick
                continue
            for record in scan(pids, handled, user, enum):
                self.dialogs.append(record)
                if self.report:
                    self.report(f"Game dialog {'answered No' if record['answered'] else 'left open'}: "
                                f"{record['title']!r} {record['text']!r}", flush=True)

    def stop(self):
        self._stop.set()
