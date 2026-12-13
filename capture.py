import ctypes
import os
from ctypes import wintypes

import numpy as np
import win32con
import win32gui
import win32process
import win32ui
from PIL import Image

from screen import COLOUR, LEVELS, STEP

PW_RENDERFULLCONTENT = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CONSOLE_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow"}
WINDOW = "window"
SCREEN = "screen"
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]])


class WindowClosed(Exception):
    pass


def make_dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


def process_name(hwnd):
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.basename(buffer.value)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def area(rect):
    left, top, right, bottom = rect
    return max(0, right - left) * max(0, bottom - top)


def open_windows():
    own = os.getpid()
    found = []

    def collect(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
            return
        if win32gui.GetClassName(hwnd) in CONSOLE_CLASSES:
            return
        if win32process.GetWindowThreadProcessId(hwnd)[1] == own:
            return
        found.append(hwnd)

    win32gui.EnumWindows(collect, None)
    return found


def describe_windows():
    return [(process_name(hwnd), win32gui.GetWindowText(hwnd)) for hwnd in open_windows()]


def find_window(text):
    wanted = text.lower()
    matches = [
        hwnd
        for hwnd in open_windows()
        if wanted in win32gui.GetWindowText(hwnd).lower() or wanted in process_name(hwnd).lower()
    ]
    if not matches:
        return None
    return max(matches, key=lambda hwnd: area(win32gui.GetWindowRect(hwnd)))


def dither_pattern(width, height):
    tiles = (-(-height // BAYER.shape[0]), -(-width // BAYER.shape[1]))
    return np.tile((BAYER + 0.5) / BAYER.size - 0.5, tiles)[:height, :width, np.newaxis]


def to_values(image, width, height, mode, dither=True):
    pixels = np.asarray(image.convert("RGB").resize((width, height), Image.BOX), dtype=np.float32)
    if mode == COLOUR:
        shifted = pixels / STEP + 0.5
        if dither:
            shifted += dither_pattern(width, height)
        levels = np.clip(np.floor(shifted), 0, LEVELS - 1).astype(np.int32)
        values = levels[..., 0] * LEVELS * LEVELS + levels[..., 1] * LEVELS + levels[..., 2]
    else:
        values = (pixels[..., 0] * 299 + pixels[..., 1] * 587 + pixels[..., 2] * 114).astype(np.int32) // 1000
    return values.tolist()


class WindowCapture:
    def __init__(self, hwnd, method=WINDOW):
        if method not in (WINDOW, SCREEN):
            raise ValueError(f"method must be {WINDOW!r} or {SCREEN!r}")
        self.hwnd = hwnd
        self.method = method

    def game_rect(self):
        left, top, right, bottom = win32gui.GetClientRect(self.hwnd)
        x, y = win32gui.ClientToScreen(self.hwnd, (left, top))
        client = (x, y, x + right - left, y + bottom - top)
        children = []

        def collect(child, _):
            if win32gui.IsWindowVisible(child):
                children.append(win32gui.GetWindowRect(child))

        try:
            win32gui.EnumChildWindows(self.hwnd, collect, None)
        except win32gui.error:
            pass
        large = [rect for rect in children if area(rect) >= area(client) // 2]
        return min(large, key=area, default=client)

    def grab(self):
        if not win32gui.IsWindow(self.hwnd):
            raise WindowClosed
        if win32gui.IsIconic(self.hwnd):
            return None
        game = self.game_rect()
        if area(game) == 0:
            return None
        if self.method == WINDOW:
            origin = win32gui.GetWindowRect(self.hwnd)
            image = self._copy(self.hwnd, origin, printing=True)
        else:
            origin = game
            image = self._copy(0, origin, printing=False)
        if image is None:
            return None
        return image.crop((game[0] - origin[0], game[1] - origin[1], game[2] - origin[0], game[3] - origin[1]))

    def _copy(self, hwnd, rect, printing):
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        if width <= 0 or height <= 0:
            return None
        window_dc = win32gui.GetWindowDC(hwnd)
        source = win32ui.CreateDCFromHandle(window_dc)
        memory = source.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        try:
            bitmap.CreateCompatibleBitmap(source, width, height)
            memory.SelectObject(bitmap)
            if printing:
                copied = ctypes.windll.user32.PrintWindow(hwnd, memory.GetSafeHdc(), PW_RENDERFULLCONTENT)
            else:
                memory.BitBlt((0, 0), (width, height), source, (rect[0], rect[1]), win32con.SRCCOPY)
                copied = True
            if not copied:
                return None
            bits = bitmap.GetBitmapBits(True)
            return Image.frombuffer("RGB", (width, height), bits, "raw", "BGRX", 0, 1)
        finally:
            win32gui.DeleteObject(bitmap.GetHandle())
            memory.DeleteDC()
            source.DeleteDC()
            win32gui.ReleaseDC(hwnd, window_dc)
