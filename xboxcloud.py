"""Satisfactory saves in Xbox cloud storage, reached through the Xbox app on this PC.

Copyright (C) 2026 bear03x. GNU GPL v3; see LICENSE.
"""
import atexit
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import blueprints as bplib
import broker

DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "SatisfactoryXboxSaves"
CACHE = DATA_DIR / "names.json"
BLUEPRINTS = "Blueprints_0,savedgame"
TICKS_EPOCH = 621355968000000000  # .NET ticks at 1970-01-01
SILENCE = 300  # seconds without any progress before giving up


class CloudError(Exception):
    def __init__(self, message, details=None, changed=False):
        super().__init__(message)
        self.details, self.changed = details or {}, changed  # changed: False, True or None (unknown)
        self.kind = ""  # "signin" or "noapp" when the person needs to sort out the Xbox app first


# ---------- reading saves ----------

def parse_header(buf):
    """Header details of a Satisfactory save, or None if it is something else."""
    def string(p):
        (n,) = struct.unpack_from("<i", buf, p)
        p += 4
        size = n if n >= 0 else -2 * n
        if size > 8192 or p + size > len(buf):
            raise ValueError("bad string")
        raw = buf[p:p + size]
        return (raw[:-1].decode("latin-1") if n > 0 else raw[:-2].decode("utf-16-le")), p + size

    try:
        header_v, save_v, _build = struct.unpack_from("<iii", buf, 0)
        if not (5 <= header_v <= 60 and 1 <= save_v <= 500):
            return None
        name, p = string(12)
        _map, p = string(p)
        _options, p = string(p)
        world, p = string(p)
        secs, ticks = struct.unpack_from("<iq", buf, p)
        when = (ticks - TICKS_EPOCH) / 1e7
        if secs < 0 or not (1451606400 <= when <= 4102444800):  # 2016 to 2100
            return None
        return {"name": name, "world": world, "secs": secs, "when": when}
    except (ValueError, struct.error):
        return None


def check_save(path):
    """The header of a .sav file. Raises ValueError if the file isn't a complete, undamaged save."""
    data = Path(path).read_bytes()
    head = parse_header(data)
    if not head:
        raise ValueError("This is not a Satisfactory save file.")
    bplib.check_chunks(data, 0, ".sav")
    return head


def slot_id(name):
    """The game files each save under the MD5 of its name."""
    return hashlib.md5(name.encode("utf-8")).hexdigest()


def when_text(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%d %b %Y %H:%M")


# ---------- running the broker ----------

_work = None


def work_dir():
    global _work
    if _work is None:
        _work = Path(tempfile.mkdtemp(prefix="SatisfactoryXbox_"))
        (_work / "broker.ps1").write_text(broker.BROKER, encoding="ascii")
        (_work / "launch.ps1").write_text(broker.LAUNCH, encoding="ascii")
        atexit.register(shutil.rmtree, str(_work), True)
    return _work


def temp_file(ext):
    return work_dir() / (uuid.uuid4().hex + ext)


def launch(request, output):
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    subprocess.run([str(root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
                    "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(work_dir() / "launch.ps1"),
                    "-Broker", str(work_dir() / "broker.ps1"), "-Request", str(request), "-Output", str(output)],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# What the Xbox app answers when nobody is signed in. 0x89245106 (no default user) was seen on a real PC.
SIGNED_OUT = ("No Xbox app account", "0x89245101", "0x89245102", "0x89245104", "0x89245106")
FRIENDLY = (
    ("ACCOUNT_CHANGED", "The Xbox app is now signed in to a different account. Press Refresh first. Nothing was changed."),
    ("0x800700C1", "Windows couldn't load the Xbox app's sign-in. This can happen on ARM PCs, and on Macs running Windows. Update "
                   "Windows and the Xbox app, then try again. If it still fails, use a PC with an Intel or AMD processor."),
    ("Satisfactory not found", "This Xbox account hasn't played Satisfactory. Press Change user if it's the wrong account."),
    ("AcquireLock", "Xbox says these saves are in use. Fully close Satisfactory on the Xbox, wait a minute, then try again."),
    ("The cloud copy changed", "The cloud copy changed after it was backed up, so nothing was uploaded. Close the game, press "
                               "Refresh and try again."),
)
STAGES = {
    "launch": "Windows couldn't reach the Xbox app. Open the Xbox app, check it's up to date, then try again.",
    "start": "The Xbox app didn't answer properly. Open it, check it's up to date, then try again.",
    "signin": "The Xbox app couldn't sign in. Open it, check you're signed in and online, then try again.",
    "discover": "Xbox didn't answer when asked for your games. Check your internet connection, then try again.",
    "list": "Xbox didn't answer when asked for your saves. Wait a minute, then try again.",
    "blueprints": "Your blueprints couldn't be read. Wait a minute, then press Refresh.",
    "download": "The download didn't finish. Wait a minute, then try again.",
    "verify": "The upload finished, but checking it afterwards failed.",
}


def explain(r):
    """(plain English, kind) for a failed answer. The raw error stays in the details."""
    error = str(r.get("error") or "")
    if "XBOX_APP_MISSING" in error:
        return "The Xbox app isn't installed on this PC.", "noapp"
    if any(k.lower() in error.lower() for k in SIGNED_OUT):
        return "Nobody is signed in to the Xbox app.", "signin"
    for key, text in FRIENDLY:
        if key in error:
            return text, ""
    return STAGES.get(r.get("stage"), "The upload stopped before it finished. Wait a minute, then try again."), ""


def call(mode, say=lambda text: None, **req):
    if os.name != "nt" and launch.__module__ == __name__:
        raise CloudError("This only works on Windows.")
    out, progress, request = temp_file(".json"), temp_file(".txt"), temp_file(".req")
    req.update(mode=mode, output=str(out), progress=str(progress))
    request.write_text(json.dumps(req), encoding="utf-8")
    unknown = None if mode == "upload" else False
    try:
        launch(request, out)
    except (OSError, subprocess.SubprocessError) as e:
        raise CloudError("Windows PowerShell could not be started.", {"error": str(e)}, unknown) from e
    last, last_change = "", time.monotonic()
    while not out.exists():
        try:
            text = progress.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = last
        if text != last:
            last, last_change = text, time.monotonic()
            say(text)
        if time.monotonic() - last_change > SILENCE:
            raise CloudError("The Xbox app stopped answering. Open it, check it's signed in, then try again.",
                             {"mode": mode, "last": last}, unknown)
        time.sleep(0.2)
    r = json.loads(out.read_text(encoding="utf-8"))
    if not r.get("ok"):
        nice, kind = explain(r)
        r = {k: v for k, v in r.items() if k not in ("saves", "etag")}
        e = CloudError(nice, r, bool(r.get("wrote_to_cloud")))
        e.kind = kind
        raise e
    return r


# ---------- what the app does ----------

def load_cache():
    try:
        c = json.loads(CACHE.read_text(encoding="utf-8"))
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def scan(say=lambda text: None):
    """Everything in the cloud: saves with their real names, blueprints, and the worlds they belong to."""
    cache, bp_file = load_cache(), temp_file(".bin")
    r = call("scan", say, known=list(cache), blueprints=BLUEPRINTS, blueprints_out=str(bp_file))
    saves, keep = [], {}
    for s in r.get("saves") or []:
        key = "%s|%s" % (s["fileName"], s["etag"])
        head = parse_header(base64.b64decode(s["head"])) if s.get("head") else cache.get(key)
        if head:
            keep[key] = head
        sid = s["fileName"].split(",")[0]
        saves.append(dict(head or {"name": "(name couldn't be read)", "world": "", "secs": 0, "when": 0},
                          container=s["fileName"], id=sid, size=s["size"] or 0, readable=bool(head),
                          own_slot=bool(head) and slot_id(head["name"]) == sid.lower()))
    saves.sort(key=lambda s: s["when"], reverse=True)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        cache.update(keep)
        CACHE.write_text(json.dumps(dict(list(cache.items())[-2000:])), encoding="utf-8")
    except OSError:
        pass  # only makes the next refresh slower
    bps, bp_error = None, ""
    if r.get("has_blueprints"):
        try:
            bps = bplib.read_file(bp_file.read_bytes())
        except ValueError as e:
            bp_error = str(e)
    worlds = []
    for w in [s["world"] for s in saves] + [b["world"] for b in (bplib.live(bps) if bps else [])]:
        if w and w not in worlds:
            worlds.append(w)
    return {"gamertag": r.get("gamertag") or "Xbox account", "saves": saves, "blueprints": bps, "bp_error": bp_error,
            "bp_sha": r.get("blueprints_sha"), "worlds": worlds}


def fetch(account, containers, say=lambda text: None):
    """Download containers to temporary files. Returns [(path, sha)] in the same order."""
    items = [{"container": c, "file": str(temp_file(".bin"))} for c in containers]
    r = call("download", say, account=account, items=items)
    return [(Path(i["file"]), d["sha"]) for i, d in zip(items, r["items"])]


def documents():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except (ImportError, OSError):
        return Path.home() / "Documents"


def backup_dir(gamertag):
    return documents() / "Satisfactory Xbox backups" / bplib.safe_name(gamertag, "account")


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")


def replace(cloud, container, new_bytes, backup_name, say=lambda text: None, expected=None):
    """Back up one container to Documents, then replace it. Returns the backup's path."""
    say("Backing up the current copy...")
    [(current, sha)] = fetch(cloud["gamertag"], [container])
    if expected and sha != expected:
        raise CloudError("The cloud copy changed since it was read, so nothing was uploaded. Refresh and try again.")
    folder = backup_dir(cloud["gamertag"])
    backup = folder / backup_name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(current, backup)
        good = hashlib.sha256(backup.read_bytes()).hexdigest() == sha
    except OSError as e:
        raise CloudError("The backup could not be saved, so nothing was uploaded.\n\n%s" % e) from e
    if not good:
        raise CloudError("The backup did not match the cloud copy, so nothing was uploaded.")
    new = temp_file(".new")
    new.write_bytes(new_bytes)
    try:
        r = call("upload", say, account=cloud["gamertag"], container=container, new_file=str(new), backup=str(temp_file(".bak")), expected_sha=sha)
    except CloudError as e:
        e.backup = backup
        raise
    if not r.get("verified"):
        e = CloudError("The upload could not be checked.", r, True)
        e.backup = backup
        raise e
    return backup


# ---------- matching a file to its save ----------

BACKUP_TAG = re.compile(r" \(backup [0-9 -]+ ([0-9a-f]{8})\)$", re.I)


def save_backup_name(save):
    return "%s (backup %s %s).sav" % (bplib.safe_name(save["name"], "save"), stamp(), save["id"][:8])


def file_is_for(path, save):
    """True if the file's own name is this save's name, ignoring the (2) Windows adds to copies."""
    stem = re.sub(r" ?\(\d+\)$", "", Path(path).stem)
    return slot_id(stem) == save["id"].lower() or \
        (save["own_slot"] and stem == bplib.safe_name(save["name"], "save"))


def match(path, head, saves):
    """The cloud save this file belongs to, or None. The file name decides, then the name inside it."""
    m = BACKUP_TAG.search(Path(path).stem)
    if m:
        return next((s for s in saves if s["id"].lower().startswith(m.group(1).lower())), None)
    return next((s for s in saves if file_is_for(path, s)), None) or \
        next((s for s in saves if s["id"].lower() == slot_id(head["name"])), None) or \
        next((s for s in saves if s["readable"] and s["name"] == head["name"]), None)


def mismatch(path, head, save):
    """Why this file might not belong in this save, or ''."""
    m = BACKUP_TAG.search(Path(path).stem)
    if m:
        return "" if save["id"].lower().startswith(m.group(1).lower()) else "This is a backup of a different save."
    named, inside = file_is_for(path, save), slot_id(head["name"]) == save["id"].lower()
    if named and inside:
        return ""
    if named:
        return "The file name matches, but the save inside it is called “%s”, so the game may list it under that name." % head["name"]
    if not save["own_slot"] and save["readable"] and save["name"] == head["name"]:
        return "This cloud save first had a different name, before another save was uploaded over it. You can still replace it."
    if inside:
        return "The file has been renamed. The save inside it does match the one you picked."
    return "Neither the file name nor the save inside it (“%s”) matches the save you picked to replace." % head["name"]


def export_saves(account, saves, folder, say=lambda text: None):
    written = []
    for s, (tmp, _sha) in zip(saves, fetch(account, [s["container"] for s in saves], say)):
        base = stem = bplib.safe_name(s["name"] if s["readable"] else s["id"], "save")
        n = 2
        while (Path(folder) / (stem + ".sav")).exists():
            stem, n = "%s (%d)" % (base, n), n + 1
        target = Path(folder) / (stem + ".sav")
        shutil.copyfile(tmp, target)
        written.append(target)
    return written


def is_backup(path):
    return bool(BACKUP_TAG.search(Path(path).stem))


def open_xbox_app():
    subprocess.Popen(["explorer.exe", r"shell:AppsFolder\Microsoft.GamingApp_8wekyb3d8bbwe!Microsoft.Xbox.App"])


def open_store_page():
    os.startfile("ms-windows-store://pdp/?PFN=Microsoft.GamingApp_8wekyb3d8bbwe")
