"""The panda (moves like the cat) and the cloud speech bubbles."""
import math

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from cat import CANVAS, Cat

BROWN, CREAM = QColor("#4a3732"), QColor("#fffdf9")


class Panda(Cat):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / CANVAS, self.height() / CANVAS)
        t, face = self.tick, self.face
        walking = self.mode in ("walk", "crawl") and self.drag is None
        playing = self.mode in ("play", "jump", "fall") or self.drag is not None
        line = QPen(BROWN, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)

        def blob(color, x, y, w, h, pen=line):
            p.setPen(pen)
            p.setBrush(QColor(color))
            p.drawEllipse(QRectF(x, y, w, h))

        def limb(color, start, end, width):
            p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(*start), QPointF(*end))

        p.save()
        turn = bob = 0
        phase = self.fx * 0.13  # steps follow distance, so the feet don't slide
        if walking:
            if self.direction < 0:
                p.translate(CANVAS, 0)
                p.scale(-1, 1)
                phase = -phase
            turn, bob = 8, abs(math.sin(phase)) * 4
        elif self.mode == "play":
            p.translate(0, -abs(math.sin(t / 4 + 1.5)) * 4)
        swing = math.sin(phase) * 17 if walking else 0

        if not playing and not walking and face != "movie":  # umbrella
            limb("#9a6b3f", (128, 36), (118, 108), 5)
            p.setPen(line)
            p.setBrush(QColor("#f8d775"))
            p.drawChord(QRectF(10, 4, 130, 70), 0, 180 * 16)
            p.drawLine(QPointF(75, 5), QPointF(60, 38))
            p.drawLine(QPointF(75, 5), QPointF(104, 38))

        if walking:  # far leg and arm go behind the body
            lift = max(0, -math.cos(phase)) * 9
            limb("#2f211e", (72, 122 - bob), (74 - swing, 138 - lift), 18)
            limb("#2f211e", (72, 104 - bob), (72 + swing, 122 - bob), 15)
            blob(CREAM, 40, 112 - bob, 16, 15)  # tail
        p.translate(0, -bob)
        for x in (26, 98):
            blob(BROWN, x - turn / 3, 28, 30, 30)  # ears
        blob(CREAM, 45, 90, 60, 46)  # body
        p.translate(0, bob)
        if walking:
            lift = max(0, math.cos(phase)) * 9
            limb("#4a3732", (80, 122 - bob), (78 + swing, 138 - lift), 19)
            limb("#4a3732", (84, 104 - bob), (84 - swing, 123 - bob), 16)
        else:
            blob(BROWN, 40, 128, 30, 18)
            blob(BROWN, 80, 128, 30, 18)
            wave = math.sin(t * 0.5) * 8 if self.mode == "play" else 0
            blob(BROWN, 28, (82 if playing else 102) + wave, 26, 18)
            blob(BROWN, 98, (82 if playing else 102) - wave, 26, 18)

        p.translate(0, -bob)
        blob(CREAM, 28, 34, 94, 72)  # head
        limb("#e5646e", (56, 106), (94, 106), 9)  # red scarf
        limb("#e5646e", (75, 108), (68, 119), 8)
        limb("#e5646e", (75, 108), (83, 119), 8)
        p.translate(turn, 0)  # look where we walk
        for x in (55, 95):
            if face == "sleepy":
                limb("#4a3732", (x - 8, 68), (x + 8, 68), 3.5)
            elif (face == "movie" or walking or t % 240 > 170) and not self.blink:
                blob(BROWN, x - 9, 57, 18, 20)  # big shiny eyes
                blob("white", x - 2, 59, 8, 8, Qt.PenStyle.NoPen)
                blob("white", x - 5, 70, 4, 4, Qt.PenStyle.NoPen)
            else:  # ^ ^
                p.setPen(line)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(QRectF(x - 8, 63, 16, 14), 0, 180 * 16)
        for x in (36, 94):
            blob("#ffaaa6", x, 77, 21, 13, Qt.PenStyle.NoPen)
        blob(BROWN, 71, 73, 8, 5, Qt.PenStyle.NoPen)
        p.setPen(line)
        p.setBrush(QColor("#c8434f"))
        if face in ("sleepy", "movie"):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(68, 76, 14, 10), 180 * 16, 180 * 16)
        else:
            p.drawChord(QRectF(65, 70, 20, 24), 180 * 16, 180 * 16)
        p.restore()

        if not playing and not walking:  # little blue bag
            p.setPen(line)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(19, 104, 22, 22), 0, 180 * 16)
            p.setBrush(QColor("#a9d8f0"))
            p.drawRoundedRect(QRectF(16, 115, 28, 22), 6, 6)
        self.paint_hearts(p)


class Bubble(QWidget):
    """A cloud above a pet. Clicks pass straight through it."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFont(QFont("Segoe UI", 10))
        self.text, self.pet = "", None

    def say(self, pet, text):
        self.pet, self.text = pet, text
        wrap = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter
        box = QFontMetrics(self.font()).boundingRect(QRect(0, 0, 190, 300), wrap, text)
        self.resize(box.width() + 48, box.height() + 46)
        self.follow()
        self.show()
        self.update()

    def follow(self):
        if self.pet:
            area = self.pet.area()
            x = self.pet.x() + (self.pet.width() - self.width()) // 2
            x = min(max(x, area.left()), area.right() - self.width())
            self.move(x, max(area.top(), self.pet.y() - self.height() + 8))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 12
        cloud = QPainterPath()
        cloud.addRoundedRect(QRectF(10, 10, w - 20, h - 20), 18, 18)
        count = max(3, w // 40)
        for i in range(count):  # puffs along the top and bottom
            x = 24 + i * (w - 48) / (count - 1)
            for y in (14, h - 14):
                puff = QPainterPath()
                puff.addEllipse(QPointF(x, y), 13, 12)
                cloud = cloud.united(puff)
        p.setPen(QPen(QColor("#8d7b74"), 1.5))
        p.setBrush(QColor(255, 255, 255, 245))
        p.drawPath(cloud.simplified())
        p.drawEllipse(QPointF(w / 2, h + 3), 5, 4)
        p.setPen(QColor("#3d2c2e"))
        p.drawText(QRectF(16, 8, w - 32, h - 16),
                   Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter, self.text)
