"""Where the typing cursor is on the screen, so Blip can keep out of its way.

Only the cursor's position is asked of Windows: never what you type or what's in the
window. Two ways of asking, because apps answer differently: the classic Windows
caret, and the accessibility caret that browsers and apps built on them report.
Some apps report neither.
"""

import ctypes
import os
import threading
import time
from ctypes import wintypes

POLL = 0.15             # seconds between looks
OBJID_CARET = 0xFFFFFFF8
STATE_INVISIBLE = 0x8000


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT)]


class GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                ("d", ctypes.c_ubyte * 8)]


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                ("value", ctypes.c_longlong), ("extra", ctypes.c_void_p)]


IID_IACCESSIBLE = GUID(0x618736E0, 0x3C3D, 0x11CF,
                       (ctypes.c_ubyte * 8)(0x81, 0x0C, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71))
VT_I4 = 3
# Places in IAccessible's table of functions.
RELEASE, ACC_STATE, ACC_LOCATION = 2, 14, 22

# Private copies of the libraries, so these declarations can't clash with Blip's own.
user32 = ctypes.WinDLL("user32")
oleacc = ctypes.WinDLL("oleacc")
ole32 = ctypes.WinDLL("ole32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
oleacc.AccessibleObjectFromWindow.argtypes = [
    wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
oleacc.AccessibleObjectFromWindow.restype = ctypes.c_long


def method(obj, index, *argtypes):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    kind = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return lambda *args: kind(table[index])(obj, *args)


def classic_caret(info):
    """The caret Windows itself draws: (left, top, right, bottom), or None."""
    r = info.rcCaret
    if not info.hwndCaret or r.bottom <= r.top:
        return None
    corner = wintypes.POINT(r.left, r.top)
    if not user32.ClientToScreen(info.hwndCaret, ctypes.byref(corner)):
        return None
    return (corner.x, corner.y, corner.x + max(1, r.right - r.left),
            corner.y + r.bottom - r.top)


def accessible_caret(window):
    """The caret an app reports to screen magnifiers and the like, or None."""
    obj = ctypes.c_void_p()
    if oleacc.AccessibleObjectFromWindow(window, OBJID_CARET,
                                         ctypes.byref(IID_IACCESSIBLE),
                                         ctypes.byref(obj)) != 0 or not obj:
        return None
    try:
        itself = VARIANT(VT_I4)
        state = VARIANT()
        got = method(obj, ACC_STATE, VARIANT, ctypes.POINTER(VARIANT))(
            itself, ctypes.byref(state))
        if got == 0 and state.vt == VT_I4 and state.value & STATE_INVISIBLE:
            return None
        x, y, w, h = (ctypes.c_long() for _ in range(4))
        pointer = ctypes.POINTER(ctypes.c_long)
        got = method(obj, ACC_LOCATION, pointer, pointer, pointer, pointer, VARIANT)(
            ctypes.byref(x), ctypes.byref(y), ctypes.byref(w), ctypes.byref(h), itself)
        if got != 0 or h.value <= 0 or (x.value == 0 and y.value == 0):
            return None
        return (x.value, y.value, x.value + max(1, w.value), y.value + h.value)
    finally:
        method(obj, RELEASE)()


def find_caret():
    """The typing cursor in the window you're using, other than Blip's own."""
    window = user32.GetForegroundWindow()
    if not window:
        return None
    process = wintypes.DWORD()
    thread = user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    if process.value == os.getpid():
        return None
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not user32.GetGUIThreadInfo(thread, ctypes.byref(info)):
        return None
    return classic_caret(info) or accessible_caret(info.hwndFocus or window)


class CaretWatcher:
    """Looks for the typing cursor in the background: asking a busy app can take a
    while, and Blip mustn't freeze while it waits. `rect` is the latest answer."""

    def __init__(self, log=None):
        self.rect = None
        self.log = log
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        ole32.CoInitialize(None)
        failed = False
        while True:
            try:
                self.rect = find_caret()
            except (OSError, ValueError, ctypes.ArgumentError):
                self.rect = None
                if self.log and not failed:
                    self.log.exception("could not look for the typing cursor")
                failed = True
            time.sleep(POLL)
