"""
ZANDER Desktop UI
==================
PyQt6 cyberpunk interface.  Deep black background, crimson red accents,
animated voice waveform, streaming chat bubbles, system tray support.

Architecture
------------
  ZanderWaveform   — custom QWidget that draws animated equalizer bars
  MessageBubble    — single chat message (user or ZANDER)
  ChatWorker       — QThread that calls ZanderIntelligence.chat()
  ZanderMainWindow — main application window, wires everything together
"""

import math
import sys

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from zander_intelligence import ZanderIntelligence
from zander_voice import ZanderVoice


# ---------------------------------------------------------------------------
# Waveform widget
# ---------------------------------------------------------------------------

class ZanderWaveform(QWidget):
    """
    Animated equalizer bars.

    When active=True (speaking / processing) bars bounce aggressively.
    When idle they do a gentle slow pulse so the UI never feels dead.

    How it works:
      QPainter draws N vertical rectangles each frame.
      Bar height = sum of three offset sine waves → looks organic, not robotic.
    """

    NUM_BARS = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._t = 0.0
        self._active = False
        # Give each bar a unique phase so they don't all move together
        self._phases = [i * 0.41 for i in range(self.NUM_BARS)]

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)   # ~30 fps

    def set_active(self, active: bool):
        self._active = active

    def _tick(self):
        self._t += 0.10 if self._active else 0.028
        self.update()   # schedule a repaint

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        bar_w = max(2, w // (self.NUM_BARS * 2))
        gap   = (w - self.NUM_BARS * bar_w) // (self.NUM_BARS + 1)

        for i in range(self.NUM_BARS):
            ph = self._phases[i]
            t  = self._t

            if self._active:
                # Three harmonics → speech-like irregular motion
                amp = (math.sin(t * 2.1 + ph)       * 0.40 +
                       math.sin(t * 3.7 + ph * 1.3) * 0.30 +
                       math.sin(t * 1.3 + ph * 0.7) * 0.30)
                bar_h = int(h * 0.18 + abs(amp) * h * 0.80)
            else:
                amp   = 0.28 + 0.14 * math.sin(t + ph)
                bar_h = int(4 + amp * 10)

            bar_h = max(3, min(bar_h, h - 2))
            x = gap + i * (bar_w + gap)
            y = (h - bar_h) // 2

            # Brighter red for taller bars
            intensity = bar_h / h
            r = int(70 + intensity * 180)
            p.fillRect(x, y, bar_w, bar_h, QColor(r, 0, 0))

        p.end()


# ---------------------------------------------------------------------------
# Message bubble
# ---------------------------------------------------------------------------

class MessageBubble(QFrame):
    """
    A single chat message.  User messages align to the right side,
    ZANDER responses to the left, with a red left-border accent.
    """

    def __init__(self, text: str, is_user: bool, parent=None):
        super().__init__(parent)
        self.is_user = is_user

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(5)

        # Sender tag
        sender = QLabel("YOU" if is_user else "ZANDER")
        sender.setStyleSheet(
            f"color: {'#CC0000' if is_user else '#505050'};"
            "font-family: Consolas, monospace;"
            "font-size: 9px; font-weight: bold; letter-spacing: 2px;"
            "background: transparent;"
        )
        lay.addWidget(sender)

        # Message body — stored so we can update it during streaming
        self._body = QLabel(text)
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._body.setStyleSheet(
            "color: #DDDDDD;"
            "font-family: 'Segoe UI', Arial, sans-serif;"
            "font-size: 14px; line-height: 1.6;"
            "background: transparent;"
        )
        lay.addWidget(self._body)

        # Frame styling
        if is_user:
            self.setStyleSheet(
                "QFrame {"
                "  background: #160000;"
                "  border: 1px solid #3D0000;"
                "  border-radius: 4px;"
                "  margin: 6px 0px 6px 60px;"   # indent from left
                "}"
            )
        else:
            self.setStyleSheet(
                "QFrame {"
                "  background: #0C0C0C;"
                "  border: 1px solid #1E1E1E;"
                "  border-left: 2px solid #CC0000;"   # red accent stripe
                "  border-radius: 4px;"
                "  margin: 6px 60px 6px 0px;"   # indent from right
                "}"
            )

    def set_text(self, text: str):
        """Update text during streaming."""
        self._body.setText(text)


# ---------------------------------------------------------------------------
# Background chat worker
# ---------------------------------------------------------------------------

class ChatWorker(QThread):
    """
    Runs the Claude API call on a background thread so the UI stays responsive.

    WHY a QThread?
      Networking blocks. Blocking the main thread freezes PyQt6's event loop —
      no window repaints, no button clicks, nothing.  QThread + signals is the
      correct Qt pattern for background work.
    """

    chunk_received    = pyqtSignal(str)   # fires for each streamed token
    response_complete = pyqtSignal(str)   # fires once with the full text
    error_occurred    = pyqtSignal(str)   # fires on exception

    def __init__(self, brain: ZanderIntelligence, message: str):
        super().__init__()
        self.brain   = brain
        self.message = message

    def run(self):
        try:
            full = self.brain.chat(
                self.message,
                on_chunk=lambda c: self.chunk_received.emit(c),
            )
            self.response_complete.emit(full)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class ZanderMainWindow(QMainWindow):
    """
    Root application window.

    Signal flow:
      User types → _send() → ChatWorker → chunk_received → _on_chunk (updates bubble)
                                        → response_complete → _on_done → voice.speak
                                                                        → speaking_done_sig
                                                                        → _on_speaking_done
    """

    # We need a Qt signal to safely call UI code from the voice thread
    speaking_done_sig = pyqtSignal()

    def __init__(self):
        super().__init__()

        self.brain  = ZanderIntelligence()
        self.voice  = ZanderVoice()

        self._worker: ChatWorker | None = None
        self._live_bubble: MessageBubble | None = None
        self._accumulated = ""

        # Wire the thread-safe signal
        self.speaking_done_sig.connect(self._on_speaking_done)

        self._build_ui()
        self._apply_styles()

        # Startup greeting after 400 ms (lets the window paint first)
        QTimer.singleShot(400, self._greet)

    # ================================================================ build UI

    def _build_ui(self):
        self.setWindowTitle("ZANDER")
        self.setMinimumSize(780, 580)
        self.resize(980, 740)

        root_widget = QWidget()
        root_widget.setObjectName("root")
        self.setCentralWidget(root_widget)

        root_lay = QVBoxLayout(root_widget)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        root_lay.addWidget(self._mk_header())
        root_lay.addWidget(self._mk_hr("#250000"))
        root_lay.addWidget(self._mk_waveform_panel())
        root_lay.addWidget(self._mk_hr("#150000"))
        root_lay.addWidget(self._mk_chat_area(), stretch=1)
        root_lay.addWidget(self._mk_input_bar())
        root_lay.addWidget(self._mk_status_bar())

    # ---- header

    def _mk_header(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(68)
        w.setStyleSheet("background: #080808;")

        lay = QHBoxLayout(w)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(16)

        logo = QLabel("Z A N D E R")
        logo.setStyleSheet(
            "color: #CC0000;"
            "font-family: Consolas, 'Courier New', monospace;"
            "font-size: 22px; font-weight: bold; letter-spacing: 8px;"
            "background: transparent;"
        )
        lay.addWidget(logo)

        tagline = QLabel(
            "ZERO · AUTONOMOUS · NEURAL · DEFENSE · ENCRYPTION · RESOURCE"
        )
        tagline.setStyleSheet(
            "color: #1E1E1E;"
            "font-family: Consolas, monospace;"
            "font-size: 7px; letter-spacing: 2px;"
            "background: transparent;"
        )
        lay.addWidget(tagline)
        lay.addStretch()

        btn = QPushButton("CLEAR MEM")
        btn.setObjectName("clear_btn")
        btn.setFixedSize(90, 34)
        btn.clicked.connect(self._clear)
        lay.addWidget(btn)

        return w

    # ---- waveform panel

    def _mk_waveform_panel(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(70)
        w.setStyleSheet("background: #060606;")

        lay = QHBoxLayout(w)
        lay.setContentsMargins(24, 8, 24, 8)
        lay.setSpacing(14)

        lbl_left = QLabel("VOICE STREAM")
        lbl_left.setFixedWidth(88)
        lbl_left.setStyleSheet(
            "color: #280000; font-family: Consolas, monospace;"
            "font-size: 7px; letter-spacing: 2px; background: transparent;"
        )
        lay.addWidget(lbl_left)

        self.waveform = ZanderWaveform()
        lay.addWidget(self.waveform, stretch=1)

        self._wave_label = QLabel("IDLE")
        self._wave_label.setFixedWidth(54)
        self._wave_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._wave_label.setStyleSheet(
            "color: #280000; font-family: Consolas, monospace;"
            "font-size: 7px; letter-spacing: 2px; background: transparent;"
        )
        lay.addWidget(self._wave_label)

        return w

    # ---- chat area

    def _mk_chat_area(self) -> QScrollArea:
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(
            "QScrollArea { background: #080808; border: none; }"
        )

        inner = QWidget()
        inner.setObjectName("chat_inner")
        inner.setStyleSheet("background: #080808;")

        self._chat_lay = QVBoxLayout(inner)
        self._chat_lay.setContentsMargins(20, 18, 20, 18)
        self._chat_lay.setSpacing(2)
        self._chat_lay.addStretch()   # pushes messages toward the top

        self._scroll.setWidget(inner)
        return self._scroll

    # ---- input bar

    def _mk_input_bar(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(76)
        w.setStyleSheet("background: #080808; border-top: 1px solid #150000;")

        lay = QHBoxLayout(w)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(10)

        self._input = QLineEdit()
        self._input.setObjectName("input_field")
        self._input.setPlaceholderText("Enter command or query...")
        self._input.returnPressed.connect(self._send)
        lay.addWidget(self._input)

        self._send_btn = QPushButton("TRANSMIT")
        self._send_btn.setObjectName("send_btn")
        self._send_btn.setFixedSize(100, 46)
        self._send_btn.clicked.connect(self._send)
        lay.addWidget(self._send_btn)

        return w

    # ---- status bar

    def _mk_status_bar(self) -> QLabel:
        self._status = QLabel("● ZANDER ONLINE  —  SYSTEMS NOMINAL")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setFixedHeight(28)
        self._status.setObjectName("status_bar")
        return self._status

    # ---- divider

    def _mk_hr(self, color: str) -> QFrame:
        f = QFrame()
        f.setFixedHeight(1)
        f.setStyleSheet(f"background: {color};")
        return f

    # ================================================================ styles

    def _apply_styles(self):
        self.setStyleSheet("""
            QWidget#root, QWidget { background: #080808; }

            QScrollBar:vertical {
                background: #080808; width: 5px; border: none; margin: 0;
            }
            QScrollBar::handle:vertical {
                background: #280000; border-radius: 2px; min-height: 28px;
            }
            QScrollBar::handle:vertical:hover { background: #CC0000; }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical { height: 0; }

            QLineEdit#input_field {
                background: #0C0C0C;
                color: #DDDDDD;
                border: 1px solid #280000;
                border-radius: 3px;
                padding: 0px 14px;
                font-family: Consolas, monospace;
                font-size: 14px;
                selection-background-color: #8B0000;
            }
            QLineEdit#input_field:focus { border: 1px solid #990000; }

            QPushButton#send_btn {
                background: #990000;
                color: #EEEEEE;
                border: none;
                border-radius: 3px;
                font-family: Consolas, monospace;
                font-size: 11px;
                font-weight: bold;
                letter-spacing: 1px;
            }
            QPushButton#send_btn:hover  { background: #CC0000; }
            QPushButton#send_btn:pressed { background: #660000; }
            QPushButton#send_btn:disabled {
                background: #190000; color: #330000;
            }

            QPushButton#clear_btn {
                background: transparent;
                color: #333333;
                border: 1px solid #1A1A1A;
                border-radius: 3px;
                font-family: Consolas, monospace;
                font-size: 9px;
                letter-spacing: 1px;
            }
            QPushButton#clear_btn:hover {
                color: #990000;
                border-color: #330000;
            }

            QLabel#status_bar {
                color: #600000;
                font-family: Consolas, monospace;
                font-size: 9px;
                letter-spacing: 3px;
                background: #050505;
                border-top: 1px solid #150000;
            }
        """)

    # ================================================================ helpers

    def _add_bubble(self, text: str, is_user: bool) -> MessageBubble:
        b = MessageBubble(text, is_user)
        # Insert before the trailing stretch item
        self._chat_lay.insertWidget(self._chat_lay.count() - 1, b)
        QTimer.singleShot(40, self._scroll_to_bottom)
        return b

    def _scroll_to_bottom(self):
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _set_status(self, text: str, color: str = "#600000"):
        self._status.setText(text)
        self._status.setStyleSheet(
            f"color: {color};"
            "font-family: Consolas, monospace;"
            "font-size: 9px; letter-spacing: 3px;"
            "background: #050505;"
            "border-top: 1px solid #150000;"
        )

    def _set_wave(self, active: bool, label: str = "IDLE"):
        self.waveform.set_active(active)
        self._wave_label.setText(label)
        self._wave_label.setStyleSheet(
            f"color: {'#AA0000' if active else '#280000'};"
            "font-family: Consolas, monospace;"
            "font-size: 7px; letter-spacing: 2px; background: transparent;"
        )

    # ================================================================ logic

    def _greet(self):
        greeting = "Systems initialized. I'm ZANDER. What do you need?"
        self._add_bubble(greeting, is_user=False)
        self._set_wave(True, "SPEAKING")
        self._set_status("● ZANDER SPEAKING", "#AA0000")
        self.voice.speak(greeting, on_done=lambda: self.speaking_done_sig.emit())

    def _send(self):
        """Called when the user hits Enter or the TRANSMIT button."""
        if self._worker and self._worker.isRunning():
            return   # ignore while processing

        text = self._input.text().strip()
        if not text:
            return

        self._input.clear()
        self._add_bubble(text, is_user=True)

        # Placeholder bubble for ZANDER's streaming response
        self._live_bubble = self._add_bubble("...", is_user=False)
        self._accumulated = ""

        # Lock the UI while ZANDER thinks
        self._send_btn.setEnabled(False)
        self._set_wave(True, "PROC")
        self._set_status("● PROCESSING QUERY", "#AA0000")

        self._worker = ChatWorker(self.brain, text)
        self._worker.chunk_received.connect(self._on_chunk)
        self._worker.response_complete.connect(self._on_done)
        self._worker.error_occurred.connect(self._on_error)
        self._worker.start()

    def _on_chunk(self, chunk: str):
        """Each streamed token: append to bubble in real time."""
        self._accumulated += chunk
        if self._live_bubble:
            self._live_bubble.set_text(self._accumulated)
        self._scroll_to_bottom()

    def _on_done(self, full_response: str):
        """All tokens received — now speak the response."""
        self._send_btn.setEnabled(True)
        self._set_status("● ZANDER SPEAKING", "#AA0000")
        self._set_wave(True, "SPEAKING")
        self.voice.speak(
            full_response,
            on_done=lambda: self.speaking_done_sig.emit(),
        )

    def _on_speaking_done(self):
        """Voice playback finished — return to idle."""
        self._set_wave(False, "IDLE")
        self._set_status("● ZANDER ONLINE  —  SYSTEMS NOMINAL")

    def _on_error(self, err: str):
        self._send_btn.setEnabled(True)
        self._set_wave(False, "ERROR")
        self._set_status("● SYSTEM FAULT", "#CC3333")
        if self._live_bubble:
            self._live_bubble.set_text(f"System fault: {err}")

    def _clear(self):
        """Wipe chat and memory."""
        # Remove all MessageBubble widgets (leave the trailing stretch)
        while self._chat_lay.count() > 1:
            item = self._chat_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.brain.clear_memory()
        self._add_bubble("Memory wiped. New session initialized.", is_user=False)

    # ================================================================ lifecycle

    def closeEvent(self, event):
        self.voice.stop()
        event.accept()
