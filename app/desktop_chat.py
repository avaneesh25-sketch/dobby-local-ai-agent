from local_models import (
    HIGHER_MODEL, ROUTER_MODEL, TURBO_CONTEXT, TURBO_KEEP_ALIVE,
    chat as local_chat, unload_turbo, warm_turbo,
)

import asyncio
from math import hypot
import re
from random import choice
from statistics import median
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QPropertyAnimation, Qt, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QPolygon, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout,
    QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextBrowser, QTextEdit
)

from ollama import AsyncClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from pet import Dobby

ROOT = Path(__file__).resolve().parents[1]
from model_routing import greeting_reply, route_request
from desktop_actions import run_desktop_command


SOCK_GIFT = re.compile(
    r"^(?:dobby[, ]+)?(?:have a sock|here(?: is|'s|’s) (?:a|your) sock|"
    r"(?:i )?give (?:you|dobby) a sock)[.! ]*$",
    re.IGNORECASE,
)

CAP_COMMAND = re.compile(
    r"^(?:dobby[, ]+)?(?:please +)?(?:take(?: out)?|put(?: on)?|wear|grab|use)"
    r" +(?:your|the) +(?:sorting hat|thinking cap)(?: +on)?(?=$|[.!?,:; ]|[–—])"
    r"(?: *(?:[,.:;!?–—]+ *|and +|then +))?",
    re.IGNORECASE,
)


def cap_request(prompt):
    parts = prompt.split(maxsplit=1)
    if parts and parts[0].lower() == "/think":
        return parts[1] if len(parts) == 2 else ""
    command = CAP_COMMAND.match(prompt)
    return prompt[command.end():].strip() if command else None


def paint_bubble(painter, width, height, tail_on_right):
    base = height - 27
    outer = [
        (18, 0), (width - 18, 0), (width - 18, 6), (width - 12, 6),
        (width - 12, 12), (width - 6, 12), (width - 6, 18), (width, 18),
        (width, base - 18), (width - 6, base - 18), (width - 6, base - 12),
        (width - 12, base - 12), (width - 12, base - 6), (width - 18, base - 6),
        (width - 18, base), (112, base), (112, base + 7), (106, base + 7),
        (106, base + 14), (96, base + 14), (96, base + 21), (85, base + 21),
        (85, base + 27), (72, base + 27), (72, base + 21), (66, base + 21),
        (66, base + 14), (72, base + 14), (72, base), (18, base),
        (18, base - 6), (12, base - 6), (12, base - 12), (6, base - 12),
        (6, base - 18), (0, base - 18), (0, 18), (6, 18), (6, 12),
        (12, 12), (12, 6), (18, 6),
    ]
    inner = [
        (18, 6), (width - 18, 6), (width - 18, 12), (width - 12, 12),
        (width - 12, 18), (width - 6, 18), (width - 6, base - 18),
        (width - 12, base - 18), (width - 12, base - 12),
        (width - 18, base - 12), (width - 18, base - 6),
        (106, base - 6), (106, base + 7), (96, base + 7), (96, base + 14),
        (85, base + 14), (85, base + 21), (72, base + 21), (72, base + 14),
        (78, base + 14), (78, base - 6), (18, base - 6), (18, base - 12),
        (12, base - 12), (12, base - 18), (6, base - 18), (6, 18),
        (12, 18), (12, 12), (18, 12),
    ]
    if tail_on_right:
        painter.translate(width, 0)
        painter.scale(-1, 1)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#111015"))
    painter.drawPolygon(QPolygon([QPoint(x, y) for x, y in outer]))
    fill = QPainterPath()
    for index, (x, y) in enumerate(inner):
        if index == 0:
            fill.moveTo(x, y)
        else:
            fill.lineTo(x, y)
    fill.closeSubpath()
    painter.setClipPath(fill)
    painter.fillRect(0, 0, width, height, QColor("#aaa9e8"))
    painter.fillRect(0, 0, width, base - 12, QColor("#dcddff"))
    painter.setCompositionMode(QPainter.CompositionMode_Source)
    # A nearly invisible alpha keeps the transcript area interactive on Windows.
    painter.fillRect(0, 0, width, base - 19, QColor(255, 255, 255, 1))


def foreground_for(image, scale, x, y, width):
    samples = []
    for row_offset in (-3, 0, 3):
        for offset in range(0, max(1, width), max(4, width // 13)):
            px = min(image.width() - 1, max(0, round((x + offset) * scale)))
            py = min(image.height() - 1, max(0, round((y + row_offset) * scale)))
            color = image.pixelColor(px, py)
            samples.append(0.2126 * color.red() + 0.7152 * color.green() + 0.0722 * color.blue())
    return QColor("#171526" if median(samples) >= 145 else "#ffffff")


def make_thinking_hat():
    pixmap = QPixmap(60, 36)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#483057"))
        crown = QPainterPath(QPointF(12, 27))
        crown.cubicTo(21, 20, 19, 1, 33, 3)
        crown.quadTo(42, 4, 47, 11)
        crown.quadTo(34, 7, 46, 27)
        crown.closeSubpath()
        painter.drawPath(crown)
        painter.setBrush(QColor("#b28a58"))
        painter.drawRoundedRect(17, 23, 27, 6, 2, 2)
        painter.setBrush(QColor("#35223e"))
        painter.drawEllipse(3, 27, 54, 8)
    return pixmap


class BrainWorker(QThread):

    answer = Signal(str)
    error = Signal(str)

    def __init__(self, prompt):
        super().__init__()
        self.prompt = prompt

    def run(self):
        try:
            result = asyncio.run(self.process())
            self.answer.emit(result)
        except Exception as exc:
            self.error.emit(str(exc))

    async def process(self):
        immediate, model, request = route_request(self.prompt)
        if immediate is not None:
            return immediate

        llm = AsyncClient(
            host="http://localhost:11434",
            timeout=180
        )

        server = StdioServerParameters(
            command=sys.executable,
            args=[
                str(ROOT / "mcp_servers" /
                    "desktop_server.py")
            ]
        )

        async with stdio_client(server) as (r, w):
            async with ClientSession(r, w) as session:

                await session.initialize()
                status = await run_desktop_command(session, llm, self.prompt)
                if status is not None:
                    return status
                discovered = await session.list_tools()

                tools = [
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description":
                                tool.description or "",
                            "parameters": tool.inputSchema
                        }
                    }
                    for tool in discovered.tools
                    if tool.name == "get_system_status"
                ]

                messages = [
                    {
                        "role": "system",
                        "content": (
                            "You are Dobby, a funny and "
                            "helpful desktop house-elf. "
                            "Keep replies concise. "
                            "Use tools for live system data. "
                            "Never invent tool results."
                        )
                    },
                    {
                        "role": "user",
                        "content": request
                    }
                ]

                for step in range(3):

                    response = await local_chat(
                        llm,
                        model=model,
                        keep_alive=TURBO_KEEP_ALIVE if model == ROUTER_MODEL else 0,
                        messages=messages,
                        tools=tools,
                        think=True if model == HIGHER_MODEL else None,
                        options={
                            "num_ctx": 4096 if model == HIGHER_MODEL else TURBO_CONTEXT,
                            "num_predict": 2048 if model == HIGHER_MODEL else 512,
                            "temperature": 0.2
                        }
                    )

                    messages.append(response.message)

                    if not response.message.tool_calls:
                        return (
                            response.message.content
                            or "Dobby has no final answer."
                        )

                    for call in response.message.tool_calls:

                        name = call.function.name
                        args = call.function.arguments


                        if name == "get_system_status" and not args:
                            result = await session.call_tool(
                                name, arguments={}
                            )
                            if result.isError:
                                raise RuntimeError(
                                    result.model_dump_json()
                                )
                            text = result.model_dump_json()
                        else:
                            text = "Tool request rejected."

                        messages.append({
                            "role": "tool",
                            "tool_name": name,
                            "content": text
                        })

                return "Dobby needs further guidance."


class ModelLifecycleWorker(QThread):
    failed = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation

    async def process(self):
        client = AsyncClient(host="http://localhost:11434", timeout=30)
        await asyncio.wait_for(self.operation(client), timeout=40)

    def run(self):
        try:
            asyncio.run(self.process())
        except Exception as error:
            self.failed.emit(str(error))


class ChatWindow(QDialog):

    def __init__(self, pet):
        super().__init__(pet)

        self.pet = pet

        self.setWindowFlags(
            Qt.Tool |
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint
        )

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(408, 305)
        self.tail_on_right = False
        self.setStyleSheet("""
            QLabel {
                color: #45416a;
                font: 11px 'Consolas';
            }
            QTextBrowser, QLineEdit {
                background: transparent;
                color: #171526;
                border: none;
                font: 13px 'Segoe UI';
            }
            QLineEdit {
                background: #f4f3ff;
                border: 1px solid #c8c4e9;
                padding: 6px;
            }
            QPushButton {
                background: #efedff;
                color: #26213f;
                border: 1px solid #c8c4e9;
                padding: 5px 8px;
                font: 12px 'Segoe UI';
            }
            QPushButton:hover { background: #dedafa; }
            QPushButton:disabled { color: #656078; }
            QScrollBar:vertical { background: transparent; width: 8px; }
            QScrollBar::handle:vertical { background: #c8c4e9; min-height: 20px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 19, 24, 48)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.title = QLabel("DOBBY")
        self.title.setStyleSheet("font-weight: bold; letter-spacing: 2px;")
        header.addWidget(self.title)
        header.addStretch()

        hide = QPushButton("Hide")
        hide.clicked.connect(self.hide)
        header.addWidget(hide)

        quit_button = QPushButton("Sleep" if "--open-chat" in sys.argv else "Quit")
        quit_button.clicked.connect(pet.safe_quit)
        header.addWidget(quit_button)

        layout.addLayout(header)

        self.history = QTextBrowser()
        self.history.setPlainText("Dobby: What can Dobby do for Master?")
        layout.addWidget(self.history)

        self.status = QLabel("Ready | Local AI")
        layout.addWidget(self.status)

        controls = QHBoxLayout()

        self.input = QLineEdit()
        self.input.setPlaceholderText(
            "Ask Dobby anything..."
        )

        self.send = QPushButton("Send")

        controls.addWidget(self.input)
        controls.addWidget(self.send)
        self.think = QPushButton("Thinking Cap")
        self.think.clicked.connect(lambda: self.submit(thinking=True))
        controls.addWidget(self.think)

        layout.addLayout(controls)

        self.send.clicked.connect(lambda: self.submit())
        self.input.returnPressed.connect(self.submit)
        self.contrast_timer = QTimer(self)
        self.contrast_timer.setInterval(700)
        self.contrast_timer.timeout.connect(self.update_text_contrast)

    def showEvent(self, event):
        super().showEvent(event)
        self.contrast_timer.start()
        QTimer.singleShot(0, self.update_text_contrast)

    def hideEvent(self, event):
        self.contrast_timer.stop()
        super().hideEvent(event)
        self.pet.roam_next = True
        self.pet.idle_timer.start(3500)

    def update_text_contrast(self):
        if not self.isVisible():
            return
        screen = self.screen()
        origin = self.mapToGlobal(QPoint()) - screen.geometry().topLeft()
        screenshot = screen.grabWindow(0, origin.x(), origin.y(), self.width(), self.height())
        if screenshot.isNull():
            return
        image = screenshot.toImage()
        scale = screenshot.devicePixelRatio()
        for label, style in (
            (self.title, "font-weight: bold; letter-spacing: 2px;"),
            (self.status, ""),
        ):
            pos = label.mapTo(self, QPoint())
            color = foreground_for(image, scale, pos.x(), pos.y() + label.height() // 2, 86)
            label.setStyleSheet(f"{style} color: {color.name()};")

        viewport = self.history.viewport()
        offset = viewport.mapTo(self, QPoint())
        document = self.history.document()
        block = self.history.cursorForPosition(QPoint(0, 0)).block()
        selections = []
        while block.isValid():
            start = QTextCursor(block)
            if self.history.cursorRect(start).top() >= viewport.height():
                break
            layout = block.layout()
            for index in range(layout.lineCount()):
                line = layout.lineAt(index)
                if not line.textLength():
                    continue
                cursor = QTextCursor(document)
                cursor.setPosition(block.position() + line.textStart())
                rect = self.history.cursorRect(cursor)
                if rect.bottom() < 0 or rect.top() >= viewport.height():
                    continue
                cursor.setPosition(cursor.position() + line.textLength(), QTextCursor.KeepAnchor)
                color = foreground_for(
                    image, scale, offset.x() + rect.x(), offset.y() + rect.center().y(),
                    min(viewport.width() - rect.x(), max(24, round(line.naturalTextWidth()))),
                )
                selection = QTextEdit.ExtraSelection()
                selection.cursor = cursor
                selection.format.setForeground(color)
                selections.append(selection)
            block = block.next()
        self.history.setExtraSelections(selections)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            paint_bubble(painter, self.width(), self.height(), self.tail_on_right)

    def add_message(self, name, message):
        cursor = self.history.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(
            "\n\n" + name + ": " + message
        )
        self.history.setTextCursor(cursor)
        self.history.ensureCursorVisible()

    def submit(self, thinking=False):

        prompt = self.input.text().strip()

        if self.pet.busy or (not prompt and not thinking):
            return

        cap = prompt if thinking else cap_request(prompt)
        if prompt:
            self.add_message("Master", prompt)
        self.input.clear()
        if SOCK_GIFT.fullmatch(prompt) and not thinking and not self.pet.cap_armed:
            self.pet.accept_sock()
        elif cap == "":
            self.pet.arm_cap()
        else:
            self.pet.start_task(prompt if cap is None else f"/think {cap}")


class SmartDobby(Dobby):

    def __init__(self):
        super().__init__()

        self.busy = False
        self.worker = None
        self.model_worker = None
        self.sleeping = False
        self.shutdown_complete = False
        self.cap_armed = False
        self.thinking = False
        self.wait_dots = 0
        self.thinking_delay = QTimer(self)
        self.thinking_delay.setSingleShot(True)
        self.thinking_delay.timeout.connect(self.show_thinking)
        self.thought_timer = QTimer(self)
        self.thought_timer.setInterval(320)
        self.thought_timer.timeout.connect(self.advance_thought)
        self.setFixedHeight(self.height() + 26)
        self.label.move(0, 26)
        self.move(self.x(), self.y() - 26)
        self.chat = ChatWindow(self)
        self.hat = QLabel(self)
        self.hat.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hat.setPixmap(make_thinking_hat())
        self.hat.adjustSize()
        self.hat.hide()
        self.hat_animation = QPropertyAnimation(self.hat, b"pos", self)
        self.hat_animation.setDuration(1100)
        self.hat_animation.setStartValue(QPoint(58, 83))
        self.hat_animation.setKeyValueAt(0.20, QPoint(82, 87))
        self.hat_animation.setKeyValueAt(0.48, QPoint(85, 61))
        self.hat_animation.setKeyValueAt(0.75, QPoint(73, 15))
        self.hat_animation.setEndValue(QPoint(42, 7))
        self.hat_animation.valueChanged.connect(self.update_cap_pose)
        self.hat_animation.finished.connect(self.cap_is_on)

        self.stroll_target = self.pos()
        self.roam_next = True
        self.stroll_timer = QTimer(self)
        self.stroll_timer.setInterval(32)
        self.stroll_timer.timeout.connect(self.stroll_tick)
        self.idle_timer = QTimer(self)
        self.idle_timer.setInterval(4000)
        self.idle_timer.timeout.connect(self.idle_activity)
        self.idle_timer.start()

        self.reaction_timer = QTimer(self)
        self.reaction_timer.setSingleShot(True)
        self.reaction_timer.timeout.connect(
            self.return_to_idle
        )

        self.warm_timer = QTimer(self)
        self.warm_timer.setInterval(45000)
        self.warm_timer.timeout.connect(self.warm_model)
        self.warm_timer.start()
        QTimer.singleShot(0, self.warm_model)

    def warm_model(self):
        if not self.busy and not self.sleeping and self.model_worker is None:
            self.start_model_worker(warm_turbo)

    def start_model_worker(self, operation):
        self.model_worker = ModelLifecycleWorker(operation, self)
        self.model_worker.failed.connect(self.model_operation_failed)
        self.model_worker.finished.connect(self.model_operation_finished)
        self.model_worker.start()

    def model_operation_failed(self, error):
        if not self.sleeping and not self.busy and not self.cap_armed:
            self.chat.status.setText("Turbo warm-up unavailable")

    def model_operation_finished(self):
        operation = self.model_worker.operation
        self.model_worker.deleteLater()
        self.model_worker = None
        if self.sleeping:
            if operation is unload_turbo:
                self.shutdown_complete = True
                QApplication.quit()
            else:
                self.start_model_worker(unload_turbo)

    def idle_activity(self):
        if self.busy or self.drag_start is not None or self.cap_armed or self.chat.isVisible() or self.state != "idle":
            return
        if self.roam_next:
            self.start_stroll()
        else:
            choice((self.bow, self.fidget))()
        self.roam_next = not self.roam_next
        self.idle_timer.setInterval(choice((6500, 8500, 11000)))

    def bow(self):
        self.react("bowing", duration=1040)

    def fidget(self):
        self.react("fidgeting", duration=1040)

    def accept_sock(self):
        self.stop_stroll()
        self.react("sock", duration=2200)
        self.chat.add_message("Dobby", "A sock for Dobby! Dobby will treasure it.")

    def start_stroll(self):
        if self.busy or self.chat.isVisible() or self.cap_armed or self.drag_start is not None:
            return
        area = self.screen().availableGeometry()
        free_width = max(0, area.width() - self.width())
        free_height = max(0, area.height() - self.height())
        stops = [
            QPoint(area.left() + round(free_width * x), area.top() + round(free_height * y))
            for x in (0.08, 0.48, 0.90)
            for y in (0.18, 0.55, 0.90)
        ]
        destinations = [point for point in stops if (point - self.pos()).manhattanLength() >= 160]
        self.stroll_target = choice(destinations or stops)
        self.set_state("running-left" if self.stroll_target.x() < self.x() else "running-right")
        self.stroll_timer.start()

    def stroll_tick(self):
        delta = self.stroll_target - self.pos()
        distance = hypot(delta.x(), delta.y())
        pace = 8
        if distance <= pace:
            self.move(self.stroll_target)
            self.stop_stroll()
            return
        self.move(self.pos() + QPoint(round(pace * delta.x() / distance), round(pace * delta.y() / distance)))

    def stop_stroll(self):
        if self.stroll_timer.isActive():
            self.stroll_timer.stop()
            self.set_state("idle")

    def mousePressEvent(self, event):
        self.stop_stroll()
        super().mousePressEvent(event)

    def return_to_idle(self):
        if not self.busy:
            self.set_state("idle")

    def react(self, state, duration=2000):
        if not self.busy and not self.cap_armed:
            self.set_state(state)
            self.animate()
            self.reaction_timer.start(duration)

    def contextMenuEvent(self, event):

        if self.chat.isVisible():
            self.chat.hide()
            return

        self.show_chat()

    def show_chat(self):
        self.stop_stroll()
        self.position_chat()
        self.chat.show()
        self.chat.raise_()
        self.chat.activateWindow()
        self.chat.input.setFocus()
        self.bow()

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "chat") and self.chat.isVisible():
            self.position_chat()

    def position_chat(self):
        area = self.screen().availableGeometry()
        self.chat.tail_on_right = self.x() + self.width() + self.chat.width() > area.right()
        if self.chat.tail_on_right:
            x = self.x() + 62 - (self.chat.width() - 80)
        else:
            x = self.x() + self.width() - 110
        y = self.y() - self.chat.height() + 22

        x = max(
            area.left(),
            min(x, area.right() - self.chat.width() + 1)
        )

        y = max(
            area.top(),
            min(y, area.bottom() - self.chat.height() + 1)
        )

        self.chat.move(x, y)
        self.chat.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.react("jumping")

    def arm_cap(self):
        if self.cap_armed or self.hat.isVisible():
            return
        self.stop_stroll()
        self.reaction_timer.stop()
        self.timer.stop()
        self.cap_armed = True
        self.hat.move(58, 83)
        self.hat.stackUnder(self.label)
        self.chat.status.setText("Getting the Thinking Cap...")
        self.hat.show()
        self.hat_animation.setCurrentTime(0)
        self.update_cap_pose()
        self.hat_animation.start()

    def update_cap_pose(self, _position=None):
        elapsed = self.hat_animation.currentTime()
        if elapsed < 220:
            frame = self.frames["running-left"][2]
        else:
            self.hat.raise_()
            frame = self.frames["waving"][2 if elapsed < 890 else 3]
        self.label.setPixmap(frame.scaled(self.label.size(), Qt.KeepAspectRatio, Qt.FastTransformation))

    def cap_is_on(self):
        self.set_state("review")
        self.timer.start(130)
        if self.worker is not None:
            self.show_thinking()
            self.worker.start()
        else:
            self.chat.status.setText("Thinking Cap on. Ask away.")

    def show_thinking(self):
        self.set_state("review")
        self.wait_dots = 0
        self.advance_thought()
        self.thought_timer.start()

    def advance_thought(self):
        label = "Thinking Cap" if self.thinking else "Dobby is thinking"
        self.wait_dots = self.wait_dots % 3 + 1
        self.chat.status.setText(label + "." * self.wait_dots)

    def stop_work_animation(self):
        self.thinking_delay.stop()
        self.thought_timer.stop()
        self.hat_animation.stop()
        self.hat.hide()
        self.cap_armed = False
        self.timer.start(130)

    def start_task(self, prompt):
        self.stop_stroll()
        self.reaction_timer.stop()
        reply = greeting_reply(prompt) if not self.cap_armed else None
        if reply is not None:
            self.chat.add_message("Dobby", reply)
            self.chat.status.clear()
            self.react("waving")
            return
        self.busy = True
        self.thinking = cap_request(prompt) is not None or self.cap_armed
        if self.thinking and cap_request(prompt) is None:
            prompt = f"/think {prompt}"
        if self.thinking and not self.cap_armed:
            self.arm_cap()

        self.chat.send.setEnabled(False)
        self.chat.think.setEnabled(False)
        self.chat.input.setEnabled(False)
        self.worker = BrainWorker(prompt)
        self.worker.answer.connect(self.task_success)
        self.worker.error.connect(self.task_failed)
        self.worker.finished.connect(self.worker_finished)

        if self.hat_animation.state() == QPropertyAnimation.Running:
            return
        if self.thinking:
            self.show_thinking()
        else:
            self.chat.status.setText("Dobby is listening...")
            self.thinking_delay.start(450)
        self.worker.start()

    def task_success(self, answer):

        self.stop_work_animation()

        self.chat.add_message("Dobby", answer)
        self.chat.status.clear()

        self.set_state("jumping")
        self.reaction_timer.start(2500)

    def task_failed(self, error):

        self.stop_work_animation()

        self.chat.add_message(
            "Dobby",
            "Something went wrong: " + error
        )

        self.chat.status.setText("Task failed")
        self.set_state("failed")
        self.reaction_timer.start(3000)

    def worker_finished(self):

        self.busy = False

        self.chat.send.setEnabled(True)
        self.chat.think.setEnabled(True)
        self.chat.input.setEnabled(True)
        self.chat.input.setFocus()

        self.worker.deleteLater()
        self.worker = None
        if self.thinking:
            self.warm_model()

    def safe_quit(self):
        if self.busy:
            self.chat.status.setText("Please let Dobby finish his task.")
            return
        if self.sleeping:
            return
        self.sleeping = True
        self.warm_timer.stop()
        self.chat.send.setEnabled(False)
        self.chat.think.setEnabled(False)
        self.chat.input.setEnabled(False)
        self.chat.status.setText("Going to sleep...")
        if self.model_worker is None:
            self.start_model_worker(unload_turbo)

    def closeEvent(self, event):
        if self.shutdown_complete:
            self.chat.hide()
            event.accept()
        else:
            event.ignore()
            self.safe_quit()


if __name__ == "__main__":

    app = QApplication(sys.argv)

    dobby = SmartDobby()
    dobby.show()
    if "--open-chat" in sys.argv:
        dobby.show_chat()

    sys.exit(app.exec())
