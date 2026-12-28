"""Command line: parse a ROM, or verify roms/ against its manifest."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vbios_inspect.manifest import load_reference, verify
from vbios_inspect.parse import parse_rom
from vbios_inspect.powerplay import compare_with_reference, parse_powerplay


def describe(rom: bytes) -> dict:
    info = parse_rom(rom)
    info["powerplay"] = parse_powerplay(rom)
    known = load_reference().get(info["part_number"] or "")
    info["reference_comparison"] = compare_with_reference(info["powerplay"], known)
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vbios_inspect", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    parse_cmd = commands.add_parser("parse", help="print the structure and PowerPlay limits of one ROM file as JSON")
    parse_cmd.add_argument("rom", type=Path)
    verify_cmd = commands.add_parser("verify", help="check every ROM in a directory against its manifest.json")
    verify_cmd.add_argument("roms_dir", type=Path, nargs="?", default=Path("roms"))
    verify_cmd.add_argument("--allow-missing", action="store_true",
                            help="check manifest entries whose ROM file is absent (public checkout) by metadata only")
    args = parser.parse_args(argv)

    if args.command == "parse":
        print(json.dumps(describe(args.rom.read_bytes()), indent=2))
        return 0
    errors = verify(args.roms_dir, allow_missing=args.allow_missing)
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        return 1
    entries = json.loads((args.roms_dir / "manifest.json").read_text(encoding="utf-8"))["roms"]
    present = sum(1 for e in entries if (args.roms_dir / e["file"]).is_file())
    print(f"OK: {len(entries)} manifest entr{'y' if len(entries) == 1 else 'ies'}; "
          f"{present} ROM file(s) present and matching, {len(entries) - present} checked by metadata only")
    return 0
