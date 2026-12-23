"""Reads the Xbox blueprint file and saves single blueprints as .sbp and .sbpcfg. Read-only.

Copyright (c) 2026 bear03x. MIT licence; see LICENSE. No Android code in here.
"""
import re
import struct
from pathlib import Path

LIST_TYPE = "ArrayProperty|StructProperty|FGBlueprintSaveData|/Script/FactoryGame"
ICON_PATH, ICON_NAME = "/Game/FactoryGame/-Shared/Blueprint/IconLibrary", "IconLibrary"
DEFAULT_ICON = 782
DEFAULT_COLOUR = bytes.fromhex("E02EDB3D6F49DE3E70EF0E3F0000803F")
KEEP = ("Category", "SubCategory", "Priority")


class Reader:
    def __init__(self, data, at=0):
        self.d, self.o = data, at

    def i32(self):
        if self.o + 4 > len(self.d):
            raise ValueError("Unexpected end of blueprint data")
        (v,) = struct.unpack_from("<i", self.d, self.o)
        self.o += 4
        return v

    def text(self):
        n = self.i32()
        size = n if n >= 0 else -2 * n
        if self.o + size > len(self.d):
            raise ValueError("Bad text length in blueprint data")
        raw = bytes(self.d[self.o:self.o + size])
        self.o += size
        return raw[:-1].decode("latin-1") if n > 0 else raw[:-2].decode("utf-16-le")

    def type(self):
        name, kids = self.text(), self.i32()
        if not 0 <= kids <= 8:
            raise ValueError("Bad property type in blueprint data")
        return "|".join([name] + [self.type() for _ in range(kids)])

    def tag(self):
        """One property tag, or None at the end-of-list marker."""
        name = self.text()
        if name == "None":
            return None
        kind, size_at, size = self.type(), self.o, self.i32()
        if self.o >= len(self.d):
            raise ValueError("Unexpected end of blueprint data")
        flags = self.d[self.o]
        self.o += 1 + (4 if flags & 1 else 0) + (16 if flags & 2 else 0)
        if size < 0 or self.o + size > len(self.d):
            raise ValueError("Bad size for %s in blueprint data" % name)
        return {"name": name, "type": kind, "size_at": size_at, "size": size, "val": self.o}

    def props(self):
        found = {}
        while True:
            t = self.tag()
            if t is None:
                return found
            found[t["name"]] = t
            self.o = t["val"] + t["size"]


# ---------- the cloud file ----------

def read_file(d):
    if len(d) < 64 or d[:4] != b"GVAS":
        raise ValueError("This is not a Satisfactory blueprint file")
    at = d.find(struct.pack("<i", 12) + b"mBlueprints\0")
    if at < 0:
        raise ValueError("No blueprint list found. Make one blueprint in the game first.")
    r = Reader(d, at)
    tag = r.tag()
    if tag["type"] != LIST_TYPE:
        raise ValueError("Unknown blueprint list type: " + tag["type"])
    r.o = tag["val"]
    count, items = r.i32(), []
    for i in range(count):
        start = r.o
        p = r.props()
        for need in ("SessionName", "record", "Data"):
            if need not in p:
                raise ValueError("Blueprint %d has no %s" % (i, need))
        rec = Reader(d, p["record"]["val"])
        f = rec.props()
        if rec.o != p["record"]["val"] + p["record"]["size"]:
            raise ValueError("Blueprint %d has an unexpected layout" % i)
        size = Reader(d, p["Data"]["val"]).i32()
        if size + 4 != p["Data"]["size"]:
            raise ValueError("Blueprint %d has an unexpected size" % i)

        def text(tags, key, default=""):
            return Reader(d, tags[key]["val"]).text() if key in tags else default

        icon, lib_path, lib_name = DEFAULT_ICON, ICON_PATH, ICON_NAME
        if "IconID" in f:
            ip = Reader(d, f["IconID"]["val"]).props()
            if "IconID" in ip:
                icon = Reader(d, ip["IconID"]["val"]).i32()
            if "IconLibrary" in ip:
                lp = Reader(d, ip["IconLibrary"]["val"]).props()
                lib_path, lib_name = text(lp, "PackageName", ICON_PATH), text(lp, "AssetName", ICON_NAME)

        def raw(key):
            return bytes(d[f[key]["val"]:f[key]["val"] + f[key]["size"]])

        items.append({
            "start": start, "end": r.o, "world": text(p, "SessionName"), "name": text(f, "BlueprintName"),
            "desc": text(f, "BlueprintDescription"), "icon": icon, "lib_path": lib_path, "lib_name": lib_name,
            "colour": raw("Color") if "Color" in f and f["Color"]["size"] == 16 else DEFAULT_COLOUR,
            "keep": {k: raw(k) for k in KEEP if k in f},
            "sbp": bytes(d[p["Data"]["val"] + 4:p["Data"]["val"] + 4 + size])})
    if r.o != tag["val"] + tag["size"]:
        raise ValueError("The blueprint list has an unexpected length")
    return {"bytes": d, "tag": tag, "total": count, "items": items}


def live(f):
    """Real blueprints. The game also leaves empty entries behind, which are skipped."""
    return [x for x in f["items"] if x["sbp"]]


def i32(v):
    return struct.pack("<i", v)


def text(s):
    if not s:
        return i32(0)
    if s.isascii():
        return i32(len(s) + 1) + s.encode("ascii") + b"\0"
    raw = s.encode("utf-16-le")
    return i32(-(len(raw) // 2 + 1)) + raw + b"\0\0"


def safe_name(name, fallback):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".") or fallback
    return "_" + s if re.fullmatch(r"(?i)CON|PRN|AUX|NUL|COM\d|LPT\d", s) else s


def files(bp):
    """[(file name, bytes)] for one blueprint: the .sbp and the .sbpcfg that goes with it."""
    stem = safe_name(bp["name"], "blueprint")
    # Version 3 is the newest .sbpcfg layout that holds no player account details.
    cfg = i32(3) + text(bp["desc"]) + i32(bp["icon"]) + bp["colour"] + text(bp["lib_path"]) + text(bp["lib_name"])
    return [(stem + ".sbp", bp["sbp"]), (stem + ".sbpcfg", cfg)]


def find_blueprints(root):
    """(blueprints sorted by world and name, problem text) from an export folder."""
    found, problem = [], ""
    for data in Path(root).rglob("Data"):
        if not (data.is_file() and "reconstructed" in data.parts):
            continue
        b = data.read_bytes()
        if b[:4] != b"GVAS" or b"mBlueprints\0" not in b:
            continue
        try:
            found += live(read_file(b))
        except (ValueError, struct.error, UnicodeError) as e:
            problem = str(e)
    found.sort(key=lambda x: (x["world"].lower(), x["name"].lower()))
    return found, problem
