#!/usr/bin/env python3
"""Check a built mod release folder before you hand it to anyone.

Every check here is offline and reads bytes only. Passing does NOT prove the game loads the mod;
it proves the mistakes that cost authors the most time are absent:

  * the trio is incomplete, or named so the game ignores it (no _P suffix, wrong folder);
  * the discovery pak is missing entirely -- the mod then loads but is never found;
  * the discovery pak mounts below the folder the loader scans, which makes it useless in a way
    nothing reports at runtime;
  * the container does not actually contain the packages the mod claims to ship;
  * SHA256SUMS.txt no longer matches the files beside it.

Usage:
    python verify_mod.py <release folder>            # the folder holding OblivionRemastered\\
    python verify_mod.py <release folder> --expect /Game/Mods/MyMod/DA_MyModModInfo
"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

# The loader scans these; a discovery pak mounted anywhere else is not enumerated by UE 5.3.
VALID_MOUNTS = (
    "../../../OblivionRemastered/Content/Mods/",
    "../../../OblivionRemastered/Content/Maps/VerticalSlice/",
)
MOUNT_PATTERN = re.compile(rb"\.\./\.\./\.\./[\x20-\x7e]{1,200}")


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, ok: bool | None, label: str, detail: str = "") -> None:
        self.rows.append(("PASS" if ok else ("WARN" if ok is None else "FAIL"), label, detail))

    @property
    def failed(self) -> int:
        return sum(1 for state, _, _ in self.rows if state == "FAIL")

    def print(self) -> None:
        width = max((len(label) for _, label, _ in self.rows), default=0)
        for state, label, detail in self.rows:
            print(f"  [{state}] {label.ljust(width)}  {detail}".rstrip())


def normalize_game_path(path: str) -> str:
    """Recover a `/Game/...` argument that a POSIX-emulating shell rewrote into a Windows path.

    Git Bash and MSYS expand a lone `/Game/Mods/X` argument to `C:/Program Files/Git/Game/Mods/X`
    before Python sees it, which would make every --expect check fail for a reason the author
    cannot see in what they typed.
    """
    if not path or path.startswith("/Game"):
        return path
    flat = path.replace("\\", "/")
    marker = flat.find("/Game/")
    return flat[marker:] if marker > 0 else path


def mounts_of(pak: Path) -> list[str]:
    """Mount-point strings stored in a classic pak's index."""
    data = pak.read_bytes()
    return [m.group().decode("ascii") for m in MOUNT_PATTERN.finditer(data)]


def check_trio(paks: Path, report: Report) -> list[str]:
    """Containers present in Paks/~mods, as stem names without the extension."""
    stems = sorted({p.stem for p in paks.glob("*_P.utoc")})
    if not stems:
        report.add(False, "IoStore container", f"no *_P.utoc in {paks}")
        return []
    for stem in stems:
        parts = [ext for ext in (".pak", ".ucas", ".utoc") if (paks / f"{stem}{ext}").exists()]
        report.add(len(parts) == 3, f"container {stem}", f"has {', '.join(parts)}")
    return stems


def check_discovery(paks: Path, expect: list[str], required: bool, report: Report) -> None:
    candidates = [p for p in sorted(paks.glob("*.pak")) if not (paks / f"{p.stem}.utoc").exists()]
    if not candidates:
        report.add(None if not required else False, "discovery pak",
                   "none found" if not required
                   else "none found. Without it the loader never sees this mod (Package-Discovery.ps1)")
        return
    for pak in candidates:
        found = mounts_of(pak)
        unique = sorted(set(found))
        if len(unique) != 1:
            report.add(False, f"discovery {pak.name}", f"expected one mount point, found {len(unique)}")
            continue
        mount = unique[0]
        report.add(mount in VALID_MOUNTS, f"discovery {pak.name}", f"mount {mount}")
        body = pak.read_bytes()
        for package in expect:
            leaf = package.rsplit("/", 1)[-1]
            hit = leaf.encode("ascii") in body
            report.add(hit, f"  header {leaf}", "present in discovery pak" if hit else "MISSING from discovery pak")


def check_container_contents(paks: Path, stems: list[str], expect: list[str], report: Report) -> None:
    if not expect:
        return
    # Package path strings live in the .ucas payload; the .utoc index is hashed and holds none of
    # them, so a utoc-only scan reports every package missing. Read whichever parts exist.
    blob = b"".join(
        (paks / f"{stem}{ext}").read_bytes()
        for stem in stems for ext in (".ucas", ".utoc", ".pak")
        if (paks / f"{stem}{ext}").exists()
    )
    for package in expect:
        relative = package[len("/Game/"):].encode("ascii")
        hit = relative in blob
        report.add(hit, f"  package {package}",
                   "listed in the container" if hit else "NOT in any container: cooked but not packed?")


def check_sums(root: Path, report: Report) -> None:
    sums = root / "SHA256SUMS.txt"
    if not sums.exists():
        report.add(None, "SHA256SUMS.txt", "absent (optional, but it is what a bug report can be matched against)")
        return
    bad = 0
    lines = [line for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()]
    for line in lines:
        digest, _, relative = line.partition("  ")
        target = root / relative
        if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != digest.strip().lower():
            bad += 1
    report.add(bad == 0, "SHA256SUMS.txt", f"{len(lines) - bad}/{len(lines)} files match")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("release", type=Path, help="the release folder that contains OblivionRemastered\\")
    ap.add_argument("--expect", action="append", default=[],
                    help="a /Game package the build must ship; repeatable")
    ap.add_argument("--no-discovery", action="store_true",
                    help="this build is the loader itself, not a mod: the hub is spawned by the "
                         "GameMode rather than discovered, so it needs no discovery pak")
    args = ap.parse_args(argv)
    args.expect = [normalize_game_path(p) for p in args.expect]

    root = args.release.resolve()
    paks = root / "OblivionRemastered" / "Content" / "Paks" / "~mods"
    report = Report()
    print(f"Checking {root}")
    if not paks.is_dir():
        report.add(False, "layout", f"expected {paks} -- players drop OblivionRemastered\\ on the game folder")
        report.print()
        return 1
    report.add(True, "layout", str(paks.relative_to(root)))

    stems = check_trio(paks, report)
    check_discovery(paks, args.expect, not args.no_discovery, report)
    check_container_contents(paks, stems, args.expect, report)

    data = root / "OblivionRemastered" / "Content" / "Dev" / "ObvData" / "Data"
    if data.is_dir():
        plugins = sorted(p.name for p in data.glob("*.es[pm]"))
        report.add(bool(plugins), "plugin", ", ".join(plugins) + " (players must enable it in Plugins.txt)")

    check_sums(root, report)
    report.print()
    print()
    if report.failed:
        print(f"{report.failed} check(s) failed.")
        return 1
    print("Offline checks pass. This does not prove the game loads the mod -- test it in game.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
