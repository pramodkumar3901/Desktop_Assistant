"""Blip the assistant: acts on what you type, and speaks up at the right moment.

`Assistant` is mixed into the main Blip in blip.pyw, which does the drawing and the
speech cards. Mini Blips have no assistant of their own."""

import os
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import blip_assist
import blip_brain
import blip_panels
import blip_providers
import blip_session
import blip_windows

DATA_FILE = Path(__file__).with_name("blip_data.json")   # yours; never in git or updates
ACCENT = "#ff9f1c"
NOTICE_SECONDS = 60      # how long a card that needs you stays up
NOTICE_AGAIN = 5 * 60    # and how long after it goes before it comes back
PRESENCE_EVERY = 5       # seconds between looks at whether it's a good moment
WRAPUP_HOUR = 18         # offer the wrap-up from this hour
DAY_STARTS = 5           # a new day, for the briefing, starts at this hour
MAX_WATCHERS = 10
CLIP_MAX_CHARS = 12000
CHAT_NOTE = (
    "\n\nBlip itself keeps the user's reminders, to-dos and notes. You can't change them: "
    "to add or finish one, tell the user to type it in Blip's box, such as \"remind me "
    "at 4 to ...\", \"add: ...\", \"done ...\" or \"remember that ...\"."
)


class Assistant:
    # -- setting up

    def init_assistant(self, settings, log):
        self.assist_log = log
        self.store = blip_brain.Store(DATA_FILE, log)
        self.good_timing = tk.BooleanVar(value=bool(settings.get("good_timing", True)))
        self.daily_briefing = tk.BooleanVar(value=bool(settings.get("daily_briefing", True)))
        for var in (self.good_timing, self.daily_briefing):
            var.trace_add("write", lambda *_: self.save())
        self.jobs = queue.Queue()
        self.job = None              # what Claude is being asked right now
        self.watch_results = queue.Queue()
        self.checking_watchers = False
        self.next_watch = time.time() + 10
        self.busy_why = None         # "away", "presenting"... when it's a bad moment
        self.next_presence = 0.0
        self.next_reminder_look = 0.0
        self.notice_after = {}       # card -> don't show it again before this time
        self.held = []               # news kept for a better moment
        self.assistant_started = time.time()
        self.panel = self.text_window = self.picker = self.preview = None

    def assistant_settings(self):
        return {"good_timing": self.good_timing.get(),
                "daily_briefing": self.daily_briefing.get()}

    def assistant_menu(self, menu, submenu):
        menu.add_command(label="My stuff\u2026", command=self.show_stuff)
        menu.add_command(label="Today's briefing", command=self.show_briefing)
        menu.add_command(label="Wrap up my day", command=self.show_wrapup)
        focus = submenu()
        for minutes in (25, 45, 60):
            focus.add_command(label=f"{minutes} minutes",
                              command=lambda m=minutes: self.start_focus(m))
        focus.add_command(label="Stop focusing", command=self.stop_focus)
        menu.add_cascade(label="Focus", menu=focus)
        copied = submenu()
        for label, kind in (("Summarize it", "summarize"), ("Explain it", "explain"),
                            ("Translate it to English", "translate"),
                            ("Draft a reply", "reply"), ("Make tasks from it", "tasks")):
            copied.add_command(label=label, command=lambda k=kind: self.start_clip(k))
        menu.add_cascade(label="Help with copied text", menu=copied)
        menu.add_command(label="Ask about my screen\u2026", command=self.start_screen,
                         accelerator="Ctrl+Alt+S")

    def card(self, text, tag="Blip", buttons=(), detail=None, seconds=None, owner=None):
        if seconds is None:
            seconds = max(8.0, 3 + (len(text) + len(detail or "")) * 0.06)
        self.say(text, seconds=seconds, tag=tag, buttons=list(buttons), detail=detail,
                 accent=ACCENT, width=250, owner=owner)

    # -- what you typed

    def handle_message(self, message):
        """The box's Enter. True if the message was taken."""
        names = [r.get("name", "") for r in self.store.items("routines")]
        command = blip_brain.read_command(message, names)
        if command["action"] == "chat":
            return self.ask(command["message"])
        if command["action"] == "unclear":
            return self.start_job("understand", message, "Working out what you mean\u2026",
                                  lambda brain: blip_assist.interpret(brain, message))
        self.run_command(command, message)
        return True

    def edit_button(self, name, item, message):
        def edit():
            self.store.remove(name, item["id"])
            self.ask_draft = message
            self.open_ask()
        return ("Edit", edit)

    def undo_button(self, name, item):
        def undo():
            self.store.remove(name, item["id"])
            self.card("Undone.", seconds=3)
        return ("Undo", undo)

    def added(self, name, item, message, text, tag):
        """Show what was understood, with a way to put it right."""
        self.jump()
        self.mood("happy", 2)
        self.card(text, tag=tag, seconds=20,
                  buttons=[("OK", None), self.edit_button(name, item, message),
                           self.undo_button(name, item)])

    def run_command(self, command, message):
        action = command["action"]
        if action == "reminder":
            item = self.store.add_reminder(command["text"], command["due"], command["repeat"])
            when = (blip_brain.repeat_text(command["repeat"]) + ", next "
                    if command["repeat"] else "") + blip_brain.when_text(command["due"])
            self.added("reminders", item, message,
                       f"{command['text']}\n{when[:1].upper()}{when[1:]}", "Reminder set")
        elif action == "todo":
            item = self.store.add_todo(command["text"])
            self.added("todos", item, message, command["text"], "Added to your list")
        elif action == "memory":
            item = self.store.add("memories", text=command["text"])
            self.added("memories", item, message, command["text"], "I'll remember")
        elif action == "done":
            self.finish_by_name(command["which"])
        elif action == "forget":
            self.forget_by_name(command["which"])
        elif action == "show":
            self.show_stuff(command["what"])
        elif action == "next":
            self.show_next()
        elif action == "briefing":
            self.show_briefing()
        elif action == "wrapup":
            self.show_wrapup()
        elif action == "focus":
            self.start_focus(command["minutes"], command["task"])
        elif action == "stop_focus":
            self.stop_focus()
        elif action == "clipboard":
            self.start_clip(command["kind"], command["language"])
        elif action == "screen":
            self.root.after(150, self.start_screen)  # let the box close first
        elif action == "watch":
            self.add_watcher(command["kind"], command["target"], message)
        elif action == "routine":
            self.offer_routine(command, message)
        elif action == "run_routine":
            self.run_routine(command["name"])
        elif action == "clarify":
            def answer():
                self.ask_draft = message + " "
                self.open_ask()
            self.mood("curious", 3)
            self.card(command["question"], tag="One question", seconds=40,
                      buttons=[("Answer", answer)])
        elif action == "unsupported":
            self.mood("worried", 3)
            self.card(command["reason"], tag="I can't do that yet", seconds=30,
                      buttons=[("Ask Claude", lambda: self.ask(message))])

    def finish_by_name(self, which):
        found = self.store.match("todos", which)
        if len(found) == 1:
            item = found[0]
            self.store.finish_todo(item["id"])
            self.jump()
            self.mood("excited", 2.5)

            def undo():
                self.store.reopen_todo(item["id"])
                self.card("Back on the list.", seconds=3)
            self.card(item["text"], tag="Done", buttons=[("OK", None), ("Undo", undo)])
            return
        ringing = [r for r in self.store.match("reminders", which) if r.get("ringing")]
        if not found and len(ringing) == 1:
            self.store.finish_reminder(ringing[0]["id"])
            self.card(ringing[0]["text"], tag="Done")
            return
        self.card("A few to-dos match that. Pick one in the list." if found
                  else "I couldn't find that on your list.", tag="To-do",
                  buttons=[("Show list", lambda: self.show_stuff("todos"))])

    def forget_by_name(self, which):
        found = self.store.match("memories", which)
        if len(found) != 1:
            self.card("A few notes match that. Delete the right one in the list." if found
                      else "I couldn't find a note about that.", tag="Memory",
                      buttons=[("Show memory", lambda: self.show_stuff("memories"))])
            return
        item = found[0]

        def forget():
            self.store.remove("memories", item["id"])
            self.card("Forgotten.", seconds=3)
        self.card("Forget this?", tag="Memory", detail=item["text"], seconds=30,
                  buttons=[("Keep it", None), ("Forget", forget)])

    def show_next(self):
        todos = self.store.open_todos()
        if not todos:
            self.card("Your list is empty. Add something with \u201cadd: ...\u201d.",
                      tag="Next")
            return
        item = todos[0]
        why = "It's marked urgent." if item.get("urgent") else "It's been waiting longest."

        def done():
            self.store.finish_todo(item["id"])
            self.card(item["text"], tag="Done")
        self.card(item["text"], tag="Do this next", detail=why, seconds=30,
                  buttons=[("Focus 25 min", lambda: self.start_focus(25, item["text"])),
                           ("Done", done)])

    # -- My stuff

    def show_stuff(self, tab="todos"):
        if self.panel and self.panel.alive():
            self.panel.show(tab)
            self.panel.focus()
            return
        colors, fonts = self.chat_style()

        def closed():
            self.panel = None

        def remove(name):
            return lambda item_id: self.store.remove(name, item_id)

        def run(item_id):
            item = self.store.get("routines", item_id)
            if item:
                self.panel.close()
                self.run_routine(item["name"])

        actions = {("todos", "Done"): self.store.finish_todo,
                   ("todos", "Delete"): remove("todos"),
                   ("reminders", "Delete"): remove("reminders"),
                   ("memories", "Delete"): remove("memories"),
                   ("watchers", "Delete"): remove("watchers"),
                   ("routines", "Run"): run,
                   ("routines", "Delete"): remove("routines")}
        self.hush()
        self.panel = blip_panels.MyStuff(self.root, colors, fonts, self.store, tab, actions,
                                         closed, self.area(), self.ui)
        self.panel.focus()

    # -- the briefing and the wrap-up

    def show_briefing(self):
        head, details = blip_brain.briefing(self.store)
        buttons = [("My stuff", self.show_stuff)]
        if self.store.open_todos():
            first = self.store.open_todos()[0]["text"]
            buttons.insert(0, ("Focus 25 min", lambda: self.start_focus(25, first)))
        self.mood("happy", 2.5)
        self.card(head, tag="Today", detail=details or None, buttons=buttons,
                  seconds=90 if details else 10)

    def show_wrapup(self):
        head, details, standup = blip_brain.wrapup(self.store)

        def copy():
            self.put_on_clipboard(standup)
            self.card("Standup draft copied. Check it before you send it.", seconds=5)
        self.mood("happy", 2.5)
        self.card(head, tag="Wrap-up", detail=details or None, seconds=90,
                  buttons=[("Copy standup", copy), ("My stuff", self.show_stuff)])

    # -- focus

    def focus_now(self):
        return self.store.state.get("focus")

    def focusing(self):
        """True while a focus session is running: Blip keeps out of the way."""
        focus = self.parent is None and getattr(self, "store", None) and self.focus_now()
        return bool(focus and not focus.get("over"))

    def start_focus(self, minutes, task=""):
        now = time.time()
        self.store.state["focus"] = {"started": now, "until": now + minutes * 60,
                                     "task": task, "over": False}
        self.store.save()
        self.notice_after.pop(("focus",), None)
        self.mood("happy", 2)
        about = f" on {task}" if task else ""
        self.card(f"Focus for {minutes} minutes{about}. I'll hold the small stuff.",
                  tag="Focus", seconds=8, buttons=[("OK", None), ("Stop", self.stop_focus)])

    def log_focus(self, focus, until):
        minutes = int(round((min(until, focus["until"]) - focus["started"]) / 60))
        if minutes >= 1:
            task = f" on {focus['task']}" if focus.get("task") else ""
            self.store.log_activity("focus", f"{minutes} min{task}")

    def end_focus(self):
        focus = self.store.state.pop("focus", None)
        if focus:
            self.log_focus(focus, time.time())
            self.store.save()
        return focus

    def stop_focus(self):
        if self.end_focus():
            self.card("Focus stopped.", tag="Focus", seconds=4)
        else:
            self.card("You weren't in focus time.", tag="Focus", seconds=4)

    def focus_card(self, focus):
        task = focus.get("task")

        def done():
            self.end_focus()
            self.jump()
            self.mood("excited", 2.5)
            matching = self.store.match("todos", task) if task else []
            if len(matching) == 1:
                item = matching[0]
                self.card(f"Nice work. Tick off \u201c{item['text']}\u201d too?", tag="Focus",
                          seconds=30, buttons=[
                              ("Tick it off", lambda: self.finish_by_name(item["text"])),
                              ("Not yet", None)])
            else:
                self.card("Nice work.", tag="Focus", seconds=4)

        def more():
            self.end_focus()
            self.start_focus(15, task or "")

        def stop():
            self.end_focus()
            self.card("That's fine. It stays on your list if it was there.", tag="Focus",
                      seconds=5)
        self.card("Time's up" + (f" on {task}" if task else "") + ". How did it go?",
                  tag="Focus", seconds=NOTICE_SECONDS,
                  buttons=[("Went well", done), ("15 more", more), ("Not done", stop)])

    # -- good timing

    def holding(self):
        """Why small news should wait, or None."""
        focus = self.focus_now()
        if focus and not focus.get("over"):
            return "focus"
        return self.busy_why if self.good_timing.get() else None

    def assistant_window_open(self):
        return bool(self.picker or (self.preview and self.preview.alive()))

    def assistant_busy(self):
        """True when an update or a trick would get in the way. Being away doesn't
        count: that's a good moment to update."""
        return bool(self.job or self.assistant_window_open()
                    or self.holding() not in (None, "away")
                    or (self.panel and self.panel.alive()))

    def hold_alert(self, event):
        """Keep a Claude Code alert for later if now is a bad moment. True if kept."""
        why = self.holding()
        kind = event.get("hook_event_name")
        if not why or event.get("source") == "test" or not self.claude_alerts.get():
            return False
        if why == "focus" and kind == "Notification":
            return False  # Claude can't carry on without you
        project = Path(str(event.get("cwd") or "")).name or "a session"
        message = " ".join(str(event.get("message") or "").split())[:100]
        line = {"Stop": f"Claude finished in {project}",
                "Notification": f"{project} needs you"}.get(kind, f"{project}: {message}")
        self.hold(line)
        return True

    def hold(self, line):
        if line not in self.held:
            self.held.append(line)
            del self.held[:-20]

    def note_claude_done(self, event):
        if event.get("source") != "test":
            project = Path(str(event.get("cwd") or "")).name
            if project:
                self.store.log_activity("claude", project)

    # -- speaking up

    def can_notify(self):
        return (not self.door and not self.dragging and self.air == 0 and not self.leap
                and not self.menu_open and not self.ask_box and not self.chat_asks
                and not self.assistant_window_open()
                and (not self.bubble_until or self.card_owner in ("chat", "job")))

    def due_notice(self, now):
        """(key, function that shows its card, urgent) for what needs saying, or None."""
        def ready(key):
            return now >= self.notice_after.get(key, 0)

        for item in self.store.ringing():
            key = ("reminder", item["id"], item["ringing"])
            if ready(key):
                return key, lambda i=item: self.reminder_card(i), True
        for item in self.store.items("watchers"):
            key = ("watch", item["id"])
            if item.get("fired") and ready(key):
                return key, lambda i=item: self.watcher_card(i), True
        focus = self.focus_now()
        if focus and focus.get("over") and ready(("focus",)):
            return ("focus",), lambda: self.focus_card(focus), True
        return None

    def daily_notice(self, now):
        """The morning briefing, then in the evening an offer to wrap up. Once a day."""
        if (not self.daily_briefing.get() or self.holding() or self.job or self.chat_turn
                or self.drafting or self.act not in (None, "wait")
                or now - self.assistant_started < 20 or blip_windows.idle_seconds() > 60):
            return None
        moment = datetime.fromtimestamp(now)
        if moment.hour < DAY_STARTS:
            return None
        day, state = moment.date().isoformat(), self.store.state
        if state.get("briefed") != day:
            state["briefed"] = day
            self.store.save()
            if self.store.open_todos() or any(
                    r.get("due") is not None
                    and r["due"] < blip_brain.day_bounds(now)[1]
                    for r in self.store.items("reminders")):
                return self.show_briefing
            return None
        start = blip_brain.day_bounds(now)[0]
        if (moment.hour >= WRAPUP_HOUR and state.get("wrapped") != day
                and any(a.get("at", 0) >= start for a in self.store.items("activity"))):
            state["wrapped"] = day
            self.store.save()
            return lambda: self.card("Ready to wrap up the day?", tag="Wrap-up", seconds=60,
                                     buttons=[("Show me", self.show_wrapup),
                                              ("Not today", None)])
        return None

    def reminder_card(self, item):
        item_id, now = item["id"], time.time()

        def done():
            self.store.finish_reminder(item_id)
            self.jump()
            self.mood("happy", 2)

        def snooze(until):
            self.store.snooze(item_id, until)
            self.card(f"I'll remind you {blip_brain.when_text(until)}.", seconds=4)

        tomorrow = datetime.fromtimestamp(now + 86400).replace(
            hour=blip_brain.DEFAULT_HOUR, minute=0, second=0).timestamp()
        late = (f"It was due {blip_brain.when_text(item['ringing'], now)}."
                if now - item["ringing"] > 5 * 60 else None)
        self.card(item["text"], tag="Reminder", detail=late, seconds=NOTICE_SECONDS,
                  buttons=[("Done", done),
                           ("In 10 min", lambda: snooze(time.time() + 600)),
                           ("Tomorrow", lambda: snooze(tomorrow))])

    def watcher_card(self, item):
        self.card(blip_brain.watch_news(item), tag="You asked me to watch",
                  seconds=NOTICE_SECONDS,
                  buttons=[("Got it",
                            lambda: self.store.remove("watchers", item["id"]))])

    def speak_up(self, now):
        notice = self.due_notice(now)
        if notice:
            key, show, _ = notice
            if not self.can_notify():
                return
            self.notice_after[key] = now + NOTICE_SECONDS + NOTICE_AGAIN
            self.wake_for_notice()
            show()
            self.phone_until = now + 12
            self.wave_until = now + 8
            return
        if not self.can_notify() or self.card_owner in ("chat", "job"):
            return
        if self.held and not self.holding():
            lines, self.held = self.held, []
            self.wake_for_notice()
            self.card("While you were busy:", tag="Catch-up", buttons=[("OK", None)],
                      detail="\n".join(blip_brain.listed(lines, 6)), seconds=45)
            return
        daily = self.daily_notice(now)
        if daily:
            self.wake_for_notice()
            daily()

    def wake_for_notice(self):
        if self.skill:
            self.stop_skill()
        if self.act not in (None, "wait", "download"):
            self.act, self.lean = None, None
        self.jump()

    # -- watchers

    def add_watcher(self, kind, target, message):
        if kind.startswith("file"):
            target = os.path.expandvars(os.path.expanduser(target))
            if not os.path.isabs(target):
                self.card("Give me the file's full path, such as C:\\work\\report.pdf.",
                          tag="Watching")
                return
        if len(self.store.items("watchers")) >= MAX_WATCHERS:
            self.card(f"I'm already watching {MAX_WATCHERS} things. Delete one first.",
                      tag="Watching", buttons=[("Show them",
                                                lambda: self.show_stuff("watchers"))])
            return
        item = self.store.add("watchers", kind=kind, target=target, seen={}, fired=False)
        self.next_watch = 0.0
        self.added("watchers", item, message,
                   f"I'll tell you when I see {blip_brain.watch_text(item)}."
                   if kind != "program_closes" else
                   f"I'll tell you when {target} closes (once I've seen it running).",
                   "Watching")

    def check_watchers(self, now):
        while True:
            try:
                item_id, came_true, seen = self.watch_results.get_nowait()
            except queue.Empty:
                break
            if item_id is None:
                self.checking_watchers = False
                continue
            item = self.store.get("watchers", item_id)
            if item and not item.get("fired") and (came_true or seen != item.get("seen")):
                item["seen"], item["fired"] = seen, came_true
                self.store.save()
        if self.checking_watchers or now < self.next_watch:
            return
        self.next_watch = now + blip_brain.WATCH_EVERY
        for item in list(self.store.items("watchers")):
            if not item.get("fired") and now - item["created"] > \
                    blip_brain.WATCH_DAYS * 86400:
                self.store.remove("watchers", item["id"])
                self.hold(f"I stopped waiting for {blip_brain.watch_text(item)} after "
                          f"{blip_brain.WATCH_DAYS} days")
        waiting = [dict(w) for w in self.store.items("watchers") if not w.get("fired")]
        if not waiting:
            return
        self.checking_watchers = True

        def work():
            for item in waiting:
                try:
                    came_true, seen = blip_brain.check_watcher(item)
                except Exception:
                    self.assist_log.warning("could not check a watcher", exc_info=True)
                    continue
                self.watch_results.put((item["id"], came_true, seen))
            self.watch_results.put((None, None, None))
        threading.Thread(target=work, daemon=True).start()

    # -- routines

    def offer_routine(self, command, message):
        """Show every step before anything is saved."""
        steps = "\n".join(f"{n}. {blip_brain.step_text(s)}"
                          for n, s in enumerate(command["steps"], 1))
        name = command["name"]
        replaces = any(r["name"] == name for r in self.store.items("routines"))

        def keep():
            for old in [r for r in self.store.items("routines") if r["name"] == name]:
                self.store.remove("routines", old["id"])
            self.store.add("routines", name=name, steps=command["steps"])
            self.card(f"Saved. Type \u201c{name}\u201d to run it.", tag="Routine")

        def edit():
            self.ask_draft = message
            self.open_ask()
        self.mood("curious", 3)
        self.card(f"When you say \u201c{name}\u201d I'll do this"
                  + (" (replacing the old one):" if replaces else ":"),
                  tag="New routine", detail=steps, seconds=300,
                  buttons=[("Save", keep), ("Edit", edit), ("Cancel", None)])

    def run_routine(self, name):
        routine = next((r for r in self.store.items("routines")
                        if r.get("name") == name), None)
        if not routine:
            return
        try:  # checked again: the file may have been edited by hand
            steps = blip_brain.check_steps(routine.get("steps"))
        except ValueError as error:
            self.card(f"I can't run \u201c{name}\u201d: {error}.", tag="Routine")
            return
        said, failed, briefing = [], [], False
        for step in steps:
            if step["do"] == "open":
                try:
                    os.startfile(os.path.expandvars(os.path.expanduser(step["target"])))
                except OSError:
                    self.assist_log.warning("routine could not open %s", step["target"],
                                            exc_info=True)
                    failed.append(step["target"])
            elif step["do"] == "focus":
                self.start_focus(step["minutes"])
            elif step["do"] == "say":
                said.append(step["text"])
            else:
                briefing = True
        self.jump()
        self.mood("excited", 2)
        if briefing:
            self.show_briefing()
        if failed:
            self.card("I couldn't open: " + ", ".join(failed), tag="Routine")
        elif said:
            self.card(" ".join(said), tag=name.title())
        elif not briefing and not any(s["do"] == "focus" for s in steps):
            self.card(f"Done: {name}.", tag="Routine", seconds=4)

    # -- asking Claude one thing

    def start_job(self, kind, context, waiting, work):
        """Run `work(brain)` away from the window. True if it started."""
        if self.job:
            self.card("I'm still on your last one. One moment.", seconds=4)
            return False
        brain = blip_providers.current()
        if not brain.find():
            self.card(f"I can't find the {brain.program} command.", detail=brain.install)
            return False
        self.job = kind

        def run():
            try:
                self.jobs.put((kind, context, work(brain), None))
            except Exception as error:
                self.assist_log.warning("%s failed", kind, exc_info=True)
                self.jobs.put((kind, context, None, error))
        threading.Thread(target=run, daemon=True).start()
        if self.act is None:
            self.act, self.act_start = "wait", time.time()
        self.card(waiting, seconds=180, owner="job")
        return True

    def take_job(self):
        try:
            kind, context, result, error = self.jobs.get_nowait()
        except queue.Empty:
            return
        self.job = None
        if self.card_owner == "job":
            self.hush()
        if self.act == "wait" and not (self.lines.waiting or self.drafting
                                       or self.chat_turn):
            self.act = None
        if error:
            self.mood("sad", 5)
            if kind == "understand":
                def again():
                    self.ask_draft = context
                    self.open_ask()
                self.card("I couldn't work that out just now. Nothing was changed.",
                          buttons=[("Try again", again)], seconds=30)
            else:
                self.card(f"{blip_providers.current().label} didn't answer. Details are "
                          "in blip.log.", seconds=10)
        elif kind == "understand":
            if result["action"] == "chat":
                if not self.ask(result["message"]):
                    self.ask_draft = context
            else:
                self.run_command(result, context)
        elif kind == "tasks":
            self.offer_tasks(result)
        else:
            self.show_answer(context, result)

    def show_answer(self, title, answer):
        text = blip_session.plain(answer)
        short = len(text) <= 420 and len(text.splitlines()) <= 10

        def copy():
            self.put_on_clipboard(answer)
            self.card("Copied.", seconds=3)
        self.jump()
        self.mood("happy", 2.5)
        if short:
            self.card(text, tag=title, seconds=90, buttons=[("Copy", copy), ("Close", None)])
        else:
            self.open_text(title, text)

    def open_text(self, title, text):
        if self.text_window and self.text_window.alive():
            self.text_window.close()
        colors, fonts = self.chat_style()

        def closed():
            self.text_window = None
        self.text_window = blip_panels.TextWindow(
            self.root, colors, fonts, title, text, self.put_on_clipboard, closed,
            self.area(), self.ui)
        self.text_window.focus()

    # -- copied text

    def start_clip(self, kind, language=""):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            text = ""
        if len(text) < 2:
            self.mood("curious", 3)
            self.card("Copy some text first (Ctrl+C), then ask me again.", tag="Copied text")
            return
        if len(text) > CLIP_MAX_CHARS:
            self.card(f"That's a lot of text ({len(text):,} characters). I can take up to "
                      f"{CLIP_MAX_CHARS:,}.", tag="Copied text")
            return
        title = blip_assist.CLIP_JOBS[kind][0]

        def work(brain):
            answer = blip_assist.copied_text_job(brain, kind, text, language)
            return blip_assist.parse_tasks(answer) if kind == "tasks" else answer
        self.start_job("tasks" if kind == "tasks" else "clipboard", title,
                       "Reading what you copied\u2026", work)

    def offer_tasks(self, tasks):
        if not tasks:
            self.card("I didn't find anything you need to do in that.", tag="Tasks")
            return

        def add():
            for text in tasks:
                self.store.add_todo(text)
            self.card(f"Added {len(tasks)} to your list.", tag="Tasks",
                      buttons=[("Show list", lambda: self.show_stuff("todos"))])
        self.card(f"Add {'these' if len(tasks) > 1 else 'this'} to your list?", tag="Tasks",
                  detail="\n".join(f"\u2022 {t}" for t in tasks), seconds=180,
                  buttons=[("Add", add), ("Cancel", None)])

    # -- the screen

    def start_screen(self):
        if self.assistant_window_open() or self.hidden or self.door:
            return
        brain = blip_providers.current()
        if not brain.pictures:
            self.card(f"I can't send pictures to {brain.label}. Switch the AI service to "
                      "Claude or ChatGPT for this.", tag="AI service")
            return
        if self.ask_box:
            self.ask_box.close()
        self.hush()
        x, y = self.root.winfo_pointerxy()
        index = self.screen_at(x, y)
        rect = self.screens[self.screen if index is None else index]["rect"]
        self.picker = blip_panels.RegionPicker(self.root, rect, self.picked, self.bubble_font)

    def picked(self, region):
        if region is None:
            self.picker = None
            return

        def grab():  # after the dimming has gone from the screen
            self.picker = None
            try:
                picture = blip_windows.capture(*region)
            except (OSError, ValueError):
                self.assist_log.exception("could not take the picture")
                self.card("I couldn't take that picture. Details are in blip.log.")
                return
            colors, fonts = self.chat_style()

            def closed():
                self.preview = None
            self.preview = blip_panels.PicturePreview(
                self.root, colors, fonts, picture, self.send_picture, closed,
                self.area(), self.ui, blip_providers.current().label)
            self.preview.focus()
            self.preview.entry.focus_force()
        self.root.after(250, grab)

    def send_picture(self, picture, question):
        return self.start_job(
            "screen", "About your screen", "Looking at your picture\u2026",
            lambda brain: blip_assist.ask_about_picture(brain, picture, question))

    # -- every frame

    def chat_extra(self):
        """What Claude is told for a chat message: Blip's notes, to-dos and reminders."""
        known = blip_brain.memory_context(self.store)
        return CHAT_NOTE + (f"\n\n{known}" if known else "")

    def assistant_step(self, now):
        """Runs even while Blip is hidden, so a reminder is never missed."""
        if now >= self.next_presence:
            self.next_presence = now + PRESENCE_EVERY
            self.busy_why = blip_windows.busy_reason()
        if now >= self.next_reminder_look:
            self.next_reminder_look = now + 1
            self.store.ring_due(now)
            focus = self.focus_now()
            if focus and not focus.get("over") and now >= focus["until"]:
                focus["over"] = True
                self.store.save()
            if self.panel and self.panel.alive():
                self.panel.refresh()
        self.check_watchers(now)
        away = self.busy_why if self.good_timing.get() else None
        if self.hidden:
            # Something you asked for is due: come back to tell you.
            if not away and not self.door and self.due_notice(now):
                self.toggle_hidden()
            return
        self.take_job()
        if self.job and self.act is None and not self.ask_box and not self.skill:
            self.act, self.act_start = "wait", now
        if not away:
            self.speak_up(now)
