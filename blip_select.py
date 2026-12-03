"""Text you select in other apps: noticing it, and safely putting new text in its place.

Windows' accessibility interface (UI Automation, what screen readers use) is asked for
the selection only right after you've done something that selects: a mouse drag, a
double click, letting go of Shift, or Ctrl+A. What you type is never read. Password
boxes and terminals are skipped, nothing is logged or sent from here, and some apps
simply don't report their selection.

Replacing means pasting over the selection, so it first checks that the same window is
in front with the same text selected. Whatever was on your clipboard is put back."""

import ctypes
import itertools
import os
import queue
import threading
import time
import uuid
from ctypes import wintypes

POLL = 0.05             # seconds between looks at the mouse and keys
SETTLE = 0.3            # wait this long after a selection gesture
RECHECK = 0.4           # how often a reported selection is looked at again
DRAG_LEAST = 6          # pixels the mouse must travel to count as a drag
DOUBLE_CLICK = 0.5
MIN_CHARS = 12          # shorter selections, such as one word, are ignored
MIN_WORDS = 2
MIN_UNSPACED = 4        # characters, where words aren't spaced
MAX_CHARS = 6000
CLIMB = 30              # how far up from the focused item to look for the text
PASTE_WAIT = 3.0        # how long an app gets to show the pasted text

# Never offered in these: pasting could run a command, or the text is a secret.
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe",
             "openconsole.exe", "wsl.exe", "bash.exe", "mintty.exe", "wezterm-gui.exe",
             "alacritty.exe", "kitty.exe", "putty.exe", "wmux.exe", "hyper.exe",
             "tabby.exe", "conemu.exe", "conemu64.exe", "ttermpro.exe", "mobaxterm.exe"}
SECRET_APPS = {"keepass.exe", "keepassxc.exe", "1password.exe", "bitwarden.exe",
               "lastpass.exe", "dashlane.exe", "protonpass.exe", "consent.exe",
               "credentialuibroker.exe", "logonui.exe", "lockapp.exe"}
TERMINAL_CLASSES = {"consolewindowclass", "cascadia_hosting_window_class",
                    "virtualconsoleclass", "mintty", "putty"}

# UI Automation numbers
TEXT_PATTERN, VALUE_PATTERN = 10014, 10002
IS_READ_ONLY = 40015
EDIT, DOCUMENT = 50004, 50030


class GUID(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                ("value", ctypes.c_longlong), ("extra", ctypes.c_void_p)]


# The newer one reads more apps' text; the older one is there in case.
CLSIDS = (GUID("e22ad333-b25f-460c-83d0-0581107395c9"),
          GUID("ff48dba4-60ef-4201-aa87-54103eef594e"))
IID_AUTOMATION = GUID("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
IID_TEXT = GUID("32eba289-3583-42c9-9c59-3b6d9a1e9b6a")
IID_VALUE = GUID("a94cd8b1-0844-4cd6-9d2d-640537ab39e9")

# Private copies of the libraries, so these declarations can't clash with Blip's own.
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")


def declare(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, list(args)


H, P = wintypes.HANDLE, ctypes.c_void_p
declare(user32, "GetForegroundWindow", wintypes.HWND)
declare(user32, "SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
declare(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
declare(user32, "GetCursorPos", wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
declare(user32, "WindowFromPoint", wintypes.HWND, wintypes.POINT)
declare(user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD))
declare(user32, "GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
declare(user32, "CreateWindowExW", wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR,
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, H, H, P)
declare(user32, "PeekMessageW", wintypes.BOOL, ctypes.POINTER(wintypes.MSG), wintypes.HWND,
        wintypes.UINT, wintypes.UINT, wintypes.UINT)
declare(user32, "TranslateMessage", wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
declare(user32, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(wintypes.MSG))
declare(user32, "OpenClipboard", wintypes.BOOL, wintypes.HWND)
declare(user32, "CloseClipboard", wintypes.BOOL)
declare(user32, "EmptyClipboard", wintypes.BOOL)
declare(user32, "EnumClipboardFormats", wintypes.UINT, wintypes.UINT)
declare(user32, "GetClipboardData", H, wintypes.UINT)
declare(user32, "SetClipboardData", H, wintypes.UINT, H)
declare(user32, "RegisterClipboardFormatW", wintypes.UINT, wintypes.LPCWSTR)
declare(user32, "GetClipboardSequenceNumber", wintypes.DWORD)
declare(kernel32, "GlobalAlloc", H, wintypes.UINT, ctypes.c_size_t)
declare(kernel32, "GlobalLock", P, H)
declare(kernel32, "GlobalUnlock", wintypes.BOOL, H)
declare(kernel32, "GlobalSize", ctypes.c_size_t, H)
declare(kernel32, "GlobalFree", H, H)
declare(kernel32, "OpenProcess", H, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
declare(kernel32, "CloseHandle", wintypes.BOOL, H)
declare(kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, H, wintypes.DWORD,
        wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
declare(ole32, "CoInitializeEx", ctypes.c_long, P, wintypes.DWORD)
declare(ole32, "CoCreateInstance", ctypes.c_long, ctypes.POINTER(GUID), P, wintypes.DWORD,
        ctypes.POINTER(GUID), ctypes.POINTER(P))
declare(oleaut32, "SysAllocStringLen", P, wintypes.LPCWSTR, wintypes.UINT)
declare(oleaut32, "SysStringLen", wintypes.UINT, P)
declare(oleaut32, "SysFreeString", None, P)
declare(oleaut32, "SafeArrayGetUBound", ctypes.c_long, P, wintypes.UINT,
        ctypes.POINTER(ctypes.c_long))
declare(oleaut32, "SafeArrayAccessData", ctypes.c_long, P, ctypes.POINTER(P))
declare(oleaut32, "SafeArrayUnaccessData", ctypes.c_long, P)
declare(oleaut32, "SafeArrayDestroy", ctypes.c_long, P)
declare(oleaut32, "VariantClear", ctypes.c_long, ctypes.POINTER(VARIANT))


# -- talking to COM --------------------------------------------------------------

class Com:
    """One COM object, called by the place of each function in its table."""

    def __init__(self, pointer):
        self.pointer = pointer

    def call(self, index, types, *args):
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(P)))[0]
        function = ctypes.WINFUNCTYPE(ctypes.c_long, P, *types)(table[index])
        result = function(self.pointer, *args)
        if result < 0:
            raise OSError(f"UI Automation call {index} failed: {result & 0xffffffff:#x}")

    def get(self, index, kind, types=(), *args):
        out = kind()
        self.call(index, (*types, ctypes.POINTER(kind)), *args, ctypes.byref(out))
        return out

    def obj(self, index, types=(), *args):
        out = self.get(index, P, types, *args)
        return Com(out) if out else None

    def string(self, index, types=(), *args):
        out = self.get(index, P, types, *args)
        if not out:
            return ""
        try:
            return ctypes.wstring_at(out, oleaut32.SysStringLen(out))
        finally:
            oleaut32.SysFreeString(out)

    def __del__(self):
        if self.pointer:
            try:
                self.call_release()
            except (OSError, ValueError):
                pass

    def call_release(self):
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(P)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, P)(table[2])(self.pointer)
        self.pointer = None


class Range(Com):
    """A stretch of text in another app."""

    def text(self, limit=MAX_CHARS + 1):
        return self.string(12, (ctypes.c_int,), limit)

    def clone(self):
        return as_range(self.obj(3))

    def select(self):
        self.call(16, ())

    def compare_ends(self, mine, other, theirs):
        """<0, 0 or >0 as my end `mine` is before, at or after their end `theirs`."""
        return self.get(5, ctypes.c_int, (ctypes.c_int, P, ctypes.c_int),
                        mine, other.pointer, theirs).value

    def move_end_to(self, mine, other, theirs):
        self.call(15, (ctypes.c_int, P, ctypes.c_int), mine, other.pointer, theirs)

    def find(self, text):
        wanted = oleaut32.SysAllocStringLen(text, len(text))
        try:
            return as_range(self.obj(8, (P, wintypes.BOOL, wintypes.BOOL), wanted, 0, 0))
        finally:
            oleaut32.SysFreeString(wanted)

    def read_only(self):
        """True or False, or None when the app doesn't say."""
        value = VARIANT()
        self.call(9, (ctypes.c_int, ctypes.POINTER(VARIANT)), IS_READ_ONLY,
                  ctypes.byref(value))
        try:
            return bool(value.value & 0xFFFF) if value.vt == 11 else None
        finally:
            oleaut32.VariantClear(ctypes.byref(value))

    def rects(self):
        """The boxes the text covers on screen: [(left, top, right, bottom), ...]."""
        array = self.get(10, P)
        if not array:
            return []
        try:
            upper = ctypes.c_long()
            if oleaut32.SafeArrayGetUBound(array, 1, ctypes.byref(upper)) < 0:
                return []
            data = P()
            if oleaut32.SafeArrayAccessData(array, ctypes.byref(data)) < 0:
                return []
            try:
                numbers = ctypes.cast(data, ctypes.POINTER(ctypes.c_double))
                return [(int(numbers[i]), int(numbers[i + 1]),
                         int(numbers[i] + numbers[i + 2]),
                         int(numbers[i + 1] + numbers[i + 3]))
                        for i in range(0, upper.value - 2, 4)
                        if numbers[i + 2] > 0 and numbers[i + 3] > 0]
            finally:
                oleaut32.SafeArrayUnaccessData(array)
        finally:
            oleaut32.SafeArrayDestroy(array)


def as_range(com):
    if com is None:
        return None
    pointer, com.pointer = com.pointer, None
    return Range(pointer)


class Automation:
    def __init__(self):
        out = P()
        for clsid in CLSIDS:
            result = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                            ctypes.byref(IID_AUTOMATION), ctypes.byref(out))
            if result >= 0:
                break
        if result < 0:
            raise OSError(f"UI Automation isn't available: {result & 0xffffffff:#x}")
        self.root = Com(out)

    def focused(self):
        return self.root.obj(8)

    def at(self, x, y):
        return self.root.obj(7, (wintypes.POINT,), wintypes.POINT(x, y))

    def parent(self, element):
        walker = self.root.obj(14)  # the tree of controls
        return walker.obj(3, (P,), element.pointer) if walker else None


def pattern(element, number, iid):
    try:
        return element.obj(14, (ctypes.c_int, ctypes.POINTER(GUID)), number,
                           ctypes.byref(iid))
    except OSError:
        return None


def flag(element, index):
    return bool(element.get(index, wintypes.BOOL).value)


def selected_range(text_pattern):
    """The one selected stretch of text, or None (none, or several at once)."""
    ranges = text_pattern.obj(5)
    if ranges is None or ranges.get(3, ctypes.c_int).value != 1:
        return None
    return as_range(ranges.obj(4, (ctypes.c_int,), 0))


# -- which app ---------------------------------------------------------------------

def process_of(window):
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    return process.value


def program_name(process):
    handle = kernel32.OpenProcess(0x1000, False, process)  # just enough to ask its name
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        name = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
            return ""
        return os.path.basename(name.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def window_class(window):
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, 256)
    return name.value.lower()


def off_limits(window):
    """True for terminals and password managers."""
    app = program_name(process_of(window))
    return app in TERMINALS or app in SECRET_APPS or window_class(window) in TERMINAL_CLASSES


def terminal_inside(element):
    """A terminal built into another app, such as an editor."""
    try:
        name, kind = element.string(23).lower(), element.string(30).lower()
    except OSError:
        return False
    return "xterm" in kind or "termcontrol" in kind or name.startswith("terminal ") \
        or name in ("terminal", "terminal input")


def normal(text):
    """Text as compared: apps differ in how they end lines."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def unspaced(text):
    """Writing that puts no spaces between words: Japanese, Chinese, Thai and others."""
    return any(0x0E00 <= ord(c) <= 0x0EFF or 0x3040 <= ord(c) <= 0x30FF
               or 0x3400 <= ord(c) <= 0x9FFF for c in text)


def worth_offering(text):
    text = text.strip()
    if unspaced(text):
        enough = len(text) >= MIN_UNSPACED
    else:
        enough = len(text) >= MIN_CHARS and len(text.split()) >= MIN_WORDS
    secret = set(text) <= set("•●*· ")  # a hidden password
    return enough and not secret and len(text) <= MAX_CHARS         and any(c.isalpha() for c in text)


class Selection:
    def __init__(self, number, text, rect, window, editable, element, text_pattern,
                 point):
        self.number = number
        self.text = text            # exactly as the app gave it
        self.rect = rect            # (left, top, right, bottom) on screen, or None
        self.point = point          # where the mouse was let go, or None
        self.window = window
        self.editable = editable
        self.element, self.pattern = element, text_pattern
        self.written = None         # what we last put in its place

    def __repr__(self):  # never shows the text itself
        return f"<Selection {self.number}: {len(self.text)} characters>"


def bounds(rects):
    if not rects:
        return None
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))


def read_selection(automation, number, point=None, window=None):
    """The text selected in the window you're using, if it's one to offer help with."""
    window = window or user32.GetForegroundWindow()
    if not window or process_of(window) == os.getpid() or off_limits(window):
        return None
    candidates = []
    for look in (automation.focused, (lambda: automation.at(*point)) if point else None):
        if look is None:
            continue
        try:
            element = look()
        except OSError:
            continue
        for _ in range(CLIMB):  # the text may belong to a parent far above
            if element is None:
                break
            candidates.append(element)
            try:
                element = automation.parent(element)
            except OSError:
                break
    for element in candidates:
        try:
            if flag(element, 35):  # a password box
                return None
            if terminal_inside(element):
                return None
            text_pattern = pattern(element, TEXT_PATTERN, IID_TEXT)
            if text_pattern is None:
                continue
            chosen = selected_range(text_pattern)
            if chosen is None:
                continue
            text = chosen.text()
            if not text.strip():
                continue
            if not worth_offering(text):
                return None
            if not holds(text_pattern, text):
                continue  # some apps report the page's selection from another box
            return Selection(number, text, bounds(chosen.rects()), window,
                             can_edit(element, chosen), element, text_pattern, point)
        except OSError:
            continue
    return None


def holds(text_pattern, text):
    """True unless this box's own text is short enough to check and lacks the text."""
    whole = as_range(text_pattern.obj(7)).text(200000)
    return len(whole) >= 200000 or normal(text) in normal(whole)


def can_edit(element, chosen):
    """True only when the app gives a good reason to think pasting will replace it."""
    try:
        locked = chosen.read_only()
    except OSError:
        locked = None
    if locked is not None:
        return not locked
    try:
        value = pattern(element, VALUE_PATTERN, IID_VALUE)
        if value is not None:
            return not value.get(5, wintypes.BOOL).value
        return element.get(21, ctypes.c_int).value == EDIT
    except OSError:
        return False


def find_written(selection, wanted):
    """The place `wanted` now is, only if there's no doubt which: the one that ends
    at the typing cursor, or the only one there is. None otherwise."""
    document = as_range(selection.pattern.obj(7))
    cursor = selected_range(selection.pattern)
    variants = {normal(wanted).replace("\n", end) for end in ("\n", "\r\n", "\r")}
    for variant in variants:
        found, rest = [], document.clone()
        while len(found) < 20:
            hit = rest.find(variant)
            if hit is None:
                break
            found.append(hit)
            if rest.compare_ends(0, hit, 1) >= 0:
                break  # not moving forward
            rest.move_end_to(0, hit, 1)
        if cursor is not None:
            at_cursor = [r for r in found if r.compare_ends(1, cursor, 1) == 0]
            if len(at_cursor) == 1:
                return at_cursor[0]
        if len(found) == 1:
            return found[0]
    return None


# -- the clipboard and the paste ---------------------------------------------------

CF_UNICODETEXT = 13
# Formats that aren't plain memory, which Windows rebuilds from the others.
NOT_MEMORY = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}


class Clipboard:
    def __init__(self):
        # A hidden window to own what we put there.
        self.owner = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0,
                                            wintypes.HWND(-3), None, None, None)
        self.private = [user32.RegisterClipboardFormatW(name) for name in (
            "ExcludeClipboardContentFromMonitorProcessing",
            "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")]

    def open(self):
        for _ in range(40):
            if user32.OpenClipboard(self.owner):
                return
            time.sleep(0.025)
        raise OSError("another program is using the clipboard")

    def save(self):
        """Everything on the clipboard: [(format, bytes)]."""
        self.open()
        try:
            kept, number = [], user32.EnumClipboardFormats(0)
            while number:
                if number not in NOT_MEMORY and not 0x200 <= number <= 0x3FF:
                    handle = user32.GetClipboardData(number)
                    size = kernel32.GlobalSize(handle) if handle else 0
                    pointer = kernel32.GlobalLock(handle) if size else None
                    if pointer:
                        kept.append((number, ctypes.string_at(pointer, size)))
                        kernel32.GlobalUnlock(handle)
                number = user32.EnumClipboardFormats(number)
            return kept
        finally:
            user32.CloseClipboard()

    def put(self, items, private=False):
        self.open()
        try:
            user32.EmptyClipboard()
            if private:  # keeps our passing use out of clipboard history and sync
                items = items + [(number, bytes(4)) for number in self.private]
            for number, data in items:
                handle = kernel32.GlobalAlloc(0x0002, max(1, len(data)))
                pointer = kernel32.GlobalLock(handle) if handle else None
                if not pointer:
                    raise OSError("no memory for the clipboard")
                ctypes.memmove(pointer, data, len(data))
                kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(number, handle):
                    kernel32.GlobalFree(handle)
        finally:
            user32.CloseClipboard()

    def put_text(self, text, private=False):
        data = (normal(text).replace("\n", "\r\n") + "\0").encode("utf-16-le")
        self.put([(CF_UNICODETEXT, data)], private)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("key", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("keyboard", KEYBDINPUT), ("pad", ctypes.c_ubyte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


declare(user32, "SendInput", wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT),
        ctypes.c_int)


def press_paste():
    VK_CONTROL, VK_V, UP = 0x11, 0x56, 0x2
    keys = [(VK_CONTROL, 0), (VK_V, 0), (VK_V, UP), (VK_CONTROL, UP)]
    inputs = (INPUT * len(keys))()
    for item, (key, flags) in zip(inputs, keys):
        item.type = 1
        item.keyboard = KEYBDINPUT(key, 0, flags, 0, 0)
    return user32.SendInput(len(keys), inputs, ctypes.sizeof(INPUT)) == len(keys)


def down(key):
    return bool(user32.GetAsyncKeyState(key) & 0x8000)


def mouse():
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


class Failed(Exception):
    """Why text wasn't replaced: 'changed', 'window', 'read only', 'keys',
    'clipboard' or 'unsure' (pasted, but the app never showed it)."""


class Watcher:
    """Does all its work on its own thread, since asking another app can be slow.

    `events` receives ("selected", Selection), ("gone", number) when it's no longer
    selected, ("left", number) when you've clicked or switched away while it was
    held, and ("replaced", number, token, problem) with problem None on success."""

    def __init__(self, log=None):
        self.log = log
        self.events = queue.Queue()
        self.commands = queue.Queue()
        self.enabled = True
        self.current = None     # the selection last reported and still looked after
        self.held = False       # true while Blip is working on it
        self.stopping = False
        self.numbers = itertools.count(1)
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    # called from Blip's side
    def hold(self, number, held=True):
        self.commands.put(("hold", number, held))

    def release(self, number):
        self.commands.put(("release", number))

    def replace(self, selection, new, token=None):
        """Put `new` where the selection (or what we last wrote there) is."""
        self.commands.put(("replace", selection, new, token))

    def stop(self):
        self.stopping = True

    # on the watcher's thread
    def report(self, what):
        if self.log:
            self.log.warning("selected text: %s", what, exc_info=True)

    def run(self):
        try:
            ole32.CoInitializeEx(None, 0)
            self.automation = Automation()
            self.clipboard = Clipboard()
        except OSError:
            self.report("can't watch selections")
            return
        was_down, press_at, last_up = False, None, 0.0
        press_ours, shift_was, due, point, checked, failed = False, False, None, None, 0.0, False
        message = wintypes.MSG()
        while not self.stopping:
            time.sleep(POLL)
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
            try:
                while not self.commands.empty():
                    self.obey(self.commands.get())
                if not self.enabled:
                    self.current, due = None, None
                    continue
                now = time.time()
                button = down(0x01)
                if button and not was_down:
                    press_at = mouse()
                    under = user32.WindowFromPoint(wintypes.POINT(*press_at))
                    press_ours = bool(under) and process_of(under) == os.getpid()
                    if not press_ours:
                        due = None
                        if self.current and self.held:
                            self.leave()
                elif was_down and not button and not press_ours and press_at:
                    here = mouse()
                    dragged = abs(here[0] - press_at[0]) + abs(here[1] - press_at[1]) \
                        >= DRAG_LEAST
                    double = now - last_up < DOUBLE_CLICK
                    last_up = now
                    if dragged or double or down(0x10):
                        due, point = now + SETTLE, here
                    elif self.current and not self.held:
                        checked = 0.0  # a plain click: is it still selected?
                was_down = button
                shift = down(0x10)
                if (shift_was and not shift) or (down(0x11) and down(0x41)):
                    due, point = now + SETTLE, None
                shift_was = shift
                if due and now >= due and not button and not shift:
                    due = None
                    self.look(point)
                    checked = now
                elif self.current and now - checked >= RECHECK and not button:
                    checked = now
                    self.recheck()
            except (OSError, ValueError, ctypes.ArgumentError):
                if not failed:
                    self.report("could not look at a selection")
                failed = True
                self.drop()

    def drop(self):
        if self.current:
            self.events.put(("gone", self.current.number))
            self.current, self.held = None, False

    def leave(self):
        self.events.put(("left", self.current.number))
        self.current, self.held = None, False

    def look(self, point):
        if self.held:
            return
        found = read_selection(self.automation, next(self.numbers), point)
        if found is None:
            self.drop()
        elif self.current is None or found.text != self.current.text \
                or found.window != self.current.window or found.rect != self.current.rect:
            self.current = found
            self.events.put(("selected", found))

    def recheck(self):
        window = user32.GetForegroundWindow()
        away = window != self.current.window and not (
            window and process_of(window) == os.getpid())
        if self.held:
            if away:
                self.leave()
            return
        if away:
            self.drop()
            return
        try:
            chosen = selected_range(self.current.pattern)
            same = chosen is not None and chosen.text() == self.current.text
        except OSError:
            same = False
        if not same:
            self.drop()
        else:
            rect = bounds(chosen.rects())
            if self.current.rect is None:
                # Chrome and Edge can give the text before they know where it is.
                self.current.rect = rect
            elif rect != self.current.rect:  # scrolled or moved
                self.drop()

    def obey(self, command):
        kind = command[0]
        if kind == "replace":
            _, selection, new, token = command
            try:
                self.write(selection, new)
                problem = None
            except Failed as reason:
                problem = str(reason)
            except (OSError, ValueError, ctypes.ArgumentError):
                self.report("could not replace the text")
                problem = "changed"
            self.events.put(("replaced", selection.number, token, problem))
        elif self.current and self.current.number == command[1]:
            if kind == "hold":
                self.held = command[2]
            else:
                self.current, self.held = None, False

    def in_front(self, window):
        if user32.GetForegroundWindow() == window:
            return True
        # Only possible while one of Blip's own boxes has the focus.
        front = user32.GetForegroundWindow()
        if not front or process_of(front) != os.getpid():
            return False
        user32.SetForegroundWindow(window)
        for _ in range(30):
            if user32.GetForegroundWindow() == window:
                time.sleep(0.15)
                return True
            time.sleep(0.02)
        return False

    def write(self, selection, new):
        if not selection.editable:
            raise Failed("read only")
        if not self.in_front(selection.window):
            raise Failed("window")
        expected = selection.written if selection.written is not None else selection.text
        if flag(selection.element, 35):
            raise Failed("read only")
        chosen = selected_range(selection.pattern)
        if chosen is None or normal(chosen.text()) != normal(expected):
            if selection.written is None:
                raise Failed("changed")  # the first time, it must still be selected
            place = find_written(selection, expected)
            if place is None:
                raise Failed("changed")
            place.select()
            time.sleep(0.1)
            chosen = selected_range(selection.pattern)
            if chosen is None or normal(chosen.text()) != normal(expected):
                raise Failed("changed")
        for _ in range(40):  # a key you're holding would turn Ctrl+V into something else
            if not any(down(key) for key in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
                break
            time.sleep(0.05)
        else:
            raise Failed("keys")
        try:
            kept = self.clipboard.save()
            self.clipboard.put_text(new, private=True)
        except OSError:
            raise Failed("clipboard") from None
        ours = user32.GetClipboardSequenceNumber()
        if user32.GetForegroundWindow() != selection.window or not press_paste():
            self.clipboard.put(kept)
            raise Failed("window")
        place, end = None, time.time() + PASTE_WAIT
        while place is None and time.time() < end:
            time.sleep(0.1)
            try:
                place = find_written(selection, new)
            except OSError:
                pass
        if place is None:
            # A slow app may still paste: leave the new text there, not your old one.
            raise Failed("unsure")
        time.sleep(0.25)
        if user32.GetClipboardSequenceNumber() == ours:  # you haven't copied since
            try:
                self.clipboard.put(kept)
            except OSError:
                self.report("could not put your clipboard back")
        selection.written = new
        try:  # it may cover more or fewer lines now: keep the button clear of it
            selection.rect = bounds(place.rects()) or selection.rect
        except OSError:
            pass
