"""右下角翻譯中載入動畫"""

import ctypes
import math

import win32con

from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen, QFont
from PyQt6.QtWidgets import QWidget, QApplication

import config


class SpinnerWidget(QWidget):
    """右下角浮動的載入動畫，顯示翻譯進度。"""

    def __init__(self):
        super().__init__()
        self._angle = 0
        self._message = "翻譯中"

        size = config.SPINNER_SIZE * 3
        self.setFixedSize(size, size)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def show_spinner(self, message: str = "翻譯中"):
        self._message = message
        self._angle = 0
        self._move_to_bottom_right()
        self.show()

        # 點擊穿透
        hwnd = int(self.winId())
        ex_style = ctypes.windll.user32.GetWindowLongW(hwnd, win32con.GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, win32con.GWL_EXSTYLE,
            ex_style | win32con.WS_EX_TRANSPARENT | win32con.WS_EX_LAYERED,
        )
        self._timer.start(50)

    def hide_spinner(self):
        self._timer.stop()
        self.hide()

    def set_message(self, message: str):
        self._message = message
        self.update()

    def _move_to_bottom_right(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            margin = config.SPINNER_MARGIN
            x = geo.right() - self.width() - margin
            y = geo.bottom() - self.height() - margin
            self.move(x, y)

    def _tick(self):
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 - 12

        # 背景圓角矩形
        bg = QRectF(0, 0, w, h)
        painter.setBrush(QColor(0, 0, 0, 200))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(bg, 12, 12)

        # 旋轉弧線
        arc_size = config.SPINNER_SIZE
        arc_rect = QRectF(cx - arc_size / 2, cy - arc_size / 2, arc_size, arc_size)
        pen = QPen(QColor(100, 180, 255), 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(arc_rect, int(self._angle * 16), int(270 * 16))

        # 文字
        painter.setPen(QColor(255, 255, 255))
        font = QFont(config.OVERLAY_FONT_FAMILY, 11)
        painter.setFont(font)
        text_rect = QRectF(0, cy + arc_size / 2 + 4, w, 24)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self._message)

        painter.end()
