"""Reading Satisfactory save headers and exporting saves. No Android code in here."""
import datetime
import os
import re
import struct
import textwrap
from pathlib import Path

TICKS_EPOCH = 621355968000000000  # .NET ticks at 1970-01-01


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
    """All Satisfactory saves under an export folder, newest first."""
    found = []
    for data in Path(root).rglob("Data"):
        if data.is_file() and "reconstructed" in data.parts:
            info = read_header(data)
            if info:
                found.append(info)
    found.sort(key=lambda s: s["when"], reverse=True)
    return found


def safe_filename(name):
    base = re.sub(r'[<>:"/\\|?*]', "_", name).strip()
    return (base or "save") + ".sav"


def describe(save):
    """One line for the picker, e.g. '20 Dec 08:10 - Second.Attempt_autosave_2 - 333 h'."""
    local = save["when"].astimezone().strftime("%d %b %Y %H:%M")
    return "%s - %s - %.0f h" % (local, save["name"], save["secs"] / 3600)


def wrap(text, width):
    """Break text into short lines. Android labels don't wrap by themselves, so long
    text would run off the right edge of the screen."""
    lines = []
    for paragraph in str(text).split("\n"):
        lines.extend(textwrap.wrap(paragraph, width, break_long_words=True) or [""])
    return "\n".join(lines)


def short_label(save, strip_session=True, limit=24):
    """Short picker text that fits on a phone, e.g. '20 Dec 18:36 - autosave_1'."""
    when = save["when"].astimezone()
    stamp = when.strftime("%d %b %H:%M") if when.year == datetime.datetime.now().year \
        else when.strftime("%d %b %Y %H:%M")
    name = save["name"]
    prefix = save["session"] + "_"
    if strip_session and save["session"] and name.startswith(prefix) and len(name) > len(prefix):
        name = name[len(prefix):]
    if len(name) > limit:
        name = name[:limit - 1] + "\u2026"
    return "%s \u00b7 %s" % (stamp, name)


def details(save):
    """The full story of one save, shown under the picker."""
    local = save["when"].astimezone().strftime("%d %b %Y %H:%M")
    return "%s\n%.0f h played \u00b7 %.1f MB \u00b7 saved %s" % (
        save["name"], save["secs"] / 3600, save["size"] / 1048576, local)
