"""Blip's memory and common sense: reminders, to-dos, notes, focus time, watchers and
routines, and how to read what you type about them.

No window code and no Claude calls here, so it all works offline. Everything is kept
in one file on this PC, blip_data.json. Times are seconds since 1970, shown and read
in local time."""

import copy
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

LISTS = ("reminders", "todos", "memories", "watchers", "routines", "activity")
ACTIVITY_DAYS = 30       # how long the record of finished things is kept
DONE_DAYS = 30           # and finished to-dos
MAX_TEXT = 500
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DEFAULT_HOUR = 9         # "tomorrow" or "every Friday" with no time


# --- the store ---------------------------------------------------------------

class Store:
    """Blip's data file. Every change is saved straight away."""

    def __init__(self, path, log=None):
        self.path, self.log = Path(path), log
        self.data = {name: [] for name in LISTS}
        self.data.update(next_id=1, state={})
        self.load()

    def load(self):
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except OSError:
            self.warn("could not read %s", self.path)
            return
        try:
            found = json.loads(raw)
            if not isinstance(found, dict):
                raise ValueError("not an object")
        except ValueError:
            # Keep the broken file: it may hold things worth getting back by hand.
            self.warn("%s is damaged; keeping a copy and starting afresh", self.path)
            try:
                os.replace(self.path, self.path.with_name(self.path.name + ".damaged"))
            except OSError:
                pass
            return
        for name in LISTS:
            items = found.get(name)
            if isinstance(items, list):
                self.data[name] = [i for i in items if isinstance(i, dict)]
        if isinstance(found.get("state"), dict):
            self.data["state"] = found["state"]
        ids = [i.get("id", 0) for name in LISTS for i in self.data[name]]
        self.data["next_id"] = max([int(found.get("next_id") or 1), *(n + 1 for n in ids)])

    def warn(self, message, *args):
        if self.log:
            self.log.warning(message, *args)

    def save(self):
        temp = self.path.with_name(self.path.name + ".tmp")
        try:
            temp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False),
                            encoding="utf-8")
            os.replace(temp, self.path)
        except OSError:
            self.warn("could not save %s", self.path)

    @property
    def state(self):
        return self.data["state"]

    def items(self, name):
        return self.data[name]

    def get(self, name, item_id):
        return next((i for i in self.data[name] if i.get("id") == item_id), None)

    def add(self, name, /, **fields):  # "name" may be a field too
        item = {"id": self.data["next_id"], "created": time.time(), **fields}
        self.data["next_id"] += 1
        self.data[name].append(item)
        self.save()
        return item

    def remove(self, name, item_id):
        """Take an item out. Returns it, so it can be put back."""
        item = self.get(name, item_id)
        if item:
            self.data[name].remove(item)
            self.save()
        return item

    def restore(self, name, item):
        if not self.get(name, item["id"]):
            self.data[name].append(item)
            self.save()

    def log_activity(self, kind, text, now=None):
        now = now or time.time()
        keep = now - ACTIVITY_DAYS * 86400
        self.data["activity"] = [a for a in self.data["activity"] if a.get("at", 0) > keep]
        self.data["todos"] = [t for t in self.data["todos"]
                              if not t.get("done") or t["done"] > now - DONE_DAYS * 86400]
        self.add("activity", kind=kind, text=text[:MAX_TEXT], at=now)

    # -- reminders

    def add_reminder(self, text, due, repeat=None):
        return self.add("reminders", text=text[:MAX_TEXT], due=float(due), repeat=repeat,
                        ringing=None)

    def ring_due(self, now=None):
        """Mark reminders whose time has come as ringing, until you answer them. A
        repeating one books its next time straight away."""
        now = now or time.time()
        changed = False
        for item in self.data["reminders"]:
            if item.get("due") is not None and item["due"] <= now:
                item["ringing"] = item["due"]
                item["due"] = (next_repeat(item["repeat"], item["due"], now)
                               if item.get("repeat") else None)
                changed = True
        if changed:
            self.save()

    def ringing(self):
        found = [r for r in self.data["reminders"] if r.get("ringing")]
        return sorted(found, key=lambda r: r["ringing"])

    def finish_reminder(self, item_id, now=None):
        item = self.get("reminders", item_id)
        if not item:
            return
        item["ringing"] = None
        self.log_activity("reminder", item["text"], now)
        if item.get("due") is None:
            self.remove("reminders", item_id)

    def snooze(self, item_id, until):
        """Ring again at `until`. A repeating reminder keeps its own times too."""
        item = self.get("reminders", item_id)
        if not item:
            return
        item["ringing"] = None
        if item.get("repeat"):
            self.add_reminder(item["text"], until)
        else:
            item["due"] = float(until)
        self.save()

    # -- to-dos

    def add_todo(self, text):
        return self.add("todos", text=text[:MAX_TEXT], done=None, urgent=is_urgent(text))

    def open_todos(self):
        """What to do, in the order to do it: urgent first, then oldest first."""
        found = [t for t in self.data["todos"] if not t.get("done")]
        return sorted(found, key=lambda t: (not t.get("urgent"), t["id"]))

    def finish_todo(self, item_id, now=None):
        item = self.get("todos", item_id)
        if item and not item.get("done"):
            item["done"] = now or time.time()
            self.log_activity("todo", item["text"], now)

    def reopen_todo(self, item_id):
        item = self.get("todos", item_id)
        if item:
            item["done"] = None
            self.data["activity"] = [
                a for a in self.data["activity"]
                if not (a.get("kind") == "todo" and a.get("text") == item["text"])]
            self.save()

    def match(self, name, wanted):
        """Items a few words (or a to-do's number in the list) could mean."""
        wanted = wanted.strip().strip(".\"'").lower()
        pool = self.open_todos() if name == "todos" else list(self.data[name])
        number = re.fullmatch(r"#?(\d+)", wanted)
        if number and name == "todos":
            n = int(number.group(1))
            return pool[n - 1:n] if n else []
        field = "name" if name == "routines" else "text"
        exact = [i for i in pool if str(i.get(field, "")).lower() == wanted]
        if exact:
            return exact
        words = [w for w in re.findall(r"\w+", wanted) if w not in ("the", "a", "an", "my")]
        if not words:
            return []
        return [i for i in pool
                if all(re.search(rf"\b{re.escape(w)}", str(i.get(field, "")).lower())
                       for w in words)]


def is_urgent(text):
    return bool(re.search(r"(?i)\b(urgent|asap|important|today)\b|!!", text))


# --- times -------------------------------------------------------------------

def next_repeat(repeat, after, now):
    """The first time later than `now` that a repeating reminder is due again."""
    if repeat.get("every_minutes"):
        step = max(1, int(repeat["every_minutes"])) * 60
        return after + step * (int(max(0, now - after) // step) + 1)
    days = repeat.get("days") or list(range(7))
    hour, minute = repeat.get("hour", DEFAULT_HOUR), repeat.get("minute", 0)
    day = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0,
                                              microsecond=0)
    for ahead in range(8):
        when = day + timedelta(days=ahead)
        if when.weekday() in days and when.timestamp() > now:
            return when.timestamp()
    return now + 86400


def when_text(stamp, now=None):
    """"today at 4:00 PM", "tomorrow at 9:00 AM", "Fri 4 Dec at 5:00 PM"."""
    now = datetime.fromtimestamp(now or time.time())
    when = datetime.fromtimestamp(stamp)
    clock = when.strftime("%I:%M %p").lstrip("0")
    days = (when.date() - now.date()).days
    if days == 0:
        day = "today"
    elif days == 1:
        day = "tomorrow"
    elif days == -1:
        day = "yesterday"
    else:
        day = f"{when:%a} {when.day} {when:%b}"
    return f"{day} at {clock}"


def repeat_text(repeat):
    if not repeat:
        return ""
    if repeat.get("every_minutes"):
        minutes = int(repeat["every_minutes"])
        if minutes % 60 == 0:
            hours = minutes // 60
            return "every hour" if hours == 1 else f"every {hours} hours"
        return f"every {minutes} minutes"
    days = sorted(repeat.get("days") or range(7))
    if len(days) == 7:
        name = "day"
    elif days == [0, 1, 2, 3, 4]:
        name = "weekday"
    else:
        name = " and ".join(WEEKDAYS[d].title() for d in days)
    clock = datetime(2000, 1, 1, repeat.get("hour", DEFAULT_HOUR),
                     repeat.get("minute", 0)).strftime("%I:%M %p").lstrip("0")
    return f"every {name} at {clock}"


NUMBER = r"(\d+|an?|one|two|three|four|five|ten|fifteen|twenty|thirty)"
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
         "fifteen": 15, "twenty": 20, "thirty": 30}
UNIT = r"(minutes?|mins?|hours?|hrs?|days?|weeks?)"
UNIT_MINUTES = {"m": 1, "h": 60, "d": 1440, "w": 10080}
CLOCK = r"(noon|midnight|(?:[01]?\d|2[0-3])(?:[:.][0-5]\d)?(?:\s*[ap]\.?m\b\.?)?)"
DAY = r"(today|tonight|tomorrow|(?:on |this |next )?(?:" + "|".join(WEEKDAYS) + r"))"
# Words that say "this is about a time" which the rules below didn't take in. Rather
# than guess and ring at the wrong moment, leave such a request to Claude.
UNREAD = re.compile(
    r"(?i)\b(every|next|later|soon|after|before|until|by|morning|afternoon|evening|night|"
    r"lunch|weekend|week|month|year|today|tonight|tomorrow|noon|midnight|"
    r"jan(uary)?|feb(ruary)?|march|april|may \d|june?|july?|aug(ust)?|sep(t|tember)?|"
    r"oct(ober)?|nov(ember)?|dec(ember)?|" + "|".join(WEEKDAYS) + r")\b|"
    r"\b\d{1,2}(st|nd|rd|th)\b|\b\d{1,2}[:/]\d{1,2}\b|\b(at|in) \d")


def amount(word):
    return int(word) if word.isdigit() else WORDS[word.lower()]


def read_clock(text):
    """(hour, minute, sure) for "4", "4:30pm", "16:00", "noon". `sure` is False when
    it could be morning or evening."""
    text = text.lower().replace(".m.", "m").replace(".m", "m")
    if text == "noon":
        return 12, 0, True
    if text == "midnight":
        return 0, 0, True
    found = re.fullmatch(r"(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)?\.?", text)
    if not found:
        return None
    hour, minute, half = int(found.group(1)), int(found.group(2) or 0), found.group(3)
    if half:
        if not 1 <= hour <= 12:
            return None
        return hour % 12 + (12 if half == "pm" else 0), minute, True
    sure = hour == 0 or hour > 12 or found.group(1).startswith("0")
    return hour, minute, sure


def parse_when(text, now=None):
    """Find the time in a request. Returns (due, repeat, the rest of the text), or
    None when there's no time here that can be read for certain."""
    now = now or time.time()
    today = datetime.fromtimestamp(now)
    rest = " " + " ".join(text.split()) + " "

    def take(pattern):
        nonlocal rest
        found = re.search(r"(?i)(?<![\w:])" + pattern + r"(?![\w:])", rest)
        if found:
            rest = rest[:found.start()] + " " + rest[found.end():]
        return found

    def done(due, repeat=None):
        left = " ".join(rest.split()).strip(" ,.-:")
        if UNREAD.search(left):
            return None
        return due, repeat, left

    # every 2 hours / every 30 minutes
    found = take(rf"every (?:{NUMBER} )?(minutes?|mins?|hours?|hrs?)")
    if found:
        every = amount(found.group(1) or "1") * UNIT_MINUTES[found.group(2)[0].lower()]
        if every < 1:
            return None
        return done(now + every * 60, {"every_minutes": every})

    # in 20 minutes / in half an hour
    found = take(r"in half an hour")
    if found:
        return done(now + 1800)
    found = take(rf"(?:in|after) {NUMBER} ?{UNIT}")
    if found:
        minutes = amount(found.group(1)) * UNIT_MINUTES[found.group(2)[0].lower()]
        return done(now + minutes * 60)

    repeat_days = None
    found = take(r"every ?(day|weekday|(?:" + "|".join(WEEKDAYS) + r")s?)")
    if found:
        word = found.group(1).lower()
        if word == "day":
            repeat_days = list(range(7))
        elif word == "weekday":
            repeat_days = list(range(5))
        else:
            repeat_days = [WEEKDAYS.index(word.rstrip("s"))]

    # A day and a time far apart may not belong together ("at 5 about Monday's plan").
    if not repeat_days:
        a = re.search(rf"(?i)(?<![\w:]){DAY}(?![\w:])", rest)
        b = re.search(rf"(?i)(?<![\w:])(?:(?:at|@) ?)?{CLOCK}(?![\w:])", rest)
        if a and b and re.search(r"(?:at|@|[ap]\.?m)", b.group(0), re.I):
            first, second = sorted((a, b), key=lambda m: m.start())
            if rest[first.end():second.start()].strip():
                return None
    day = None if repeat_days else take(DAY)
    day = day.group(1).lower() if day else None

    clock = take(rf"(?:at|@) ?{CLOCK}") or take(
        r"((?:1[0-2]|0?[1-9])(?:[:.][0-5]\d)?\s*[ap]\.?m\b\.?)")
    read = read_clock(clock.group(1)) if clock else None
    if clock and not read:
        return None

    if repeat_days:
        hour, minute, sure = read or (DEFAULT_HOUR, 0, True)
        if not sure and 1 <= hour <= 6:
            hour += 12
        repeat = {"days": repeat_days, "hour": hour, "minute": minute}
        return done(next_repeat(repeat, now, now), repeat)
    if not day and not read:
        return None

    offset = 0
    if day == "tomorrow":
        offset = 1
    elif day and day not in ("today", "tonight"):
        wanted = WEEKDAYS.index(day.split()[-1])
        offset = (wanted - today.weekday()) % 7 or 7

    def at(hour, minute, days):
        return (today.replace(hour=hour, minute=minute, second=0, microsecond=0)
                + timedelta(days=days)).timestamp()

    if not read:
        if day == "today":
            return None  # when today?
        return done(at(20 if day == "tonight" else DEFAULT_HOUR, 0, offset))
    hour, minute, sure = read
    if day == "tonight" and not sure and hour < 12:
        hour, sure = hour + 12, True
    if sure:
        due = at(hour, minute, offset)
        if due <= now:
            if day:
                return None  # that time has gone
            due = at(hour, minute, 1)
        return done(due)
    if offset:  # another day: 1 to 6 means the afternoon
        return done(at(hour + 12 if 1 <= hour <= 6 else hour, minute, offset))
    # Today, morning or evening not said: the next one in waking hours.
    choices = sorted(at(h, minute, d) for d in ((0,) if day else (0, 1))
                     for h in {hour % 12, hour % 12 + 12})
    ahead = [c for c in choices if c > now]
    awake = [c for c in ahead if 7 <= datetime.fromtimestamp(c).hour <= 21]
    if not ahead:
        return None
    return done((awake or ahead)[0])


# --- reading what you typed ---------------------------------------------------

POLITE = re.compile(r"(?i)^(?:(?:hey|ok|okay)[ ,]+)?(?:blip[ ,:]+)?"
                    r"(?:(?:can|could|will|would) you )?(?:please )?")
# Requests that start like this are for Blip, even when the rules can't read them.
BLIPS_JOB = re.compile(r"(?i)^(remind me\b|set (a )?reminder\b|remember\b|add (a )?"
                       r"(task|to-?do|reminder)\b|add:|note:|todo:|task:|focus\b|watch\b|"
                       r"tell me when\b|let me know when\b|when i say\b|every .+remind\b)")
CLIP_ACTIONS = {"summar": "summarize", "explain": "explain", "translat": "translate",
                "reply": "reply", "tasks": "tasks"}


def clean_title(text):
    text = re.sub(r"(?i)^(to |about |that |of |for )", "", text.strip(" ,.-:"))
    text = re.sub(r"(?i)\s+(on|at)$", "", text).strip(" ,.-:")
    return text[:1].upper() + text[1:]


MUSIC_ANY = {"music", "some music", "something", "a song", "songs", "some songs",
             "a tune", "some tunes", "tunes"}
MUSIC_LIKED = {"my liked songs", "liked songs", "my likes", "my favorites", "my favourites",
               "my favorite songs", "my favourite songs", "my songs", "my music"}
MUSIC_SAME = r"( the| this)?( music| song| track| songs)?"


def read_music(plain):
    """A music command ("play lofi", "pause", "skip", "what's playing"), or None.
    "next" alone comes back as op "next?": the next song if music is on, else your
    next task."""
    def music(op, query="", service=None):
        return {"action": "music", "op": op, "query": query, "service": service}

    if plain in ("pause", "next") or re.fullmatch(r"(pause|stop)" + MUSIC_SAME, plain) \
            and plain not in ("stop", "stop this"):
        return music("next?" if plain == "next" else "pause")
    if re.fullmatch(r"(play|resume|unpause|continue( playing)?)( the)?( music| song)?",
                    plain) and plain not in ("continue",):
        return music("play")
    if re.fullmatch(r"(skip|next)" + MUSIC_SAME + r"|play (the )?next( one| song| track)?"
                    r"|(next|another|different) (song|track)", plain):
        return music("next")
    if re.fullmatch(r"(previous|prev|last)( song| track| one)?|play (the )?(previous|last)"
                    r"( one| song| track)|(go )?back a (song|track)", plain):
        return music("prev")
    if re.fullmatch(r"what'?s( this| that)?( song| track)?( playing| on)?( now)?|"
                    r"what is (playing|this song)|what (song|music|track) is (this|playing|on)|"
                    r"(which|what) song is (this|that|playing)|now playing|name (of )?this song",
                    plain) and plain not in ("what's", "whats", "what's on", "whats on"):
        return music("what")
    if re.fullmatch(r"(volume up|louder|turn (it|the music|the volume) up|turn up the "
                    r"(music|volume))", plain):
        return music("louder")
    if re.fullmatch(r"(volume down|quieter|softer|turn (it|the music|the volume) down|"
                    r"turn down the (music|volume))", plain):
        return music("quieter")
    if re.fullmatch(r"(un)?mute( the)?( music| sound| volume)?", plain):
        return music("mute")
    if re.fullmatch(r"(show|open)( me)? (the )?(music|youtube music|spotify|music player|"
                    r"player)( window)?", plain):
        return music("show")
    if re.fullmatch(r"(hide|close)( the)? (music |youtube music |spotify )?(player|window)"
                    r"( window)?", plain):
        return music("hide")
    found = re.fullmatch(r"(?:play|put on|listen to)(?: me)? (.+?)"
                         r"(?: (?:on|from|in) (youtube(?: music)?|yt music|spotify))?", plain)
    if found:
        service = found.group(2) and ("spotify" if found.group(2) == "spotify" else "youtube")
        query = re.sub(r"^(the song|song|some|a few|a bit of)\s+", "", found.group(1)).strip()
        if query in MUSIC_ANY or query == "something":
            return music("any", service=service)
        if query in MUSIC_LIKED:
            return music("liked", service=service)
        return music("search", query, service)
    return None


def read_command(message, routines=(), now=None):
    """What a message typed into the box asks Blip to do, as a dict with an "action".
    {"action": "chat"} is for Claude; {"action": "unclear"} is a request for Blip that
    these rules can't read, so Claude is asked what it means."""
    now = now or time.time()
    raw = message.strip()
    if raw.startswith("?"):  # "?" first: straight to Claude, whatever it says
        return {"action": "chat", "message": raw[1:].strip()}
    chat = {"action": "chat", "message": raw}
    if "\n" in raw or len(raw) > MAX_TEXT:
        return chat
    text = " ".join(POLITE.sub("", raw).split())
    plain = text.rstrip("?.! ").lower()

    def full(pattern, source=None):
        return re.fullmatch("(?i)" + pattern, text.rstrip(" .!") if source is None
                            else source)

    for name in routines:
        if plain in (name.lower(), f"run {name.lower()}"):
            return {"action": "run_routine", "name": name}

    music = read_music(plain)
    if music:
        return music

    if re.fullmatch(r"(brief me|(show (me )?)?(my )?(morning )?briefing|"
                    r"what'?s (on )?(for )?today|my day)", plain):
        return {"action": "briefing"}
    if re.fullmatch(r"(wrap[ -]?up( my day)?|end of day|(draft )?(my )?stand[ -]?up)", plain):
        return {"action": "wrapup"}
    if re.fullmatch(r"(what'?s (pending|left|on my (to-?do )?list)|what is pending|"
                    r"(show |list )?(me )?(my )?(tasks?|to-?dos?|to-?do list))", plain):
        return {"action": "show", "what": "todos"}
    if re.fullmatch(r"what (should|do) i (do|work on) (next|now)|what'?s next|next task", plain):
        return {"action": "next"}
    if re.fullmatch(r"(show |list )?(me )?(my )?reminders", plain):
        return {"action": "show", "what": "reminders"}
    if re.fullmatch(r"(what do you remember|(show |list )?(me )?(my )?(memory|memories|notes))",
                    plain):
        return {"action": "show", "what": "memories"}
    if re.fullmatch(r"(show |open )?(me )?my stuff", plain):
        return {"action": "show", "what": "todos"}

    if re.fullmatch(r"(stop|end|cancel) (the )?focus( mode| time)?", plain):
        return {"action": "stop_focus"}
    found = full(rf"(?:start )?focus(?: mode| time)?(?: for)?(?: {NUMBER} ?"
                 r"(minutes?|mins?|m|hours?|hrs?|h)\b)?(?: on (.+))?")
    if found:
        minutes = 25
        if found.group(1):
            minutes = amount(found.group(1).lower()) * UNIT_MINUTES[found.group(2)[0].lower()]
        if 1 <= minutes <= 480:
            return {"action": "focus", "minutes": minutes,
                    "task": (found.group(3) or "").strip()}
        return {"action": "unclear", "message": raw}

    found = full(r"(summari[sz]e|explain|translate|reply to|draft a reply to|"
                 r"(?:make|create|extract) tasks from)(?: this| the copied| what i copied|"
                 r" copied| the clipboard| my clipboard| clipboard)"
                 r"(?: text| error| message| email| code)?(?: (?:in|to|into) (\w+))?")
    if found:
        verb = found.group(1).lower()
        key = next(v for k, v in CLIP_ACTIONS.items() if k in verb)
        return {"action": "clipboard", "kind": key, "language": found.group(2) or ""}
    if re.fullmatch(r"(look at|ask about|help( me)? with) (my |the |this )?screen|"
                    r"(take a )?screenshot", plain):
        return {"action": "screen"}

    if full(r"(?:remind me|set (?:a )?reminder|add (?:a )?reminder)\b.*") or \
            re.match(r"(?i)(every .+? remind me\b|remember to .+)", text):
        body = re.sub(r"(?i)\b(remind me|set (a )?reminder|add (a )?reminder|"
                      r"remember(?= to))\b:?", " ", text, count=1)
        read = parse_when(body.rstrip(" .!"), now)
        if read:
            due, repeat, left = read
            title = clean_title(left)
            if title:
                return {"action": "reminder", "text": title, "due": due, "repeat": repeat}
        elif text.lower().startswith("remember to ") and not UNREAD.search(body):
            return {"action": "todo", "text": clean_title(body)}  # no time: a to-do
        return {"action": "unclear", "message": raw}

    found = (full(r"(?:add(?: a)?(?: new)? (?:task|to-?do)|todo|to-do|task|add):\s*(.+)")
             or full(r"add (?:a )?(?:new )?(?:task|to-?do) (?:to )?(.+)")
             or full(r"add (.+) to (?:my )?(?:to-?do|task)s?(?: list)?"))
    if found:
        return {"action": "todo", "text": clean_title(found.group(1))}
    found = (full(r"(?:done|finished|completed|tick off)[: ]+(.+)")
             or full(r"mark (.+?) (?:as )?(?:done|complete|finished)"))
    if found:
        return {"action": "done", "which": found.group(1)}

    found = full(r"(?:remember(?: that)?|note:)\s*(.+)")
    if found and not text.endswith("?"):
        return {"action": "memory", "text": found.group(1).strip()}
    found = full(r"forget (?:about |that |what i said about )?(.+)")
    if found and found.group(1).lower() not in ("it", "that", "this", "everything"):
        return {"action": "forget", "which": found.group(1)}

    found = full(r"(?:tell me|let me know) when (\S+) is (back )?(up|down|online|offline)")
    if found and looks_like_site(found.group(1)):
        down = found.group(3).lower() in ("down", "offline")
        return {"action": "watch", "kind": "site_down" if down else "site_up",
                "target": as_url(found.group(1))}
    found = full(r"(?:tell me|let me know) when (?:the )?file (.+?) "
                 r"(appears|exists|shows up|changes|is updated)")
    if found:
        changes = found.group(2).lower() in ("changes", "is updated")
        return {"action": "watch", "kind": "file_changes" if changes else "file_appears",
                "target": found.group(1).strip("\"'")}
    found = full(r"(?:tell me|let me know) when (\S+\.exe) (?:closes|exits|finishes|stops)")
    if found:
        return {"action": "watch", "kind": "program_closes", "target": found.group(1)}

    if BLIPS_JOB.match(text):
        return {"action": "unclear", "message": raw}
    return chat


# --- watchers ----------------------------------------------------------------

WATCH_KINDS = ("site_up", "site_down", "file_appears", "file_changes", "program_closes")
WATCH_EVERY = 60          # seconds between checks
WATCH_DAYS = 7            # a watcher that never comes true is dropped after this long


def looks_like_site(text):
    return bool(re.fullmatch(r"(?i)(https?://\S+|(localhost|[\w-]+(\.[\w-]+)+)(:\d+)?(/\S*)?)",
                             text))


def as_url(text):
    if re.match(r"(?i)https?://", text):
        return text
    local = re.match(r"(?i)(localhost|127\.|192\.168\.|10\.)", text)
    return ("http://" if local else "https://") + text


def watch_text(watcher):
    target = watcher.get("target", "")
    return {"site_up": f"{target} to be up", "site_down": f"{target} to go down",
            "file_appears": f"the file {target} to appear",
            "file_changes": f"the file {target} to change",
            "program_closes": f"{target} to close"}.get(watcher.get("kind"), target)


def watch_news(watcher):
    target = watcher.get("target", "")
    return {"site_up": f"{target} is up.", "site_down": f"{target} is down.",
            "file_appears": f"The file {target} has appeared.",
            "file_changes": f"The file {target} has changed.",
            "program_closes": f"{target} has closed."}.get(watcher.get("kind"), target)


def site_answers(url):
    """True if the site answered without an error, False if not."""
    request = urllib.request.Request(url, headers={"User-Agent": "Blip-watcher"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            return reply.status < 400
    except urllib.error.HTTPError as error:
        return error.code in (401, 403)  # it's there, it just wants you to sign in
    except (OSError, ValueError):
        return False


def file_stamp(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return [info.st_mtime, info.st_size]


def program_running(name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, timeout=30, errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if out.returncode:
        raise OSError(out.stderr.strip() or "tasklist failed")
    return f'"{name.lower()}"' in out.stdout.lower()


def check_watcher(watcher):
    """(has it come true?, what to remember for next time). May take a while, so run
    it away from the window thread. Leaves `watcher` alone."""
    kind, target = watcher["kind"], watcher["target"]
    seen = copy.deepcopy(watcher.get("seen") or {})
    if kind in ("site_up", "site_down"):
        up = site_answers(target)
        if kind == "site_up":
            return up, seen
        # One missed answer can be a blip in the network: wait for two in a row.
        seen["misses"] = 0 if up else seen.get("misses", 0) + 1
        return seen["misses"] >= 2, seen
    if kind == "file_appears":
        return os.path.exists(target), seen
    if kind == "file_changes":
        now = file_stamp(target)
        if "stamp" not in seen:
            return False, {"stamp": now}
        return now != seen["stamp"], seen
    if kind == "program_closes":
        running = program_running(target)
        was = seen.get("ran", False)
        seen["ran"] = was or running
        return was and not running, seen
    return False, seen


# --- routines ----------------------------------------------------------------

STEP_KINDS = ("open", "briefing", "focus", "say")
MAX_STEPS = 10
# Opening one of these would run a script, which a routine may not do.
SCRIPT_TYPES = (".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
                ".wsf", ".wsh", ".hta", ".scr", ".msi", ".reg", ".pif", ".cpl", ".msc",
                ".jar", ".py", ".pyw", ".scf", ".inf")


def check_steps(steps):
    """Tidy a routine's steps, or raise ValueError saying what's wrong with them."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError(f"a routine needs 1 to {MAX_STEPS} steps")
    tidy = []
    for step in steps:
        kind = step.get("do") if isinstance(step, dict) else None
        if kind == "open":
            target = str(step.get("target") or "").strip().strip('"')
            if not target or len(target) > MAX_TEXT or any(c in target for c in "\r\n\0"):
                raise ValueError("an 'open' step needs one app, file, folder or web address")
            link = bool(re.match(r"(?i)(https?|mailto):", target))
            if not link and re.match(r"(?i)[a-z][a-z0-9+.-]+:", target):
                raise ValueError(f"only web and mail links can be opened: {target}")
            if not link and target.rstrip(" .").lower().endswith(SCRIPT_TYPES):
                raise ValueError(f"a routine can't run scripts or installers: {target}")
            tidy.append({"do": "open", "target": target})
        elif kind == "briefing":
            tidy.append({"do": "briefing"})
        elif kind == "focus":
            minutes = step.get("minutes")
            if not isinstance(minutes, int) or not 1 <= minutes <= 480:
                raise ValueError("a focus step needs 1 to 480 minutes")
            tidy.append({"do": "focus", "minutes": minutes})
        elif kind == "say":
            line = " ".join(str(step.get("text") or "").split())[:200]
            if not line:
                raise ValueError("a 'say' step needs something to say")
            tidy.append({"do": "say", "text": line})
        else:
            raise ValueError(f"unknown step: {kind!r}")
    return tidy


def step_text(step):
    kind = step["do"]
    if kind == "open":
        return f"Open {step['target']}"
    if kind == "briefing":
        return "Show your briefing"
    if kind == "focus":
        return f"Start {step['minutes']} minutes of focus"
    return f"Say “{step['text']}”"


# --- the briefing and the wrap-up --------------------------------------------

def day_bounds(now):
    start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def listed(lines, limit):
    shown = [f"• {line}" for line in lines[:limit]]
    if len(lines) > limit:
        shown.append(f"• and {len(lines) - limit} more")
    return shown


def briefing(store, now=None, limit=4):
    """(headline, details): what today holds and where to start."""
    now = now or time.time()
    start, end = day_bounds(now)
    overdue = [r["text"] for r in store.ringing()]
    later = sorted((r for r in store.items("reminders")
                    if r.get("due") is not None and r["due"] < end), key=lambda r: r["due"])
    todos = store.open_todos()
    carried = [t for t in todos if t.get("created", now) < start]
    parts = []
    if overdue:
        parts += ["Waiting for you:", *listed(overdue, limit)]
    if later:
        parts += ["Later today:", *listed(
            [f"{when_text(r['due'], now).split(' at ')[1]}  {r['text']}" for r in later], limit)]
    if todos:
        title = f"To do ({len(todos)}"
        title += f", {len(carried)} from before):" if carried else "):"
        parts += [title, *listed([t["text"] for t in todos], limit)]
    if not parts:
        return "A clear day: no reminders or to-dos yet.", ""
    first = (overdue + [t["text"] for t in todos] + [r["text"] for r in later])[0]
    return f"Start with: {first}", "\n".join(parts)


def wrapup(store, now=None):
    """(headline, details, standup text): what got done and what carries over."""
    now = now or time.time()
    start, end = day_bounds(now)
    today = [a for a in store.items("activity") if start <= a.get("at", 0) < end]
    done = [a["text"] for a in today if a["kind"] in ("todo", "reminder")]
    focus = [a["text"] for a in today if a["kind"] == "focus"]
    projects = list(dict.fromkeys(a["text"] for a in today if a["kind"] == "claude"))
    todos = [t["text"] for t in store.open_todos()]
    did = done + [f"Focused: {f}" for f in focus]
    if projects:
        did.append("Worked with Claude Code on " + ", ".join(projects))
    standup = ["Done today:", *([f"- {d}" for d in did] or ["- (nothing recorded)"]),
               "", "Next:", *([f"- {t}" for t in todos] or ["- (nothing listed)"])]
    parts = []
    if did:
        parts += ["Done:", *listed(did, 5)]
    if todos:
        parts += ["Carries over:", *listed(todos, 5)]
    count = len(done)
    head = (f"{count} thing{'s' * (count != 1)} ticked off today." if count
            else "Nothing ticked off today.")
    return head, "\n".join(parts), "\n".join(standup)


def memory_context(store, limit=6000):
    """What Blip knows, for Claude to answer from. Newest first when space runs out."""
    notes = [f"- {m['text']}" for m in reversed(store.items("memories"))]
    todos = [f"- {t['text']}" for t in store.open_todos()]
    reminders = [f"- {when_text(r['due'])}: {r['text']}"
                 for r in sorted(store.items("reminders"), key=lambda r: r.get("due") or 0)
                 if r.get("due") is not None]
    parts = []
    for title, lines in (("Things the user asked you to remember", notes),
                         ("Their open to-dos", todos), ("Their coming reminders", reminders)):
        if lines:
            parts.append(title + ":\n" + "\n".join(lines))
    return "\n\n".join(parts)[:limit]
