"""Help with what you've selected, with a small button beside the text.

Where you can type, it's Improve: the text is rewritten in English and put in place,
with Keep, Change or Revert. Where you can only read, it's Translate: the translation
is shown to you and the page is left alone. Meanwhile Blip looks at your text.

`Improver` is mixed into the main Blip in blip.pyw. blip_select does the looking and
the pasting; nothing is sent to the AI service until you click Improve."""

import queue
import threading
import time
import tkinter as tk

import blip_chat
import blip_providers
import blip_select

ACCENT = "#b07cff"
TONES = {
    "professional": ("Professional", "Rewrite in a clear, professional tone: polished, "
                     "courteous and to the point. Fix spelling, grammar and punctuation. "
                     "Keep the meaning and roughly the same length."),
    "friendly": ("Friendly", "Rewrite in a warm, friendly and natural tone. Fix spelling, "
                 "grammar and punctuation. Keep the meaning and roughly the same length."),
    "shorter": ("Shorter", "Make it noticeably shorter and clearer, in a professional "
                "tone. Keep every important fact."),
    "grammar": ("Grammar only", "Fix spelling, grammar and punctuation only. Change "
                "nothing else."),
}
DEFAULT_TONE = "professional"
TRANSLATE = "translate"
DEFAULT_LANGUAGE = "English"
LANGUAGES = ("English", "Hindi", "Telugu", "Tamil", "Kannada", "Malayalam", "Marathi",
             "Bengali", "Spanish", "French", "German", "Japanese", "Chinese (Simplified)",
             "Arabic")
MAX_LANGUAGE = 40


def tidy_language(text):
    """A language name as typed, or "" if it doesn't look like one."""
    text = " ".join(str(text).split()).strip(" .")
    ok = 1 < len(text) <= MAX_LANGUAGE and any(c.isalpha() for c in text) \
        and all(c.isalnum() or c in " ()-'" for c in text)
    return text[0].upper() + text[1:] if ok else ""


def instruction_for(mode, language):
    if mode == TRANSLATE:
        return (f"Translate the draft into {language}. This replaces any rule about "
                "keeping the author's language. Keep the meaning, tone, names, numbers, "
                f"links and line breaks. If it is already in {language}, reply with it "
                "exactly as it is.")
    return TONES[mode][1] + ENGLISH


def name_for(mode, language):
    return language if mode == TRANSLATE else TONES[mode][0]


ENGLISH = (" Write the result in English. If the draft is in another language, put it "
           "into natural English as you rewrite it; this replaces any rule about keeping "
           "the author's language.")
PART_ONLY = (" This may be only part of a longer text, so don't add a greeting, sign-off "
             "or anything else that isn't in it.")
# Seconds each stage stays up if you leave it alone. Pointing at it stops the clock.
STAY = {"offer": 10, "done": 20, "menu": 20, "suggest": 60, "error": 15, "note": 6}
AFTER_LEAVING = 6        # after you click or switch away from a finished rewrite
PREVIEW_CHARS = 600
NOT_NOW = ("presenting", "fullscreen", "locked")
PROBLEMS = {
    "changed": "The text or your selection changed, so I didn't touch it.",
    "window": "You moved to another window, so I didn't paste.",
    "read only": "This text can't be edited.",
    "keys": "A key was held down, so I didn't paste.",
    "clipboard": "Another program was using your clipboard, so I didn't paste.",
    "unsure": "I pasted it, but couldn't confirm it appeared. Check your text (Ctrl+Z "
              "undoes). The new version is on your clipboard.",
}


class Pill:
    """A small card beside the selected text. It never takes the typing focus."""

    def __init__(self, master, style, make_overlay, raise_overlay):
        self.style = style
        self.raise_overlay = raise_overlay
        self.win = tk.Toplevel(master)
        self.win.withdraw()
        make_overlay(self.win)
        self.canvas = tk.Canvas(self.win, bg=style["transparent"], highlightthickness=0)
        self.canvas.pack()
        self.box = None          # (left, top, right, bottom) on screen while shown
        self.actions = {}

    def show(self, near, area, scale, text=None, body=None, rows=(), title=None,
             on_close=None):
        """near: the rectangle to sit under. rows: lists of (label, action, primary).
        on_close: a small × in the top-right corner runs it."""
        s, c, st = scale, self.canvas, self.style
        colors, fonts = st["colors"], st["fonts"]
        pad, gap = s(8), s(5)
        c.delete("all")
        self.actions = {}
        y, width = pad, 0
        items = []
        for value, font, color in ((title, fonts["tag"], colors["muted"]),
                                   (text, fonts["small"], colors["text"]),
                                   (body, fonts["body"], colors["text"])):
            if not value:
                continue
            item = c.create_text(pad, y, text=value, font=font, fill=color, anchor="nw",
                                 width=s(250))
            x1, y1, x2, y2 = c.bbox(item)
            width, y = max(width, x2 - x1), y + (y2 - y1) + gap
            items.append(item)
        number = 0
        for row in rows:
            x = pad
            for label, action, primary in row:
                bw, bh = fonts["button"].measure(label) + s(18), s(19)
                tag = f"b{number}"
                number += 1
                fill = colors["accent"] if primary else colors["raised"]
                self.round(x, y, x + bw, y + bh, bh / 2, fill=fill,
                           outline=fill if primary else colors["border"],
                           tags=(tag, f"{tag}bg"))
                c.create_text(x + bw / 2, y + bh / 2, text=label, font=fonts["button"],
                              fill=colors["card"] if primary else colors["text"],
                              tags=(tag, f"{tag}text"))
                hover = st["mix"](fill, "#ffffff", 0.2)
                c.tag_bind(tag, "<Enter>", lambda e, t=tag, f=hover: (
                    c.itemconfig(f"{t}bg", fill=f), c.config(cursor="hand2")))
                c.tag_bind(tag, "<Leave>", lambda e, t=tag, f=fill: (
                    c.itemconfig(f"{t}bg", fill=f), c.config(cursor="")))
                c.tag_bind(tag, "<ButtonRelease-1>",
                           lambda e, a=action: self.win.after_idle(a))
                self.actions[label] = action
                x += bw + gap
            width = max(width, x - gap - pad)
            y += s(19) + gap
        cross = s(14) if on_close else 0   # room for the × beside the first line
        w, h = int(width + 2 * pad + cross + (gap if cross else 0)), int(y - gap + pad)
        shape = self.round(0, 0, w - 1, h - 1, s(10), fill=colors["card"],
                           outline=colors["border"])
        c.tag_lower(shape)
        if on_close:
            cx, cy, r = w - pad - cross / 2, pad + s(19) / 2, s(7)
            hit = c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=colors["card"],
                                outline="", tags=("close", "closebg"))
            c.create_text(cx, cy, text="\u00d7", font=fonts["button"], fill=colors["muted"],
                          tags=("close", "closetext"))
            c.tag_bind("close", "<Enter>", lambda e: (
                c.itemconfig("closebg", fill=colors["raised"]),
                c.itemconfig("closetext", fill=colors["text"]), c.config(cursor="hand2")))
            c.tag_bind("close", "<Leave>", lambda e: (
                c.itemconfig("closebg", fill=colors["card"]),
                c.itemconfig("closetext", fill=colors["muted"]), c.config(cursor="")))
            c.tag_bind("close", "<ButtonRelease-1>", lambda e: self.win.after_idle(on_close))
            self.actions["\u00d7"] = on_close
            c.tag_raise(hit)
            c.tag_raise("closetext")
        c.config(width=w, height=h)
        left, top, right, floor = area
        x1, y1, x2, y2 = near
        x = min(max(x2 - w // 2, left + 4), right - w - 4)
        below = y2 + s(6)
        py = below if below + h <= floor - 4 else max(top + 4, y1 - h - s(6))
        self.box = (int(x), int(py), int(x) + w, int(py) + h)
        self.win.geometry(f"{w}x{h}+{int(x)}+{int(py)}")
        self.win.deiconify()
        self.raise_overlay(self.win)

    def round(self, x1, y1, x2, y2, r, **options):
        r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
        points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
                  x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(points, smooth=True, **options)

    def hide(self):
        self.box = None
        self.actions = {}
        self.win.withdraw()


class Improver:
    # -- setting up

    def init_improve(self, settings, rewrite, style, make_overlay, raise_overlay, log):
        self.improve_log = log
        self.rewrite = rewrite
        tone = settings.get("select_tone")
        self.select_tone = tk.StringVar(value=tone if tone in TONES else DEFAULT_TONE)
        language = tidy_language(settings.get("select_language", ""))
        self.select_language = tk.StringVar(value=language or DEFAULT_LANGUAGE)
        self.language_box = None
        self.select_offer = tk.BooleanVar(value=bool(settings.get("select_offer", True)))
        for var in (self.select_tone, self.select_offer, self.select_language):
            var.trace_add("write", lambda *_: self.save())
        self.improving = None       # the selection being helped with, and how far
        self.rewrites = queue.Queue()
        self.pill = Pill(self.root, style, make_overlay, raise_overlay)
        self.feedback_box = None
        self.watcher = blip_select.Watcher(log)
        self.watcher.enabled = False

    def improve_settings(self):
        return {"select_offer": self.select_offer.get(),
                "select_tone": self.select_tone.get(),
                "select_language": self.select_language.get()}

    def improve_menu(self, items, heading):
        items.add_checkbutton(label="Offer help with text I select",
                              variable=self.select_offer)
        items.add_separator()
        items.add_command(label="Where you type: Improve, in English", state="disabled",
                          font=heading)
        for key, (label, _) in TONES.items():
            items.add_radiobutton(label=label, value=key, variable=self.select_tone)
        items.add_separator()
        items.add_command(label="Where you read: Translate", state="disabled",
                          font=heading)
        languages = tk.Menu(items, tearoff=0, font=items.cget("font"))

        def fill():  # rebuilt as it opens, so a language you typed is listed too
            languages.delete(0, "end")
            chosen = self.select_language.get()
            for name in (*LANGUAGES, *(() if chosen in LANGUAGES else (chosen,))):
                languages.add_radiobutton(label=name, value=name,
                                          variable=self.select_language)
            languages.add_separator()
            languages.add_command(label="Another language\u2026",
                                  command=self.choose_language)
        languages.configure(postcommand=fill)
        fill()
        items.add_cascade(label="Translate into", menu=languages)

    def choose_language(self):
        """Type any language to make it the default for translating."""
        if self.language_box:
            self.language_box.focus()
            return
        colors, fonts = self.chat_style()

        def send(message):
            language = tidy_language(message)
            if language:
                self.select_language.set(language)
                self.card(f"I'll translate to {language}.", tag="Selected text",
                          seconds=5)
            return bool(language)

        def closed(_left):
            self.language_box = None
        self.language_box = blip_chat.AskBox(self.root, colors, fonts, self.upx(250), "",
                                             send, [], closed,
                                             title="TRANSLATE TO WHICH LANGUAGE?")
        self.language_box.place(int(self.x) + self.w // 2,
                                int(self.window_y() + self.head_y), self.area())
        self.language_box.focus()

    # -- what Blip does about it

    def attending(self):
        """The selection Blip should be standing still and looking at, or None."""
        job = self.parent is None and getattr(self, "improving", None)
        return job if job and job["watch"] and not self.focusing() else None

    def attention_point(self):
        """Where on the screen Blip should look, or None."""
        job = self.attending()
        if not job:
            return None
        x1, y1, x2, y2 = job["near"]
        return (x1 + x2) / 2, (y1 + y2) / 2

    def attention_zones(self):
        """The text and the button, which Blip must not cover."""
        job = self.attending()
        if not job:
            return []
        selection = job["selection"]
        return [box for box in (selection.rect, self.pill.box) if box]

    def near_for(self, selection):
        if selection.rect:
            return selection.rect
        x, y = selection.point or self.root.winfo_pointerxy()
        return (x - 1, y - self.upx(10), x + 1, y + self.upx(10))

    def settle_down(self):
        """Stop whatever Blip was doing, and notice the text."""
        if self.focusing():
            return  # it stays quietly in its corner
        if self.skill:
            self.stop_skill()
        if self.act not in (None, "wait", "download"):
            self.act, self.lean = None, None
        self.mode, self.mode_until = "rest", time.time() + 2
        self.vx = 0.0
        self.mood("curious", 1.4)

    # -- the stages

    def offer(self, selection):
        if self.hidden or self.door or self.dragging or self.menu_open or self.ask_box \
                or self.assistant_window_open() or self.busy_why in NOT_NOW:
            self.watcher.release(selection.number)
            return
        self.close_improve(release=False)
        self.improving = {"selection": selection, "near": self.near_for(selection),
                          "stage": "offer", "until": 0.0, "watch": True, "left": False,
                          "tone": self.select_tone.get() if selection.editable
                          else TRANSLATE,
                          "language": self.select_language.get(), "result": None,
                          "written": False, "asked": 0, "feedback": []}
        self.settle_down()
        self.show_stage("offer")

    def show_stage(self, stage, message=None):
        job = self.improving
        if not job:
            return
        job["stage"], job["message"] = stage, message
        job["until"] = time.time() + STAY[stage] if stage in STAY else None
        tone = name_for(job["tone"], job["language"])
        rows, title, text, body = [], None, message, None
        if stage == "offer":
            if job["selection"].editable:
                note = "" if job["tone"] == DEFAULT_TONE else f" ({tone.lower()})"
                label = "\u2728 Improve" + note
            else:
                label = f"Translate to {job['language']}"
            rows = [[(label, self.improve_now, True)]]
        elif stage == "busy":
            if job["tone"] == TRANSLATE:
                text = f"Translating to {job['language']}…"
            else:
                text = "Improving…" if not job["result"] else "Changing…"
            rows = [[("Cancel", self.cancel_improve, False)]]
        elif stage == "writing":
            text = "Putting it in…"
        elif stage == "done":
            title = f"REPLACED · {tone.upper()}"
            rows = [[("Keep", self.keep, True), ("Change", self.change_menu, False),
                     ("Revert", self.revert, False)]]
        elif stage == "menu":
            title = "CHANGE IT TO"
            rows = [[(label, lambda k=key: self.retone(k), key == job["tone"])
                     for key, (label, _) in TONES.items()],
                    [("Type what to change\u2026", self.type_feedback, False),
                     ("Back", self.menu_back, False)]]
        elif stage == "suggest":
            translated = job["tone"] == TRANSLATE
            title = (f"TRANSLATION \u00b7 {tone.upper()}" if translated
                     else f"SUGGESTION \u00b7 {tone.upper()}")
            body = job["result"].strip()
            if len(body) > PREVIEW_CHARS:
                body = body[:PREVIEW_CHARS - 1].rstrip() + "\u2026"
            second = (("Other language\u2026", self.type_language, False) if translated
                      else ("Change", self.change_menu, False))
            row = [("Copy", self.copy_suggestion, True), second]
            if translated and len(job["result"].strip()) > PREVIEW_CHARS:
                row.append(("Read it all", self.read_all, False))
            rows = [row]
        elif stage == "error":
            rows = job.get("error_rows") or []
        # The corner × closes the box at every stage: what's in your text stays as it
        # is, and a rewrite still on its way is dropped.
        self.pill.show(job["near"], self.area_at(job["near"]), self.upx, text, body,
                       rows, title,
                       on_close=self.cancel_improve if stage == "busy" else self.close_improve)

    def area_at(self, near):
        index = self.screen_at(int(near[0]), int(near[1]))
        return self.screens[index]["work"] if index is not None else self.area()

    def close_improve(self, release=True):
        job, self.improving = self.improving, None
        if self.feedback_box:
            box, self.feedback_box = self.feedback_box, None
            box.close()
        if job and release:
            self.watcher.release(job["selection"].number)
        self.pill.hide()

    def cancel_improve(self):
        job = self.improving
        if not job:
            return
        job["asked"] += 1  # whatever comes back is ignored
        if job["result"] is not None and job["written"]:
            self.show_stage("done")
        else:
            self.close_improve()

    # -- asking for the rewrite

    def improve_now(self):
        job = self.improving
        if not job or job["stage"] not in ("offer", "error"):
            return
        self.watcher.hold(job["selection"].number)
        self.ask_rewrite()

    def ask_rewrite(self, feedback=None):
        job = self.improving
        brain = blip_providers.current()
        if not brain.find():
            job["error_rows"] = []
            self.show_stage("error", f"I can't find the {brain.program} command.")
            return
        job["asked"] += 1
        asked, number = job["asked"], job["selection"].number
        original = job["selection"].text.strip()
        instruction = instruction_for(job["tone"], job["language"]) + PART_ONLY
        options = {}
        if feedback:
            options = {"current": job["result"].strip(), "feedback": feedback,
                       "earlier": list(job["feedback"])}
            job["feedback"].append(feedback)
        job["retry"] = feedback
        self.show_stage("busy")

        def work():
            try:
                result, error = self.rewrite(original, instruction, **options), None
            except Exception as problem:
                self.improve_log.warning("could not improve the selection", exc_info=True)
                result, error = None, problem
            self.rewrites.put((number, asked, result, error))
        threading.Thread(target=work, daemon=True).start()

    def take_rewrite(self, number, asked, result, error):
        job = self.improving
        if not job or job["selection"].number != number or job["asked"] != asked:
            return  # cancelled, or about an older selection
        if error:
            self.mood("sad", 4)

            def again():
                self.ask_rewrite(job["retry"])
            job["error_rows"] = [[("Try again", again, True)]]
            self.show_stage("error", f"{blip_providers.current().label} didn't answer. "
                                     "Your text hasn't changed.")
            return
        old = job["selection"].text  # keep the spaces and line ends around it
        head = old[:len(old) - len(old.lstrip())]
        tail = old[len(old.rstrip()):]
        job["result"] = head + result.strip() + tail
        if job["tone"] == TRANSLATE and result.strip() == old.strip():
            self.show_stage("note", f"It's already in {job['language']}.")
            job["watch"] = False
            return
        if not job["selection"].editable or job["left"] and not job["written"]:
            self.show_stage("suggest")
            return
        job["pending"] = "new"
        self.show_stage("writing")
        self.watcher.replace(job["selection"], job["result"], "new")

    def took_replace(self, number, token, problem):
        job = self.improving
        if not job or job["selection"].number != number:
            return
        if problem is None:
            if token == "revert":
                self.show_stage("note", "Your original is back.")
                job["watch"] = False
                self.mood("normal", 0)
            else:
                job["written"] = True
                job["near"] = self.near_for(job["selection"])
                self.mood("happy", 2)
                self.show_stage("done")
                if job["left"]:
                    self.let_go()
            return
        self.mood("worried", 3)
        reason = PROBLEMS.get(problem, PROBLEMS["changed"])
        original = token == "revert"
        wanted = job["selection"].text if original else job["result"]

        def copy():
            self.put_on_clipboard(wanted)
            self.show_stage("note", "Copied. Paste it with Ctrl+V.")
        label = "Copy original" if original else "Copy"
        job["error_rows"] = [[(label, copy, True)]]
        if original and problem != "unsure":
            reason += " Your app's undo (Ctrl+Z) may also bring it back."
        self.show_stage("error", reason)

    # -- keep, change, revert

    def keep(self):
        self.close_improve()

    def revert(self):
        job = self.improving
        if job and job["stage"] == "done":
            self.show_stage("writing")
            self.watcher.replace(job["selection"], job["selection"].text, "revert")

    def change_menu(self):
        job = self.improving
        if job and job["stage"] in ("done", "suggest"):
            job["before_menu"] = job["stage"]
            self.show_stage("menu")

    def menu_back(self):
        job = self.improving
        if job:
            self.show_stage(job.get("before_menu", "done"))

    def retone(self, tone):
        job = self.improving
        if job and job["stage"] == "menu":
            job["tone"] = tone
            job["feedback"] = []
            self.ask_rewrite()

    def type_feedback(self):
        job = self.improving
        if job:
            self.type_box("WHAT SHOULD CHANGE?", self.ask_rewrite)

    def type_language(self):
        """Translate this one into another language; your usual one stays as it is."""
        job = self.improving
        if not job:
            return

        def translate(message):
            job["language"] = tidy_language(message)
            job["result"] = None
            self.ask_rewrite()
        self.type_box("TRANSLATE TO WHICH LANGUAGE?", translate,
                      lambda message: bool(tidy_language(message)))

    def type_box(self, title, then, accept=lambda message: True):
        job = self.improving
        if not job or self.feedback_box:
            return
        colors, fonts = self.chat_style()

        def send(message):
            if not accept(message):
                return False  # stays open for another go
            self.feedback_box = None
            if self.improving is job:
                then(message)
            return True

        back = job["stage"]

        def closed(_left):
            self.feedback_box = None
            if self.improving is job and job["stage"] == "typing":
                if back == "menu":
                    self.show_stage(job.get("before_menu", "done"))
                elif job["result"] is None:  # a new language that never came back
                    self.close_improve()
                else:
                    self.show_stage(back)
        self.pill.hide()
        job["stage"], job["until"] = "typing", None
        self.feedback_box = blip_chat.AskBox(self.root, colors, fonts, self.upx(250), "",
                                             send, [], closed, title=title)
        x1, _, x2, y2 = job["near"]
        area = self.area_at(job["near"])
        self.feedback_box.place((x1 + x2) // 2, int(y2 + self.upx(130)), area)
        self.feedback_box.focus()

    def read_all(self):
        """A long translation, in a window you can scroll."""
        job = self.improving
        if job:
            result, language = job["result"].strip(), job["language"]
            self.close_improve()
            self.open_text(f"In {language}", result)

    def copy_suggestion(self):
        job = self.improving
        if job:
            self.put_on_clipboard(job["result"])
            self.show_stage("note", "Copied. Paste it with Ctrl+V.")
            job["watch"] = False

    def let_go(self):
        """You've moved on: Blip gets back to its own business, and what's still on
        show closes soon. A rewrite already in your text stays."""
        job = self.improving
        job["watch"] = False
        if job["stage"] in ("done", "menu", "error", "suggest"):
            job["until"] = time.time() + (AFTER_LEAVING if job["stage"] != "suggest"
                                          else STAY["suggest"])

    # -- every frame

    def improve_step(self, now):
        watcher = self.watcher
        enabled = self.select_offer.get() and not self.hidden and self.alive
        if watcher.enabled != enabled:
            watcher.enabled = enabled
        if not enabled and self.improving:
            self.close_improve(release=False)
        while not watcher.events.empty():
            event = watcher.events.get()
            kind = event[0]
            job = self.improving
            if kind == "selected":
                if not job or job["stage"] in ("offer", "note") or not job["watch"]:
                    self.offer(event[1])
                else:
                    watcher.release(event[1].number)
            elif kind == "replaced":
                self.took_replace(*event[1:])
            elif job and job["selection"].number == event[1]:
                if kind == "gone" and job["stage"] == "offer":
                    self.close_improve(release=False)
                elif kind == "left":
                    job["left"] = True
                    self.let_go()
        while not self.rewrites.empty():
            self.take_rewrite(*self.rewrites.get())
        job = self.improving
        if not job:
            return
        if job["until"] is not None:
            if self.pointer_on_pill():
                job["until"] = max(job["until"], now + 3)
            elif now > job["until"]:
                self.close_improve()

    def pointer_on_pill(self):
        box = self.pill.box
        if not box:
            return False
        x, y = self.root.winfo_pointerxy()
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]
