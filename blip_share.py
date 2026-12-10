"""Is a screen being shared (Teams, Zoom, a browser meeting), and which one?

Meeting apps draw a click-through border right round the screen they share (Teams red,
Zoom green): a topmost, see-through window from the app that covers that whole screen.
Browsers show a small "… is sharing your screen" bar instead, which doesn't say which
screen. `Watcher` looks every second on its own thread and reports
(sharing, [screen rects]): sharing is True for any screen share, and the rects are the
screens known to be shared.
"""

import ctypes
import ctypes.wintypes as wt
import os
import queue
import re
import threading
import time

EVERY = 1.0              # seconds between looks
# Programs whose full-screen, click-through, topmost window is a sharing border.
SHARERS = {"ms-teams.exe", "teams.exe", "zoom.exe", "cpthost.exe", "webex.exe",
           "ciscocollabhost.exe", "atmgr.exe", "slack.exe", "discord.exe", "skype.exe",
           "msedge.exe", "chrome.exe", "brave.exe", "firefox.exe", "anydesk.exe",
           "teamviewer.exe", "gotomeeting.exe", "g2mcomm.exe"}
# The browsers' bar ("meet.google.com is sharing your screen."), any language
# we know of; a shared window or tab doesn't count, only a whole screen.
BAR_TITLE = re.compile(r"is sharing your (entire )?screen|sharing your screen with",
                       re.IGNORECASE)
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x8, 0x20, 0x80000
GWL_EXSTYLE = -20
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.GetWindowLongW.restype = ctypes.c_long


def process_name(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wt.DWORD(520)
        name = ctypes.create_unicode_buffer(520)
        if kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
            return os.path.basename(name.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def covers(rect, screen):
    """True if the window rect sits right round the screen (a border does)."""
    left, top, right, bottom = rect
    s_left, s_top, s_right, s_bottom = screen
    slack = max(48, (s_right - s_left) // 40)
    return (abs(left - s_left) <= slack and abs(top - s_top) <= slack
            and abs(right - s_right) <= slack and abs(bottom - s_bottom) <= slack)


def look(screens, sharers=SHARERS):
    """(sharing, shared): whether any screen is being shared, and the rects (from
    `screens`) of those known to be."""
    sharing, shared = False, set()

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _):
        nonlocal sharing
        if not user32.IsWindowVisible(hwnd):
            return True
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        if BAR_TITLE.search(title.value):
            sharing = True
            return True
        border = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_LAYERED
        if style & border != border:
            return True
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        box = (rect.left, rect.top, rect.right, rect.bottom)
        hits = [s for s in screens if covers(box, s)]
        if hits and process_name(hwnd) in sharers:
            sharing = True
            shared.update(hits)
        return True

    user32.EnumWindows(each, 0)
    return sharing, sorted(shared)


class Watcher:
    """Looks on its own thread. Set `screens` (monitor rects) when they change; read
    `events` for each new (sharing, shared rects)."""

    def __init__(self, screens, log):
        self.screens = list(screens)
        self.log = log
        self.events = queue.Queue()
        self.stopped = False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        last = None
        while not self.stopped:
            try:
                now = look(self.screens)
            except Exception:
                self.log.exception("share: could not look at the windows")
                now = (False, [])
            if now != last:
                self.events.put(now)
                last = now
            time.sleep(EVERY)

    def stop(self):
        self.stopped = True


def hide_from_capture(hwnd, hidden):
    """Leave a window out of screen captures and shares (you still see it)."""
    try:
        return bool(user32.SetWindowDisplayAffinity(
            hwnd, WDA_EXCLUDEFROMCAPTURE if hidden else WDA_NONE))
    except (OSError, AttributeError):
        return False
