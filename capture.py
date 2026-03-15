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
        r = win32gui.GetWindowRect(hwnd)
        return r
    return (rect.left, rect.top, rect.right, rect.bottom)


def get_client_rect(hwnd: int) -> Optional[tuple[int, int, int, int]]:
    """取得視窗客戶區域（不含標題列和邊框）的螢幕座標。"""
    try:
        # GetClientRect 回傳相對於客戶區域的座標 (0, 0, w, h)
        cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
        # ClientToScreen 轉換左上角為螢幕座標
        left, top = win32gui.ClientToScreen(hwnd, (cl, ct))
        right, bottom = win32gui.ClientToScreen(hwnd, (cr, cb))
        return (left, top, right, bottom)
    except Exception:
        return get_window_rect(hwnd)


def get_foreground_window() -> Optional[tuple[int, str]]:
    """取得目前前景視窗的 (hwnd, title)，排除自身工具視窗。"""
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd or not win32gui.IsWindow(hwnd):
        return None
    title = win32gui.GetWindowText(hwnd)
    if not title:
        return None
    return (hwnd, title)


def capture_window(hwnd: int) -> Optional[Image.Image]:
    """截取指定視窗的客戶區域（不含標題列），回傳 PIL.Image。"""
    rect = get_client_rect(hwnd)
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

    return img
