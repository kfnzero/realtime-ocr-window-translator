"""入口點 + 主視窗 UI"""

import ctypes
import logging
import sys
import traceback

# DPI 感知設定 — 必須在所有 Qt import 之前
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# PyTorch 必須在 PyQt6 之前載入，否則 DLL 搜尋路徑衝突導致 c10.dll 載入失敗
import torch  # noqa: F401

import keyboard
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

import config

# 設定 logging：同時輸出到 console 和日誌檔
log = logging.getLogger("translator")
log.setLevel(logging.DEBUG)
_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
_ch = logging.StreamHandler(sys.stderr)
_ch.setFormatter(_fmt)
log.addHandler(_ch)
_fh = logging.FileHandler("translator.log", encoding="utf-8")
_fh.setFormatter(_fmt)
log.addHandler(_fh)

from capture import capture_window, enum_visible_windows
from ocr_engine import OcrEngine
from overlay import OverlayWidget
from translator import translate_batch

CAPTURE_PATH = "debug_capture.png"


class TranslateWorker(QThread):
    """在背景執行截圖 → CRAFT偵測 → MangaOCR辨識 → Claude翻譯。"""

    finished = pyqtSignal(int, list, list)  # hwnd, ocr_results, translations
    error = pyqtSignal(str)
    status_update = pyqtSignal(str)

    def __init__(self, hwnd: int, ocr_engine: OcrEngine):
        super().__init__()
        self._hwnd = hwnd
        self._ocr_engine = ocr_engine

    def run(self):
        try:
            # 1. 截圖
            log.info("開始截圖 hwnd=%s", self._hwnd)
            self.status_update.emit("截圖中...")
            image = capture_window(self._hwnd)
            if image is None:
                msg = "截圖失敗，視窗可能已關閉或最小化"
                log.warning(msg)
                self.error.emit(msg)
                return

            image.save(CAPTURE_PATH)
            log.info("截圖已儲存: %s (%dx%d)", CAPTURE_PATH, image.width, image.height)

            # 2. CRAFT 偵測 + MangaOCR 辨識
            self.status_update.emit("文字偵測+辨識中...")
            ocr_results = self._ocr_engine.recognize(image)
            if not ocr_results:
                msg = "未偵測到任何文字"
                log.warning(msg)
                self.error.emit(msg)
                return

            log.info("辨識到 %d 段文字", len(ocr_results))
            self._save_debug(image, ocr_results)

            # 3. Claude 翻譯
            texts = [r.text for r in ocr_results]
            self.status_update.emit(f"翻譯 {len(texts)} 段文字中...")
            log.info("開始翻譯 %d 段文字", len(texts))
            translations = translate_batch(texts)
            log.info("翻譯完成")
            for i, (src, dst) in enumerate(zip(texts, translations)):
                log.debug("  [%d] %s → %s", i, src, dst)

            self.finished.emit(self._hwnd, ocr_results, translations)

        except Exception as e:
            msg = f"錯誤：{e}"
            log.error("%s\n%s", msg, traceback.format_exc())
            self.error.emit(msg)

    @staticmethod
    def _save_debug(image, ocr_results):
        """在截圖上繪製偵測結果並儲存。"""
        from PIL import ImageDraw
        debug_img = image.copy()
        draw = ImageDraw.Draw(debug_img)
        for i, r in enumerate(ocr_results):
            draw.rectangle([r.x, r.y, r.x + r.w, r.y + r.h], outline="red", width=2)
            draw.text((r.x, r.y - 14), f"[{i}] {r.text}", fill="red")
        debug_img.save("debug_ocr.png")
        log.info("OCR debug 圖已儲存: debug_ocr.png")


class MainWindow(QMainWindow):
    """主視窗：視窗選擇 + 狀態列。"""

    _trigger_translate = pyqtSignal()
    _trigger_close_overlay = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._ocr_engine = OcrEngine()
        self._overlay: OverlayWidget | None = None
        self._worker: TranslateWorker | None = None
        self._windows: list[tuple[int, str]] = []

        self._init_ui()
        self._register_hotkeys()

    def _init_ui(self):
        self.setWindowTitle("即時螢幕翻譯工具")
        self.setMinimumWidth(450)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # 視窗選擇列
        row = QHBoxLayout()
        row.addWidget(QLabel("目標視窗："))

        self._combo = QComboBox()
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._combo.setMinimumWidth(300)
        row.addWidget(self._combo, stretch=1)

        btn_refresh = QPushButton("重新整理")
        btn_refresh.clicked.connect(self._refresh_windows)
        row.addWidget(btn_refresh)

        layout.addLayout(row)

        # 說明
        hint = QLabel(
            f"快捷鍵：{config.HOTKEY_TRANSLATE} 翻譯 / "
            f"{config.HOTKEY_CLOSE_OVERLAY} 關閉覆蓋層"
        )
        hint.setStyleSheet("color: gray; font-size: 12px;")
        layout.addWidget(hint)

        # 狀態列
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)
        self._statusbar.showMessage("就緒")

    def _refresh_windows(self):
        self._windows = enum_visible_windows()
        self._combo.clear()
        my_hwnd = int(self.winId()) if self.isVisible() else 0
        for hwnd, title in self._windows:
            if hwnd == my_hwnd:
                continue
            display = f"[{hwnd}] {title[:60]}"
            self._combo.addItem(display, userData=hwnd)

    def _register_hotkeys(self):
        self._trigger_translate.connect(self._on_translate_triggered)
        self._trigger_close_overlay.connect(self._close_overlay)
        keyboard.add_hotkey(config.HOTKEY_TRANSLATE, self._on_hotkey_translate)
        keyboard.add_hotkey(config.HOTKEY_CLOSE_OVERLAY, lambda: self._trigger_close_overlay.emit())

    def _on_hotkey_translate(self):
        self._trigger_translate.emit()

    def _on_translate_triggered(self):
        if self._overlay is not None:
            self._close_overlay()
            return

        hwnd = self._combo.currentData()
        if hwnd is None:
            self._statusbar.showMessage("請先選擇目標視窗")
            return

        if self._worker is not None and self._worker.isRunning():
            return

        self._worker = TranslateWorker(hwnd, self._ocr_engine)
        self._worker.finished.connect(self._on_translate_done)
        self._worker.error.connect(self._on_translate_error)
        self._worker.status_update.connect(self._statusbar.showMessage)
        self._worker.start()

    def _on_translate_done(self, hwnd: int, ocr_results: list, translations: list):
        self._close_overlay()
        self._overlay = OverlayWidget(hwnd, ocr_results, translations)
        self._statusbar.showMessage(f"翻譯完成，顯示 {len(translations)} 段翻譯")

    def _on_translate_error(self, msg: str):
        log.error(msg)
        self._statusbar.showMessage(msg)

    def _close_overlay(self):
        if self._overlay is not None:
            self._overlay.close_overlay()
            self._overlay = None
            self._statusbar.showMessage("覆蓋層已關閉")

    def closeEvent(self, event):
        self._close_overlay()
        self._ocr_engine.cleanup()
        keyboard.unhook_all()
        event.accept()


def main():
    log.info("程式啟動")
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
