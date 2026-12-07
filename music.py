"""Spotify and media keys. Standard library only; works with the Spotify desktop app."""
import ctypes
import os
import subprocess
import time
import urllib.parse
from ctypes import wintypes

APP = "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"
KEYS = {"playpause": 0xB3, "next": 0xB0, "previous": 0xB1, "volup": 0xAF, "voldown": 0xAE,
        "mute": 0xAD}
IDLE_TITLES = {"spotify", "spotify free", "spotify premium", ""}
user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32


def press(key, times=1):
    for _ in range(times):
        user32.keybd_event(KEYS[key], 0, 0, 0)
        user32.keybd_event(KEYS[key], 0, 2, 0)  # key up
        time.sleep(0.05)


def spotify_title():
    """Title of Spotify's window ('Artist - Song' while playing), or None if it isn't open."""
    found = []

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid)  # query limited information
        if process:
            path, size = ctypes.create_unicode_buffer(260), wintypes.DWORD(260)
            kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
            kernel32.CloseHandle(process)
            if path.value.lower().endswith("spotify.exe"):
                title = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, title, 256)
                if title.value:
                    found.append(title.value)
        return True
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
    user32.EnumWindows(callback, 0)
    return found[0] if found else None


def playing(title):
    return bool(title) and title.lower() not in IDLE_TITLES and " - " in title


def open_spotify(wait=15):
    """Start Spotify if needed; True once its window is there."""
    if spotify_title() is None:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + APP])
    end = time.time() + wait
    while time.time() < end:
        if spotify_title() is not None:
            return True
        time.sleep(0.5)
    return False


def play_music():
    """Open Spotify and resume. Returns what is playing, or a reason it isn't."""
    if not open_spotify():
        return "Spotify didn't open."
    for attempt in range(6):  # a Spotify that is still starting ignores the key, so retry
        title = spotify_title()
        if playing(title):
            return f"Playing {title}."
        press("playpause")
        for _ in range(6):
            time.sleep(0.5)
            if playing(spotify_title()):
                break
    title = spotify_title()
    if playing(title):
        return f"Playing {title}."
    return "Spotify is open, but nothing started. Pick a song and I'll handle the rest."


def search(query):
    if not open_spotify():
        return "Spotify didn't open."
    os.startfile("spotify:search:" + urllib.parse.quote(query))
    return f"Here's {query} on Spotify. Pick one and enjoy."


def now_playing():
    title = spotify_title()
    if title is None:
        return "Spotify isn't open."
    return f"Now playing {title}." if playing(title) else "Spotify is paused."
