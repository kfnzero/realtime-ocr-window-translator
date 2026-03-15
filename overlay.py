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

    def show_overlay(self):
        """顯示覆蓋層並重新套用點擊穿透。"""
        self.show()
        self._apply_click_through()

    def _sync_position(self) -> bool:
        """同步覆蓋層位置到目標視窗，回傳 False 表示目標視窗已關閉/最小化。"""
        if not win32gui.IsWindow(self._hwnd):
            return False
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

    def _fit_font_size(self, text: str, box_w: float, box_h: float) -> QFont:
        """計算能塞進框體的最大字型大小。"""
        font_size = min(config.OVERLAY_MAX_FONT_SIZE, int(box_h * 0.8))
        font = QFont(config.OVERLAY_FONT_FAMILY, font_size)

        while font_size > config.OVERLAY_MIN_FONT_SIZE:
            fm = QFontMetrics(font)
            if self._vertical:
                # 垂直排列：每個字一行，寬度取單字寬，高度取總行高
                char_w = fm.horizontalAdvance("國")  # 用全形字測量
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
        """繪製翻譯文字於對應位置。"""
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
                # 垂直排列：逐字由上而下繪製，居中於框體
                fm = QFontMetrics(font)
                char_h = fm.height()
                char_w = fm.horizontalAdvance("國")
                total_h = char_h * len(translation)

                # 垂直居中起始 y，水平居中 x
                start_y = ocr_result.y - pad + (box_h - total_h) / 2
                center_x = ocr_result.x - pad + (box_w - char_w) / 2

                for j, ch in enumerate(translation):
                    cy = start_y + j * char_h
                    ch_w = fm.horizontalAdvance(ch)
                    cx = center_x + (char_w - ch_w) / 2  # 每字水平微調居中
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
        """關閉覆蓋層。"""
        self._timer.stop()
        self.close()
