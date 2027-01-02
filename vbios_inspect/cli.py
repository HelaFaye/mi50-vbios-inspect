"""Command line: parse, list or compare ROMs, open the terminal or Qt UI, or verify roms/ against its manifest."""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any

from vbios_inspect.integrations import discover_tools, run_tool
from vbios_inspect.inventory import compare, describe, load_inventory
from vbios_inspect.manifest import verify

__all__ = ["describe", "main"]

# Most important first: an 80-column serial console cuts off the right side.
LIST_COLUMNS = (
    ("file", "File"),
    ("part_number", "Part number"),
    ("ref_resizable_bar", "ReBAR (ref)"),
    ("ref_bar0", "BAR0 (ref)"),
    ("max_pcie_gen", "PCIe"),
    ("power_ac_w", "AC W"),
    ("efi", "EFI"),
    ("status", "Status"),
    ("card", "Card"),
)


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def record_status(record: dict[str, Any]) -> str:
    if not record["present"]:
        return "missing"
    if record["sha256_matches"] is False:
        return "SHA-256 MISMATCH"
    if record["same_as"]:
        return f"same as {record['same_as']}"
    return "ok"


def list_rows(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows = []
    for r in records:
        s = r["summary"] or {}
        row = {
            "file": r["file"],
            "part_number": s.get("part_number") or r["manifest_part_number"],
            "card": r["card"],
            "max_pcie_gen": s.get("max_pcie_gen"),
            "power_ac_w": s.get("power_ac_w"),
            "efi": s.get("efi"),
            "ref_resizable_bar": r["ref_resizable_bar"],
            "ref_bar0": r["ref_bar0"],
            "status": record_status(r),
        }
        rows.append({k: _cell(v) for k, v in row.items()})
    return rows


def format_table(rows: list[dict[str, str]]) -> str:
    widths = {k: max([len(title)] + [len(r[k]) for r in rows]) for k, title in LIST_COLUMNS}
    lines = ["  ".join(title.ljust(widths[k]) for k, title in LIST_COLUMNS).rstrip()]
    lines.append("  ".join("-" * widths[k] for k, _ in LIST_COLUMNS))
    for r in rows:
        lines.append("  ".join(r[k].ljust(widths[k]) for k, _ in LIST_COLUMNS).rstrip())
    return "\n".join(lines)


def format_compare(result: dict[str, Any]) -> str:
    a, b = result["a"], result["b"]
    lines = [f"A: {a['part_number']} {a['version']} ({a['sha256'][:12]})",
             f"B: {b['part_number']} {b['version']} ({b['sha256'][:12]})"]
    if result["identical"]:
        lines.append("Identical files.")
        return "\n".join(lines)
    for title, key in (("Identity", "identity_differences"), ("PowerPlay", "powerplay_differences"),
                       ("Firmware info", "firmware_info_differences"),
                       ("Data tables (revision)", "data_table_differences"),
                       ("PSP directory entries", "psp_entry_differences")):
        diffs = result[key]
        lines.append(f"{title}: {'no differences' if not diffs else f'{len(diffs)} field(s) differ'}")
        for d in diffs:
            lines.append(f"  {d['field']}: {json.dumps(d['a'])} -> {json.dumps(d['b'])}")
    pp = result["powerplay_bytes"]
    if pp:
        lines.append(f"PowerPlay table bytes: {pp['differing_bytes']} differ "
                     f"(sizes {pp['size_a']} / {pp['size_b']})")
    img = result["image_bytes"]
    lines.append(f"Image bytes: lengths {img['length_a']} / {img['length_b']}, "
                 f"{img['differing_bytes_in_common_length']} differ in the common length")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vbios_inspect", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    parse_cmd = commands.add_parser("parse", help="print the structure and PowerPlay limits of one ROM file as JSON")
    parse_cmd.add_argument("rom", type=Path)
    list_cmd = commands.add_parser("list", help="one line per manifest ROM: identity, limits and the reference answers")
    list_cmd.add_argument("roms_dir", type=Path, nargs="?", default=Path("roms"))
    list_cmd.add_argument("--json", action="store_true", help="print the full records as JSON")
    compare_cmd = commands.add_parser("compare", help="show how two ROM files differ")
    compare_cmd.add_argument("rom_a", type=Path)
    compare_cmd.add_argument("rom_b", type=Path)
    compare_cmd.add_argument("--json", action="store_true", help="print the comparison as JSON")
    tui_cmd = commands.add_parser("tui", help="browse and compare the manifest ROMs in an ncurses terminal")
    tui_cmd.add_argument("roms_dir", type=Path, nargs="?", default=Path("roms"))
    tui_cmd.add_argument("--dump", action="store_true", help="print the list screen as text instead of opening the UI")
    gui_cmd = commands.add_parser("gui", help="browse and compare ROMs in the optional PySide6 desktop UI")
    gui_cmd.add_argument("roms_dir", type=Path, nargs="?", default=Path("roms"))
    tools_cmd = commands.add_parser("tools", help="report availability of optional ROM inspection tools")
    external_cmd = commands.add_parser("external", help="run a read-only external analyzer against one ROM")
    external_cmd.add_argument("tool", choices=("upp", "atomdis"))
    external_cmd.add_argument("rom", type=Path)
    external_cmd.add_argument("--timeout", type=int, default=30, help="maximum seconds per tool operation")
    verify_cmd = commands.add_parser("verify", help="check every ROM in a directory against its manifest.json")
    verify_cmd.add_argument("roms_dir", type=Path, nargs="?", default=Path("roms"))
    verify_cmd.add_argument("--allow-missing", action="store_true",
                            help="check manifest entries whose ROM file is absent (public checkout) by metadata only")
    args = parser.parse_args(argv)

    if args.command == "parse":
        print(json.dumps(describe(args.rom.read_bytes()), indent=2))
        return 0
    if args.command == "list":
        records = load_inventory(args.roms_dir)
        if args.json:
            print(json.dumps(records, indent=2))
        else:
            print(format_table(list_rows(records)))
            print("ReBAR and BAR0 are the reference table's answers, not read from the files.")
        return 0
    if args.command == "compare":
        result = compare(args.rom_a.read_bytes(), args.rom_b.read_bytes())
        print(json.dumps(result, indent=2) if args.json else format_compare(result))
        return 0
    if args.command == "tui":
        from vbios_inspect import tui  # imports curses only when the UI opens
        if args.dump:
            print(tui.dump(args.roms_dir))
            return 0
        return tui.run(args.roms_dir)
    if args.command == "tools":
        for tool in discover_tools():
            state = "available" if tool.available else "not installed"
            version = f" ({tool.version})" if tool.version else ""
            print(f"{tool.label}: {state}{version} — {tool.note}")
        return 0
    if args.command == "external":
        result = run_tool(args.tool, args.rom, timeout=args.timeout)
        if result.output:
            print(result.output)
        if result.error:
            print(f"ERROR: {result.error}", file=sys.stderr)
        return 0 if result.success else 1
    if args.command == "gui":
        try:
            gui = importlib.import_module("vbios_inspect.gui")  # PySide6 is optional; only this command needs it
        except ImportError as exc:
            print(f"The Qt UI needs PySide6 ({exc}). Install it with: python -m pip install -r requirements-gui.txt",
                  file=sys.stderr)
            return 2
        return gui.run(args.roms_dir)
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
