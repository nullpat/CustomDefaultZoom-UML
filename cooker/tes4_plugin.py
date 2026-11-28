"""Read-only reader for Oblivion (TES4) plugins: records, groups, subrecords and FormID resolution.

Format facts used here (Oblivion Remastered ships the same TES4 layout as Oblivion):
- Record header, 20 bytes: type, data size, flags, FormID, version-control info.
- Group header, 20 bytes: "GRUP", total size including the header, label, group type, stamp.
  Group types: 0 top (label = record type), 1 world children (label = WRLD), 2/3 interior
  block/sub-block, 4/5 exterior block/sub-block, 6 cell children (label = CELL),
  7 topic children, 8/9/10 cell persistent/temporary/visible-distant children.
- Record flag 0x00040000 marks a zlib body prefixed by its uint32 decompressed size.
- Subrecord header, 6 bytes: type, uint16 size; an `XXXX` subrecord carries the uint32 size of the next one.
- A FormID's top byte indexes the plugin's master list; a value equal to the master count is the plugin itself.

Resolved ("global") FormIDs use a caller-supplied load order: (index of the owning file) << 24 | low 24 bits.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

COMPRESSED = 0x00040000
DELETED = 0x00000020
PERSISTENT = 0x00000400
INITIALLY_DISABLED = 0x00000800
REFERENCE_TYPES = ("REFR", "ACHR", "ACRE")

WORLD_CHILDREN, CELL_CHILDREN = 1, 6
CELL_CHILD_GROUPS = (6, 8, 9, 10)


def subrecords(data: bytes):
    """Yield (type, payload) for a record body."""
    i, big = 0, None
    n = len(data)
    while i + 6 <= n:
        tag = data[i:i + 4].decode("latin-1")
        size = struct.unpack_from("<H", data, i + 4)[0]
        i += 6
        if tag == "XXXX":
            big = struct.unpack_from("<I", data, i)[0]
            i += size
            continue
        if big is not None:
            size, big = big, None
        yield tag, data[i:i + size]
        i += size


def zstring(payload: bytes) -> str:
    return payload.split(b"\0", 1)[0].decode("latin-1")


@dataclass
class Record:
    type: str
    form_id: int
    flags: int
    body: bytes
    groups: tuple  # ((label as uint32, group type), ...) outermost first

    def subrecords(self):
        return subrecords(self.body)


@dataclass
class Plugin:
    path: Path
    masters: list = field(default_factory=list)
    version: float = 0.0
    record_count: int = 0

    @classmethod
    def open(cls, path: Path) -> "Plugin":
        p = cls(Path(path))
        data = p.path.read_bytes()[:1 << 20]
        if data[:4] != b"TES4":
            raise ValueError(f"{path}: not a TES4 plugin")
        size = struct.unpack_from("<I", data, 4)[0]
        for tag, payload in subrecords(data[20:20 + size]):
            if tag == "HEDR" and len(payload) >= 8:
                p.version, p.record_count = struct.unpack_from("<fi", payload)
            elif tag == "MAST":
                p.masters.append(zstring(payload))
        return p

    def records(self, want=None, skip_bodies_of=()):
        """Yield Records in file order. `want` limits yielded types (None = all); records whose type is in
        `skip_bodies_of` are yielded with an empty body (cheap header-only pass)."""
        buf = self.path.read_bytes()
        end = len(buf)
        stack = []  # [end offset, label uint32, group type]
        i = 0
        while i < end:
            while stack and i >= stack[-1][0]:
                stack.pop()
            if buf[i:i + 4] == b"GRUP":
                size, label, gtype = struct.unpack_from("<IIi", buf, i + 4)
                stack.append((i + size, label, gtype))
                i += 20
                continue
            rtype = buf[i:i + 4].decode("latin-1")
            size, flags, fid = struct.unpack_from("<III", buf, i + 4)
            start = i + 20
            i = start + size
            if rtype == "TES4" or (want is not None and rtype not in want):
                continue
            if rtype in skip_bodies_of:
                body = b""
            else:
                body = buf[start:start + size]
                if flags & COMPRESSED:
                    body = zlib.decompress(body[4:])
            yield Record(rtype, fid, flags, body, tuple((g[1], g[2]) for g in stack))

    def count_records_and_groups(self) -> tuple[int, int]:
        """(records, groups) as the file physically contains them, TES4 excluded.

        HEDR's record count must equal records + groups (measured on every retail plugin; see
        docs/research/tes-author-ops.md). This recounts from the bytes rather than trusting the header, so a
        writer that miscounts is caught by a reader that never saw the writer's arithmetic.
        """
        buf = self.path.read_bytes()
        end = len(buf)
        records = groups = 0
        i = 0
        while i < end:
            if buf[i:i + 4] == b"GRUP":
                groups += 1
                i += 20
                continue
            rtype = buf[i:i + 4].decode("latin-1")
            size = struct.unpack_from("<I", buf, i + 4)[0]
            i += 20 + size
            if rtype != "TES4":
                records += 1
        return records, groups

    def cell_children_groups(self) -> list:
        """Every cell-children (type 6) group in file order, with what physically precedes it.

        A plugin that touches a cell's references carries that CELL as an override record in front of its
        children group. Measured 2026-09-19 over the whole retail Data folder: 41,446 of 41,446 cell-children
        groups are immediately preceded by the CELL record whose FormID labels them -- interior (3,818),
        exterior (37,478) and worldspace-persistent (150) alike, with zero exceptions, and the same holds for
        the two community plugins proven in game (`Eli_WatersideHouse.esp` 6/6, `UnbTestRoom.esp` 1/1). See
        docs/research/tes-author-ops.md, "A touched cell always carries its CELL record".

        Each row is {label, labelHex, precededBy, ok}: `precededBy` names the entry physically before the group
        inside the same parent ("CELL 0002C171", "GRUP 3", "record REFR", or None when the group opens its
        parent), and `ok` is True only when that entry is this group's own CELL record.
        """
        buf = self.path.read_bytes()
        end = len(buf)
        rows = []
        # One frame per open group, innermost last; `last` is the previous sibling inside that frame.
        levels = [{"end": end, "last": None}]
        i = 0
        while i < end:
            while len(levels) > 1 and i >= levels[-1]["end"]:
                levels.pop()
            parent = levels[-1]
            if buf[i:i + 4] == b"GRUP":
                size, label, gtype = struct.unpack_from("<IIi", buf, i + 4)
                if gtype == CELL_CHILDREN:
                    before = parent["last"]
                    rows.append({
                        "label": label, "labelHex": "%08X" % label,
                        "precededBy": None if before is None else (
                            "%s %08X" % (before[0], before[1]) if before[0] != "GRUP" else "GRUP %d" % before[1]),
                        "ok": before is not None and before[0] == "CELL" and before[1] == label,
                    })
                parent["last"] = ("GRUP", gtype)
                levels.append({"end": i + size, "last": None})
                i += 20
                continue
            rtype = buf[i:i + 4].decode("latin-1")
            size, _flags, fid = struct.unpack_from("<III", buf, i + 4)
            parent["last"] = (rtype, fid)
            i += 20 + size
        return rows

    def owner_file(self, local_id: int) -> str:
        m = local_id >> 24
        return self.masters[m] if m < len(self.masters) else self.path.name

    def resolve(self, local_id: int, load_index: dict) -> int | None:
        """Global FormID under `load_index` (file name lower -> index), or None when the owner is not loaded.
        FormIDs below 0x800 are engine-reserved and keep their value."""
        if local_id == 0:
            return 0
        if (local_id & 0xFFFFFF) < 0x800 and local_id >> 24 == 0:
            return local_id
        idx = load_index.get(self.owner_file(local_id).lower())
        return None if idx is None else (idx << 24) | (local_id & 0xFFFFFF)


def read_load_order(path: Path) -> list[str]:
    """Plugin names from a load-order text file (one per line, '#' comments)."""
    names = []
    for line in path.read_text(encoding="latin-1").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def guid_hex(payload: bytes) -> str:
    """16-byte Unreal FGuid payload (A, B, C, D as little-endian uint32) as 32 hex digits, A first."""
    a, b, c, d = struct.unpack("<IIII", payload)
    return f"{a:08X}{b:08X}{c:08X}{d:08X}"


def reference_fields(rec: Record) -> dict:
    """Decoded REFR/ACHR/ACRE subrecords used for placement and pairing."""
    out = {}
    for tag, d in rec.subrecords():
        if tag == "NAME" and len(d) == 4:
            out["base"] = struct.unpack("<I", d)[0]
        elif tag == "DATA" and len(d) == 24:
            out["pos"] = struct.unpack("<3f", d[:12])
            out["rot"] = struct.unpack("<3f", d[12:])
        elif tag == "XSCL" and len(d) == 4:
            out["scale"] = struct.unpack("<f", d)[0]
        elif tag == "XAAG" and len(d) == 16:
            out["xaag"] = guid_hex(d)
        elif tag == "XACN":
            out["xacn"] = zstring(d)
        elif tag == "XESP" and len(d) == 8:
            out["xesp"] = struct.unpack("<II", d)
        elif tag == "XTEL" and len(d) >= 4:
            out["xtel"] = struct.unpack_from("<I", d)[0]
            if len(d) >= 28:
                out["xtel_pos"] = struct.unpack_from("<3f", d, 4)
                out["xtel_rot"] = struct.unpack_from("<3f", d, 16)
        elif tag == "EDID":
            out["edid"] = zstring(d)
        elif tag == "XOWN" and len(d) == 4:
            out["xown"] = struct.unpack("<I", d)[0]
        elif tag == "XLOC" and len(d) >= 8:
            out["xloc_key"] = struct.unpack_from("<I", d, 4)[0]
    return out


def base_fields(rec: Record) -> dict:
    out = {}
    for tag, d in rec.subrecords():
        if tag == "EDID":
            out["edid"] = zstring(d)
        elif tag == "FULL":
            out["full"] = zstring(d)
        elif tag == "MODL":
            out["modl"] = zstring(d)
        elif tag == "ICON":
            out["icon"] = zstring(d)
        elif tag == "SCRI" and len(d) == 4:
            out["script"] = struct.unpack("<I", d)[0]
    return out


def cell_fields(rec: Record) -> dict:
    out = {}
    for tag, d in rec.subrecords():
        if tag == "EDID":
            out["edid"] = zstring(d)
        elif tag == "FULL":
            out["full"] = zstring(d)
        elif tag == "DATA" and len(d) >= 1:
            out["cell_flags"] = d[0]
        elif tag == "XCLC" and len(d) >= 8:
            out["grid"] = struct.unpack_from("<ii", d)
    return out


def enclosing(rec: Record, group_types) -> int | None:
    """Label (local FormID) of the innermost enclosing group of one of `group_types`."""
    for label, gtype in reversed(rec.groups):
        if gtype in group_types:
            return label
    return None
