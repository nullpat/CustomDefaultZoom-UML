#!/usr/bin/env python3
"""Turn a plugin's forms into ST_SyncMapping DataTable rows.

The Unblivion Mod Loader resolves a mod's Unreal asset from `(OriginPlugin, LocalFormID)`.
Writing that table by hand means copying a FormID out of xEdit for every record, which is
where most of the mistakes come from. This reads the plugin instead and emits a CSV that
Unreal's DataTable importer accepts directly.

What it emits, per row:
  OriginPlugin  the file that OWNS the record, taken from the FormID's master index. For a
                record the plugin introduces that is the plugin itself; for an override it is
                the master being overridden, which is what the loader keys on.
  LocalFormID   the low 24 bits, 1..16777215. The load-order prefix is deliberately dropped:
                it changes whenever the player reorders plugins, so it can never be shipped.
  AssetPath     proposed from --asset-root when given, otherwise left blank for the author.
                A blank path is valid CSV and an obvious to-do in the imported table.

By default only records the plugin introduces are emitted, because those are the ones that
need a new Unreal asset. --include-overrides adds records it changes but does not own.

Author-side only: this reads the plugin and writes a CSV. It never touches the game.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tes4_plugin import Plugin, base_fields  # noqa: E402

# Base records a mod normally pairs with an Unreal asset. Reference records (REFR/ACHR/ACRE)
# are deliberately absent: the loader maps base forms, and the game spawns references from
# their base form's Blueprint.
DEFAULT_TYPES = (
    "ARMO", "CLOT", "WEAP", "AMMO", "MISC", "BOOK", "INGR", "ALCH", "APPA",
    "SGST", "SLGM", "KEYM", "LIGH", "STAT", "CONT", "FURN", "DOOR", "FLOR",
    "ACTI", "TREE", "NPC_", "CREA",
)

MAX_LOCAL_FORM_ID = 0xFFFFFF


def collect(plugin: Plugin, types, include_overrides: bool):
    own_index = len(plugin.masters)
    rows, skipped = [], []
    for rec in plugin.records(want=types):
        local = rec.form_id & 0xFFFFFF
        introduced = (rec.form_id >> 24) == own_index
        if not introduced and not include_overrides:
            continue
        if not 1 <= local <= MAX_LOCAL_FORM_ID:
            # 0 is the null form; the engine reserves everything below 0x800 in the first slot.
            skipped.append((rec.type, "%08X" % rec.form_id, "local FormID out of range"))
            continue
        fields = base_fields(rec)
        rows.append({
            "type": rec.type,
            "edid": fields.get("edid", ""),
            "full": fields.get("full", ""),
            "model": fields.get("modl", ""),
            "origin_plugin": plugin.owner_file(rec.form_id),
            "local_form_id": local,
            "introduced": introduced,
        })
    return rows, skipped


def normalize_asset_root(root: str) -> str:
    """Recover a `/Game/...` root that a POSIX-emulating shell rewrote into a Windows path.

    Git Bash and MSYS expand a lone `/Game/Mods/X` argument to `C:/Program Files/Git/Game/Mods/X`
    before Python ever sees it. Authors hit this constantly on Windows, and the only symptom is a
    whole table of unusable AssetPath values, so repair it here rather than emit the damage.
    """
    if not root or root.startswith("/Game"):
        return root
    marker = root.replace("\\", "/").find("/Game/")
    return root.replace("\\", "/")[marker:] if marker > 0 else root


def row_name(row, used):
    stem = row["edid"] or f"{row['type']}_{row['local_form_id']:06X}"
    name, n = stem, 2
    while name in used:  # EditorIDs are unique in practice; a duplicate must not silently drop a row.
        name, n = f"{stem}_{n}", n + 1
    used.add(name)
    return name


def read_existing(path: Path):
    """Existing AssetPath values keyed by (OriginPlugin lower, LocalFormID), so a re-run keeps work."""
    kept = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for record in csv.DictReader(handle):
            try:
                key = (record["OriginPlugin"].strip().lower(), int(record["LocalFormID"]))
            except (KeyError, ValueError):
                continue
            if record.get("AssetPath", "").strip():
                kept[key] = record["AssetPath"].strip()
    return kept


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plugin", type=Path, help="the .esp/.esm to read")
    ap.add_argument("--out", type=Path, required=True, help="CSV to write, for Unreal's DataTable import")
    ap.add_argument("--asset-root", default="",
                    help="propose AssetPath as <root>/<EditorID>.<EditorID>, e.g. /Game/Mods/MyMod/Forms")
    ap.add_argument("--types", default=",".join(DEFAULT_TYPES),
                    help="comma-separated record types, or 'all'")
    ap.add_argument("--include-overrides", action="store_true",
                    help="also emit records the plugin changes but does not own")
    ap.add_argument("--origin-plugin", default="",
                    help="force OriginPlugin instead of deriving it from each FormID's master index")
    ap.add_argument("--fill-from", type=Path,
                    help="a previous CSV; AssetPath values already filled in are carried over")
    ap.add_argument("--json", type=Path, help="also write the decoded rows as JSON")
    args = ap.parse_args(argv)

    args.asset_root = normalize_asset_root(args.asset_root)
    plugin = Plugin.open(args.plugin)
    types = None if args.types.strip().lower() == "all" else tuple(
        t.strip() for t in args.types.split(",") if t.strip())
    rows, skipped = collect(plugin, types, args.include_overrides)
    if not rows:
        print("No matching forms. Check --types, or pass --include-overrides for an override-only plugin.",
              file=sys.stderr)

    kept = read_existing(args.fill_from) if args.fill_from and args.fill_from.exists() else {}
    used, out_rows, carried = set(), [], 0
    for row in sorted(rows, key=lambda r: (r["type"], r["local_form_id"])):
        if args.origin_plugin:
            row["origin_plugin"] = args.origin_plugin
        key = (row["origin_plugin"].lower(), row["local_form_id"])
        asset = kept.get(key, "")
        if asset:
            carried += 1
        elif args.asset_root and row["edid"]:
            asset = f"{args.asset_root.rstrip('/')}/{row['edid']}.{row['edid']}"
        row["name"] = row_name(row, used)
        row["asset_path"] = asset
        out_rows.append(row)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Unreal's importer ignores the first header cell and uses column one as the row name.
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Name", "OriginPlugin", "LocalFormID", "AssetPath"])
        for row in out_rows:
            writer.writerow([row["name"], row["origin_plugin"], row["local_form_id"], row["asset_path"]])

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out_rows, indent=2), encoding="utf-8")

    by_type = {}
    for row in out_rows:
        by_type[row["type"]] = by_type.get(row["type"], 0) + 1
    blank = sum(1 for row in out_rows if not row["asset_path"])
    print(f"{args.plugin.name}: masters={len(plugin.masters)} "
          f"({', '.join(plugin.masters) if plugin.masters else 'none'})")
    print(f"{len(out_rows)} rows -> {args.out}")
    for kind in sorted(by_type):
        print(f"  {kind} {by_type[kind]}")
    if carried:
        print(f"  {carried} AssetPath values carried over from {args.fill_from}")
    if blank:
        print(f"  {blank} rows still need an AssetPath before the table is useful")
    for kind, fid, why in skipped:
        print(f"  skipped {kind} {fid}: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
