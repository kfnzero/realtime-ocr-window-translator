"""視窗列舉與截圖"""

import ctypes
import ctypes.wintypes
import logging
from typing import Optional

import mss
import win32gui
import win32con
from PIL import Image

log = logging.getLogger("translator")


dwmapi = ctypes.windll.dwmapi


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def enum_visible_windows() -> list[tuple[int, str]]:
    """列舉所有可見且有標題的視窗，回傳 (hwnd, title) 清單。"""
    results = []

    def callback(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return True
        # 過濾最小化視窗
        if win32gui.IsIconic(hwnd):
            return True
        # 過濾工具視窗（如工作列）
        ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        if ex_style & win32con.WS_EX_TOOLWINDOW:
            return True
        results.append((hwnd, title))
        return True

    win32gui.EnumWindows(callback, None)
    return results


def get_window_rect(hwnd: int) -> Optional[tuple[int, int, int, int]]:
    """使用 DwmGetWindowAttribute 取得視窗精確矩形 (left, top, right, bottom)。"""
    rect = RECT()
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(rect),
        ctypes.sizeof(rect),
    )
    if hr != 0:
        # fallback to GetWindowRect
        r = win32gui.GetWindowRect(hwnd)
        return r
    return (rect.left, rect.top, rect.right, rect.bottom)


def capture_window(hwnd: int) -> Optional[Image.Image]:
    """截取指定視窗的畫面，回傳 PIL.Image。"""
    rect = get_window_rect(hwnd)
    if rect is None:
        return None

    left, top, right, bottom = rect
    width = right - left
    height = bottom - top
    log.info("視窗矩形: left=%d top=%d right=%d bottom=%d (%dx%d)",
             left, top, right, bottom, width, height)
    if width <= 0 or height <= 0:
        return None

    with mss.mss() as sct:
        monitor = {"left": left, "top": top, "width": width, "height": height}
        screenshot = sct.grab(monitor)
        img = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

    # 儲存截圖供 debug
    debug_path = "debug_capture.png"
    img.save(debug_path)
    log.info("截圖已儲存: %s (%dx%d)", debug_path, img.width, img.height)

    return img
