"""透明覆蓋層視窗"""

import ctypes

import win32con
import win32gui

from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QWidget

import config
from ocr_engine import OcrResult


class OverlayWidget(QWidget):
    """透明點擊穿透的覆蓋層，顯示翻譯結果於對應位置。"""

    def __init__(
        self,
        hwnd: int,
        ocr_results: list[OcrResult],
        translations: list[str],
        vertical: bool = True,
    ):
        super().__init__()
        self._hwnd = hwnd
        self._ocr_results = ocr_results
        self._translations = translations
        self._vertical = vertical
        self._visible_flag = True  # 控制是否顯示覆蓋層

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

        self._sync_position()
        self.show()
        self._apply_click_through()

    def _apply_click_through(self):
        """設定點擊穿透 (Win32)，每次 show 後都需要重新套用。"""
        hwnd_overlay = int(self.winId())
        ex_style = ctypes.windll.user32.GetWindowLongW(hwnd_overlay, win32con.GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd_overlay,
            win32con.GWL_EXSTYLE,
            ex_style | win32con.WS_EX_TRANSPARENT | win32con.WS_EX_LAYERED,
        )

    @property
    def visible_flag(self) -> bool:
        return self._visible_flag

    def set_visible_flag(self, visible: bool):
        """設定顯示/隱藏 flag，實際控制覆蓋層可見性。"""
        self._visible_flag = visible
        if visible:
            self.show()
            self._apply_click_through()
        else:
            self.hide()

    def _sync_position(self) -> bool:
        """同步覆蓋層位置到目標視窗，回傳 False 表示目標視窗已關閉。"""
        if not win32gui.IsWindow(self._hwnd):
            return False

        # 最小化時隱藏，但不改變 flag
        if win32gui.IsIconic(self._hwnd):
            self.hide()
            return True

        from capture import get_client_rect
        rect = get_client_rect(self._hwnd)
        if rect is None:
            return False

        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        if width <= 0 or height <= 0:
            return False

        self.setGeometry(left, top, width, height)

        # 只有 flag 為 True 且視窗未最小化時才顯示
        if self._visible_flag and not self.isVisible():
            self.show()
            self._apply_click_through()

        return True

    def _setup_tracking_timer(self):
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_track)
        self._timer.start(config.OVERLAY_TRACK_INTERVAL)

    def _on_track(self):
        if not self._sync_position():
            self.close()

    def _fit_font_size(self, text: str, box_w: float, box_h: float) -> QFont:
        font_size = min(config.OVERLAY_MAX_FONT_SIZE, int(box_h * 0.8))
        font = QFont(config.OVERLAY_FONT_FAMILY, font_size)

        while font_size > config.OVERLAY_MIN_FONT_SIZE:
            fm = QFontMetrics(font)
            if self._vertical:
                char_w = fm.horizontalAdvance("國")
                char_h = fm.height()
                total_h = char_h * len(text)
                if char_w <= box_w and total_h <= box_h:
                    break
            else:
                text_rect = fm.boundingRect(
                    0, 0, int(box_w), int(box_h),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    text,
                )
                if text_rect.width() <= box_w and text_rect.height() <= box_h:
                    break
            font_size -= 1
            font = QFont(config.OVERLAY_FONT_FAMILY, font_size)

        return font

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        bg_color = QColor(*config.OVERLAY_BG_COLOR)
        text_color = QColor(*config.OVERLAY_TEXT_COLOR)
        pen = QPen(text_color)

        for ocr_result, translation in zip(self._ocr_results, self._translations):
            if not translation:
                continue

            pad = config.OVERLAY_PADDING
            box_w = ocr_result.w + pad * 2
            box_h = ocr_result.h + pad * 2

            font = self._fit_font_size(translation, box_w, box_h)
            painter.setFont(font)

            rect = QRectF(
                ocr_result.x - pad, ocr_result.y - pad,
                box_w, box_h,
            )
            painter.fillRect(rect, bg_color)
            painter.setPen(pen)

            if self._vertical:
                fm = QFontMetrics(font)
                char_h = fm.height()
                char_w = fm.horizontalAdvance("國")
                total_h = char_h * len(translation)

                start_y = ocr_result.y - pad + (box_h - total_h) / 2
                center_x = ocr_result.x - pad + (box_w - char_w) / 2

                for j, ch in enumerate(translation):
                    cy = start_y + j * char_h
                    ch_w = fm.horizontalAdvance(ch)
                    cx = center_x + (char_w - ch_w) / 2
                    painter.drawText(QRectF(cx, cy, char_w, char_h),
                                     Qt.AlignmentFlag.AlignCenter, ch)
            else:
                painter.drawText(
                    rect,
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    translation,
                )

        painter.end()

    def close_overlay(self):
        self._timer.stop()
        self.close()
