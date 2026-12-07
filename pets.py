"""Cat and panda desktop pets. They sit in a corner while you work and roam when you're away.
Online: Google News headlines, and OpenRouter for their dialogue. Window titles stay local."""
import ctypes
import json
import logging
import os
import random
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QDir, QLockFile, QSettings, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QInputDialog, QMenu

import net
import world
from cat import SIZES, Cat, idle_seconds, window_title
from panda import Bubble, Panda

ROOT = Path(__file__).parent
RUN_KEY = r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run"
NAME = os.environ.get("USERNAME", "friend").split()[0].title()
IDLE, NAP = 180, 900  # seconds without keyboard or mouse
CHECK_IN, NEWS_EVERY = 15 * 60, 40 * 60

KINDS = (  # first match wins
    ("movie", ("netflix", "prime video", "hotstar", "youtube", "vlc", "media player",
               "movies & tv", "jiocinema", "sonyliv", "zee5", ".mkv", ".mp4")),
    ("music", ("spotify", "gaana", "jiosaavn", "wynk")),
    ("chat", ("whatsapp", "telegram", "discord", "instagram", "gmail", "teams", "zoom")),
    ("code", ("visual studio", "pycharm", "claude", "terminal", "powershell", "jupyter",
              "arduino", "packet tracer", "antigravity", "cursor", "github")),
    ("docs", ("word", "excel", "powerpoint", ".pdf", "docs", "sheets", "notion")),
    ("game", ("steam", "minecraft", "valorant", "roblox", "chess")),
    ("web", ("chrome", "edge", "firefox", "brave")),
)
DOING = {"code": "writing code", "music": "listening to music", "chat": "chatting or mailing",
         "docs": "working on documents", "game": "gaming", "web": "browsing the web",
         "other": "using the laptop"}
REACT = {
    "code": ["Coding time. We'll be quiet, {n}.", "Squash those bugs, {n}!"],
    "music": ["Nice music, {n}!"],
    "chat": ["Say hi from us, {n}!"],
    "docs": ["Serious work now. You can do it, {n}."],
    "game": ["Good luck in the game, {n}!"],
}
IDLE_CHATS = [
    ["{n} stepped away.", "Let's explore the screen!"],
    ["It's quiet now.", "Race you to that icon!"],
    ["I hope {n} is having a snack.", "Bring us some too!"],
]
MOVIE = ["Ooh!", "Pass the popcorn.", "Shh... good part.", "What a twist!"]


def category(title):
    return next((kind for kind, words in KINDS if any(w in title for w in words)), "other")


class _Power(ctypes.Structure):
    _fields_ = [("ac", wintypes.BYTE), ("flag", wintypes.BYTE), ("percent", ctypes.c_ubyte),
                ("saver", wintypes.BYTE), ("life", wintypes.DWORD), ("full", wintypes.DWORD)]


def power():
    status = _Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    return status.ac == 1, status.percent


class Friends:
    def __init__(self):
        self.cat, self.panda = Cat(self.menu), Panda(self.menu)
        self.pets = (self.cat, self.panda)
        self.settings = QSettings("jarvis", "cat")
        right = self.cat.area().right() - self.cat.width()
        self.home = self.settings.value("home", right, type=int)
        for pet in self.pets:
            pet.fx = float(self.spot(pet))
        self.bubble = Bubble()
        self.state, self.kind, self.turn = "active", "other", 0
        self.busy_until = self.next_sound = self.next_play = self.next_react = 0
        self.next_movie = self.force_until = self.hide_at = self.low_warned = 0
        now = time.time()
        self.next_news, self.next_check = now + 60, now + CHECK_IN
        self.work_since, self.charging = now, power()[0]
        self.inbox, self.history, self.news, self.box = [], [], [], None
        self.cat.on_session = self.session_changed
        for pet in self.pets:
            pet.on_double, pet.on_drop = self.open_chat, self.dropped
            pet.show()
        for delay, action in ((50, self.follow), (1000, self.think)):
            timer = QTimer(self.bubble)
            timer.timeout.connect(action)
            timer.start(delay)
        QTimer.singleShot(1500, self.greet)

    def spot(self, pet):
        """The pet's resting place in the corner."""
        return self.home if pet is self.cat else self.home - pet.width() * 1.05

    def dropped(self, pet):
        if self.state == "active":  # dragging a pet moves the corner
            area = pet.area()
            x = pet.fx if pet is self.cat else pet.fx + pet.width() * 1.05
            low, high = area.left() + pet.width() * 1.6, area.right() - pet.width() / 2
            self.home = int(min(max(x, low), high))
            self.settings.setValue("home", self.home)

    # ---- talking ----
    def say(self, pet, text, seconds=5):
        self.bubble.say(pet, text.replace("{n}", NAME))
        self.hide_at = time.time() + seconds

    def converse(self, lines):
        """lines: plain strings (pets take turns) or ('cat'|'panda', text) pairs."""
        self.turn += 1
        turn, at = self.turn, 0.0
        for i, line in enumerate(lines):
            who, text = line if isinstance(line, tuple) else (("cat", "panda")[i % 2], line)
            pet = self.cat if who == "cat" else self.panda
            seconds = max(4.0, len(text) / 13)  # long enough to read
            QTimer.singleShot(int(at * 1000), lambda pet=pet, text=text, seconds=seconds:
                              turn == self.turn and not self.cat.quiet
                              and self.say(pet, text, seconds))
            at += seconds + 0.4
        self.busy_until = time.time() + at

    def sound(self):
        if self.cat.sound and not self.cat.quiet and idle_seconds() >= IDLE:
            world.sound(random.choice(list(world.SOUNDS)))

    def follow(self):
        if self.bubble.isVisible():
            if time.time() > self.hide_at or self.cat.quiet:
                self.bubble.hide()
            else:
                self.bubble.follow()

    # ---- internet (runs in the background, results are picked up by think) ----
    def background(self, job):
        def run():
            try:
                self.inbox.append(job())
            except Exception:
                logging.exception("background job failed")
        threading.Thread(target=run, daemon=True).start()

    def tell_news(self):
        self.next_news = time.time() + NEWS_EVERY

        def job():
            try:
                self.news = net.headlines()
            except Exception as error:
                logging.warning("news failed: %s", error)
                return [("panda", "I couldn't reach the news just now.")]
            listed = "\n".join(self.news)
            ask = (f"Summarise these headlines for {NAME} as a short chat between you. "
                   f"Use only what they say:\n{listed}")
            plain = [("cat", "News time, {n}!")] + [
                (("panda", "cat")[i % 2], title[:120]) for i, title in enumerate(self.news[:3])]
            return net.talk(NAME, [{"role": "user", "content": ask}]) or plain
        self.background(job)

    def check_in(self):
        self.next_check = time.time() + CHECK_IN
        minutes = int((time.time() - self.work_since) / 60)
        context = (f"It is {datetime.now():%A %H:%M}. {NAME} is "
                   f"{DOING.get(self.kind, DOING['other'])} and has been active for {minutes} "
                   f"minutes. Battery {power()[1]}%. Facts about {NAME}: {self.facts()}. "
                   "Say something short, kind and useful about this.")
        self.background(lambda: net.talk(NAME, [{"role": "user", "content": context}]))

    def open_chat(self):
        if self.box:
            self.box.close()
        self.box = QInputDialog()
        self.box.setWindowTitle("Cat & Panda")
        self.box.setLabelText("Say something to us:")
        self.box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.box.textValueSelected.connect(self.ask)
        self.box.open()
        self.box.activateWindow()

    def ask(self, text):
        text = text.strip()[:500]
        if not text:
            return
        self.say(self.panda, "Hmm, let me think...", 40)
        extra = f"\n(Latest headlines: {' | '.join(self.news)})" if self.news else ""
        messages = [*self.history[-6:], {"role": "user", "content": text + extra}]

        def job():
            lines = net.talk(NAME, messages)
            if not lines:
                why = ("The free AI is busy. Ask me again soon." if net.key()
                       else "I need a key in the .env file.")
                return [("panda", why)]
            self.history += [{"role": "user", "content": text}, {"role": "assistant", "content":
                             "\n".join(f"{w.upper()}: {t}" for w, t in lines)}]
            return lines
        self.background(job)

    @staticmethod
    def facts():
        try:
            data = json.loads((ROOT / "memory.json").read_text(encoding="utf-8"))
            return "; ".join(data["facts"][-8:]) or "none yet"
        except (OSError, ValueError, KeyError):
            return "none yet"

    # ---- moments ----
    def celebrate(self, lines):
        for pet in self.pets:
            pet.goal, pet.cheer, pet.mode, pet.left = None, 150, "play", 150
        self.converse(lines)

    def greet(self):
        hour = datetime.now().hour
        part = "morning" if 4 <= hour < 12 else "afternoon" if hour < 17 else "evening"
        self.celebrate([f"Good {part}, {{n}}!", "Yay, you're here! We missed you."])

    def session_changed(self, locked):
        for pet in self.pets:
            pet.quiet = locked
        if not locked:
            self.work_since = time.time()
            QTimer.singleShot(1000, self.greet)

    def enter(self, state):
        old, self.state = self.state, state
        for pet in self.pets:
            pet.goal, pet.cheer = None, 0
            pet.mood = {"movie": "movie", "nap": "sleepy"}.get(state, "idle")
        now = time.time()
        if state == "movie":
            self.next_movie = now + 120
            self.converse(["Movie time!", "I brought popcorn."])
        elif state == "idle":
            self.next_play, self.next_sound = now, now + 5
        elif state == "active" and old in ("idle", "nap"):
            self.work_since = now
            self.converse(["Welcome back, {n}!"])

    # ---- once a second ----
    def think(self):
        covered = window_title() == "jarvis"  # step aside while the Jarvis screen is open
        for pet in self.pets:
            if pet.isVisible() == covered:
                pet.setVisible(not covered)
        if covered:
            self.bubble.hide()
            return
        if self.cat.quiet:
            return
        now, idle, kind = time.time(), idle_seconds(), category(window_title())
        if kind == "movie":
            state = "movie"
        elif now < self.force_until:
            state = "idle"
        else:
            state = "nap" if idle > NAP else "idle" if idle > IDLE else "active"
        if state != self.state:
            self.enter(state)
        if self.inbox:
            lines = self.inbox.pop(0)
            if lines:
                self.converse(lines)

        if state in ("active", "movie"):  # stay in the corner, out of the way
            for pet in self.pets:
                pet.goal = None if pet.cheer else self.spot(pet)
        if state == "idle":
            if now >= self.next_play and now > self.busy_until:
                self.next_play = now + 45
                self.converse(random.choice(IDLE_CHATS))
            if now >= self.next_sound:
                self.next_sound = now + random.uniform(35, 70)
                self.sound()
        elif state == "movie" and now >= self.next_movie:
            self.next_movie = now + random.uniform(180, 300)
            self.say(random.choice(self.pets), random.choice(MOVIE))
        elif state == "active":
            for pet in self.pets:
                pet.mood = {"code": "focused", "music": "enjoying"}.get(kind, "idle")
            free = now > self.busy_until
            if free and kind != self.kind and kind in REACT and now >= self.next_react:
                self.next_react = now + 300
                self.say(random.choice(self.pets), random.choice(REACT[kind]))
            self.kind = kind
            if free and now >= self.next_news:
                self.tell_news()
            elif free and now >= self.next_check:
                self.check_in()

        charging, percent = power()
        if charging != self.charging:
            self.charging = charging
            self.say(self.cat, "Yum, electricity!" if charging else "Charger unplugged.")
        elif not charging and percent <= 20 and now > self.low_warned:
            self.low_warned = now + 600
            self.say(self.panda, f"{{n}}, battery is at {percent}%. Please plug in!")

    # ---- menu ----
    def menu(self, parent):
        menu = QMenu(parent)
        menu.addAction("Talk to us... (or double-click)", self.open_chat)
        menu.addAction("Tell me the news", self.tell_news)
        menu.addAction("Play together now (1 minute)", self.play_now)
        run = QSettings(RUN_KEY, QSettings.Format.NativeFormat)
        for label, checked, slot in (("Sounds when I'm away", self.cat.sound, self.set_sound),
                                     ("Start when I sign in", run.contains("JarvisCat"),
                                      self.autostart)):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(checked)
            action.toggled.connect(slot)
        sizes = menu.addMenu("Size")
        for label, size in SIZES.items():
            sizes.addAction(label, lambda _=False, size=size:
                            [pet.set_size(size) for pet in self.pets])
        menu.addAction("Quit", QApplication.quit)
        return menu

    def play_now(self):
        self.force_until = time.time() + 60

    def set_sound(self, on):
        for pet in self.pets:
            pet.set_sound(on)

    def autostart(self, on):
        run = QSettings(RUN_KEY, QSettings.Format.NativeFormat)
        if on:
            run.setValue("JarvisCat", f'"{sys.executable}" "{ROOT / "pets.py"}"')
        else:
            run.remove("JarvisCat")


if __name__ == "__main__":
    logging.basicConfig(filename=ROOT / "pets.log", level=logging.WARNING)
    sys.excepthook = lambda *error: logging.error("crash", exc_info=error)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    only_one = QLockFile(QDir.temp().filePath("jarvis-cat.lock"))
    if not only_one.tryLock(100):
        sys.exit(0)  # already running
    friends = Friends()
    sys.exit(app.exec())
