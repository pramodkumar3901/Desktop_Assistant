"""What Blip asks Windows for the assistant: whether it's a good moment to speak, and a
picture of a part of the screen you chose.

Blip never records what you type. To know you're away it asks only how long it has
been since the last key or mouse movement."""

import ctypes
import os
import struct
import zlib
from ctypes import wintypes

AWAY_AFTER = 5 * 60      # seconds without a key or mouse movement
# SHQueryUserNotificationState answers: why it's a bad moment.
NOT_PRESENT, BUSY, FULL_SCREEN_GAME, PRESENTING = 1, 2, 3, 4
SEND_MAX_EDGE = 1568     # a bigger picture is shrunk before it's sent


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    ctypes.windll.kernel32.GetTickCount.restype = wintypes.DWORD
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def front_window_centre():
    """The middle of the window you're working in, or None if it's Blip's own."""
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    window = user32.GetForegroundWindow()
    if not window:
        return None
    owner, rect = wintypes.DWORD(), wintypes.RECT()
    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
    if owner.value == os.getpid() or not user32.GetWindowRect(window, ctypes.byref(rect)):
        return None
    return (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2


def notification_state():
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)):
            return 0
    except (AttributeError, OSError):
        return 0
    return state.value


def busy_reason(state=None, idle=None):
    """"away", "full screen" or "presenting" when it's a bad moment, else None."""
    state = notification_state() if state is None else state
    idle = idle_seconds() if idle is None else idle
    if state == PRESENTING:
        return "presenting"
    if state in (BUSY, FULL_SCREEN_GAME):
        return "full screen"
    if state == NOT_PRESENT or idle >= AWAY_AFTER:
        return "away"
    return None


# --- a picture of part of the screen -------------------------------------------

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def fitted(width, height, limit=SEND_MAX_EDGE):
    scale = min(1.0, limit / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def capture(x, y, width, height, limit=SEND_MAX_EDGE):
    """A PNG of that rectangle of the screen, shrunk to fit `limit`. Kept in memory."""
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    H = wintypes.HANDLE
    user32.GetDC.restype, user32.GetDC.argtypes = H, [H]
    user32.ReleaseDC.argtypes = [H, H]
    gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = H, [H]
    gdi32.CreateCompatibleBitmap.restype = H
    gdi32.CreateCompatibleBitmap.argtypes = [H, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = H, [H, H]
    gdi32.SetStretchBltMode.argtypes = [H, ctypes.c_int]
    gdi32.StretchBlt.argtypes = [H] + [ctypes.c_int] * 4 + [H] + [ctypes.c_int] * 4 + [
        wintypes.DWORD]
    gdi32.GetDIBits.argtypes = [H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wintypes.UINT]
    gdi32.DeleteObject.argtypes, gdi32.DeleteDC.argtypes = [H], [H]
    out_w, out_h = fitted(width, height, limit)
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, out_w, out_h)
    try:
        before = gdi32.SelectObject(memory, bitmap)
        gdi32.SetStretchBltMode(memory, 4)  # HALFTONE: smooth when shrinking
        SRCCOPY, CAPTUREBLT = 0x00CC0020, 0x40000000
        if not gdi32.StretchBlt(memory, 0, 0, out_w, out_h, screen, int(x), int(y),
                                int(width), int(height), SRCCOPY | CAPTUREBLT):
            raise OSError("could not copy the screen")
        gdi32.SelectObject(memory, before)
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), out_w, -out_h, 1, 32, 0)
        pixels = ctypes.create_string_buffer(out_w * out_h * 4)
        if gdi32.GetDIBits(memory, bitmap, 0, out_h, pixels, ctypes.byref(header), 0) != out_h:
            raise OSError("could not read the picture")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
    return png(out_w, out_h, pixels.raw)


def png(width, height, bgra):
    """A PNG from 32-bit blue-green-red pixels, top row first."""
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    stride = width * 3
    rows = b"".join(b"\0" + bytes(rgb[i:i + stride]) for i in range(0, len(rgb), stride))

    def chunk(name, body):
        return (struct.pack(">I", len(body)) + name + body
                + struct.pack(">I", zlib.crc32(name + body)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))
