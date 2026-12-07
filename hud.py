"""The Jarvis screen: boot animation, dashboard, command box, voice and health warnings."""
import ctypes
import logging
import math
import os
import re
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import (QAbstractNativeEventFilter, QObject, QPointF, QRect, QRectF, QSettings,
                          Qt, QTimer, pyqtSignal)
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PyQt6.QtTextToSpeech import QTextToSpeech
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPlainTextEdit, QWidget

import brain
import health
import music
import net

NAME = os.environ.get("USERNAME", "friend").split()[0].title()
CYAN, DIM, TEXT = QColor("#3fe0ff"), QColor("#1b6f86"), QColor("#d6f6ff")
BACK, PANEL, WARN = QColor("#040b14"), QColor(12, 38, 56, 150), QColor("#ffb547")
BOOT = 3.0  # seconds
STEPS = ("Powering core", "Reading battery and memory", "Fetching headlines",
         "Waking voice", "All systems online")
HOTKEY_MESSAGE, HOTKEY_ID = 0x0312, 0x4A41


def font(size, bold=False):
    made = QFont("Segoe UI")
    made.setPixelSize(max(9, int(size)))
    made.setBold(bold)
    return made


class Hud(QWidget):
    def __init__(self, jarvis, boot):
        super().__init__()
        self.jarvis = jarvis
        self.started = time.time() - (0 if boot else BOOT)
        self.setWindowTitle("Jarvis")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)  # above everything, even at sign-in
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.reply = QPlainTextEdit(self)
        self.reply.setReadOnly(True)
        self.reply.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reply.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.input = QLineEdit(self)
        self.input.setPlaceholderText("Type a command or ask me anything, then press Enter")
        self.input.setMaxLength(500)
        self.input.returnPressed.connect(self.send)
        self.setStyleSheet(
            "QPlainTextEdit{background:transparent;border:none;color:#d6f6ff;font-size:15px}"
            "QScrollBar:vertical{background:transparent;width:6px}"
            "QScrollBar::handle:vertical{background:#1b6f86;border-radius:3px}"
            "QScrollBar::add-line,QScrollBar::sub-line{height:0}"
            "QLineEdit{background:#0a2233;border:1px solid #3fe0ff;border-radius:20px;"
            "padding:0 18px;color:#d6f6ff;font-size:15px}")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(40)
        self.ticks = 0
        self.booting = boot
        for box in (self.reply, self.input):
            box.setVisible(not boot)

    def send(self):
        text = self.input.text().strip()
        self.input.clear()
        if text:
            self.jarvis.run(text)

    def show_reply(self, text):
        self.reply.setPlainText(text)

    def core(self):
        radius = min(self.width() * 0.13, self.height() * 0.2)
        return QPointF(self.width() / 2, self.height() * 0.36), radius

    def animate(self):
        self.ticks += 1
        if self.booting and time.time() - self.started >= BOOT:
            self.booting = False
            for box in (self.reply, self.input):
                box.show()
            self.input.setFocus()
            self.update()
        elif self.booting or self.ticks % 25 == 0:
            self.update()  # whole screen: while booting, then once a second
        else:  # otherwise only the spinning core
            centre, radius = self.core()
            side = int(radius * 2.6)
            self.update(QRect(int(centre.x() - side / 2), int(centre.y() - side / 2), side, side))

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        self.reply.setGeometry(int(w * 0.31), int(h * 0.65), int(w * 0.38), int(h * 0.21))
        self.input.setGeometry(int(w * 0.2), int(h * 0.87), int(w * 0.6), 42)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, event):
        self.timer.stop()
        self.jarvis.closed()

    # ---- drawing ----
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), BACK)
        p.setPen(QPen(QColor(63, 224, 255, 16), 1))
        for x in range(0, w, 48):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 48):
            p.drawLine(0, y, w, y)
        age = time.time() - self.started
        self.draw_core(p, min(1.0, age / 1.4))
        centre, radius = self.core()
        p.setPen(CYAN)
        p.setFont(font(h * 0.036, True))
        p.drawText(QRectF(0, h * 0.03, w, h * 0.07), Qt.AlignmentFlag.AlignCenter, "J . A . R . V . I . S")
        p.setFont(font(h * 0.021))
        below = QRectF(0, centre.y() + radius * 1.12, w, h * 0.04)
        if self.booting:
            done = int(age / BOOT * len(STEPS))
            p.drawText(below, Qt.AlignmentFlag.AlignCenter,
                       STEPS[min(done, len(STEPS) - 1)] + "...")
            p.fillRect(QRectF(w * 0.35, below.bottom() + 12, w * 0.3 * age / BOOT, 4), CYAN)
        else:
            status = ("Listening... speak now" if self.jarvis.listening()
                      else f"At your service, {NAME}.  Say \"Hey Jarvis\" or type below")
            p.drawText(below, Qt.AlignmentFlag.AlignCenter, status)
            self.draw_system(p, QRectF(w * 0.025, h * 0.13, w * 0.27, h * 0.7))
            self.draw_feed(p, QRectF(w * 0.705, h * 0.13, w * 0.27, h * 0.7))
        p.setPen(DIM)
        p.setFont(font(13))
        p.drawText(QRectF(0, h - 30, w, 22), Qt.AlignmentFlag.AlignCenter,
                   "Esc to close  |  Ctrl+Alt+J to open again  |  type help")

    def draw_core(self, p, grow):
        centre, full = self.core()
        radius, spin = full * (0.3 + 0.7 * grow), time.time() * 40 % 3600
        glow = QRadialGradient(centre, radius * 1.2)
        glow.setColorAt(0, QColor(63, 224, 255, 110))
        glow.setColorAt(1, QColor(63, 224, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(centre, radius * 1.2, radius * 1.2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for scale, width, parts, speed, color in ((1.0, 3, 3, 1.0, CYAN), (0.84, 8, 6, -0.7, DIM),
                                                  (0.66, 2, 12, 1.6, CYAN), (0.46, 5, 2, -2.2, CYAN)):
            r = radius * scale
            box = QRectF(centre.x() - r, centre.y() - r, 2 * r, 2 * r)
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for i in range(parts):
                start = (spin * speed + i * 360 / parts) % 360
                p.drawArc(box, int(start * 16), int(360 / parts * 0.7 * 16))
        pulse = radius * (0.17 + 0.025 * math.sin(time.time() * 3))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#c9f8ff"))
        p.drawEllipse(centre, pulse, pulse)

    def panel(self, p, box, title):
        p.setPen(QPen(DIM, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(box, 10, 10)
        p.setPen(CYAN)
        p.setFont(font(13, True))
        inner = box.adjusted(16, 12, -16, -12)
        p.drawText(inner, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, title)
        return inner

    def write(self, p, inner, y, text, size=14, color=TEXT, bold=False):
        """Wrapped text from height y; returns where the next line starts."""
        p.setFont(font(size, bold))
        p.setPen(color)
        room = QRectF(inner.left(), y, inner.width(), max(0.0, inner.bottom() - y))
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                    | Qt.TextFlag.TextWordWrap)
        used = p.boundingRect(room, flags, text)
        if used.bottom() > inner.bottom() + 1:
            return inner.bottom()
        p.drawText(room, flags, text)
        return used.bottom() + 6

    def draw_system(self, p, box):
        inner, now, r = self.panel(p, box, "SYSTEM"), datetime.now(), self.jarvis.reading
        y = self.write(p, inner, inner.top() + 26, f"{now:%I:%M %p}".lstrip("0"), box.width() * 0.13,
                       bold=True)
        y = self.write(p, inner, y, f"{now:%A, %d %B}")
        battery = r["battery"]
        bars = [("Memory used", r["ram"], r["ram"] >= 90),
                ("Disk C used", r["disk"], r["disk_free"] < 15)]
        if battery is not None:
            label = "Battery (charging)" if r["charging"] else "Battery"
            bars.insert(0, (label, battery, battery <= 20 and not r["charging"]))
        for label, percent, bad in bars:
            y = self.write(p, inner, y + 10, f"{label}: {percent}%")
            p.fillRect(QRectF(inner.left(), y, inner.width(), 6), QColor("#123546"))
            p.fillRect(QRectF(inner.left(), y, inner.width() * percent / 100, 6),
                       WARN if bad else CYAN)
            y += 8
        if self.jarvis.wear:
            wear, cycles = self.jarvis.wear
            self.write(p, inner, y + 12, f"Battery health {wear}%  ({cycles} cycles)")

    def draw_feed(self, p, box):
        inner = self.panel(p, box, "HEADLINES")
        y = inner.top() + 28
        for title in self.jarvis.news[:4] or ["Waiting for news..."]:
            y = self.write(p, inner, y, title, 13)
        y = self.write(p, inner, y + 12, "REMINDERS", 13, CYAN, True)
        for due, text in self.jarvis.reminders.items[:4]:
            y = self.write(p, inner, y, f"{datetime.fromtimestamp(due):%d %b %I:%M %p}  {text}", 13)
        if not self.jarvis.reminders.items:
            self.write(p, inner, y, "None yet", 13, DIM)


class Toast(QLabel):
    """A small note in the top corner that does not steal the keyboard. Click to dismiss."""

    def __init__(self, text):
        super().__init__(text)
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet("background:#07202f;color:#d6f6ff;border:2px solid #3fe0ff;"
                           "padding:16px;font-size:15px")
        self.setWordWrap(True)
        self.setFixedWidth(360)
        self.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 20, area.top() + 20)
        self.show()
        QTimer.singleShot(30000, self.hide)

    def mousePressEvent(self, event):
        self.hide()


class Hotkey(QAbstractNativeEventFilter):
    """Ctrl+Alt+J from anywhere."""

    def __init__(self, action):
        super().__init__()
        self.action = action
        modifiers = 0x0001 | 0x0002 | 0x4000  # Alt, Ctrl, no repeat
        if not ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, modifiers, ord("J")):
            logging.warning("Ctrl+Alt+J is already taken by another app")

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == HOTKEY_MESSAGE and msg.wParam == HOTKEY_ID:
                self.action()
        return False, 0


class Ears(QObject):
    """Runs ears.py ("Hey Jarvis" + Whisper) and passes on what it hears. Nothing leaves the
    laptop."""
    heard = pyqtSignal(str, float, str)  # kind, number, text

    def __init__(self):
        super().__init__()
        self.process = None
        self.sent = {}

    def start(self):
        if self.process and self.process.poll() is None:
            return
        self.sent = {}
        errors = open(Path(__file__).with_name("ears.log"), "a", encoding="utf-8")
        errors.write(f"--- started {datetime.now():%d %b %H:%M:%S}\n")
        errors.flush()
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-W", "ignore", str(Path(__file__).with_name("ears.py"))],
            stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.PIPE,
            cwd=Path(__file__).parent, creationflags=subprocess.CREATE_NO_WINDOW,
            env={**os.environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
                 "OPENBLAS_NUM_THREADS": "2", "OMP_NUM_THREADS": "2"})  # less memory reserved
        errors.close()  # the child keeps its own copy
        threading.Thread(target=self.read, args=(self.process,), daemon=True).start()

    def read(self, process):
        for raw in process.stdout:
            kind, _, rest = raw.decode("utf-8", "replace").strip().partition("|")
            number, _, text = rest.partition("|")
            try:
                self.heard.emit(kind, float(number), text.strip())
            except ValueError:
                pass
        logging.warning("listener stopped, exit code %s (see ears.log)", process.wait())
        if process is self.process:  # it died by itself, not because we stopped it
            self.heard.emit("stopped", 0.0, "")

    def send(self, order, value=None):
        """Tell ears.py something; settings it already has are not sent again."""
        if not self.process or self.process.poll() is not None:
            return
        if value is not None:
            if self.sent.get(order) == value:
                return
            self.sent[order] = value
        try:
            line = order if value is None else f"{order} {int(value)}"
            self.process.stdin.write((line + "\n").encode())
            self.process.stdin.flush()
        except OSError:
            pass

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
        self.process = None


class Jarvis(QObject):
    done = pyqtSignal(object, object)  # brings a background result back to the screen thread

    def __init__(self, hotkey=True, ears=True):
        super().__init__()
        self.done.connect(self.deliver)
        self.awaiting = self.recording = self.woke = False
        self.restarts = []
        self.ears = Ears()
        self.ears.heard.connect(self.on_heard)
        self.hud = self.toast = self.pending = None
        self.reminders, self.watch = brain.Reminders(), health.Watch()
        self.reading, self.wear = health.reading(), None
        self.news, self.apps, self.history = [], {}, []
        self.settings = QSettings("jarvis", "hud")
        self.muted = self.settings.value("muted", False, type=bool)
        self.voice = QTextToSpeech(self)
        self.voice.stateChanged.connect(self.voice_changed)
        self.ears_on = ears and self.settings.value("listening", True, type=bool)
        if self.ears_on:
            self.ears.start()
        QApplication.instance().aboutToQuit.connect(self.ears.stop)
        self.hotkey = Hotkey(self.show) if hotkey else None
        if self.hotkey:
            QApplication.instance().installNativeEventFilter(self.hotkey)
        self.background(brain.start_apps, self.got_apps)
        self.background(health.battery_wear, lambda wear: setattr(self, "wear", wear))
        for interval, action in ((1000, self.every_second), (30000, self.check_health)):
            timer = QTimer(self)
            timer.timeout.connect(action)
            timer.start(interval)

    # ---- plumbing ----
    def background(self, job, then, failed=None):
        def run():
            try:
                self.done.emit(then, job())
            except Exception as error:
                logging.warning("jarvis job failed: %s", error)
                if failed:
                    self.done.emit(self.reply, failed)
        threading.Thread(target=run, daemon=True).start()

    def deliver(self, then, result):
        then(result)

    def got_apps(self, apps):
        self.apps = apps

    def speak(self, text, after=False):
        if not self.muted:
            (self.voice.enqueue if after else self.voice.say)(text)

    def reply(self, text, aloud=None):
        if self.hud:
            self.hud.show_reply(text)
        else:
            self.toast = Toast(text)
        if self.pending:  # a yes/no question: listen for the answer
            self.listen_next()
        if aloud != "":  # "" means show it without speaking over the music
            self.speak(aloud or text)

    # ---- voice ----
    def speaking(self):
        return self.voice.state() == QTextToSpeech.State.Speaking

    def screen_up(self):
        return (self.hud is not None and not self.hud.booting and self.hud.isActiveWindow()
                and not self.hud.isMinimized())

    def listening(self):
        """For the screen: is Jarvis taking what is said as a command right now?"""
        return self.ears_on and not self.speaking() and (self.recording or self.screen_up())

    def listen_next(self):
        """Take the next thing said as a command, once Jarvis has finished talking."""
        self.awaiting = True
        if self.muted or not self.speaking():
            self.voice_changed(None)

    def voice_changed(self, state):
        if self.speaking():
            self.ears.send("hold", True)  # don't hear our own voice
        else:
            QTimer.singleShot(500, self.after_speaking)
        if self.hud:
            self.hud.update()

    def after_speaking(self):
        if self.speaking():
            return
        self.ears.send("hold", False)
        if self.awaiting:
            self.awaiting = False
            self.ears.send("listen")

    def on_heard(self, kind, number, text):
        if kind not in ("overheard", "levels"):
            logging.warning("heard %s %.2f %s", kind, number, text)  # stays on this laptop
        if kind == "stopped":
            self.recording = self.woke = False
            self.restarts = [t for t in self.restarts if t > time.time() - 3600] + [time.time()]
            if self.ears_on and len(self.restarts) <= 5:
                QTimer.singleShot(5000, self.ears.start)
            elif self.ears_on:
                self.reply("My microphone listener keeps crashing, maybe from low memory. "
                           "Type start listening to try again.", "")
                self.ears_on = False
        elif kind == "wake":
            self.voice.stop()
            self.woke = True
            self.show()
            self.hud.show_reply("Yes? Listening...")
        elif kind == "listening":
            self.recording = True
        elif kind in ("said", "nothing"):
            self.recording, woke, self.woke = False, self.woke, False
            if kind == "said" and number >= 0.3:
                self.heard_command(text)
            elif woke and self.hud:
                self.hud.show_reply("I didn't catch that. Say \"Hey Jarvis\" and try again.")
        if self.hud:
            self.hud.update()

    def heard_command(self, text):
        text = re.sub(r"^(?:\W*(?:hey|hi|hello|ok|okay)?\W*jarvis\b\W*)+", "", text, flags=re.I)
        text = text.strip().rstrip(".!")
        if not text:  # only "Hey Jarvis" (maybe several times): wait for the command
            if self.hud:
                self.hud.show_reply("Yes? Listening...")
            self.ears.send("listen")
            return
        if self.hud:
            self.hud.input.setPlaceholderText(f"You said: {text}")
            self.hud.show_reply(f"You said: {text}")
        self.run(text)

    # ---- the screen ----
    def show(self, boot=False):
        if not self.hud:
            self.hud = Hud(self, boot)
            if boot:
                self.greet()
            else:
                self.hud.show_reply("Yes? I'm listening. Just speak.")
            self.background(net.headlines, self.got_news if boot else
                            lambda news: setattr(self, "news", news))
        self.reading = health.reading()
        self.hud.showFullScreen()
        self.hud.raise_()
        self.hud.activateWindow()
        # Windows only lets the app you last typed into come to the front; a tap of Alt counts.
        user32 = ctypes.windll.user32
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(wintypes.HWND(int(self.hud.winId())))
        user32.keybd_event(0x12, 0, 2, 0)
        if not self.hud.booting:
            self.hud.input.setFocus()

    def closed(self):
        self.hud = self.pending = None
        self.voice.stop()

    def greet(self):
        hour = datetime.now().hour
        part = "morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening"
        r = self.reading
        battery = f" Battery {r['battery']} percent." if r["battery"] is not None else ""
        due = len(self.reminders.items)
        waiting = f" You have {due} reminder{'s' if due > 1 else ''}." if due else ""
        text = (f"Good {part}, {NAME}. It is {datetime.now():%I:%M %p}.{battery}{waiting}"
                .replace("is 0", "is "))
        self.hud.show_reply(text)
        self.speak(text)

    def got_news(self, news):
        self.news = news
        if self.hud and news:
            titles = [title.rsplit(" - ", 1)[0] for title in news[:3]]
            self.speak("Top headlines. " + ". ".join(titles), after=True)

    # ---- time and health ----
    def every_second(self):
        if self.ears_on:  # screen open and in front: no wake word needed
            self.ears.send("active", self.screen_up() and not self.speaking())
        for text in self.reminders.pop_due(time.time()):
            QApplication.beep()
            self.reply(f"Reminder: {text}")

    def check_health(self):
        self.reading = health.reading()
        for kind, text in self.watch.check(self.reading, time.time()):
            if kind == "ram":
                self.background(health.running, lambda apps, text=text: self.warn_memory(text, apps))
            else:
                self.reply(text)

    def warn_memory(self, text, apps):
        top = health.hungriest(apps, 1)
        if top:
            text += (f" {top[0][0]} is using the most. Open me with Control Alt J and type "
                     f"close {top[0][0]}.")
        self.reply(text)

    # ---- commands ----
    def run(self, text):
        self.voice.stop()
        pending, self.pending = self.pending, None
        if pending and text.lower().strip(" .!") in ("yes", "y", "ok", "okay", "do it", "sure"):
            return pending()
        if pending and text.lower().strip(" .!") in ("no", "n", "cancel"):
            return self.reply("Okay, leaving it.")
        command, value = brain.understand(text)
        getattr(self, "do_" + command)(value)

    def away(self):
        """Step aside so what was just opened can be seen."""
        if self.hud:
            self.hud.showMinimized()

    def do_help(self, _):
        self.reply(brain.HELP, "Here is what I can do.")

    def do_close(self, _):
        if self.hud:
            self.hud.close()

    def do_say(self, text):
        self.reply(text)

    def do_time(self, _):
        self.reply(f"It is {datetime.now():%I:%M %p, %A %d %B}.")

    def do_news(self, _):
        def show(news):
            self.news = news
            titles = [title.rsplit(" - ", 1)[0] for title in news[:4]]
            self.reply("\n".join(titles), "Here are the headlines. " + ". ".join(titles))
        self.reply("Getting the news...")
        self.background(net.headlines, show, "I couldn't reach the news. Check your internet.")

    def do_health(self, _):
        def look():
            return health.reading(), self.wear or health.battery_wear(), health.running()

        def show(found):
            self.reading, self.wear = found[0], found[1]
            self.reply(health.report(*found))
        self.reply("Checking your laptop...")
        self.background(look, show, "I couldn't read the laptop's health just now.")

    def do_cleanup(self, _):
        self.reply("Opening Windows storage settings. You choose what gets deleted.")
        os.startfile("ms-settings:storagesense")
        self.away()

    def do_startup(self, _):
        self.reply("Opening startup apps. Turning off ones you don't need makes sign-in faster.")
        os.startfile("ms-settings:startupapps")
        self.away()

    def do_reminders(self, _):
        lines = [f"{datetime.fromtimestamp(due):%d %b %I:%M %p}  {text}"
                 for due, text in self.reminders.items]
        self.reply("\n".join(lines) or "You have no reminders.")

    def do_cancel(self, _):
        count = len(self.reminders.items)
        if not count:
            return self.reply("There are no reminders to cancel.")
        self.pending = lambda: (self.reminders.clear(), self.reply("All reminders cancelled."))
        self.reply(f"Cancel all {count} reminders? Say yes or no.")

    def do_remind(self, value):
        due, text = value
        self.reminders.add(due, text)
        self.reply(f"Okay, at {datetime.fromtimestamp(due):%I:%M %p on %d %B}: {text}.")

    def do_mute(self, _):
        self.muted = True
        self.settings.setValue("muted", True)
        self.voice.stop()
        self.reply("Muted. Type unmute when you want my voice back.")

    def do_unmute(self, _):
        self.muted = False
        self.settings.setValue("muted", False)
        self.reply("Voice is back on.")

    def do_deaf(self, _):
        self.ears_on = False
        self.settings.setValue("listening", False)
        self.ears.stop()
        self.reply("Microphone off. Type start listening to turn it back on.")

    def do_hear(self, _):
        self.ears_on = True
        self.settings.setValue("listening", True)
        self.ears.start()
        self.reply("I'm listening. Say Hey Jarvis whenever you need me.")

    # ---- music ----
    def do_music(self, _):
        self.reply("Starting Spotify...", "")
        self.background(music.play_music, lambda text: (self.reply(text), self.away()),
                        "I couldn't start Spotify.")

    def do_spotify(self, query):
        self.reply(f"Looking for {query} on Spotify...", "")
        self.background(lambda: music.search(query), lambda text: (self.reply(text), self.away()),
                        "I couldn't open Spotify.")

    def do_pause(self, _):
        if music.playing(music.spotify_title()):
            music.press("playpause")
            self.reply("Paused.", "")
        else:
            self.reply("Nothing is playing.")

    def do_next(self, _):
        music.press("next")
        QTimer.singleShot(1500, lambda: self.reply(music.now_playing(), ""))

    def do_previous(self, _):
        music.press("previous", 2)  # once only restarts the current song
        QTimer.singleShot(1500, lambda: self.reply(music.now_playing(), ""))

    def do_louder(self, _):
        music.press("volup", 5)
        self.reply("Louder.", "")

    def do_softer(self, _):
        music.press("voldown", 5)
        self.reply("Softer.", "")

    def do_playing(self, _):
        self.reply(music.now_playing())

    def do_url(self, address):
        self.reply("Opening it now.")
        brain.launch(("url", address))
        self.away()

    def do_open(self, name):
        target = brain.find_target(name, self.apps)
        if not target:
            return self.reply(f"I couldn't find {name}. Try: search {name}")
        self.reply(f"Opening {name}.")
        brain.launch(target)
        self.away()

    def do_quit(self, wanted):
        def found(apps):
            name = health.find_app(wanted, apps)
            if not name:
                return self.reply(f"I don't see an app called {wanted} that I can close.")
            self.pending = lambda: self.close_app(name)
            self.reply(f"Close {name}? It is using {apps[name][0] / 1024:.1f} GB. "
                       "Save your work first, then say yes or no.")
        self.background(health.running, found, "I couldn't list the running apps.")

    def close_app(self, name):
        def job():
            health.close_app(name)
            time.sleep(4)
            return name in health.running()

        def show(still_there):
            self.reply(f"{name} is still running. It may be asking you to save, or it stays in "
                       "the tray." if still_there else f"{name} is closed.")
        self.reply(f"Asking {name} to close...")
        self.background(job, show, f"I couldn't close {name}.")

    def do_build(self, request):
        try:
            folder = brain.build_with_claude(request)
        except OSError as error:
            logging.warning("build failed: %s", error)
            return self.reply("I couldn't start Claude Code.")
        if not folder:
            return self.reply("Claude Code is not installed, so I can't build yet.")
        self.reply(f"Handing this to Claude Code in a new window. Files go in {folder}. "
                   "It will ask you before it changes anything.",
                   "Handing this to Claude Code. Watch the new window.")
        self.away()

    def do_chat(self, text):
        self.history = [*self.history[-8:], {"role": "user", "content": text}]
        history = list(self.history)

        def show(result):
            reply, who = result
            self.history.append({"role": "assistant", "content": reply})
            if self.hud:
                self.hud.show_reply(f"{reply}\n\n({who})")
            else:
                self.toast = Toast(reply)
            self.speak(reply)
        if self.hud:
            self.hud.show_reply("Thinking...")
        self.background(lambda: brain.answer(history, NAME), show,
                        "Neither Claude nor the local AI answered. Is Ollama running?")
