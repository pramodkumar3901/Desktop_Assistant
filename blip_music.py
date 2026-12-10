"""Blip's music: YouTube Music or Spotify in its own Edge window, run through Windows'
media controls (and, for Spotify, its Web API: see blip_spotify).

Nothing here plays sound itself. Edge plays YouTube Music, signed in as you, in a small
app window with its own profile. Blip reads what's playing and presses play, pause, next
and previous through Windows' media sessions (the same ones the media keys and the volume
pop-up use), by way of a PowerShell helper, so any other player shows up too.

The audio watcher looks at Windows' default speakers every second or so, so Blip can
pause the music when your headphones drop off and the sound would move to the speakers.
"""

import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

import blip_spotify

HOME = "https://music.youtube.com/"
LIKED = "https://music.youtube.com/watch?list=LM"   # your liked songs, as a queue
PROFILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Blip" / "music-profile"
EDGE_PATHS = [
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    / "Microsoft/Edge/Application/msedge.exe",
]
NO_WINDOW = 0x08000000
# Windows PowerShell by its full path, so a trimmed PATH can't hide it.
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
if not os.path.exists(POWERSHELL):
    POWERSHELL = "powershell"
OUTPUT_EVERY = 1.0       # seconds between looks at the default speakers
QUIET_CLOSE = 120        # seconds without sound or a playing song before the helper closes

# One PowerShell process reads Windows' media sessions in a loop. It prints the state as
# one line of JSON whenever it changes, and takes commands (toggle, play, pause, next,
# prev, quit) one per line on its input.
PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
  $null = $task.Wait(5000)
  $task.Result
}
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
$propType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]
$mgr = Await ($mgrType::RequestAsync()) $mgrType
$in = New-Object System.IO.StreamReader([Console]::OpenStandardInput())
$pending = $in.ReadLineAsync()
$last = ''
$target = $null
while ($true) {
  try {
    $sessions = @($mgr.GetSessions())
    $current = $mgr.GetCurrentSession()
    $pick = $sessions | Where-Object { $_.GetPlaybackInfo().PlaybackStatus -eq 'Playing' } |
      Sort-Object { if ($current -and $_.SourceAppUserModelId -eq $current.SourceAppUserModelId) { 0 } else { 1 } } |
      Select-Object -First 1
    if (-not $pick) { $pick = $current }
    if (-not $pick -and $sessions.Count) { $pick = $sessions[0] }
    $target = $pick
    if ($pick) {
      $p = Await ($pick.TryGetMediaPropertiesAsync()) $propType
      $state = @{ app = [string]$pick.SourceAppUserModelId; title = [string]$p.Title;
                  artist = [string]$p.Artist; album = [string]$p.AlbumTitle;
                  status = [string]$pick.GetPlaybackInfo().PlaybackStatus } | ConvertTo-Json -Compress
    } else { $state = '{"status":"None"}' }
  } catch { $state = (@{ status = 'Error'; error = [string]$_ } | ConvertTo-Json -Compress) }
  if ($pending.IsCompleted) {
    $cmd = $pending.Result
    if ($cmd -eq $null -or $cmd -eq 'quit') { break }
    if ($target) {
      try {
        $op = switch ($cmd) {
          'toggle' { $target.TryTogglePlayPauseAsync() }
          'play'   { $target.TryPlayAsync() }
          'pause'  { $target.TryPauseAsync() }
          'next'   { $target.TrySkipNextAsync() }
          'prev'   { $target.TrySkipPreviousAsync() }
        }
        if ($op) { $null = Await $op ([bool]) }
      } catch {}
    }
    $pending = $in.ReadLineAsync()
  }
  if ($state -ne $last) {
    [Console]::Out.WriteLine($state)
    [Console]::Out.Flush()
    $last = $state
  }
  Start-Sleep -Milliseconds 400
}
"""


class Media:
    """The PowerShell helper, kept running. `events` gets each new state (a dict with
    status, title, artist, album, app); status is Playing, Paused, Stopped, Changing,
    Opened, Closed, None or Error."""

    def __init__(self, log):
        self.log = log
        self.events = queue.Queue()
        self.process = None
        self.lock = threading.Lock()
        self.stopped = False
        self.started_at = 0.0

    def start(self):
        with self.lock:
            if self.stopped or (self.process and self.process.poll() is None):
                return
            if time.time() - self.started_at < 10:
                return  # it just died: don't spin
            self.started_at = time.time()
            encoded = base64.b64encode(PS_SCRIPT.encode("utf-16-le")).decode("ascii")
            try:
                self.process = subprocess.Popen(
                    [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                     "Bypass", "-EncodedCommand", encoded],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW)
            except OSError:
                self.log.exception("music: could not start PowerShell")
                self.process = None
                return
            threading.Thread(target=self.read, args=(self.process,), daemon=True).start()

    def read(self, process):
        for raw in process.stdout:
            if getattr(process, "rested", False):
                return  # closed on purpose: what Blip knew still stands
            try:
                state = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(state, dict):
                if state.get("status") == "Error":
                    self.log.warning("music: %s", state.get("error"))
                self.events.put(state)
        if not getattr(process, "rested", False):
            self.events.put({"status": "None"})

    def send(self, command):
        """toggle, play, pause, next or prev, to the session that's showing."""
        self.start()
        with self.lock:
            process = self.process
        if not process or process.poll() is not None:
            return False
        try:
            process.stdin.write(command.encode("ascii") + b"\n")
            process.stdin.flush()
            return True
        except OSError:
            return False

    def alive(self):
        return bool(self.process and self.process.poll() is None)

    def rest(self):
        """Close the helper for now; start() or send() brings it back."""
        process, self.process = self.process, None
        self.started_at = 0.0
        if process:
            process.rested = True
        if process and process.poll() is None:
            try:
                process.stdin.write(b"quit\n")
                process.stdin.flush()
            except OSError:
                process.kill()

    def stop(self):
        self.stopped = True
        process = self.process
        if process and process.poll() is None:
            try:
                process.stdin.write(b"quit\n")
                process.stdin.flush()
                process.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()


def volume(step):
    """Windows' own volume keys: "up", "down" or "mute" (shows the usual pop-up)."""
    key = {"up": 0xAF, "down": 0xAE, "mute": 0xAD}[step]
    user32 = ctypes.windll.user32
    for _ in range(1 if step == "mute" else 3):  # one key press is 2%
        user32.keybd_event(key, 0, 0, 0)
        user32.keybd_event(key, 0, 2, 0)


# -- the default speakers (Core Audio, through COM by hand)

class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString(text, ctypes.byref(self))


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", wt.USHORT), ("r1", wt.USHORT), ("r2", wt.USHORT), ("r3", wt.USHORT),
                ("value", ctypes.c_void_p), ("extra", ctypes.c_void_p)]


CLSID_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
IID_METER = "{C02216F6-8C67-4B5B-9D00-D008E73E0064}"     # IAudioMeterInformation
NAME_KEY = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14)       # friendly name
FORM_KEY = ("{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E}", 0)        # form factor
WORN = {3, 5}            # form factors: headphones, headset
WORN_WORDS = ("headphone", "headset", "buds", "airpods", "earphone")
VT_LPWSTR, VT_UI4 = 31, 19


def call(obj, index, *args, argtypes=()):
    """Call method `index` of a COM interface pointer; returns the HRESULT."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    return proto(vtable[index])(obj, *args)


def release(obj):
    if obj:
        call(obj, 2)


def read_key(store, key):
    pk = PROPERTYKEY(GUID(key[0]), key[1])
    value = PROPVARIANT()
    try:
        call(store, 5, ctypes.byref(pk), ctypes.byref(value),
             argtypes=(ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)))
        if value.vt == VT_LPWSTR and value.value:
            return ctypes.wstring_at(value.value)
        if value.vt == VT_UI4:
            return (value.value or 0) & 0xFFFFFFFF
        return None
    finally:
        ctypes.oledll.ole32.PropVariantClear(ctypes.byref(value))


def default_output():
    """((id, name, worn), loudness) for the speakers Windows plays to now, or
    (None, 0.0). Loudness is the peak level right now, 0 when nothing plays. COM must
    be started on this thread."""
    ole32 = ctypes.oledll.ole32
    enum, device, store = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    meter = ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(GUID(CLSID_ENUMERATOR)), None, 1,
                               ctypes.byref(GUID(IID_ENUMERATOR)), ctypes.byref(enum))
        # GetDefaultAudioEndpoint(eRender, eMultimedia)
        call(enum, 4, 0, 1, ctypes.byref(device),
             argtypes=(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)))
        ident = ctypes.c_wchar_p()
        call(device, 5, ctypes.byref(ident), argtypes=(ctypes.POINTER(ctypes.c_wchar_p),))
        device_id = ident.value
        ole32.CoTaskMemFree(ident)
        call(device, 4, 0, ctypes.byref(store),       # OpenPropertyStore(STGM_READ)
             argtypes=(wt.DWORD, ctypes.POINTER(ctypes.c_void_p)))
        name = read_key(store, NAME_KEY) or "Speakers"
        form = read_key(store, FORM_KEY)
        worn = form in WORN or any(word in name.lower() for word in WORN_WORDS)
        peak = ctypes.c_float(0.0)
        try:
            call(device, 3, ctypes.byref(GUID(IID_METER)), 23, None, ctypes.byref(meter),
                 argtypes=(ctypes.POINTER(GUID), wt.DWORD, ctypes.c_void_p,
                           ctypes.POINTER(ctypes.c_void_p)))           # Activate
            call(meter, 3, ctypes.byref(peak), argtypes=(ctypes.POINTER(ctypes.c_float),))
        except OSError:
            pass
        return (device_id, name, worn), peak.value
    except OSError:
        return None, 0.0  # no speakers at all, say
    finally:
        for obj in (meter, store, device, enum):
            release(obj)


class Outputs:
    """Watches the default speakers on its own thread; `events` gets (id, name, worn)
    each time they change (None when there are none). `sound_at` is when they last
    made any sound."""

    def __init__(self, log):
        self.log = log
        self.events = queue.Queue()
        self.stopped = False
        self.sound_at = 0.0
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            ctypes.oledll.ole32.CoInitializeEx(None, 2)  # apartment threaded
        except OSError:
            pass
        last = object()
        while not self.stopped:
            try:
                now, loud = default_output()
            except Exception:
                self.log.exception("music: could not read the speakers")
                now, loud = None, 0.0
            if loud > 0.0005:
                self.sound_at = time.time()
            if now != last:
                self.events.put(now)
                last = now
            time.sleep(OUTPUT_EVERY)

    def stop(self):
        self.stopped = True


# -- the player window

def edge():
    for path in EDGE_PATHS:
        if path.exists():
            return str(path)
    return None


def find_song(query):
    """The YouTube video id of the top search result for `query`, or None."""
    url = "https://www.youtube.com/results?" + urllib.parse.urlencode(
        {"search_query": query})
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        page = reply.read().decode("utf-8", "replace")
    found = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    return found.group(1) if found else None


def song_url(video):
    return f"https://music.youtube.com/watch?v={video}"


def search_url(query):
    return "https://music.youtube.com/search?" + urllib.parse.urlencode({"q": query})


BROWSER = {"pid": 0}      # the Edge process running Blip's player profile


def find_browser():
    """Look up the Edge process for Blip's player profile (slow: off the Tk thread)."""
    script = ("Get-CimInstance Win32_Process -Filter \"name='msedge.exe'\" | Where-Object "
              f"{{ $_.CommandLine -like '*{PROFILE}*' -and $_.CommandLine -notlike "
              "'*--type=*' } | Select-Object -First 1 -ExpandProperty ProcessId")
    try:
        out = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script],
                             capture_output=True, text=True, timeout=20,
                             creationflags=NO_WINDOW).stdout.strip()
        BROWSER["pid"] = int(out) if out.isdigit() else 0
    except (OSError, subprocess.SubprocessError):
        pass
    return BROWSER["pid"]


def find_browser_soon(delay=0.0):
    def run():
        time.sleep(delay)
        find_browser()
    threading.Thread(target=run, daemon=True).start()


def running(pid):
    if not pid:
        return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = wt.DWORD()
    alive = kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259
    kernel32.CloseHandle(handle)
    return bool(alive)


def player_windows(kind=None):
    """Blip's player windows, shown or hidden: the app windows of its own Edge profile
    (YouTube Music or the Spotify web player). kind: "youtube", "spotify" or None."""
    user32 = ctypes.windll.user32
    pid = BROWSER["pid"] if running(BROWSER["pid"]) else 0
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _):
        if user32.GetParent(hwnd):
            return True
        kind_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, kind_buf, 64)
        if kind_buf.value != "Chrome_WidgetWin_1":
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        text = title.value
        if not text:
            return True
        if pid:
            owner = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            mine = owner.value == pid
        else:  # don't know the process yet: go by the title
            mine = ("YouTube Music" in text or "Spotify" in text) and "Edge" not in text
        if mine:
            found.append((hwnd, "youtube" if "YouTube Music" in text else "spotify"))
        return True

    user32.EnumWindows(each, 0)
    return [hwnd for hwnd, k in found if kind in (None, k)]


def first_time(service="youtube"):
    """True until you've been shown that service's sign-in in the player."""
    if (PROFILE / f"blip-{service}-signed-in").exists():
        return False
    if service == "youtube" and (PROFILE / "Default").exists() \
            and not list(PROFILE.glob("blip-*-signed-in")):
        mark_signed_in("youtube")  # a player profile from before Spotify: YouTube's
        return False
    return True


def mark_signed_in(service):
    PROFILE.mkdir(parents=True, exist_ok=True)
    (PROFILE / f"blip-{service}-signed-in").touch()


def open_player(url, log):
    """Close Blip's player window if one is open and open `url` in a new one. False if
    Edge is missing. (Edge won't start a song in a minimised window, so the window is
    only tucked away once the music is playing: see hide_player.)"""
    exe = edge()
    if not exe:
        return False
    for hwnd in player_windows():  # one player at a time, whichever service
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    PROFILE.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.Popen([exe, f"--user-data-dir={PROFILE}", "--no-first-run",
                          "--no-default-browser-check",
                          # Its own profile only: never signed in to, or synced with,
                          # your Microsoft account and your own Edge.
                          "--disable-sync",
                          "--autoplay-policy=no-user-gesture-required",
                          # Play even when covered, minimised or the screen is off.
                          "--disable-backgrounding-occluded-windows",
                          "--disable-background-media-suspend",
                          "--disable-renderer-backgrounding",
                          "--disable-features=CalculateNativeWinOcclusion",
                          f"--app={url}", "--window-size=1000,720"],
                         creationflags=NO_WINDOW)
    except OSError:
        log.exception("music: could not start Edge")
        return False
    find_browser_soon(4)
    return True


def hide_player():
    """Hide the player window, off the taskbar and Alt+Tab too (the music keeps
    playing; show_player brings it back)."""
    for hwnd in player_windows():
        ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE


def wake_player():
    """Show the player without taking the focus: Edge wakes a sleeping tab when it's
    visible. False if there's no player window."""
    windows = player_windows()
    for hwnd in windows:
        ctypes.windll.user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    return bool(windows)


def player_shown():
    return any(ctypes.windll.user32.IsWindowVisible(h) for h in player_windows())


def show_player():
    """Bring the player window forward. False if there isn't one."""
    windows = player_windows()
    user32 = ctypes.windll.user32
    for hwnd in windows:
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE, if it was minimised
        user32.SetForegroundWindow(hwnd)
    return bool(windows)


def ours(state):
    """True if this state is from Edge (where Blip's player runs)."""
    return "edge" in (state.get("app") or "").lower()


SERVICES = {"youtube": "YouTube Music", "spotify": "Spotify"}


def now_text(state):
    title, artist = (state.get("title") or "").strip(), (state.get("artist") or "").strip()
    if artist.endswith(" - Topic"):
        artist = artist[:-8]
    return f"{title} \u2014 {artist}" if title and artist else title


def has_song(state):
    return bool(state and state.get("title")
                and state.get("status") in ("Playing", "Paused", "Changing"))


class Listener:
    """Mixed into the main Blip: music commands, the now-playing card and strip, the
    music antic while a song plays, and pausing when the headphones drop off."""

    def init_music(self, settings, log):
        import tkinter as tk
        self.music_log = log
        self.music_say = tk.BooleanVar(value=bool(settings.get("music_say", True)))
        self.music_guard = tk.BooleanVar(value=bool(settings.get("music_guard", True)))
        for var in (self.music_say, self.music_guard):
            var.trace_add("write", lambda *_: self.save())
        self.media = Media(log)   # started only while there's sound or music (it's
        self.quiet_since = time.time()   # a PowerShell of ~90 MB)
        self.outputs = Outputs(log)
        self.music = {}               # the latest state from Windows
        self.music_said = None        # the song the last card was about
        self.output = None            # (id, name, worn) of the default speakers
        self.output_paused = None     # when Blip paused because they came off
        self.music_found = queue.Queue()
        self.music_gone = None        # (state, when) for a song that seems to have stopped
        self.player_hide = 0.0        # hide the new player once it plays, until then
        self.music_sent = 0.0         # when Blip last pressed play, pause, next...
        self.worn_paused = False      # the headphones paused it (taken off)
        service = settings.get("music_service")
        self.music_service = tk.StringVar(value=service if service in SERVICES else "youtube")
        self.music_service.trace_add("write", lambda *_: self.save())
        self.player_visible = tk.BooleanVar(value=False)
        self.spotify = blip_spotify.Spotify(log)
        self.spotify_events = queue.Queue()
        self.spotify_pending = None   # a request waiting for Spotify's setup or sign-in
        self.spotify_box = None
        self.music_url = LIKED        # what the YouTube Music player last opened
        self.waking = None            # {"until", "service"} while waking a sleeping player
        find_browser_soon()

    def music_settings(self):
        return {"music_say": self.music_say.get(), "music_guard": self.music_guard.get(),
                "music_service": self.music_service.get()}

    def music_menu(self, menu):
        menu.add_command(label="Play or pause", command=lambda: self.music_command("toggle"))
        menu.add_command(label="Next song", command=lambda: self.music_command("next"))
        menu.add_command(label="Previous song", command=lambda: self.music_command("prev"))
        menu.add_command(label="Play something\u2026", command=self.music_ask)
        menu.add_command(label="Play my liked songs",
                         command=lambda: self.music_command("liked"))
        menu.add_separator()
        menu.add_checkbutton(label="Show the player", variable=self.player_visible,
                             command=self.toggle_player)
        menu.configure(postcommand=lambda: self.player_visible.set(player_shown()))
        menu.add_separator()
        for key, label in SERVICES.items():
            menu.add_radiobutton(label=f"Play from {label}", value=key,
                                 variable=self.music_service)
        menu.add_command(label="Sign in to YouTube Music",
                         command=lambda: self.music_open(HOME, sign_in=True))
        menu.add_command(label="Set up Spotify…", command=self.spotify_setup)
        menu.add_command(label="Sign in to Spotify again", command=self.spotify_connect)
        menu.add_separator()
        menu.add_checkbutton(label="Say what's playing", variable=self.music_say)
        menu.add_checkbutton(label="Pause when my headphones come off",
                             variable=self.music_guard)

    def toggle_player(self):
        """The menu's Show the player: show it, or hide it again."""
        if self.player_visible.get():
            self.music_command("show")
        else:
            self.music_command("hide")
        self.player_visible.set(player_shown())

    def music_ask(self):
        self.ask_draft = "play "
        self.open_ask()

    # -- what's going on

    def music_playing(self):
        music = getattr(self, "music", None)
        return bool(music and music.get("status") == "Playing" and music.get("title"))

    def music_step(self, now):
        while True:
            try:
                state = self.media.events.get_nowait()
            except queue.Empty:
                break
            if not has_song(state) and has_song(self.music):
                # Between songs the session vanishes for a moment: wait before believing it.
                self.music_gone = self.music_gone or (state, now + 3)
            else:
                self.music_gone = None
                self.music_changed(state)
        if self.music_gone and now > self.music_gone[1]:
            state, self.music_gone = self.music_gone[0], None
            self.music_changed(state)
        while True:
            try:
                output = self.outputs.events.get_nowait()
            except queue.Empty:
                break
            self.output_changed(output, now)
        while True:
            try:
                query, url = self.music_found.get_nowait()
            except queue.Empty:
                break
            self.music_open(url)
        if self.waking and now > self.waking["until"]:
            self.player_woke_not(self.waking["service"])
        while True:
            try:
                event = self.spotify_events.get_nowait()
            except queue.Empty:
                break
            self.spotify_event(event)
        self.music_helper(now)

    def music_helper(self, now):
        """Run the media helper only while something plays: start it when the speakers
        make a sound (any player), close it after 2 quiet minutes with no song."""
        sounding = now - self.outputs.sound_at < 3
        if sounding or has_song(self.music) and self.music.get("status") == "Playing":
            self.quiet_since = now
        if not self.media.alive():
            if sounding:
                self.media.start()  # at most every 10 seconds
        elif now - self.quiet_since > QUIET_CLOSE and now - self.music_sent > QUIET_CLOSE:
            self.music_log.info("music: quiet for 2 minutes, closing the helper")
            self.media.rest()  # keeps the last song known, so "play" resumes it

    def music_changed(self, state):
        before, self.music = self.music, state
        song = has_song(state)
        playing = state.get("status") == "Playing"
        if self.ask_box:
            self.ask_box.set_music(now_text(state) if song else "", playing)
        self.notice_headphones(before, state)
        if self.waking and song:
            self.waking = None  # awake again: carry on where it was
            if not playing:
                self.music_send("play")
            self.player_hide = time.time() + 30
        if not (playing and state.get("title")):
            return
        if time.time() < self.player_hide:
            self.player_hide = 0.0
            hide_player()
        key = (state.get("title"), state.get("artist"))
        if key == self.music_said:
            return  # the same song, playing again after a pause
        self.music_said = key
        if self.music_say.get() and self.music_may_speak():
            self.say(now_text(state), seconds=6, tag="Now playing", owner="music")

    def music_may_speak(self):
        if self.ask_box or self.hidden or self.door:
            return False  # the box shows the song itself
        if getattr(self, "busy_why", None) == "presenting":
            return False
        return not self.bubble_until or self.card_owner == "music"

    def notice_headphones(self, before, state):
        """Headphones that pause when you take them off (and play when you put them
        back) do it themselves: Blip only sees the music pause, not by its own hand,
        while the sound goes to headphones. Say so."""
        same = (before.get("title"), before.get("artist")) == \
            (state.get("title"), state.get("artist"))
        if not same or time.time() - self.music_sent < 3 or not self.output_worn():
            return
        was, now = before.get("status"), state.get("status")
        if was == "Playing" and now == "Paused":
            self.worn_paused = True
            self.music_log.info("music: paused by the headphones")
            self.say("Headphones off, so the music's paused.", seconds=5, tag="Music",
                     owner="music")
        elif was == "Paused" and now == "Playing" and self.worn_paused:
            self.worn_paused = False
            self.say("Headphones back on. Playing.", seconds=4, tag="Music", owner="music")

    def output_worn(self):
        return bool(self.output and self.output[2])

    def output_changed(self, output, now):
        before, self.output = self.output, output
        if before is None:
            return  # just starting
        worn_before, worn_now = before[2], bool(output and output[2])
        if worn_before and not worn_now and self.music_playing() and self.music_guard.get():
            self.music_send("pause")
            self.output_paused = now
            self.music_log.info("music: paused, sound moved from %s to %s", before[1],
                                output and output[1])
            self.say("Headphones off, so I paused the music.", seconds=5, tag="Music",
                     owner="music")
        elif worn_now and not worn_before and self.output_paused \
                and now - self.output_paused < 30 * 60 \
                and self.music.get("status") == "Paused":
            self.output_paused = None
            self.music_send("play")
            self.say("Headphones back. Playing again.", seconds=4, tag="Music",
                     owner="music")

    # -- doing things

    def music_send(self, op):
        self.music_sent = time.time()
        self.worn_paused = False
        self.media.send(op)

    def lost_player(self):
        """The player is open but has gone quiet: Edge put its tab to sleep, or Windows
        dropped the paused song (it does that on the lock screen). Wake it and play on;
        if it doesn't wake, start it again. False if there's no player at all."""
        if self.waking:
            return True
        service = "spotify" if player_windows("spotify") else "youtube"
        if not wake_player():
            return False
        self.music_log.info("music: waking the %s player", service)
        self.waking = {"until": time.time() + 10, "service": service}
        self.media.start()  # so the song is seen the moment it's back
        return True

    def player_woke_not(self, service):
        """It didn't wake: start it again, where possible from where it was."""
        self.waking = None
        hide_player()
        self.music_log.info("music: the %s player didn't wake; starting it again", service)
        if service == "spotify":
            self.spotify_request("any", "")  # Spotify itself remembers where you were
        else:
            self.say("The player had fallen asleep, so I started it again.", seconds=5,
                     tag="Music")
            self.music_open(self.music_url)

    def music_command(self, op, query="", service=None):
        song = has_song(self.music)
        if op in ("search", "liked") or op == "any" and not song:
            if (service or self.music_service.get()) == "spotify":
                return self.spotify_request(op, query)
        if op == "next?":
            if song:
                op = "next"
            else:
                self.show_next()
                return
        if op in ("toggle", "pause", "next", "prev"):
            if not song:
                if op == "toggle":
                    return self.lost_player() or self.music_command("any")
                self.say("Nothing's playing. Try \u201cplay lofi\u201d.", seconds=5,
                         tag="Music")
                return
            self.output_paused = None
            self.music_send(op)
        elif op == "play":
            if song:
                self.output_paused = None
                self.music_send("play")
            elif not self.lost_player():
                self.music_command("any")
        elif op == "any":
            if song and self.music.get("status") != "Playing":
                self.music_send("play")
            elif not song:
                self.music_open(LIKED)
        elif op == "liked":
            self.music_open(LIKED)
        elif op == "what":
            if song:
                self.say(now_text(self.music), seconds=6, tag="Now playing", owner="music")
            else:
                self.say("Nothing's playing right now.", seconds=4, tag="Music")
        elif op in ("louder", "quieter", "mute"):
            volume({"louder": "up", "quieter": "down", "mute": "mute"}[op])
        elif op == "show":
            if not show_player():
                self.say("The player isn't open. Ask me to play something.", seconds=5,
                         tag="Music")
        elif op == "hide":
            self.player_hide = 0.0
            hide_player()
        elif op == "search":
            self.music_search(query)

    def music_search(self, query):
        self.say(f"Looking for {query}\u2026", seconds=4, tag="Music", owner="music")
        log = self.music_log

        def look():
            try:
                video = find_song(query)
            except Exception:
                log.exception("music: search failed")
                video = None
            self.music_found.put((query, song_url(video) if video else search_url(query)))

        threading.Thread(target=look, daemon=True).start()

    def music_open(self, url, sign_in=False):
        """Play `url` in the player window. The first time, it opens on Google's sign-in
        page (continuing to the music) and stays in view so you can sign in."""
        sign_in = sign_in or first_time("youtube")
        if url != HOME:
            self.music_url = url  # what to start again if the player falls asleep
        if sign_in:
            mark_signed_in("youtube")
            url = ("https://accounts.google.com/ServiceLogin?service=youtube&continue="
                   + urllib.parse.quote(url, safe=""))
        self.music_said = None
        self.player_hide = 0.0 if sign_in else time.time() + 120
        if not open_player(url, self.music_log):
            self.say("I need Microsoft Edge to play music, and I can't find it.",
                     seconds=8, tag="Music")
            return
        if sign_in:
            self.say("Sign in to YouTube Music in that window, once, so your Premium and "
                     "playlists work. After that it stays out of the way.", seconds=14,
                     tag="Music")

    # -- Spotify

    def spotify_setup(self):
        """Once: a free Spotify app of your own gives Blip a Client ID to sign in with."""
        def copy_redirect():
            self.root.clipboard_clear()
            self.root.clipboard_append(blip_spotify.REDIRECT)
            self.say("Copied. Paste it as the Redirect URI.", seconds=4, tag="Spotify")

        self.card("To play from Spotify, I need a Spotify app of your own (free, once):\n"
                  "1. Open the dashboard, sign in and create an app (any name).\n"
                  f"2. Redirect URI: {blip_spotify.REDIRECT}\n"
                  "3. Tick Web API, save, and copy the app's Client ID.",
                  tag="Set up Spotify", seconds=180,
                  buttons=[("Open dashboard", lambda: webbrowser.open(blip_spotify.DASHBOARD)),
                           ("Copy redirect URI", copy_redirect),
                           ("Paste Client ID", self.spotify_ask_client)])

    def spotify_ask_client(self):
        import blip_chat
        if self.spotify_box:
            self.spotify_box.focus()
            return

        def take(text):
            if not self.spotify.set_client(text):
                self.say("That doesn't look like a Client ID (32 letters and numbers).",
                         seconds=6, tag="Spotify")
                return False
            self.root.after(200, self.spotify_connect)
            return True

        def closed(_left):
            self.spotify_box = None

        colors, fonts = self.chat_style()
        self.spotify_box = blip_chat.AskBox(self.root, colors, fonts, self.upx(270), "",
                                            take, [], closed, title="SPOTIFY CLIENT ID")
        self.spotify_box.place(int(self.x) + self.w // 2,
                               int(self.area()[3] - self.h + self.head_y), self.area())
        self.spotify_box.focus()

    def spotify_connect(self):
        """Spotify's sign-in and consent page, in the player window."""
        if not self.spotify.client_id():
            return self.spotify_setup()
        url = self.spotify.sign_in(self.spotify_events)
        self.player_hide = 0.0
        if not open_player(url, self.music_log):
            self.say("I need Microsoft Edge to play music, and I can't find it.",
                     seconds=8, tag="Music")
            return
        mark_signed_in("spotify")
        self.say("Sign in to Spotify in that window and agree, so I can play your music. "
                 "It's Spotify's own page: I never see your password.", seconds=14,
                 tag="Spotify")

    def spotify_request(self, op, query):
        """Play on Spotify: a search, your liked songs, or where you left off."""
        if not self.spotify.client_id():
            self.spotify_pending = (op, query)
            return self.spotify_setup()
        if not self.spotify.connected():
            self.spotify_pending = (op, query)
            return self.spotify_connect()
        self.say(f"Looking on Spotify for {query}\u2026" if op == "search"
                 else "Starting Spotify\u2026", seconds=4, tag="Spotify", owner="music")
        spotify, events = self.spotify, self.spotify_events

        def run():
            try:
                device = spotify.web_player()
                if not device:
                    events.put(("open",))
                    device = spotify.wait_for_player()
                if not device:
                    events.put(("error", "The Spotify web player didn't come up. Show the "
                                         "player and check it's signed in."))
                    return
                if op == "search":
                    hit = spotify.find(query)
                    if not hit:
                        events.put(("error", f"Spotify found nothing for {query}."))
                        return
                    spotify.play(device, uris=[hit[0]])
                elif op == "liked":
                    spotify.play(device, context=spotify.liked())
                else:
                    try:
                        spotify.play(device)  # where you left off
                    except blip_spotify.SpotifyError:
                        spotify.play(device, context=spotify.liked())
            except blip_spotify.SpotifyError as error:
                events.put(("error", f"Spotify said: {error}"))
            except Exception as error:
                self.music_log.exception("spotify: request failed")
                events.put(("error", f"I couldn't reach Spotify ({error})."))

        threading.Thread(target=run, daemon=True).start()

    def spotify_event(self, event):
        kind = event[0]
        if kind == "open":
            self.music_said = None
            self.player_hide = time.time() + 120
            open_player(blip_spotify.WEB_PLAYER, self.music_log)
        elif kind == "connected":
            self.jump()
            self.say("Connected to Spotify!", seconds=4, tag="Spotify")
            pending, self.spotify_pending = self.spotify_pending, None
            if pending:
                self.root.after(4000, lambda: self.spotify_request(*pending))
        elif kind == "error":
            self.mood("worried", 3)
            self.say(event[1], seconds=8, tag="Spotify")

    def stop_music(self):
        self.spotify.stop_listening()
        self.media.stop()
        self.outputs.stop()
