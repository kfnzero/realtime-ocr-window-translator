"""入口點 + 主視窗 UI"""

import ctypes
import logging
import os
import sys
import traceback

# DPI 感知設定 — 必須在所有 Qt import 之前
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"

# PyTorch 必須在 PyQt6 之前載入
import torch  # noqa: F401

import keyboard
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QMainWindow,
    QPushButton,
    QRadioButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

import config

# 確保 debug 目錄存在
os.makedirs(config.DEBUG_DIR, exist_ok=True)

# logging — 同時輸出到 console 和 debug 目錄下的日誌檔
log = logging.getLogger("translator")
log.setLevel(logging.DEBUG)
_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
_ch = logging.StreamHandler(sys.stderr)
_ch.setFormatter(_fmt)
log.addHandler(_ch)
_fh = logging.FileHandler(
    os.path.join(config.DEBUG_DIR, "translator.log"), encoding="utf-8"
)
_fh.setFormatter(_fmt)
log.addHandler(_fh)

from capture import capture_window, enum_visible_windows, get_foreground_window
from ocr_engine import OcrEngine
from overlay import OverlayWidget
from spinner import SpinnerWidget
from translator import detect_content_area, translate_batch


class HotkeyEdit(QWidget):
    """快捷鍵輸入元件：顯示目前快捷鍵 + 錄製按鈕。"""
    changed = pyqtSignal(str)

    def __init__(self, label: str, default_hotkey: str):
        super().__init__()
        self._hotkey = default_hotkey
        self._recording = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(label))

        self._display = QLabel(default_hotkey)
        self._display.setStyleSheet(
            "border: 1px solid gray; padding: 2px 8px; min-width: 120px;"
        )
        layout.addWidget(self._display)

        self._btn = QPushButton("設定")
        self._btn.setFixedWidth(50)
        self._btn.clicked.connect(self._toggle_record)
        layout.addWidget(self._btn)
        layout.addStretch()

    @property
    def hotkey(self) -> str:
        return self._hotkey

    def _toggle_record(self):
        if self._recording:
            self._stop_record()
        else:
            self._start_record()

    def _start_record(self):
        self._recording = True
        self._btn.setText("完成")
        self._display.setText("請按下快捷鍵...")
        self._display.setStyleSheet(
            "border: 2px solid #4a9eff; padding: 2px 8px; min-width: 120px;"
        )
        keyboard.hook(self._on_key)

    def _on_key(self, event):
        """錄製快捷鍵：等待按鍵放開時組合成字串。"""
        if event.event_type != "up":
            return
        # 取得目前按下的所有修飾鍵 + 該鍵
        modifiers = []
        if keyboard.is_pressed("ctrl"):
            modifiers.append("ctrl")
        if keyboard.is_pressed("alt"):
            modifiers.append("alt")
        if keyboard.is_pressed("shift"):
            modifiers.append("shift")

        key_name = event.name.lower()
        if key_name in ("ctrl", "alt", "shift", "control", "left ctrl", "right ctrl",
                         "left alt", "right alt", "left shift", "right shift"):
            return  # 只按了修飾鍵，等待實際鍵

        parts = modifiers + [key_name]
        hotkey = "+".join(parts)

        self._hotkey = hotkey
        self._display.setText(hotkey)
        self._stop_record()
        self.changed.emit(hotkey)

    def _stop_record(self):
        self._recording = False
        self._btn.setText("設定")
        self._display.setStyleSheet(
            "border: 1px solid gray; padding: 2px 8px; min-width: 120px;"
        )
        keyboard.unhook(self._on_key)


class TranslateWorker(QThread):
    """在背景執行截圖 → CRAFT偵測 → MangaOCR辨識 → Claude翻譯。"""

    finished = pyqtSignal(int, list, list)
    error = pyqtSignal(str)
    status_update = pyqtSignal(str)

    def __init__(self, hwnd: int, ocr_engine: OcrEngine, smart_crop: bool = True):
        super().__init__()
        self._hwnd = hwnd
        self._ocr_engine = ocr_engine
        self._smart_crop = smart_crop

    def run(self):
        try:
            from datetime import datetime
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")

            log.info("開始截圖 hwnd=%s", self._hwnd)
            self.status_update.emit("截圖中...")
            image = capture_window(self._hwnd)
            if image is None:
                msg = "截圖失敗，視窗可能已關閉或最小化"
                log.warning(msg)
                self.error.emit(msg)
                return

            capture_path = os.path.join(config.DEBUG_DIR, f"{ts}_capture.png")
            image.save(capture_path)
            log.info("截圖已儲存: %s (%dx%d)", capture_path, image.width, image.height)

            # 智慧裁切：讓 Claude 判斷主要內容區域，裁切掉瀏覽器 UI
            crop_offset_x, crop_offset_y = 0, 0
            area = None
            if self._smart_crop:
                self.status_update.emit("分析內容區域...")
                area = detect_content_area(capture_path, image.width, image.height)
            if area:
                cx, cy, cw, ch = area
                log.info("內容區域: x=%d y=%d w=%d h=%d", cx, cy, cw, ch)
                cropped = image.crop((cx, cy, cx + cw, cy + ch))
                crop_path = os.path.join(config.DEBUG_DIR, f"{ts}_cropped.png")
                cropped.save(crop_path)
                log.info("裁切後圖片: %s (%dx%d)", crop_path, cropped.width, cropped.height)
                crop_offset_x, crop_offset_y = cx, cy
                image = cropped
            else:
                log.info("使用完整截圖（未偵測到需裁切的區域）")

            self.status_update.emit("文字偵測+辨識中...")
            ocr_results = self._ocr_engine.recognize(image)

            # 將裁切後的座標補回原始截圖座標系
            if crop_offset_x or crop_offset_y:
                for r in ocr_results:
                    r.x += crop_offset_x
                    r.y += crop_offset_y
            if not ocr_results:
                msg = "未偵測到任何文字"
                log.warning(msg)
                self.error.emit(msg)
                return

            log.info("辨識到 %d 段文字", len(ocr_results))
            self._save_debug(image, ocr_results, ts)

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
    def _save_debug(image, ocr_results, timestamp: str):
        from PIL import ImageDraw
        debug_img = image.copy()
        draw = ImageDraw.Draw(debug_img)
        for i, r in enumerate(ocr_results):
            draw.rectangle([r.x, r.y, r.x + r.w, r.y + r.h], outline="red", width=2)
            draw.text((r.x, r.y - 14), f"[{i}] {r.text}", fill="red")
        ocr_path = os.path.join(config.DEBUG_DIR, f"{timestamp}_ocr.png")
        debug_img.save(ocr_path)
        log.info("OCR debug 圖已儲存: %s", ocr_path)


class MainWindow(QMainWindow):
    """主視窗"""

    _trigger_translate = pyqtSignal()
    _trigger_toggle = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._ocr_engine = OcrEngine()
        self._overlay: OverlayWidget | None = None
        self._worker: TranslateWorker | None = None
        self._spinner = SpinnerWidget()
        self._windows: list[tuple[int, str]] = []
        self._hotkey_ids: list = []  # 用來追蹤已註冊的快捷鍵

        self._init_ui()
        self._register_hotkeys()

    def _init_ui(self):
        self.setWindowTitle("即時螢幕翻譯工具")
        self.setMinimumWidth(500)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # === 快捷鍵設定 ===
        hotkey_group = QGroupBox("快捷鍵")
        hotkey_layout = QVBoxLayout(hotkey_group)

        self._hk_translate = HotkeyEdit(
            "擷取翻譯：", config.DEFAULT_HOTKEY_TRANSLATE
        )
        self._hk_translate.changed.connect(self._on_hotkey_changed)
        hotkey_layout.addWidget(self._hk_translate)

        self._hk_toggle = HotkeyEdit(
            "顯示/隱藏：", config.DEFAULT_HOTKEY_TOGGLE
        )
        self._hk_toggle.changed.connect(self._on_hotkey_changed)
        hotkey_layout.addWidget(self._hk_toggle)

        layout.addWidget(hotkey_group)

        # === 視窗選擇模式 ===
        mode_row = QHBoxLayout()
        self._chk_auto_focus = QCheckBox("自動追蹤前景視窗")
        self._chk_auto_focus.setChecked(True)
        self._chk_auto_focus.toggled.connect(self._on_mode_changed)
        mode_row.addWidget(self._chk_auto_focus)

        self._chk_smart_crop = QCheckBox("智慧裁切（自動排除瀏覽器 UI）")
        self._chk_smart_crop.setChecked(True)
        mode_row.addWidget(self._chk_smart_crop)

        mode_row.addStretch()
        layout.addLayout(mode_row)

        # === 指定視窗選擇列 ===
        self._window_row = QWidget()
        row = QHBoxLayout(self._window_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("目標視窗："))

        self._combo = QComboBox()
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._combo.setMinimumWidth(300)
        row.addWidget(self._combo, stretch=1)

        btn_refresh = QPushButton("重新整理")
        btn_refresh.clicked.connect(self._refresh_windows)
        row.addWidget(btn_refresh)

        layout.addWidget(self._window_row)
        self._window_row.setVisible(False)

        # === 文字方向 ===
        dir_row = QHBoxLayout()
        dir_row.addWidget(QLabel("文字方向："))
        self._radio_vertical = QRadioButton("垂直")
        self._radio_horizontal = QRadioButton("水平")
        self._radio_vertical.setChecked(True)
        dir_group = QButtonGroup(self)
        dir_group.addButton(self._radio_vertical)
        dir_group.addButton(self._radio_horizontal)
        dir_row.addWidget(self._radio_vertical)
        dir_row.addWidget(self._radio_horizontal)
        dir_row.addStretch()
        layout.addLayout(dir_row)

        # 狀態列
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)
        self._statusbar.showMessage("就緒")

    # --- 快捷鍵管理 ---

    def _register_hotkeys(self):
        self._trigger_translate.connect(self._on_translate_triggered)
        self._trigger_toggle.connect(self._on_toggle_overlay)
        self._bind_hotkeys()

    def _bind_hotkeys(self):
        """綁定快捷鍵（先解除舊的再重新綁定）。"""
        for hk_id in self._hotkey_ids:
            keyboard.remove_hotkey(hk_id)
        self._hotkey_ids.clear()

        hk1 = keyboard.add_hotkey(
            self._hk_translate.hotkey,
            lambda: self._trigger_translate.emit(),
        )
        hk2 = keyboard.add_hotkey(
            self._hk_toggle.hotkey,
            lambda: self._trigger_toggle.emit(),
        )
        self._hotkey_ids.extend([hk1, hk2])
        log.info("快捷鍵已綁定: 翻譯=%s, 顯示/隱藏=%s",
                 self._hk_translate.hotkey, self._hk_toggle.hotkey)

    def _on_hotkey_changed(self, _hotkey: str):
        self._bind_hotkeys()

    # --- 視窗選擇 ---

    def _on_mode_changed(self, auto_focus: bool):
        self._window_row.setVisible(not auto_focus)
        if not auto_focus:
            self._refresh_windows()

    def _refresh_windows(self):
        self._windows = enum_visible_windows()
        self._combo.clear()
        my_hwnd = int(self.winId()) if self.isVisible() else 0
        for hwnd, title in self._windows:
            if hwnd == my_hwnd:
                continue
            display = f"[{hwnd}] {title[:60]}"
            self._combo.addItem(display, userData=hwnd)

    def _get_target_hwnd(self) -> int | None:
        if self._chk_auto_focus.isChecked():
            result = get_foreground_window()
            if result is None:
                self._statusbar.showMessage("無法取得前景視窗")
                return None
            hwnd, title = result
            if hwnd == int(self.winId()):
                self._statusbar.showMessage("前景視窗是本程式，請先切換到目標視窗")
                return None
            log.info("自動追蹤前景視窗: [%d] %s", hwnd, title)
            return hwnd
        else:
            hwnd = self._combo.currentData()
            if hwnd is None:
                self._statusbar.showMessage("請先選擇目標視窗")
            return hwnd

    @property
    def text_vertical(self) -> bool:
        return self._radio_vertical.isChecked()

    # --- 翻譯流程 ---

    def _on_translate_triggered(self):
        # 若正在翻譯中，忽略
        if self._worker is not None and self._worker.isRunning():
            return

        # 關閉舊覆蓋層
        self._close_overlay()

        hwnd = self._get_target_hwnd()
        if hwnd is None:
            return

        # 顯示載入動畫
        self._spinner.show_spinner("截圖中...")

        self._worker = TranslateWorker(
            hwnd, self._ocr_engine,
            smart_crop=self._chk_smart_crop.isChecked(),
        )
        self._worker.finished.connect(self._on_translate_done)
        self._worker.error.connect(self._on_translate_error)
        self._worker.status_update.connect(self._on_status_update)
        self._worker.start()

    def _on_status_update(self, msg: str):
        self._statusbar.showMessage(msg)
        self._spinner.set_message(msg)

    def _on_translate_done(self, hwnd: int, ocr_results: list, translations: list):
        self._spinner.hide_spinner()
        self._close_overlay()
        self._overlay = OverlayWidget(
            hwnd, ocr_results, translations, vertical=self.text_vertical
        )
        self._statusbar.showMessage(f"翻譯完成，顯示 {len(translations)} 段翻譯")

    def _on_translate_error(self, msg: str):
        self._spinner.hide_spinner()
        log.error(msg)
        self._statusbar.showMessage(msg)

    # --- 覆蓋層顯示/隱藏 ---

    def _on_toggle_overlay(self):
        """Toggle 覆蓋層的 visible flag。"""
        if self._overlay is None:
            return
        new_state = not self._overlay.visible_flag
        self._overlay.set_visible_flag(new_state)
        self._statusbar.showMessage(
            "覆蓋層已顯示" if new_state else "覆蓋層已隱藏"
        )

    def _close_overlay(self):
        if self._overlay is not None:
            self._overlay.close_overlay()
            self._overlay = None

    def closeEvent(self, event):
        self._spinner.hide_spinner()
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
