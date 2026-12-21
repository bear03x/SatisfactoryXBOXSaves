"""Satisfactory blueprints: the Xbox cloud file, .sbp and .sbpcfg. No network access in here.

Copyright (C) 2026 bear03x. GNU GPL v3; see LICENSE.

The console keeps every blueprint in one Unreal save (GVAS) holding an array, mBlueprints.
Each entry has a SessionName (the world it belongs to), a record (name, description, icon,
colour...) and Data, which is a complete .sbp file. Everything that isn't being changed is
copied through byte for byte.
"""
import re
import struct
import zlib
from pathlib import Path

CHUNK = b"\xc1\x83\x2a\x9e"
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


def find(f, world, name):
    return next((x for x in live(f) if x["world"] == world and x["name"] == name), None)


def i32(v):
    return struct.pack("<i", v)


def text(s):
    if not s:
        return i32(0)
    if s.isascii():
        return i32(len(s) + 1) + s.encode("ascii") + b"\0"
    raw = s.encode("utf-16-le")
    return i32(-(len(raw) // 2 + 1)) + raw + b"\0\0"


def prop(name, kind, value, flags=0):
    parts = kind.split("|")
    out = text(name)
    for i, k in enumerate(parts):
        out += text(k) + i32(1 if i < len(parts) - 1 else 0)
    return out + i32(len(value)) + bytes([flags]) + value


END = text("None")


def entry(world, bp):
    keep = dict.fromkeys(KEEP, bytes(4))
    keep.update(bp.get("keep") or {})
    library = prop("PackageName", "NameProperty", text(bp["lib_path"])) + \
        prop("AssetName", "NameProperty", text(bp["lib_name"])) + END
    icon = prop("IconLibrary", "StructProperty|TopLevelAssetPath|/Script/CoreUObject", library) + \
        prop("IconID", "IntProperty", i32(bp["icon"])) + END
    record = b"".join([
        prop("BlueprintName", "StrProperty", text(bp["name"])),
        prop("BlueprintDescription", "StrProperty", text(bp["desc"])),
        prop("IconID", "StructProperty|PersistentGlobalIconId|/Script/FactoryGame", icon),
        prop("Color", "StructProperty|LinearColor|/Script/CoreUObject", bp["colour"], 8),
        prop("Category", "ObjectProperty", keep["Category"]),
        prop("SubCategory", "ObjectProperty", keep["SubCategory"]),
        prop("Priority", "IntProperty", keep["Priority"]),
        prop("lastEditedBy", "StructProperty|PlayerInfoHandle|/Script/FactoryGame", bytes([2, 0, 0, 0, 0]), 8),
        prop("FilteredBlueprintName", "StrProperty", text(bp["name"])), END])
    return prop("SessionName", "StrProperty", text(world)) + \
        prop("record", "StructProperty|BlueprintRecord|/Script/FactoryGame", record) + \
        prop("Data", "ArrayProperty|ByteProperty", i32(len(bp["sbp"])) + bp["sbp"]) + END


def add(f, world, bp):
    """New file bytes with the blueprint added, or replacing the one of the same name in that world."""
    d, tag, old = f["bytes"], f["tag"], find(f, world, bp["name"])
    if old:
        bp = dict(bp, keep=old["keep"])  # stay in the same place in the build menu
        cut, resume, count = old["start"], old["end"], f["total"]
    else:
        cut = resume = tag["val"] + tag["size"]
        count = f["total"] + 1
    new = entry(world, bp)
    out = d[:tag["size_at"]] + i32(tag["size"] + len(new) - (resume - cut)) + d[tag["size_at"] + 4:tag["val"]] + \
        i32(count) + d[tag["val"] + 4:cut] + new + d[resume:]
    if not find(read_file(out), world, bp["name"]):
        raise ValueError("The self-check failed, so nothing was changed.")
    return out


# ---------- compressed building data, shared by .sbp and .sav ----------

def check_chunks(b, start, what):
    """Unpack every compressed block, so a damaged file is refused before it reaches the cloud."""
    at = b.find(CHUNK, start)
    if at < 0:
        raise ValueError("No game data was found in the %s file." % what)
    damaged = "The %s file is damaged." % what
    while at < len(b):
        if at + 49 > len(b) or b[at:at + 4] != CHUNK:
            raise ValueError(damaged)
        h = 17 if b[at + 4] == 0x22 else 16
        packed, plain = struct.unpack_from("<qq", b, at + h)
        body = at + h + 32
        if packed < 7 or body + packed > len(b):
            raise ValueError("The %s file is cut short." % what)
        try:
            size = len(zlib.decompress(b[body:body + packed]))
        except zlib.error:
            raise ValueError(damaged) from None
        if size != plain:
            raise ValueError(damaged)
        at = body + packed


# ---------- .sbp and .sbpcfg ----------

def read_sbp(b):
    if len(b) < 80:
        raise ValueError("This .sbp file is too small to be a blueprint.")
    r = Reader(b)
    header, save, _build = r.i32(), r.i32(), r.i32()
    if not (1 <= header <= 20 and 20 <= save <= 500):
        raise ValueError("This does not look like a Satisfactory .sbp file.")
    dim = (r.i32(), r.i32(), r.i32())
    for kind in ("item", "recipe"):
        n = r.i32()
        if not 0 <= n <= 2000:
            raise ValueError("Bad %s list in the .sbp file." % kind)
        for _ in range(n):
            r.text(), r.text()
            if kind == "item":
                r.i32()
    check_chunks(b, r.o, ".sbp")
    return dim


def read_cfg(b):
    r = Reader(b)
    version = r.i32()
    if not 0 <= version <= 50:
        raise ValueError("This does not look like a .sbpcfg file.")
    cfg = {"desc": r.text(), "icon": r.i32(), "colour": bytes(b[r.o:r.o + 16]),
           "lib_path": ICON_PATH, "lib_name": ICON_NAME}
    if len(cfg["colour"]) != 16:
        raise ValueError("The .sbpcfg file is cut short.")
    r.o += 16
    if version >= 3:
        path, name = r.text(), r.text()
        if path and name:
            cfg["lib_path"], cfg["lib_name"] = path, name
    return cfg


def load_sbp(path):
    """A .sbp file, plus the .sbpcfg beside it if there is one, ready for add()."""
    path = Path(path)
    b = path.read_bytes()
    bp = {"desc": "", "icon": DEFAULT_ICON, "colour": DEFAULT_COLOUR, "lib_path": ICON_PATH, "lib_name": ICON_NAME}
    dim, cfg = read_sbp(b), path.with_suffix(".sbpcfg")
    has_cfg = cfg.is_file()
    if has_cfg:
        bp.update(read_cfg(cfg.read_bytes()))
    bp.update(name=path.stem, sbp=b, dim=dim, has_cfg=has_cfg)
    return bp


def safe_name(name, fallback):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".") or fallback
    return "_" + s if re.fullmatch(r"(?i)CON|PRN|AUX|NUL|COM\d|LPT\d", s) else s


def export(bp, folder):
    base = stem = safe_name(bp["name"], "blueprint")
    n = 2
    while (Path(folder) / (stem + ".sbp")).exists():
        stem, n = "%s (%d)" % (base, n), n + 1
    target = Path(folder) / (stem + ".sbp")
    target.write_bytes(bp["sbp"])
    # Version 3 is the newest layout that holds no player account details. Newer games still read it.
    target.with_name(stem + ".sbpcfg").write_bytes(
        i32(3) + text(bp["desc"]) + i32(bp["icon"]) + bp["colour"] + text(bp["lib_path"]) + text(bp["lib_name"]))
    return target
