"""The cat: walks, crawls, plays and jumps between the taskbar and other apps."""
import ctypes
import math
import random
from ctypes import wintypes

from PyQt6.QtCore import QPointF, QRectF, QSettings, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

import world

FUR, DARK, PINK = QColor("#f39a45"), QColor("#4a2c20"), QColor("#ff9aa8")
STRIPE, WHITE = QColor("#d9722a"), QColor("#fffaf3")
SIZES = {"Tiny (60 px)": 60, "Small (80 px)": 80, "Medium (110 px)": 110, "Large (150 px)": 150}
CANVAS = 150  # the cat is drawn on a 150 x 150 canvas, then scaled
FEET = 146  # canvas height of the paws
TICK = 33  # milliseconds
BADGES = {"meow": "meow!", "listening": "!", "thinking": "...", "confused": "?", "sleepy": "z"}


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    info = _LastInput(ctypes.sizeof(_LastInput))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def window_title():
    """Title of the app in front. Used only to pick a face; never stored or sent."""
    buffer = ctypes.create_unicode_buffer(256)
    user32 = ctypes.windll.user32
    user32.GetWindowTextW(user32.GetForegroundWindow(), buffer, 256)
    return buffer.value.lower()


class Cat(QWidget):
    def __init__(self, menu_builder):
        super().__init__()
        self.menu_builder = menu_builder
        self.agent_state = None  # set by Jarvis; None means the cat does as it likes
        self.mood = "idle"  # set by pets.py
        self.goal = None  # x position to walk to
        self.cheer = 0
        self.on_double = self.on_drop = None
        self.tick = self.blink = self.meowing = 0
        self.mode, self.left, self.direction = "sit", 60, -1
        self.perch = None  # window handle the cat stands on; None means the taskbar
        self.jump_data = self.edges = None
        self.speed_down = 0.0
        self.press = self.drag = None
        self.quiet = False  # True while the laptop is locked
        self.on_session = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.settings = QSettings("jarvis", "cat")
        self.sound = self.settings.value("sound", True, type=bool)
        area = self.area()
        self.fx, self.fy = float(area.right() - 150), float(area.bottom() + 1)
        self.set_size(self.settings.value("big_size", 60, type=int))
        ctypes.windll.wtsapi32.WTSRegisterSessionNotification(
            wintypes.HWND(int(self.winId())), 0)
        timer = QTimer(self)
        timer.timeout.connect(self.animate)
        timer.start(TICK)

    @staticmethod
    def area():
        return QApplication.primaryScreen().availableGeometry()

    def set_size(self, size):
        self.setFixedSize(size, size)
        self.settings.setValue("big_size", size)
        self.place()

    def set_sound(self, on):
        self.sound = on
        self.settings.setValue("sound", on)

    def set_state(self, state):
        self.agent_state = state or None
        self.update()

    def place(self):
        size = self.width()
        top = max(self.area().top(), self.fy - size * FEET / CANVAS)
        self.move(round(self.fx - size / 2), round(top))

    def say_meow(self):
        if not self.quiet:
            self.meowing = 40  # silent: sounds are only for when the user is away

    # ---- behaviour ----
    def perches(self):
        """Window tops and desktop icons with room: {key: (left, top, right, covers)}."""
        ratio, area, result, front = self.devicePixelRatioF(), self.area(), {}, []

        def room(top):
            return area.top() + self.height() < top < area.bottom() - 40

        for hwnd, left, top, right, bottom in world.windows():
            left, top, right, bottom = (v / ratio for v in (left, top, right, bottom))
            if room(top) and left < area.right() and right > area.left():
                covers = [(l, r) for l, t, r, b in front if t <= top <= b]
                result[hwnd] = (max(left, area.left()), top, min(right, area.right()), covers)
            front.append((left, top, right, bottom))
        for i, cell in enumerate(world.desktop_icons(area.height() * ratio)):
            left, top, right = (v / ratio for v in cell)
            covers = [(l, r) for l, t, r, b in front if t <= top <= b]
            middle = (left + right) / 2
            if room(top) and not any(l <= middle <= r for l, r in covers):
                result[f"icon{i}"] = (left, top, right, covers)
        return result

    @staticmethod
    def clear(perch, x):
        left, _, right, covers = perch
        return left < x < right and not any(l <= x <= r for l, r in covers)

    def jump_to(self, x, y, perch):
        self.mode, self.perch = "jump", None
        self.jump_data = (self.fx, self.fy, x, y, perch, 0)
        self.direction = 1 if x > self.fx else -1

    def choose(self):
        mode = random.choices(("walk", "sit", "crawl", "play", "jump"), (28, 14, 10, 13, 35))[0]
        self.left = random.randint(60, 180)
        if random.random() < 0.5:
            self.direction = -self.direction
        if mode != "jump":
            self.mode = mode
            if mode == "play" and random.random() < 0.5:
                self.say_meow()
            return
        area, half = self.area(), self.width() / 2
        targets = []
        for hwnd, perch in self.perches().items():
            x = random.uniform(perch[0] + half, max(perch[0] + half, perch[2] - half))
            if hwnd != self.perch and self.clear(perch, x):
                targets.append((x, perch[1], hwnd))
        if self.perch is not None:
            targets.append((random.uniform(area.left() + half, area.right() - half),
                            area.bottom() + 1, None))
        if targets:
            self.jump_to(*random.choice(targets))
        else:  # no free window top: leap along the taskbar
            self.jump_to(random.uniform(area.left() + half, area.right() - half), area.bottom() + 1, None)

    def step(self):
        if self.drag is not None:
            return
        ground = self.area().bottom() + 1
        if self.mode == "jump":
            x0, y0, x1, y1, perch, n = self.jump_data
            n += 1
            s = n / 28
            self.fx = x0 + (x1 - x0) * s
            self.fy = y0 + (y1 - y0) * s - (70 + abs(y1 - y0) * 0.3) * 4 * s * (1 - s)
            self.jump_data = (x0, y0, x1, y1, perch, n)
            if n == 28:
                self.perch, self.mode, self.left, self.edges = perch, "sit", 40, None
        elif self.mode == "fall":
            self.speed_down += 2
            self.fy = min(ground, self.fy + self.speed_down)
            if self.fy == ground:
                self.mode, self.left, self.perch = "sit", 40, None
        else:
            if self.perch is None and self.fy < ground - 1:
                self.mode, self.speed_down = "fall", 0
                return
            if self.perch is not None and self.tick % 10 == 0:  # window moved or closed?
                perch = self.perches().get(self.perch)
                if not perch or abs(perch[1] - self.fy) > 2 or not self.clear(perch, self.fx):
                    self.perch, self.mode, self.speed_down = None, "fall", 0
                    return
                half = self.width() / 4
                self.edges = (perch[0] + half, perch[2] - half)
            if self.goal is not None:
                if self.perch is not None:
                    self.jump_to(self.fx, ground, None)
                elif abs(self.goal - self.fx) > 4:
                    self.direction = 1 if self.goal > self.fx else -1
                    self.mode, self.fx = "walk", self.fx + self.direction * 3.5
                elif self.mode == "walk":
                    self.mode = "sit"
                return
            if self.cheer:
                self.mode = "play"
                return
            if self.agent_state or self.mood in ("sleepy", "movie"):
                self.mode = "sit"  # stay still to show expressions or nap
                return
            self.left -= 1
            if self.left <= 0:
                self.choose()
            elif self.mode in ("walk", "crawl"):
                area, half = self.area(), self.width() / 2
                low, high = area.left() + half, area.right() - half
                if self.perch is not None:
                    if self.edges is None:
                        return
                    low, high = self.edges
                self.fx += self.direction * (3 if self.mode == "walk" else 1.2)
                if not low <= self.fx <= high:
                    self.direction = 1 if self.fx < low else -1
                    self.fx = min(max(self.fx, low), max(low, high))

    def animate(self):
        self.tick += 1
        self.meowing = max(0, self.meowing - 1)
        if self.blink:
            self.blink -= 1
        elif random.random() < 0.008:
            self.blink = 4
        self.cheer = max(0, self.cheer - 1)
        if self.tick % 60 == 0:
            self.raise_()
        self.step()
        self.place()
        self.update()

    # ---- mouse: click to pet, drag to pick up ----
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press = event.globalPosition()

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        spot = event.globalPosition()
        if self.drag is None and (spot - self.press).manhattanLength() > 6:
            self.drag = QPointF(self.fx, self.fy) - self.press
        if self.drag is not None:
            self.fx, self.fy = (spot + self.drag).x(), (spot + self.drag).y()
            self.place()

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.fy = min(self.fy, self.area().bottom() + 1)
            self.perch, self.mode, self.speed_down = None, "fall", 0
            if self.on_drop:
                self.on_drop(self)
        elif self.press is not None:
            self.say_meow()
        self.press = self.drag = None

    def mouseDoubleClickEvent(self, event):
        if self.on_double and event.button() == Qt.MouseButton.LeftButton:
            self.on_double()

    def paint_hearts(self, p):
        if not (self.cheer or self.meowing):
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ff6f91"))
        for x, offset in ((16, 0), (34, 20)):
            y = 62 - (self.tick + offset) % 40
            heart = QPainterPath(QPointF(x, y + 12))
            heart.cubicTo(x - 18, y, x - 6, y - 12, x, y - 2)
            heart.cubicTo(x + 6, y - 12, x + 18, y, x, y + 12)
            p.drawPath(heart)

    def contextMenuEvent(self, event):
        self.menu_builder(self).exec(event.globalPos())

    def nativeEvent(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x02B1 and msg.wParam in (7, 8):  # session lock / unlock
            self.quiet = msg.wParam == 7
            if self.on_session:
                self.on_session(self.quiet)
        return False, 0

    @property
    def face(self):
        return self.agent_state or ("happy" if self.cheer else self.mood)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / CANVAS, self.height() / CANVAS)
        face, t = self.face, self.tick
        line = QPen(DARK, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)

        p.save()
        mode = "sit" if self.agent_state and self.mode not in ("jump", "fall") else self.mode
        if self.drag is not None:
            mode = "fall"
        if mode in ("walk", "crawl", "jump"):
            if self.direction < 0:  # drawn facing right; mirror to face left
                p.translate(CANVAS, 0)
                p.scale(-1, 1)
            self.paint_side(p, line, mode, t)
            p.translate(108, 104 if mode == "crawl" else 78)
            p.scale(0.6, 0.6)
            p.translate(-75, -72)
        else:
            if mode == "play":
                p.translate(0, -abs(math.sin(t / 4)) * 6)
            self.paint_body(p, line, face, t)
        self.paint_head(p, line, face, t)
        self.paint_eyes(p, line, face, t)
        self.paint_mouth(p, line, "speaking" if self.meowing else face, t)
        p.restore()
        if face == "movie":  # popcorn bucket
            p.setPen(line)
            p.setBrush(QColor("#fff1b8"))
            for x in (14, 24, 34):
                p.drawEllipse(QPointF(x, 118), 8, 8)
            p.setBrush(QColor("#e5484d"))
            p.drawRoundedRect(QRectF(8, 120, 32, 26), 4, 4)
        if mode == "play":  # a ball of yarn
            x = 122 + math.sin(t / 7) * 14
            p.setPen(line)
            p.setBrush(QColor("#e5484d"))
            p.drawEllipse(QPointF(x, 135), 11, 11)
            p.drawArc(QRectF(x - 8, 128, 16, 14), int(t * 200) % 5760, 2400)

        self.paint_hearts(p)
        badge = BADGES.get("meow" if self.meowing else face)
        if badge:  # big enough to read even at cursor size
            p.setPen(line)
            p.setBrush(QColor("white"))
            box = QRectF(66, 2, 82, 38) if self.meowing else QRectF(102, 2, 46, 46)
            p.drawRoundedRect(box, 19, 19)
            font = QFont("Segoe UI")
            font.setPixelSize(22 if self.meowing else 30)
            font.setBold(True)
            p.setFont(font)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, badge)

    def paint_body(self, p, line, face, t):
        # tail with a white tip
        swing = math.sin(t / (4 if face in ("happy", "enjoying") else 10)) * 8
        tail = QPainterPath(QPointF(52, 138))
        tail.cubicTo(10, 148, 4, 116, 18 + swing, 100)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for color, width in ((DARK, 18), (FUR, 12)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(tail)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(WHITE)
        p.drawEllipse(QPointF(18 + swing, 100), 6, 6)

        # body, chest and paws
        p.setPen(line)
        p.setBrush(FUR)
        p.drawEllipse(QRectF(41, 90, 68, 56))
        p.setBrush(WHITE)
        p.drawEllipse(QRectF(55, 96, 40, 48))
        for x in (55, 78):
            p.drawEllipse(QRectF(x, 132, 17, 14))

    def paint_side(self, p, line, mode, t):
        """Body, legs and tail for walking, crawling and jumping."""
        crawl, jump = mode == "crawl", mode == "jump"
        top = 108 if crawl else 90
        tail = QPainterPath(QPointF(36, top + 18))
        tail.cubicTo(6, top + 16, 4, top - 8, 16 + math.sin(t / 5) * 7, top - 24)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for color, width in ((DARK, 17), (FUR, 11)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(tail)

        def leg(x, phase):
            if jump:
                end = QPointF(x + (18 if x > 70 else -18), 134)
            else:
                swing = math.sin(t * (0.25 if crawl else 0.5) + phase)
                end = QPointF(x + swing * 11, 140 - max(0, math.cos(t * 0.5 + phase)) * 4)
            start = QPointF(x, top + 24)
            for color, width in ((DARK, 15), (FUR, 9)):
                p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(start, end)
            p.setPen(QPen(WHITE, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoint(end)

        leg(48, math.pi)
        leg(100, 0)
        p.setPen(line)
        p.setBrush(FUR)
        p.drawEllipse(QRectF(26, top, 92, 34 if crawl else 40))
        p.setPen(QPen(STRIPE, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x in (50, 63, 76):
            p.drawLine(QPointF(x, top + 4), QPointF(x - 3, top + 15))
        leg(40, 0)
        leg(90, math.pi)

    def paint_head(self, p, line, face, t):
        # ears with pink insides
        lift = -4 if face == "listening" else (8 if face == "sleepy" else 0)
        for side in (-1, 1):
            for color, outer, top, inner in ((FUR, 54, 6, 16), (PINK, 45, 20, 26)):
                ear = QPainterPath(QPointF(75 + side * outer, 62))
                ear.lineTo(75 + side * (outer - 4), top + lift)
                ear.lineTo(75 + side * inner, 36 if color == FUR else 40)
                ear.closeSubpath()
                p.setPen(line if color == FUR else QPen(Qt.PenStyle.NoPen))
                p.setBrush(color)
                p.drawPath(ear)

        # head, white muzzle, stripes, cheeks
        head = QPainterPath()
        head.addEllipse(QRectF(14, 26, 122, 92))
        p.fillPath(head, FUR)
        muzzle = QPainterPath()
        muzzle.addEllipse(QRectF(38, 86, 74, 46))
        blaze = QPainterPath(QPointF(75, 56))
        blaze.lineTo(88, 96)
        blaze.lineTo(62, 96)
        muzzle.addPath(blaze)
        muzzle.setFillRule(Qt.FillRule.WindingFill)
        p.fillPath(muzzle.intersected(head), WHITE)
        p.setPen(QPen(STRIPE, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, bottom in ((63, 42), (75, 48), (87, 42)):
            p.drawLine(QPointF(x, 31), QPointF(x, bottom))
        p.setPen(line)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(head)
        for side in (-1, 1):
            for dy in (0, 9):
                p.drawLine(QPointF(75 + side * 50, 94 + dy), QPointF(75 + side * 70, 91 + dy * 1.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 130, 140, 130))
        for x in (33, 117):
            p.drawEllipse(QPointF(x, 98), 10, 6)
        p.setBrush(DARK)
        p.drawEllipse(QPointF(75, 93), 5, 3.5)

    def paint_eyes(self, p, line, face, t):
        cursor = p.transform().inverted()[0].map(QPointF(self.mapFromGlobal(QCursor.pos())))
        for x in (48, 102):
            if face == "sleepy" or self.blink or face in ("happy", "enjoying"):
                p.setPen(QPen(DARK, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                if face in ("happy", "enjoying"):  # ^ ^
                    p.drawArc(QRectF(x - 12, 74, 24, 22), 0, 180 * 16)
                else:
                    p.drawLine(QPointF(x - 12, 81), QPointF(x + 12, 81))
                continue
            big = {"listening": 19, "focused": 12, "confused": 18 if x > 75 else 12}.get(face, 16)
            if face == "movie":  # look up at the screen
                dx, dy = -2, -3
            elif face == "thinking":
                dx, dy = math.cos(t / 5) * 3, math.sin(t / 5) * 3
            else:
                vx, vy = cursor.x() - x, cursor.y() - 80
                length = math.hypot(vx, vy) or 1
                dx, dy = vx / length * 3, vy / length * 3
            p.setPen(line)
            p.setBrush(WHITE)
            p.drawEllipse(QPointF(x, 80), 15, big)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(DARK)
            p.drawEllipse(QPointF(x + dx, 80 + dy), 11.5, big - 4)
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(x + dx + 4, 80 + dy - big / 3), 4.5, 4.5)
            p.drawEllipse(QPointF(x + dx - 4, 80 + dy + big / 4), 2.2, 2.2)

    def paint_mouth(self, p, line, face, t):
        p.setPen(line)
        p.setBrush(PINK)
        if face == "speaking":
            p.drawEllipse(QPointF(75, 108), 8, 3 + abs(math.sin(t / 2)) * 7)
        elif face == "confused":
            p.drawLine(QPointF(66, 109), QPointF(84, 103))
        elif face == "listening":
            p.drawEllipse(QPointF(75, 105), 5, 5)
        else:
            if face != "sleepy":
                p.drawChord(QRectF(69, 97, 12, 16), 180 * 16, 180 * 16)  # tongue
            p.setBrush(Qt.BrushStyle.NoBrush)
            for x in (63, 75):
                p.drawArc(QRectF(x, 93, 12, 12), 180 * 16, 180 * 16)
