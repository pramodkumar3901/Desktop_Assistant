"""The assistant's windows: My stuff, a longer answer in full, picking part of the
screen, and checking the picture before it's sent."""

import base64
import tkinter as tk

import blip_brain

TABS = (("todos", "To-do"), ("reminders", "Reminders"), ("memories", "Memory"),
        ("watchers", "Watching"), ("routines", "Routines"))
EMPTY = {"todos": "Nothing to do. Type “add: ...” in my box.",
         "reminders": "No reminders. Try “remind me at 4 to call Ravi”.",
         "memories": "I'm not remembering anything yet. Try “remember that ...”.",
         "watchers": "Not watching anything. Try “tell me when example.com is up”.",
         "routines": "No routines. Try “when I say start work, ...”."}


def button(master, colors, font, text, command, primary=False):
    fill = colors["accent"] if primary else colors["raised"]
    item = tk.Label(master, text=text, font=font, bg=fill,
                    fg=colors["card"] if primary else colors["text"], padx=10, pady=3,
                    cursor="hand2")
    item.bind("<Button-1>", lambda e: command())
    return item


class Window:
    """A normal dark window that stays on top. Esc closes it."""

    def __init__(self, master, colors, fonts, title, on_close):
        self.colors, self.fonts, self.on_close = colors, fonts, on_close
        win = self.win = tk.Toplevel(master)
        win.title(title)
        win.configure(bg=colors["card"])
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def focus(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def centre(self, width, height, area):
        left, top, right, bottom = area
        width, height = min(width, right - left - 40), min(height, bottom - top - 60)
        x, y = left + (right - left - width) // 2, top + (bottom - top - height) // 2
        self.win.geometry(f"{width}x{height}+{x}+{y}")

    def close(self):
        if self.alive():
            self.win.destroy()
            self.on_close()


class MyStuff(Window):
    """Everything Blip is keeping for you, each with a way to finish or delete it."""

    def __init__(self, master, colors, fonts, store, tab, actions, on_close, area, scale):
        """actions: {(list name, label): function(item id)}."""
        super().__init__(master, colors, fonts, "Blip · My stuff", on_close)
        self.store, self.actions, self.tab, self.scale = store, actions, tab, scale
        c = colors
        self.bar = tk.Frame(self.win, bg=c["card"])
        self.bar.pack(fill="x", padx=10, pady=(10, 4))
        holder = tk.Frame(self.win, bg=c["card"])
        holder.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        scroll = tk.Scrollbar(holder)
        scroll.pack(side="right", fill="y")
        self.canvas = tk.Canvas(holder, bg=c["card"], highlightthickness=0,
                                yscrollcommand=scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll.config(command=self.canvas.yview)
        self.rows = tk.Frame(self.canvas, bg=c["card"])
        inside = self.canvas.create_window(0, 0, window=self.rows, anchor="nw")
        self.rows.bind("<Configure>", lambda e: self.canvas.config(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(inside, width=e.width))
        self.win.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))
        self.centre(int(560 * scale), int(430 * scale), area)
        self.drawn = None
        self.refresh()

    def entries(self, name):
        """(item, main text, small text) for each row of a tab."""
        store = self.store
        if name == "todos":
            return [(t, f"{n}. {t['text']}", "urgent" if t.get("urgent") else "")
                    for n, t in enumerate(store.open_todos(), 1)]
        if name == "reminders":
            items = sorted(store.items("reminders"),
                           key=lambda r: r.get("ringing") or r.get("due") or 0)
            rows = []
            for r in items:
                when = ("waiting for you" if r.get("ringing")
                        else blip_brain.when_text(r["due"]) if r.get("due") else "")
                repeat = blip_brain.repeat_text(r.get("repeat"))
                rows.append((r, r["text"], " · ".join(filter(None, (when, repeat)))))
            return rows
        if name == "memories":
            return [(m, m["text"], "") for m in reversed(store.items("memories"))]
        if name == "watchers":
            return [(w, "Waiting for " + blip_brain.watch_text(w),
                     "found it" if w.get("fired") else "") for w in store.items("watchers")]
        return [(r, f"“{r['name']}”",
                 "\n".join(blip_brain.step_text(s) for s in r["steps"]))
                for r in store.items("routines")]

    def show(self, tab):
        self.tab, self.drawn = tab, None
        self.refresh()
        self.canvas.yview_moveto(0)

    def refresh(self):
        """Redraw when what's kept has changed."""
        if not self.alive():
            return
        entries = self.entries(self.tab)
        shape = (self.tab, [(i["id"], text, small) for i, text, small in entries],
                 [len(self.entries(name)) for name, _ in TABS])
        if shape == self.drawn:
            return
        self.drawn = shape
        c, fonts = self.colors, self.fonts
        for child in [*self.bar.winfo_children(), *self.rows.winfo_children()]:
            child.destroy()
        for (name, label), count in zip(TABS, shape[2]):
            button(self.bar, c, fonts["button"], f"{label} {count}" if count else label,
                   lambda n=name: self.show(n), primary=name == self.tab
                   ).pack(side="left", padx=(0, 6))
        if not entries:
            tk.Label(self.rows, text=EMPTY[self.tab], font=fonts["body"], bg=c["card"],
                     fg=c["muted"], anchor="w", justify="left",
                     wraplength=int(480 * self.scale)).pack(fill="x", pady=8)
        for item, text, small in entries:
            row = tk.Frame(self.rows, bg=c["raised"])
            row.pack(fill="x", pady=3, padx=(0, 4))
            for (name, label), action in reversed(list(self.actions.items())):
                if name == self.tab:
                    button(row, {**c, "raised": c["hover"]}, fonts["button"], label,
                           lambda a=action, i=item["id"]: a(i)
                           ).pack(side="right", padx=(0, 8), pady=6)
            words = tk.Frame(row, bg=c["raised"])
            words.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            for value, font, color in ((text, fonts["body"], c["text"]),
                                       (small, fonts["small"], c["muted"])):
                if value:
                    tk.Label(words, text=value, font=font, bg=c["raised"], fg=color,
                             anchor="w", justify="left",
                             wraplength=int(330 * self.scale)).pack(fill="x")


class TextWindow(Window):
    """A longer answer in full, to read, select and copy."""

    def __init__(self, master, colors, fonts, title, text, on_copy, on_close, area, scale):
        super().__init__(master, colors, fonts, "Blip · " + title, on_close)
        c = colors
        foot = tk.Frame(self.win, bg=c["card"])
        foot.pack(side="bottom", fill="x", padx=12, pady=10)
        button(foot, c, fonts["button"], "Copy all", lambda: on_copy(text),
               primary=True).pack(side="left")
        button(foot, c, fonts["button"], "Close", self.close).pack(side="left", padx=8)
        bar = tk.Scrollbar(self.win)
        bar.pack(side="right", fill="y", pady=(10, 0))
        box = tk.Text(self.win, wrap="word", font=fonts["body"], bg=c["raised"],
                      fg=c["text"], relief="flat", padx=12, pady=10, highlightthickness=0,
                      yscrollcommand=bar.set)
        box.pack(side="left", fill="both", expand=True, padx=(12, 4), pady=(10, 0))
        bar.config(command=box.yview)
        box.insert("1.0", text)
        box.config(state="disabled")
        self.centre(int(580 * scale), int(420 * scale), area)


class RegionPicker:
    """Dim one screen and let you drag a box around what you want to ask about.
    on_pick((x, y, width, height)) or on_pick(None) if you gave up."""

    def __init__(self, master, rect, on_pick, font):
        left, top, right, bottom = rect
        self.on_pick, self.start, self.box = on_pick, None, None
        win = self.win = tk.Toplevel(master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.35)
        win.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
        self.canvas = tk.Canvas(win, bg="#000000", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text((right - left) // 2, 60, font=font, fill="#ffffff",
                                text="Drag a box around what you want to ask about. "
                                     "Esc cancels.")
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Button-3>", lambda e: self.done(None))
        win.bind("<Escape>", lambda e: self.done(None))
        win.focus_force()

    def press(self, event):
        self.start = (event.x_root, event.y_root, event.x, event.y)
        self.box = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                outline="#5ff3ff", width=3, fill="#ffffff")

    def drag(self, event):
        if self.box:
            self.canvas.coords(self.box, self.start[2], self.start[3], event.x, event.y)

    def release(self, event):
        if not self.start:
            return
        x0, y0 = self.start[:2]
        width, height = abs(event.x_root - x0), abs(event.y_root - y0)
        if width < 8 or height < 8:
            self.done(None)
            return
        self.done((min(x0, event.x_root), min(y0, event.y_root), width, height))

    def done(self, region):
        if self.win is None:
            return
        win, self.win = self.win, None
        win.destroy()
        self.on_pick(region)


class PicturePreview(Window):
    """Exactly what would be sent, with a box for your question. Nothing leaves the
    PC until you press Send."""

    def __init__(self, master, colors, fonts, png, on_send, on_close, area, scale,
                 service):
        super().__init__(master, colors, fonts, "Blip · Ask about this picture", on_close)
        c = colors
        self.png, self.on_send = png, on_send
        tk.Label(self.win, text=f"Only this picture and your question are sent to {service}, "
                                "and only when you press Send.", font=fonts["small"],
                 bg=c["card"], fg=c["muted"], anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        self.image = tk.PhotoImage(master=self.win,
                                   data=base64.b64encode(png).decode("ascii"))
        max_w, max_h = int(620 * scale), int(330 * scale)
        shrink = max(1, -(-self.image.width() // max_w), -(-self.image.height() // max_h))
        self.shown = self.image.subsample(shrink) if shrink > 1 else self.image
        tk.Label(self.win, image=self.shown, bg=c["raised"]).pack(padx=12)
        self.entry = tk.Entry(self.win, font=fonts["body"], bg=c["raised"], fg=c["text"],
                              insertbackground=c["text"], relief="flat")
        self.entry.pack(fill="x", padx=12, pady=8, ipady=5)
        self.entry.insert(0, "What is this, and what should I do about it?")
        self.entry.select_range(0, "end")
        self.entry.bind("<Return>", lambda e: self.send())
        foot = tk.Frame(self.win, bg=c["card"])
        foot.pack(fill="x", padx=12, pady=(0, 10))
        button(foot, c, fonts["button"], "Send", self.send, primary=True).pack(side="left")
        button(foot, c, fonts["button"], "Cancel", self.close).pack(side="left", padx=8)
        self.win.update_idletasks()
        self.centre(max(self.win.winfo_reqwidth(), int(460 * scale)),
                    self.win.winfo_reqheight(), area)

    def send(self):
        question = self.entry.get().strip()
        if question and self.on_send(self.png, question):
            self.close()
