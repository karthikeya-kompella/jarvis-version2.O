"""Places the pets can stand (windows, desktop icons) and their sounds. Standard library only."""
import ctypes
import logging
import math
import os
import struct
import tempfile
import wave
import winsound
from ctypes import wintypes
from pathlib import Path

user32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
for _find in (user32.FindWindowW, user32.FindWindowExW):
    _find.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                       wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_size_t)]


def windows():
    """Visible app windows, front first: (handle, left, top, right, bottom) in screen pixels."""
    found = []

    def visit(hwnd, _):
        pid, cloaked, rect = wintypes.DWORD(), ctypes.c_int(), wintypes.RECT()
        kind = ctypes.create_unicode_buffer(64)
        h = wintypes.HWND(hwnd)
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        user32.GetClassNameW(h, kind, 64)
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        if (pid.value != os.getpid() and user32.IsWindowVisible(h) and not user32.IsIconic(h)
                and kind.value not in ("Progman", "WorkerW")
                and not cloaked.value and user32.GetWindowTextLengthW(h)
                and not dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(rect), ctypes.sizeof(rect))
                and rect.right - rect.left > 200 and rect.bottom - rect.top > 100):
            found.append((hwnd, rect.left, rect.top, rect.right, rect.bottom))
        return True

    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
    user32.EnumWindows(proc, 0)
    return found


def _ask(window, message):
    result = ctypes.c_size_t()
    user32.SendMessageTimeoutW(window, message, 0, 0, 2, 100, ctypes.byref(result))
    return result.value


def desktop_icons(height):
    """Approximate icon cells (left, top, right), assuming Windows' default column layout."""
    view = user32.FindWindowExW(user32.FindWindowW("Progman", None), None, "SHELLDLL_DefView", None)
    worker = None
    while not view:
        worker = user32.FindWindowExW(None, worker, "WorkerW", None)
        if not worker:
            return []
        view = user32.FindWindowExW(worker, None, "SHELLDLL_DefView", None)
    icons = user32.FindWindowExW(view, None, "SysListView32", None)
    if not icons or not user32.IsWindowVisible(icons):
        return []
    count, spacing = _ask(icons, 0x1004), _ask(icons, 0x1033)  # item count, cell size
    wide, tall = spacing & 0xFFFF, (spacing >> 16) & 0xFFFF
    if not wide or not tall:
        return []
    rows = max(1, int(height // tall))
    return [(i // rows * wide, i % rows * tall, (i // rows + 1) * wide)
            for i in range(min(count, 200))]


# name: (seconds, pitch points in Hz, loudness points, repeats)
SOUNDS = {
    "meow": (0.6, (550, 850, 700, 420), (0, 1, .6, 0), 1),
    "squeak": (0.18, (900, 1500, 1700, 1200), (0, 1, .7, 0), 2),
    "chirp": (0.12, (1200, 1800, 2200, 2000), (0, 1, .5, 0), 3),
    "purr": (1.2, (70, 75, 75, 70), (0, 1, 1, 0), 1),
}


def _make(name, path, rate=16000):
    seconds, pitch, loud, repeats = SOUNDS[name]
    count, phase, samples = int(rate * seconds), 0.0, []
    for i in range(count):
        x = i / count * 3
        j = min(int(x), 2)
        mix = x - j
        phase += 2 * math.pi * (pitch[j] + (pitch[j + 1] - pitch[j]) * mix) / rate
        level = loud[j] + (loud[j + 1] - loud[j]) * mix
        tone = math.sin(phase) + 0.5 * math.sin(2 * phase) + 0.25 * math.sin(3 * phase)
        if name == "purr":
            level *= 0.6 + 0.4 * math.sin(2 * math.pi * 25 * i / rate)
        samples.append(int(1800 * tone * level))  # quiet on purpose
    samples = (samples + [0] * int(rate * 0.06)) * repeats
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def sound(name):
    try:
        path = Path(tempfile.gettempdir()) / f"pet-{name}.wav"
        if not path.exists():
            _make(name, path)
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception:
        logging.exception("sound failed")
