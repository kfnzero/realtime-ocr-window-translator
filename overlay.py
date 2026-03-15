"""透明覆蓋層視窗"""

import ctypes

import win32con
import win32gui

from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

import config
from ocr_engine import OcrResult


class OverlayWidget(QWidget):
    """透明點擊穿透的覆蓋層，顯示翻譯結果於對應位置。"""

    def __init__(self, hwnd: int, ocr_results: list[OcrResult], translations: list[str]):
        super().__init__()
        self._hwnd = hwnd
        self._ocr_results = ocr_results
        self._translations = translations

        self._setup_window()
        self._setup_tracking_timer()

    def _setup_window(self):
        """設定無邊框 + 置頂 + 透明背景 + 點擊穿透。"""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        # 初始位置與大小
        self._sync_position()
        self.show()

        # 設定點擊穿透 (Win32)
        hwnd_overlay = int(self.winId())
        ex_style = ctypes.windll.user32.GetWindowLongW(hwnd_overlay, win32con.GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd_overlay,
            win32con.GWL_EXSTYLE,
            ex_style | win32con.WS_EX_TRANSPARENT | win32con.WS_EX_LAYERED,
        )

    def _sync_position(self) -> bool:
        """同步覆蓋層位置到目標視窗，回傳 False 表示目標視窗已關閉/最小化。"""
        if not win32gui.IsWindow(self._hwnd):
            return False
        if win32gui.IsIconic(self._hwnd):
            self.hide()
            return True

        from capture import get_window_rect
        rect = get_window_rect(self._hwnd)
        if rect is None:
            return False

        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        if width <= 0 or height <= 0:
            return False

        self.setGeometry(left, top, width, height)
        if not self.isVisible():
            self.show()
        return True

    def _setup_tracking_timer(self):
        """每 100ms 追蹤目標視窗。"""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_track)
        self._timer.start(config.OVERLAY_TRACK_INTERVAL)

    def _on_track(self):
        if not self._sync_position():
            self.close()

    def paintEvent(self, event):
        """繪製翻譯文字於對應位置。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        bg_color = QColor(*config.OVERLAY_BG_COLOR)
        text_color = QColor(*config.OVERLAY_TEXT_COLOR)
        pen = QPen(text_color)
        painter.setPen(pen)

        for ocr_result, translation in zip(self._ocr_results, self._translations):
            if not translation:
                continue

            # 自適應字型大小
            font_size = max(
                config.OVERLAY_MIN_FONT_SIZE,
                min(config.OVERLAY_MAX_FONT_SIZE, int(ocr_result.h * 0.8)),
            )
            font = QFont(config.OVERLAY_FONT_FAMILY, font_size)
            painter.setFont(font)

            # 繪製半透明背景
            pad = config.OVERLAY_PADDING
            rect = QRectF(
                ocr_result.x - pad, ocr_result.y - pad,
                ocr_result.w + pad * 2, ocr_result.h + pad * 2,
            )
            painter.fillRect(rect, bg_color)

            # 繪製翻譯文字
            painter.setPen(pen)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, translation)

        painter.end()

    def close_overlay(self):
        """關閉覆蓋層。"""
        self._timer.stop()
        self.close()
