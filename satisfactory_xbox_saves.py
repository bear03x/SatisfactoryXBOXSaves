"""Satisfactory Xbox Save Exporter

Gets your Satisfactory cloud saves from Xbox, lists them with their names and
dates, and saves the ones you choose as ordinary .sav files that Satisfactory
save readers (such as the Satisfactory Calculator interactive map) can open.

The Xbox download itself is done by ardax12's xbox-cloud-save-downloader
(MIT licence), which this app fetches on first use and checks against the
published checksum. Nothing you do here is uploaded anywhere by this app.
Not affiliated with Coffee Stain Studios or Microsoft.
"""
import datetime
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP = "Satisfactory Xbox Save Exporter"
VERSION = "1.1.0"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "SatisfactoryXboxSaves"
TOOL_EXE = DATA_DIR / "xbox-save-harvest.exe"
EXPORT_DIR = DATA_DIR / "downloads"
TOOL_PAGE = "https://github.com/ardax12/xbox-cloud-save-downloader"
RELEASE_BASE = TOOL_PAGE + "/releases/latest/download/"
TICKS_EPOCH = 621355968000000000  # .NET ticks at 1970-01-01

# FICSIT orange and dark grey, like the game's own menus.
ORANGE, ORANGE_HOVER, ORANGE_PRESSED = "#F99D1C", "#FFB13D", "#D9820B"
BG, PANEL, HEADER = "#1F2226", "#2C3036", "#3A3F46"
TEXT, MUTED, DISABLED = "#ECE9E4", "#9AA0A6", "#4A4F55"


def resource(name):
    """A bundled file: next to this script, or inside the .exe when frozen by PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def apply_theme(root, k):
    root.configure(background=BG)
    style = ttk.Style(root)
    style.theme_use("clam")  # the only built-in theme that lets buttons and lists take our colours
    style.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, font=("Segoe UI", 10))
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Title.TLabel", font=("Segoe UI", 17, "bold"), foreground=ORANGE)
    style.configure("Small.TLabel", foreground=MUTED)
    style.configure("TButton", background=ORANGE, foreground=BG, font=("Segoe UI", 10, "bold"),
                    padding=(14, 7), borderwidth=0, relief="flat", focuscolor=ORANGE)
    style.map("TButton",
              background=[("disabled", DISABLED), ("pressed", ORANGE_PRESSED), ("active", ORANGE_HOVER)],
              foreground=[("disabled", MUTED)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=int(26 * k), borderwidth=0)
    style.map("Treeview", background=[("selected", ORANGE)], foreground=[("selected", BG)])
    style.configure("Treeview.Heading", background=HEADER, foreground=ORANGE,
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=6)
    style.map("Treeview.Heading", background=[("active", "#454B53")])
    style.configure("Vertical.TScrollbar", background=HEADER, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=ORANGE)


# ---------- reading saves ----------

def read_string(buf, p):
    (n,) = struct.unpack_from("<i", buf, p)
    p += 4
    if n == 0:
        return "", p
    if n > 0:
        if n > 4096 or p + n > len(buf):
            raise ValueError("bad string")
        return buf[p:p + n - 1].decode("latin-1"), p + n
    n = -n
    if n > 4096 or p + 2 * n > len(buf):
        raise ValueError("bad string")
    return buf[p:p + 2 * (n - 1)].decode("utf-16-le"), p + 2 * n


def read_header(path):
    """Header details of a Satisfactory save, or None if the file is something else."""
    try:
        with open(path, "rb") as f:
            buf = f.read(16384)
        header_v, save_v, build = struct.unpack_from("<iii", buf, 0)
        if not (5 <= header_v <= 60 and 1 <= save_v <= 500):
            return None
        p = 12
        name, p = read_string(buf, p)
        _map, p = read_string(buf, p)
        _opts, p = read_string(buf, p)
        session, p = read_string(buf, p)
        secs, ticks = struct.unpack_from("<iq", buf, p)
        when = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc) + \
            datetime.timedelta(microseconds=(ticks - TICKS_EPOCH) // 10)
        if secs < 0 or not (2016 <= when.year <= 2100):
            return None
        return {"path": Path(path), "name": name, "session": session, "secs": secs,
                "when": when, "build": build, "size": os.path.getsize(path)}
    except (ValueError, struct.error, OverflowError, OSError):
        return None


def find_saves(root):
    found = []
    for data in Path(root).rglob("Data"):
        if data.is_file() and "reconstructed" in data.parts:
            info = read_header(data)
            if info:
                found.append(info)
    found.sort(key=lambda s: s["when"], reverse=True)
    return found


def write_saves(chosen, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for s in chosen:
        base = re.sub(r'[<>:"/\\|?*]', "_", s["name"]).strip() or "save"
        target, n = dest / (base + ".sav"), 2
        while target.exists():
            target = dest / ("%s (%d).sav" % (base, n))
            n += 1
        shutil.copyfile(s["path"], target)
        written.append(target)
    return written


# ---------- getting the Xbox downloader ----------

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": APP + " " + VERSION})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def install_tool():
    """Download the Xbox downloader and check it against its published checksum."""
    want = None
    for line in fetch(RELEASE_BASE + "SHA256SUMS.txt").decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == "xbox-save-harvest.exe":
            want = parts[0].lower()
    if not want:
        raise RuntimeError("The checksum for the downloader could not be found.")
    blob = fetch(RELEASE_BASE + "xbox-save-harvest.exe")
    if hashlib.sha256(blob).hexdigest() != want:
        raise RuntimeError("The downloaded file did not match its checksum, so it was discarded.")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    part = TOOL_EXE.with_suffix(".part")
    part.write_bytes(blob)
    part.replace(TOOL_EXE)


def run_tool():
    """Run the downloader in its own window so you can sign in and see any errors."""
    EXPORT_DIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(EXPORT_DIR, ignore_errors=True)
    cmd = 'cmd.exe /c ""%s" export --filter Satisfactory --out-dir "%s" & pause"' % (TOOL_EXE, EXPORT_DIR)
    subprocess.run(cmd, cwd=str(DATA_DIR), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


# ---------- window ----------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.saves = []
        self.busy = False
        k = max(1.0, self.winfo_fpixels("1i") / 96)  # grows sizes on high-resolution screens
        apply_theme(self, k)
        try:
            self._icon = tk.PhotoImage(file=str(resource("icon-256.png")))
            self.iconphoto(True, self._icon)
        except Exception:
            pass  # a missing icon should never stop the app opening

        box = ttk.Frame(self, padding=18)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Get your Satisfactory saves from Xbox", style="Title.TLabel").pack(anchor="w")
        steps = ("1. On your Xbox, save in Satisfactory, go back to Home and wait a minute.\n"
                 "2. Click Get my saves and sign in with the code shown at microsoft.com/link.\n"
                 "3. Pick a save below and click Save as .sav.")
        ttk.Label(box, text=steps, justify="left").pack(anchor="w", pady=(8, 12))

        row = ttk.Frame(box)
        row.pack(fill="x")
        self.get_btn = ttk.Button(row, text="Get my saves from Xbox", command=self.get_saves)
        self.get_btn.pack(side="left")
        ttk.Button(row, text="Open a folder I already downloaded…", command=self.open_folder).pack(side="left", padx=10)

        # The footer and button row are packed first, at the bottom, so the list
        # only takes the space that is left and can never push them out of view.
        foot = ttk.Label(box, style="Small.TLabel", cursor="hand2", wraplength=int(780 * k),
                         text="Uses ardax12’s xbox-cloud-save-downloader (MIT). Not affiliated with Coffee Stain Studios or "
                              "Microsoft. Nothing is uploaded by this app. Click for the downloader’s page.")
        foot.pack(side="bottom", anchor="w", pady=(10, 0))
        foot.bind("<Button-1>", lambda e: webbrowser.open(TOOL_PAGE))

        bottom = ttk.Frame(box)
        bottom.pack(side="bottom", fill="x")
        self.save_btn = ttk.Button(bottom, text="Save as .sav…", command=self.save_selected, state="disabled")
        self.save_btn.pack(side="left")
        self.status = ttk.Label(bottom, text="No saves loaded yet.")
        self.status.pack(side="left", padx=14)

        cols = ("saved", "name", "session", "hours", "size")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", selectmode="extended", height=6)
        for c, text, w in (("saved", "Saved", 150), ("name", "Save name", 250), ("session", "Session", 140),
                           ("hours", "Hours played", 115), ("size", "Size", 80)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=int(w * k), anchor="w")
        self.tree.pack(fill="both", expand=True, pady=14)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.refresh_buttons())

        # Open large enough for everything, however much the screen scaling enlarges the text.
        self.update_idletasks()
        w, h = max(int(860 * k), self.winfo_reqwidth()), self.winfo_reqheight() + int(120 * k)
        self.minsize(self.winfo_reqwidth(), self.winfo_reqheight())
        self.geometry("%dx%d" % (w, h))

    # state helpers
    def refresh_buttons(self):
        self.save_btn.config(state="normal" if self.tree.selection() and not self.busy else "disabled")
        self.get_btn.config(state="disabled" if self.busy else "normal")

    def set_busy(self, busy, text=None):
        self.busy = busy
        if text:
            self.status.config(text=text)
        self.refresh_buttons()

    def load(self, folder):
        self.saves = find_saves(folder)
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.saves):
            local = s["when"].astimezone().strftime("%d %b %Y %H:%M")
            self.tree.insert("", "end", iid=str(i), values=(local, s["name"], s["session"],
                             "%.0f h" % (s["secs"] / 3600), "%.1f MB" % (s["size"] / 1048576)))
        if self.saves:
            self.tree.selection_set("0")
            n = len(self.saves)
            self.status.config(text="Found %d save%s. The newest is selected." % (n, "" if n == 1 else "s"))
        else:
            self.status.config(text="No Satisfactory saves found there.")
        self.refresh_buttons()

    # actions
    def open_folder(self):
        folder = filedialog.askdirectory(title="Choose the folder the downloader created")
        if folder:
            self.load(folder)

    def get_saves(self):
        if os.name != "nt":
            messagebox.showinfo(APP, "The Xbox download only works on Windows. You can still use "
                                     "“Open a folder I already downloaded”.")
            return
        if TOOL_EXE.exists():
            self.start_tool()
            return
        if not messagebox.askyesno(APP, "To download your saves, this app needs ardax12’s free "
                                        "xbox-cloud-save-downloader.\n\nIt will be fetched from its GitHub page and "
                                        "checked against the published checksum before it is used.\n\nContinue?"):
            return
        self.set_busy(True, "Fetching the downloader…")
        threading.Thread(target=self._install, daemon=True).start()

    def _install(self):
        try:
            install_tool()
            self.after(0, self.start_tool)
        except Exception as e:  # network problems, checksum problems
            self.after(0, lambda: (self.set_busy(False, "Could not fetch the downloader."),
                                   messagebox.showerror(APP, "Could not get the downloader.\n\n%s" % e)))

    def start_tool(self):
        messagebox.showinfo(APP, "A black window will open next.\n\nGo to microsoft.com/link, type in the code it "
                                 "shows, and sign in with the account you play on. When it asks about games, choose "
                                 "Satisfactory.\n\nWhen it finishes, press a key in that window to come back here.")
        self.set_busy(True, "Waiting for the download window to finish…")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            run_tool()
        finally:
            self.after(0, self._done)

    def _done(self):
        self.set_busy(False)
        self.load(EXPORT_DIR)

    def save_selected(self):
        chosen = [self.saves[int(i)] for i in self.tree.selection()]
        desktop = Path.home() / "Desktop"
        dest = filedialog.askdirectory(title="Where should the .sav files go?",
                                       initialdir=str(desktop if desktop.exists() else Path.home()))
        if not dest:
            return
        written = write_saves(chosen, dest)
        messagebox.showinfo(APP, "Saved %d file(s):\n\n%s\n\nUpload a .sav file to a Satisfactory save reader."
                            % (len(written), "\n".join(w.name for w in written)))
        if hasattr(os, "startfile"):
            os.startfile(str(dest))


def main():
    try:  # sharper text on high-resolution screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
