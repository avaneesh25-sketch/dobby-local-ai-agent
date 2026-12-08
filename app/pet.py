import sys
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QMenu
)
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QPainter, QPixmap, QPolygon

ROOT = Path(__file__).resolve().parents[1]
SPRITE = ROOT / "assets/character/spritesheet.webp"

FRAME_W = 192
FRAME_H = 208
DISPLAY_W = 144
DISPLAY_H = 156

STATES = {
    "idle": 0,
    "running-right": 1,
    "running-left": 2,
    "waving": 3,
    "jumping": 4,
    "failed": 5,
    "waiting": 6,
    "running": 7,
    "review": 8
}


class Dobby(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(DISPLAY_W, DISPLAY_H)

        self.sheet = QPixmap(str(SPRITE))

        self.label = QLabel(self)
        self.label.setGeometry(
            0, 0, DISPLAY_W, DISPLAY_H
        )
        self.label.setAttribute(
            Qt.WA_TransparentForMouseEvents
        )

        self.frames = {}

        for state, row in STATES.items():
            if self.sheet.isNull():
                self.frames[state] = self.placeholder_frames()
                continue
            frames = []

            for col in range(8):
                frame = self.sheet.copy(
                    col * FRAME_W,
                    row * FRAME_H,
                    FRAME_W,
                    FRAME_H
                )

                image = frame.toImage()

                visible = any(
                    image.pixelColor(x, y).alpha() > 0
                    for x in range(0, FRAME_W, 4)
                    for y in range(0, FRAME_H, 4)
                )

                if visible:
                    frames.append(frame)

            self.frames[state] = frames

        self.frames["bowing"] = self.make_bow_frames()
        waiting = self.frames["waiting"]
        self.frames["fidgeting"] = [waiting[index] for index in (0, 1, 2, 2, 3, 4, 5, 4)]
        self.frames["sock"] = self.make_sock_frames()
        self.state = "idle"
        self.frame_index = 0
        self.drag_start = None
        self.dragged = False

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(130)

        screen = QApplication.primaryScreen()
        area = screen.availableGeometry()

        self.move(
            area.right() - DISPLAY_W - 30,
            area.bottom() - DISPLAY_H
        )

        self.animate()

    @staticmethod
    def placeholder_frames():
        frames = []
        for offset in (0, 2, 4, 6, 4, 2, 0, 0):
            frame = QPixmap(FRAME_W, FRAME_H)
            frame.fill(Qt.transparent)
            with QPainter(frame) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#243054"))
                painter.drawRoundedRect(42, 59 - offset, 108, 90, 24, 24)
                painter.setBrush(QColor("#91e6e3"))
                painter.drawEllipse(70, 92 - offset, 15, 15)
                painter.drawEllipse(107, 92 - offset, 15, 15)
            frames.append(frame)
        return frames

    def make_bow_frames(self):
        frames = []
        standing = self.frames["idle"][2]
        for dip in (0, 10, 24, 36, 36, 24, 10, 0):
            frame = QPixmap(FRAME_W, FRAME_H)
            frame.fill(Qt.transparent)
            with QPainter(frame) as painter:
                painter.drawPixmap(QRect(0, dip, FRAME_W, FRAME_H - dip), standing)
            frames.append(frame)
        return frames

    def make_sock_frames(self):
        frames = []
        poses = self.frames["waving"]
        for pose_index, lift in ((3, 0), (0, 0), (0, -4), (1, -8), (2, -4), (0, 0)):
            frame = poses[pose_index].copy()
            if pose_index != 3:
                with QPainter(frame) as painter:
                    painter.translate(138, 77 + lift)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor("#302844"))
                    painter.drawPolygon(QPolygon([
                        QPoint(-6, -6), QPoint(8, -6), QPoint(8, 12), QPoint(18, 12),
                        QPoint(18, 21), QPoint(13, 25), QPoint(0, 25), QPoint(-6, 20),
                    ]))
                    painter.setBrush(QColor("#b094e1"))
                    painter.drawPolygon(QPolygon([
                        QPoint(-3, -3), QPoint(5, -3), QPoint(5, 15), QPoint(15, 15),
                        QPoint(15, 20), QPoint(11, 22), QPoint(0, 22), QPoint(-3, 19),
                    ]))
                    painter.fillRect(-3, 0, 8, 4, QColor("#eee2ff"))
            frames.append(frame)
        return frames

    def set_state(self, state):
        if not self.frames.get(state):
            return

        self.state = state
        self.frame_index = 0

    def animate(self):
        frames = self.frames.get(self.state, [])

        if not frames:
            return

        frame = frames[self.frame_index]

        self.label.setPixmap(
            frame.scaled(
                DISPLAY_W,
                DISPLAY_H,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
        )

        self.frame_index = (
            self.frame_index + 1
        ) % len(frames)

    def react(self, state):
        self.set_state(state)

        QTimer.singleShot(
            2000,
            lambda: self.set_state("idle")
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_start = (
                event.globalPosition().toPoint()
                - self.pos()
            )
            self.dragged = False

    def mouseMoveEvent(self, event):
        if self.drag_start is not None:
            new_pos = (
                event.globalPosition().toPoint()
                - self.drag_start
            )

            if (new_pos - self.pos()).manhattanLength() > 3:
                self.dragged = True

            self.move(new_pos)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if not self.dragged:
                self.react("waving")

            self.drag_start = None

    def contextMenuEvent(self, event):
        menu = QMenu(self)

        for state in self.frames:
            action = QAction(state, self)

            action.triggered.connect(
                lambda checked=False, s=state:
                self.set_state(s)
            )

            menu.addAction(action)

        menu.addSeparator()

        quit_action = QAction("Quit Dobby", self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)

        menu.exec(event.globalPos())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    dobby = Dobby()
    dobby.show()
    sys.exit(app.exec())
