"""Satisfactory Xbox Save Manager

Downloads and uploads Satisfactory saves and blueprints in your own Xbox cloud storage,
through the Xbox app on this PC.

Copyright (C) 2026 bear03x. GNU GPL v3; see LICENSE. The Xbox cloud access is derived from
Save Garage by LotteWS (github.com/NotHGM/save-garage), GNU GPL v3.
Not affiliated with Coffee Stain Studios or Microsoft.
"""
import json
import os
import queue
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import blueprints as bplib
import xboxcloud as xc

APP = "Satisfactory Xbox Save Manager"
VERSION = "2.1.1"

# FICSIT orange and dark grey, like the game's own menus.
ORANGE, ORANGE_HOVER, ORANGE_PRESSED = "#F99D1C", "#FFB13D", "#D9820B"
BG, PANEL, HEADER = "#1F2226", "#2C3036", "#3A3F46"
TEXT, MUTED, DISABLED = "#ECE9E4", "#A9AFB5", "#4A4F55"

HOME = [
    ("h", "What this app does"),
    ("p", "Download: copies saves and blueprints from the Xbox cloud to this PC. It changes nothing on your Xbox."),
    ("p", "Upload (experimental): replaces a cloud save with a file from this PC, or adds blueprints to one of your worlds."),
    ("h", "Before you start"),
    ("p", "1.  Install the Xbox app on this PC and sign in with the account you play on."),
    ("p", "2.  Press Read my Xbox cloud, at the top right."),
    ("p", "To use a different account, press Change user."),
    ("h", "Uploading"),
    ("p", "Read the step-by-step guide on the Upload tab first. It gives the best chance of an edited save working."),
    ("h", "Backups"),
    ("p", "Every upload first saves the old copy in Documents, in “Satisfactory Xbox backups”. "
          "To undo an upload, press Restore Backup on the Upload tab."),
]

GUIDE = (
    "You don't have to do it this way, but it gives the best chance of an edited save working.\n\n"
    "1.  On the Xbox, make a brand new save in Satisfactory. Quit the game and wait a minute for it to sync to the cloud.\n\n"
    "2.  Press Refresh here and download that new save.\n\n"
    "3.  Edit it, or swap in the save you want. Keep the file name exactly the same as the one you downloaded.\n\n"
    "4.  With the game still closed, upload the file. The app picks the cloud save with the same name for you.\n\n"
    "5.  On the Xbox, highlight Satisfactory, press Menu, then Manage game and add-ons, then Saved data. "
    "Choose Delete from console. This clears every Satisfactory save on the console, so make sure they have all synced first.\n\n"
    "6.  Start Satisfactory while online and load your save. If the Xbox asks which copy to keep, choose the cloud one.")
GUIDE_WARNING = "In step 5, do NOT choose Delete everywhere. That wipes the cloud copies of all your Satisfactory saves too."

DISCLAIMER = (
    "Uploading changes your Xbox cloud storage. Please read this first.\n\n"
    "•  It is experimental. A save or blueprint could become corrupted or be lost.\n\n"
    "•  It likely breaks the Microsoft Services Agreement, which covers Xbox. It says not to get around restrictions on "
    "its services, and not to use unauthorised software to access them. Microsoft could limit or close your account.\n\n"
    "•  We are not responsible for anything that happens, including corrupted or lost saves, or any action Microsoft or "
    "Xbox takes on your account. You use this at your own risk.\n\n"
    "•  This app is not made or approved by Microsoft, Xbox or Coffee Stain Studios.")

AFTER_SAVE = ("Now, on your Xbox, before you start the game:\n\n"
              "1.  Highlight Satisfactory, press Menu, then Manage game and add-ons, then Saved data.\n"
              "2.  Choose Delete from console. NOT Delete everywhere.\n"
              "3.  Start Satisfactory while online and load the save.")
AFTER_BLUEPRINT = ("Now start Satisfactory on your Xbox while online, load that world and check the blueprint menu.\n\n"
                   "If it isn't there, close the game, choose Delete from console (NOT Delete everywhere) under Saved data, "
                   "then start it again.")

AFTER_RESTORE = ("Now start Satisfactory on your Xbox while online and check your blueprint menu.\n\n"
                 "If it still shows the blueprints from before, close the game, choose Delete from console (NOT Delete "
                 "everywhere) under Saved data, then start it again.")
SIGN_IN = ("1.  Open the Xbox app on this PC.\n"
           "2.  Sign in with the account you play Satisfactory on.\n"
           "3.  Come back here and press Try again.")
NO_APP = ("This app gets to your saves through Microsoft's Xbox app, which isn't on this PC.\n\n"
          "1.  Install the Xbox app from the Microsoft Store.\n"
          "2.  Open it and sign in with the account you play Satisfactory on.\n"
          "3.  Come back here and press Try again.")


def resource(name):
    """A bundled file: next to this script, or inside the .exe when frozen by PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def tick_box(root, size, ticked):
    """A tick box picture. The built-in one is tiny on high-resolution screens and shows a cross."""
    def rgb(c):
        return [int(c[i:i + 2], 16) for i in (1, 3, 5)]

    def to_line(x, y, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
        return ((x - a[0] - t * dx) ** 2 + (y - a[1] - t * dy) ** 2) ** 0.5

    edge, back, line = max(1, round(size / 11)), rgb(ORANGE if ticked else PANEL), rgb(BG)
    a, b, c = [(size * x, size * y) for x, y in ((0.24, 0.52), (0.43, 0.71), (0.77, 0.31))]
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            if min(x, y, size - 1 - x, size - 1 - y) < edge:
                row.append(ORANGE)
                continue
            d = min(to_line(x + 0.5, y + 0.5, a, b), to_line(x + 0.5, y + 0.5, b, c)) if ticked else size
            m = max(0, min(1, size * 0.075 + 0.5 - d))
            row.append("#%02x%02x%02x" % tuple(round(p + (q - p) * m) for p, q in zip(back, line)))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=root, width=size, height=size)
    img.put(" ".join(rows))
    return img


def apply_theme(root, k):
    root.configure(background=BG)
    style = ttk.Style(root)
    style.theme_use("clam")  # the only built-in theme that lets buttons and lists take our colours
    style.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, font=("Segoe UI", 10),
                    bordercolor=HEADER, lightcolor=BG, darkcolor=BG)
    style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"), foreground=ORANGE)
    style.configure("Head.TLabel", font=("Segoe UI", 11, "bold"), foreground=ORANGE)
    style.configure("Small.TLabel", foreground=MUTED)
    style.configure("Warn.TLabel", foreground=ORANGE_HOVER)
    style.configure("Strong.TLabel", foreground=ORANGE_HOVER, font=("Segoe UI", 10, "bold"))
    style.configure("TButton", background=ORANGE, foreground=BG, font=("Segoe UI", 10, "bold"),
                    padding=(14, 7), borderwidth=0, relief="flat", focuscolor=BG)
    style.map("TButton",
              background=[("disabled", DISABLED), ("pressed", ORANGE_PRESSED), ("active", ORANGE_HOVER)],
              foreground=[("disabled", MUTED)])
    style.configure("Quiet.TButton", background=HEADER, foreground=TEXT, focuscolor=ORANGE)
    style.map("Quiet.TButton", background=[("disabled", PANEL), ("pressed", PANEL), ("active", "#4A5058")],
              foreground=[("disabled", MUTED)])
    for name, size, pad in (("TNotebook", 11, (22, 9)), ("Section.TNotebook", 10, (16, 6))):
        style.configure(name, background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure(name + ".Tab", background=HEADER, foreground=TEXT, font=("Segoe UI", size, "bold"),
                        padding=pad, borderwidth=0, focuscolor=ORANGE)
        style.map(name + ".Tab", background=[("selected", ORANGE), ("active", "#4A5058")],
                  foreground=[("selected", BG)], padding=[("selected", pad)], expand=[("selected", (0, 0, 0, 0))])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=int(26 * k), borderwidth=0)
    style.map("Treeview", background=[("selected", ORANGE)], foreground=[("selected", BG)])
    style.configure("Treeview.Heading", background=HEADER, foreground=ORANGE,
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=6)
    style.map("Treeview.Heading", background=[("active", "#454B53")])
    style.configure("Vertical.TScrollbar", background=HEADER, troughcolor=PANEL, bordercolor=PANEL, arrowcolor=ORANGE)
    style.map("Vertical.TScrollbar", background=[("disabled", PANEL), ("active", "#4A5058")], arrowcolor=[("disabled", DISABLED)])
    style.configure("TEntry", foreground=TEXT, insertcolor=TEXT, padding=5)
    style.map("TEntry", fieldbackground=[("disabled", BG)], foreground=[("disabled", MUTED)])
    style.configure("TCombobox", foreground=TEXT, background=HEADER, arrowcolor=ORANGE, padding=5)
    style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("disabled", MUTED), ("readonly", TEXT)],
              selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", TEXT)])
    size = int(22 * k)
    root.ticks = (tick_box(root, size, False), tick_box(root, size, True))  # kept, or Tk loses the pictures
    style.element_create("Tick.indicator", "image", root.ticks[0], ("selected", root.ticks[1]), width=size + int(10 * k),
                         sticky="w")
    style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("Tick.indicator", {"side": "left", "sticky": ""}), ("Checkbutton.label", {"side": "left", "sticky": "nswe"})]})])
    style.configure("TCheckbutton", padding=4)
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("focus", ORANGE_HOVER)])
    style.configure("TProgressbar", background=ORANGE, troughcolor=PANEL, bordercolor=PANEL)
    for opt, val in (("background", PANEL), ("foreground", TEXT), ("selectBackground", ORANGE), ("selectForeground", BG)):
        root.option_add("*TCombobox*Listbox." + opt, val)


def wrapped(parent, **kw):
    """A label that wraps to whatever width it is given, so text is never cut off."""
    lab = ttk.Label(parent, justify="left", **kw)
    lab.bind("<Configure>", lambda e: lab.config(wraplength=max(120, e.width)))
    return lab


def table(parent, columns, k, mode="browse", rows=6):
    """A list with a scroll bar. columns: (key, heading, width)."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode=mode, height=rows)
    for key, head, width in columns:
        tree.heading(key, text=head, anchor="w")
        tree.column(key, width=int(width * k), minwidth=int(50 * k), anchor="w")
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return frame, tree


class Dialog(tk.Toplevel):
    """A themed yes/no box. With a tick text, the yes button stays off until the box is ticked.
    extra is (text, command) for a first button that doesn't close the box."""

    def __init__(self, app, title, body, yes, no="Cancel", tick=None, warn=None, extra=None):
        super().__init__(app, background=BG)
        self.title(title)
        self.answer = False
        self.transient(app)
        self.resizable(False, False)
        box = ttk.Frame(self, padding=22)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(box, text=body, justify="left", wraplength=int(560 * app.k)).pack(anchor="w", pady=(12, 14))
        if warn:
            ttk.Label(box, text=warn, justify="left", wraplength=int(560 * app.k), style="Strong.TLabel").pack(
                anchor="w", pady=(0, 14))
        row = ttk.Frame(box)
        if extra:
            ttk.Button(row, text=extra[0], command=extra[1]).pack(side="left", padx=(0, 10))
        self.yes = ttk.Button(row, text=yes, command=self.accept, style="Quiet.TButton" if extra else "TButton")
        if tick:
            self.ticked = tk.BooleanVar(self, False)
            ttk.Checkbutton(box, text=tick, variable=self.ticked, command=self.on_tick).pack(anchor="w", pady=(0, 14))
            self.yes.config(state="disabled")
        row.pack(fill="x")
        self.yes.pack(side="left")
        if no:
            ttk.Button(row, text=no, style="Quiet.TButton", command=self.destroy).pack(side="left", padx=10)
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        self.wait_visibility()
        self.grab_set()
        self.focus_set()

    def on_tick(self):
        self.yes.config(state="normal" if self.ticked.get() else "disabled")

    def accept(self):
        self.answer = True
        self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.cloud, self.busy, self.uploading, self.agreed = None, False, False, False
        self.sav, self.sbps, self.last_tab = None, [], 0
        self.k = k = max(1.0, self.winfo_fpixels("1i") / 96)  # grows sizes on high-resolution screens
        apply_theme(self, k)
        try:
            self._icon = tk.PhotoImage(file=str(resource("icon-256.png")))
            self.iconphoto(True, self._icon)
        except Exception:
            pass  # a missing icon should never stop the app opening

        box = ttk.Frame(self, padding=(18, 14))
        box.pack(fill="both", expand=True)
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(0, 10))
        self.refresh_btn = ttk.Button(top, text="Read my Xbox cloud", command=self.refresh)
        self.refresh_btn.pack(side="right")
        self.user_btn = ttk.Button(top, text="Change user", style="Quiet.TButton", command=self.change_user)
        self.user_btn.pack(side="right", padx=10)
        self.account = ttk.Label(top, text="Satisfactory Xbox Save Manager", style="Title.TLabel")
        self.account.pack(side="left")

        # The status row is packed first, at the bottom, so nothing can push it out of view.
        foot = ttk.Frame(box)
        foot.pack(side="bottom", fill="x", pady=(10, 0))
        self.bar = ttk.Progressbar(foot, mode="indeterminate", length=int(130 * k))
        self.status = wrapped(foot, text="Press Read my Xbox cloud to start.")
        self.status.pack(side="left", fill="x", expand=True)

        self.tabs = ttk.Notebook(box)
        self.tabs.pack(fill="both", expand=True)
        self.build_home()
        self.build_download(*self.section("Download"))
        self.build_upload(*self.section("Upload"))
        self.worlds, self.bps = [], []
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # Open large enough for everything, but never larger than the screen.
        self.update_idletasks()
        w = min(max(int(900 * k), self.winfo_reqwidth()), self.winfo_screenwidth() - 40)
        h = min(max(int(680 * k), self.winfo_reqheight()), self.winfo_screenheight() - 100)
        self.minsize(min(self.winfo_reqwidth(), w), min(self.winfo_reqheight(), h))
        self.geometry("%dx%d+%d+%d" % (w, h, (self.winfo_screenwidth() - w) // 2, 20))
        self.show_cloud()
        self.inbox = queue.Queue()
        self.read_inbox()

    # ---------- layout ----------

    def section(self, title):
        page = ttk.Frame(self.tabs, padding=(0, 12, 0, 0))
        self.tabs.add(page, text=title)
        inner = ttk.Notebook(page, style="Section.TNotebook")
        inner.pack(fill="both", expand=True)
        parts = []
        for name in ("Saves", "Blueprints"):
            f = ttk.Frame(inner, padding=(0, 12, 0, 0))
            inner.add(f, text=name)
            parts.append(f)
        return parts

    def build_home(self):
        k, page = self.k, ttk.Frame(self.tabs, padding=(0, 12, 0, 0))
        self.tabs.add(page, text="Home")
        t = tk.Text(page, background=PANEL, foreground=TEXT, font=("Segoe UI", 10), wrap="word", borderwidth=0,
                    highlightthickness=0, padx=int(18 * k), pady=int(12 * k), height=10, width=40, cursor="arrow")
        t.tag_configure("h", font=("Segoe UI", 12, "bold"), foreground=ORANGE, spacing1=int(10 * k), spacing3=int(4 * k))
        t.tag_configure("p", spacing3=int(5 * k))
        for kind, text in HOME:
            t.insert("end", text + "\n", kind)
        t.insert("end", "\nVersion %s. GNU GPL v3. Xbox cloud access based on Save Garage by LotteWS. "
                        "Not affiliated with Coffee Stain Studios or Microsoft." % VERSION, "f")
        t.tag_configure("f", foreground=MUTED)
        t.config(state="disabled")
        bar = ttk.Scrollbar(page, orient="vertical", command=t.yview)

        def scrolled(first, last):  # the scroll bar only appears if the window is made too small
            bar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                bar.pack_forget()
            elif not bar.winfo_ismapped():
                bar.pack(side="right", fill="y", before=t)
        t.config(yscrollcommand=scrolled)
        t.pack(side="left", fill="both", expand=True)
        self.home = t

    SAVE_COLUMNS = (("name", "Save name", 330), ("when", "Saved", 150), ("world", "World", 150),
                    ("hours", "Played", 75), ("size", "Size", 75))

    def build_download(self, saves, bps):
        wrapped(saves, text="Pick one or more saves. Hold Ctrl to pick several. Keep the file name the same if you "
                            "plan to edit a save and upload it again.").pack(fill="x", pady=(0, 10))
        self.dl_save_btn = ttk.Button(saves, text="Download as .sav…", command=self.download_saves)
        self.dl_save_btn.pack(side="bottom", anchor="w", pady=(12, 0))
        f, self.dl_saves = table(saves, self.SAVE_COLUMNS, self.k, "extended")
        f.pack(fill="both", expand=True)

        wrapped(bps, text="Pick one or more blueprints. Each one is saved as a .sbp file and a .sbpcfg file. "
                          "Keep the two together.").pack(fill="x", pady=(0, 10))
        self.dl_bp_btn = ttk.Button(bps, text="Download as .sbp…", command=self.download_blueprints)
        self.dl_bp_btn.pack(side="bottom", anchor="w", pady=(12, 0))
        f, self.dl_bps = table(bps, (("name", "Blueprint", 280), ("world", "World", 160), ("desc", "Description", 340)),
                               self.k, "extended")
        f.pack(fill="both", expand=True)
        for tree in (self.dl_saves, self.dl_bps):
            tree.bind("<<TreeviewSelect>>", lambda e: self.refresh_buttons())

    def build_upload(self, saves, bps):
        row = ttk.Frame(saves)
        row.pack(fill="x")
        ttk.Label(row, text="1. Choose the file to upload", style="Head.TLabel").pack(side="left")
        self.sav_btn = ttk.Button(row, text="Choose a .sav…", command=self.choose_sav)
        self.sav_bk_btn = ttk.Button(row, text="Restore Backup", style="Quiet.TButton", command=lambda: self.choose_sav(True))
        self.sav_bk_btn.pack(side="right")
        self.sav_btn.pack(side="right", padx=10)
        ttk.Button(row, text="Step-by-step guide", style="Quiet.TButton", command=self.show_guide).pack(side="right")
        self.sav_info = wrapped(saves, text="No file chosen yet.", style="Small.TLabel")
        self.sav_info.pack(fill="x", pady=(6, 12))
        ttk.Label(saves, text="2. Check which cloud save it will replace", style="Head.TLabel").pack(anchor="w", pady=(0, 6))
        low = ttk.Frame(saves)
        low.pack(side="bottom", fill="x", pady=(10, 0))
        self.up_warn = wrapped(low, text="", style="Warn.TLabel")
        self.up_warn.pack(fill="x", pady=(0, 6))
        self.up_save_btn = ttk.Button(low, text="Replace this save", command=self.upload_save)
        self.up_save_btn.pack(anchor="w")
        f, self.up_saves = table(saves, self.SAVE_COLUMNS, self.k)
        f.pack(fill="both", expand=True)
        self.up_saves.bind("<<TreeviewSelect>>", lambda e: self.refresh_buttons())

        row = ttk.Frame(bps)
        row.pack(fill="x")
        ttk.Label(row, text="1. Choose the blueprints", style="Head.TLabel").pack(side="left")
        self.bp_bk_btn = ttk.Button(row, text="Restore Backup", style="Quiet.TButton", command=self.restore_blueprints)
        self.bp_bk_btn.pack(side="right")
        self.sbp_btn = ttk.Button(row, text="Choose .sbp or .zip…", command=self.choose_sbp)
        self.sbp_btn.pack(side="right", padx=10)
        wrapped(bps, text="Pick .sbp files, or a .zip to add every blueprint inside it. Keep each .sbpcfg file in the same "
                           "folder as its .sbp, with the same name.",
                style="Small.TLabel").pack(fill="x", pady=(6, 8))
        low = ttk.Frame(bps)
        low.pack(side="bottom", fill="x", pady=(12, 0))
        low.columnconfigure(1, weight=1)
        ttk.Label(low, text="2. Name in the game", style="Head.TLabel").grid(row=0, column=0, sticky="w", pady=4)
        self.bp_name = tk.StringVar(self)
        self.bp_entry = ttk.Entry(low, textvariable=self.bp_name, state="disabled", font=("Segoe UI", 10))
        self.bp_entry.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        ttk.Label(low, text="3. World to add it to", style="Head.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        self.world = ttk.Combobox(low, state="readonly", font=("Segoe UI", 10))
        self.world.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=4)
        self.up_bp_btn = ttk.Button(low, text="Add to my Xbox", command=self.upload_blueprints)
        self.up_bp_btn.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        f, self.up_bps = table(bps, (("name", "File", 300), ("dim", "Size", 90), ("desc", "Description", 390)), self.k, rows=4)
        f.pack(fill="both", expand=True)
        self.world.bind("<<ComboboxSelected>>", lambda e: (self.world.selection_clear(), self.refresh_buttons()))
        self.bp_name.trace_add("write", lambda *a: self.refresh_buttons())

    def show_guide(self):
        self.ask("Best way to upload an edited save", GUIDE, "OK", None, warn=GUIDE_WARNING)

    def change_user(self):
        now = "\n\nYou're using %s now." % self.cloud["gamertag"] if self.cloud else ""
        if self.ask("Change user", "This app uses whichever account the Xbox app is signed in to.%s\n\n"
                    "1.  Open the Xbox app and sign out.\n2.  Sign in with the account you want to use.\n"
                    "3.  Come back here and press Refresh." % now, "Refresh", "Close", extra=("Open Xbox app", self.open_xbox)):
            self.refresh()

    def open_xbox(self):
        self.open_outside(xc.open_xbox_app, "Open the Xbox app from the Start menu.")

    def open_outside(self, action, otherwise):
        try:
            action()
        except Exception:  # never let a shortcut button cause its own error box
            self.status.config(text=otherwise)

    # ---------- state ----------

    def picked_save(self):
        sel = self.up_saves.selection()
        return self.cloud["saves"][int(sel[0])] if self.cloud and sel else None

    def refresh_buttons(self):
        def on(button, ok):
            button.config(state="normal" if ok and not self.busy else "disabled")
        save, bps = self.picked_save(), bool(self.cloud and self.cloud["blueprints"])
        on(self.refresh_btn, True)
        on(self.user_btn, True)
        on(self.dl_save_btn, self.dl_saves.selection())
        on(self.dl_bp_btn, self.dl_bps.selection())
        for b in (self.sav_btn, self.sav_bk_btn, self.sbp_btn):
            on(b, self.cloud)
        on(self.bp_bk_btn, bps)
        on(self.up_save_btn, self.sav and save)
        on(self.up_bp_btn, bps and self.sbps and self.world.current() >= 0 and (len(self.sbps) > 1 or self.bp_name.get().strip()))
        warn = xc.mismatch(self.sav[0], self.sav[1], save) if self.sav and save else ""
        if self.sav and not save:
            warn = "No cloud save has the same name as this file. Make a save with that name on the Xbox, or pick one to replace."
        self.up_warn.config(text=warn)

    def run(self, text, work, done, uploading=False):
        """Run work(say) in the background, then done(result) back in the window."""
        self.busy, self.uploading = True, uploading
        self.status.config(text=text)
        self.bar.pack(side="right", padx=(12, 0))
        self.bar.start(12)
        self.refresh_buttons()

        def finish(result, error, trace):
            self.busy = self.uploading = False
            self.bar.stop()
            self.bar.pack_forget()
            self.status.config(text="Stopped." if error else "Done.")
            self.refresh_buttons()
            if error:
                self.show_error(error, trace)
            else:
                done(result)

        def job():
            result = error = None
            trace = ""
            try:
                result = work(lambda t: self.inbox.put(lambda: self.status.config(text=t)))
            except Exception as e:  # everything is shown to the person, with details to copy
                error, trace = e, traceback.format_exc()
            self.inbox.put(lambda: finish(result, error, trace))
        threading.Thread(target=job, daemon=True).start()

    def read_inbox(self):
        """Background work never touches the window itself. It leaves messages here instead."""
        self.after(100, self.read_inbox)
        while True:
            try:
                message = self.inbox.get_nowait()
            except queue.Empty:
                return
            message()

    def show_error(self, error, trace):
        kind = getattr(error, "kind", "")
        if kind:
            self.cloud = None  # don't leave the last account's saves on screen
            self.clear_files()
            self.show_cloud()
            self.status.config(text=str(error))
            title, body = ("Sign in to the Xbox app first", SIGN_IN) if kind == "signin" else ("The Xbox app isn't installed", NO_APP)
            extra = ("Open Xbox app", self.open_xbox) if kind == "signin" else (
                "Open Microsoft Store", lambda: self.open_outside(xc.open_store_page, "Search for Xbox in the Microsoft Store."))
            if self.ask(title, body, "Try again", "Close", extra=extra):
                self.refresh()
            return
        expected = isinstance(error, (xc.CloudError, ValueError))
        text = str(error) if expected else "Something went wrong.\n\n%s: %s" % (type(error).__name__, error)
        changed, backup = getattr(error, "changed", False), getattr(error, "backup", None)
        if changed:
            text += "\n\nYour Xbox cloud WAS changed. Press Restore Backup on the Upload tab to put the old copy back."
        elif changed is None:
            text += "\n\nThe upload may or may not have finished. Wait a few minutes, then press Refresh and check."
        if backup:
            text += "\n\nBackup:\n%s" % backup
        if self.ask("That didn't work", text, "Copy details", "Close"):
            self.clipboard_clear()
            self.clipboard_append("%s %s\n%s\n%s\n%s" % (APP, VERSION, text, json.dumps(getattr(error, "details", {}), indent=1),
                                                       "" if expected else trace))
            self.update()

    def ask(self, *args, **kw):
        d = Dialog(self, *args, **kw)
        self.wait_window(d)
        return d.answer

    def on_tab(self, _event):
        now = self.tabs.index("current")
        if now == 2 and not self.agreed:
            self.tabs.select(self.last_tab)  # nothing on the Upload tab shows until the person agrees
            self.after_idle(self.ask_agreement)
            return
        self.last_tab = now

    def ask_agreement(self):
        if self.ask("Before you upload", DISCLAIMER, "I agree", "Go back"):
            self.agreed = True
            self.tabs.select(2)

    def on_close(self):
        if self.uploading and not messagebox.askyesno(
                APP, "An upload is still running. Closing now could leave it half finished.\n\nClose anyway?", icon="warning"):
            return
        self.destroy()

    # ---------- showing the cloud ----------

    def refresh(self, then=None):
        def done(cloud):
            if self.cloud and self.cloud["gamertag"] != cloud["gamertag"]:
                self.clear_files()  # so a file picked for one account can't go to another
            self.cloud = cloud
            self.show_cloud()
            if then:
                then()
        self.run("Opening the Xbox app's sign-in…", xc.scan, done)

    def clear_files(self):
        self.sav = None
        self.sav_info.config(text="No file chosen yet.")
        self.set_sbps([])

    def show_cloud(self):
        c, world = self.cloud, self.world.current()
        old_world = self.worlds[world] if world >= 0 else None
        for tree in (self.dl_saves, self.up_saves, self.dl_bps):
            tree.delete(*tree.get_children())
        self.worlds, self.bps = [], []
        if not c:
            self.account.config(text=APP)
            self.refresh_btn.config(text="Read my Xbox cloud")
        else:
            self.account.config(text="Account: " + c["gamertag"])
            self.refresh_btn.config(text="Refresh")
            for i, s in enumerate(c["saves"]):
                name = s["name"]
                if not s["readable"]:
                    name += "  " + s["id"][:8]
                row = (name, xc.when_text(s["when"]) if s["when"] else "", s["world"],
                       "%.0f h" % (s["secs"] / 3600) if s["readable"] else "", "%.1f MB" % (s["size"] / 1048576))
                for tree in (self.dl_saves, self.up_saves):
                    tree.insert("", "end", iid=str(i), values=row)
            self.bps = sorted(bplib.live(c["blueprints"]) if c["blueprints"] else [],
                              key=lambda b: (b["world"].lower(), b["name"].lower()))
            for i, b in enumerate(self.bps):
                self.dl_bps.insert("", "end", iid=str(i), values=(b["name"], b["world"], " ".join(b["desc"].split())))
            self.worlds = c["worlds"]
            text = "%d save%s and %d blueprint%s in the cloud." % (
                len(c["saves"]), "" if len(c["saves"]) == 1 else "s", len(self.bps), "" if len(self.bps) == 1 else "s")
            if c["bp_error"]:
                text += " The blueprint file could not be read: " + c["bp_error"]
            elif not c["blueprints"]:
                text += " To upload blueprints, first make one in the game and let it sync."
            self.status.config(text=text)
        count = {w: sum(b["world"] == w for b in self.bps) for w in self.worlds}
        self.world.config(values=["%s   (%d blueprint%s)" % (w, count[w], "" if count[w] == 1 else "s") for w in self.worlds])
        self.world.set("")
        if old_world in self.worlds:
            self.world.current(self.worlds.index(old_world))
        self.pick_match()
        self.refresh_buttons()

    # ---------- download ----------

    def ask_folder(self, title):
        desktop = Path.home() / "Desktop"
        return filedialog.askdirectory(title=title, initialdir=str(desktop if desktop.exists() else Path.home()))

    def saved(self, folder, files):
        self.status.config(text="Saved %d file%s to %s" % (len(files), "" if len(files) == 1 else "s", folder))
        if hasattr(os, "startfile"):
            os.startfile(str(folder))

    def download_saves(self):
        chosen = [self.cloud["saves"][int(i)] for i in self.dl_saves.selection()]
        folder = self.ask_folder("Where should the .sav files go?")
        if folder:
            account = self.cloud["gamertag"]
            self.run("Downloading…", lambda say: xc.export_saves(account, chosen, folder, say),
                     lambda files: self.saved(folder, files))

    def download_blueprints(self):
        chosen = [self.bps[int(i)] for i in self.dl_bps.selection()]
        folder = self.ask_folder("Where should the blueprint files go?")
        if folder:
            self.run("Saving…", lambda say: [bplib.export(b, folder) for b in chosen], lambda files: self.saved(folder, files))

    # ---------- upload: saves ----------

    def choose_sav(self, backup=False):
        folder = xc.backup_dir(self.cloud["gamertag"])
        start = {"initialdir": str(folder)} if backup and folder.exists() else {}
        path = filedialog.askopenfilename(title="Choose the save to upload", parent=self,
                                          filetypes=[("Satisfactory save", "*.sav")], **start)
        if path:
            self.run("Checking the file…", lambda say: xc.check_save(path), lambda head: self.set_sav(path, head))

    def set_sav(self, path, head):
        self.sav = (path, head)
        self.sav_info.config(text="%s\nSave name: %s   ·   World: %s   ·   Saved: %s   ·   Played: %.0f h" % (
            path, head["name"], head["world"], xc.when_text(head["when"]), head["secs"] / 3600))
        self.pick_match()
        self.refresh_buttons()

    def pick_match(self):
        if not (self.sav and self.cloud):
            return
        m = xc.match(self.sav[0], self.sav[1], self.cloud["saves"])
        self.up_saves.selection_set(str(self.cloud["saves"].index(m)) if m else ())
        if m:
            self.up_saves.see(str(self.cloud["saves"].index(m)))

    def confirm(self, title, lines, yes):
        return self.ask(title, "Account:  %s\n\n%s\n\nThe current copy is backed up first." % (self.cloud["gamertag"], lines),
                        yes, tick="Satisfactory is fully closed on my Xbox")

    def upload_save(self):
        (path, head), save, cloud = self.sav, self.picked_save(), self.cloud
        warn = xc.mismatch(path, head, save)
        lines = "Replace:  %s   (saved %s)\nWith:  %s   (saved %s)" % (
            save["name"], xc.when_text(save["when"]) if save["when"] else "unknown", head["name"], xc.when_text(head["when"]))
        if warn:
            lines += "\n\nNote:  %s" % warn
        restoring = xc.is_backup(path)
        if not self.confirm("Restore this backup?" if restoring else "Replace this save?", lines,
                            "Restore" if restoring else "Replace it"):
            return

        def work(say):
            data = Path(path).read_bytes()
            xc.check_save(path)
            return xc.replace(cloud, save["container"], data, xc.save_backup_name(save), say)
        self.run("Starting…", work, lambda backup: self.uploaded(
            "%s “%s” and checked it.\n\n%s" % ("Restored" if restoring else "Uploaded", head["name"], AFTER_SAVE), backup,
            "Backup restored" if restoring else "Upload finished"), uploading=True)

    def uploaded(self, text, backup, title="Upload finished"):
        self.refresh(then=lambda: self.ask(title, "%s\n\nBackup of what was there before:\n%s" % (text, backup), "OK", None))

    # ---------- upload: blueprints ----------

    def choose_sbp(self):
        paths = filedialog.askopenfilenames(title="Choose the blueprints, or a zip of them", parent=self,
                                            filetypes=[("Blueprints and zip files", ("*.sbp", "*.zip"))])
        if paths:
            self.run("Checking the file…", lambda say: bplib.load_files(paths), self.loaded_sbps)

    def loaded_sbps(self, result):
        bps, skipped = result
        self.set_sbps(bps)
        self.status.config(text="%d blueprint%s ready to add." % (len(bps), "" if len(bps) == 1 else "s"))
        if skipped:
            more = "\n\nand %d more" % (len(skipped) - 8) if len(skipped) > 8 else ""
            self.ask("Some files were skipped", "%d blueprint%s ready to add. These were left out:\n\n%s%s" % (
                len(bps), " is" if len(bps) == 1 else "s are", "\n".join(skipped[:8]), more), "OK", None)

    def set_sbps(self, bps):
        self.sbps = bps
        self.up_bps.delete(*self.up_bps.get_children())
        for i, b in enumerate(bps):
            desc = " ".join(b["desc"].split()) if b["has_cfg"] else "No .sbpcfg found, so no description and a default icon"
            self.up_bps.insert("", "end", iid=str(i), values=(b["name"], " x ".join(map(str, b["dim"])), desc))
        one = len(bps) == 1
        self.bp_entry.config(state="normal")
        self.bp_name.set(bps[0]["name"] if one else "(each file keeps its own name)" if bps else "")
        self.bp_entry.config(state="normal" if one else "disabled")
        self.refresh_buttons()

    def upload_blueprints(self):
        cloud, world = self.cloud, self.worlds[self.world.current()]
        bps = [dict(self.sbps[0], name=self.bp_name.get().strip())] if len(self.sbps) == 1 else self.sbps
        lines = "World:  %s\n" % world
        there = {b["name"] for b in self.bps if b["world"] == world}
        for b in sorted(bps, key=lambda b: b["name"] not in there)[:8]:  # replacements first, so they are seen
            lines += "\nBlueprint:  %s  %s" % (b["name"], "(replaces the existing one)" if b["name"] in there else "(new)")
        if len(bps) > 8:
            replaced = sum(b["name"] in there for b in bps)
            lines += "\nand %d more\n\nIn total:  %d new, %d replaced" % (len(bps) - 8, len(bps) - replaced, replaced)
        if not self.confirm("Add blueprint to your Xbox?" if len(bps) == 1 else "Add blueprints to your Xbox?", lines, "Add"):
            return

        def work(say):
            f = cloud["blueprints"]
            for b in bps:
                f = bplib.read_file(bplib.add(f, world, b))
            return xc.replace(cloud, xc.BLUEPRINTS, f["bytes"], "Blueprints (backup %s).bin" % xc.stamp(), say, cloud["bp_sha"])
        self.run("Starting…", work, lambda backup: self.uploaded(
            "Added %d blueprint%s to “%s” and checked the upload.\n\n%s" % (
                len(bps), "" if len(bps) == 1 else "s", world, AFTER_BLUEPRINT), backup), uploading=True)

    def restore_blueprints(self):
        cloud, folder = self.cloud, xc.backup_dir(self.cloud["gamertag"])
        path = filedialog.askopenfilename(title="Choose the blueprint backup", parent=self, filetypes=[("Blueprint backup", "*.bin")],
                                          **({"initialdir": str(folder)} if folder.exists() else {}))
        if not path:
            return
        try:
            data = Path(path).read_bytes()
            n = len(bplib.live(bplib.read_file(data)))
        except (OSError, ValueError) as e:
            self.show_error(e, "")
            return
        if self.confirm("Restore this backup?", "%s\n\nThis replaces ALL %d of your current blueprints, in every world, with "
                        "the %d in the backup." % (Path(path).name, len(self.bps), n), "Restore"):
            self.run("Starting…", lambda say: xc.replace(cloud, xc.BLUEPRINTS, data, "Blueprints (backup %s).bin" % xc.stamp(),
                                                         say, cloud["bp_sha"]),
                     lambda backup: self.uploaded(
                         "Your blueprints are back to how they were in the backup.\n\n" + AFTER_RESTORE, backup, "Backup restored"), uploading=True)


def main():
    try:  # sharper text on high-resolution screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
