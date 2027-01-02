"""Shared model for every front-end (CLI, curses TUI, Qt GUI).

Read-only: it parses ROM files and the committed manifest, and never writes
to a ROM or a card. The Resizable BAR and BAR0 values it reports come from the
manifest and reference table (`ref_*` keys); a ROM file cannot show them.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vbios_inspect.atomtables import describe_atom
from vbios_inspect.manifest import load_reference
from vbios_inspect.parse import parse_rom
from vbios_inspect.powerplay import compare_with_reference, parse_powerplay

# Parsed PowerPlay fields that say where the table is, not what it holds.
PP_LOCATION_FIELDS = {"offset"}


def describe(rom: bytes) -> dict[str, Any]:
    """Structure, identity, PowerPlay limits and reference comparison of one ROM."""
    info = parse_rom(rom)
    info["powerplay"] = parse_powerplay(rom)
    known = load_reference().get(info["part_number"] or "")
    info["reference_comparison"] = compare_with_reference(info["powerplay"], known)
    info["atom"] = describe_atom(rom, [i["length_bytes"] for i in info["images"]])
    return info


def summary(info: dict[str, Any]) -> dict[str, Any]:
    """The few fields a list view shows, from a describe() result."""
    images = info.get("images") or []
    pcir = (images[0].get("pcir") or {}) if images else {}
    atom = info.get("atom_header") or {}
    pp = info.get("powerplay") or {}
    gfx = pp.get("gfxclk_levels_mhz") or []
    uclk = pp.get("uclk_levels_mhz") or []
    return {
        "part_number": info.get("part_number"),
        "version": info.get("version"),
        "sha256": info.get("sha256"),
        "pci_device": pcir.get("device"),
        "subsystem": f"{atom['subsystem_vendor']}:{atom['subsystem_id']}" if atom else None,
        "efi": info.get("has_efi_image"),
        "max_pcie_gen": pp.get("max_pcie_gen"),
        "power_ac_w": pp.get("socket_power_limit_ac0_w"),
        "top_gfx_mhz": max(gfx) if gfx else None,
        "top_uclk_mhz": max(uclk) if uclk else None,
        "checksums_ok": all(i.get("checksum_ok") for i in images) if images else None,
        "config_filename": ((info.get("atom") or {}).get("rom_header") or {}).get("config_filename"),
        "psp_directory": ((info.get("atom") or {}).get("signing_evidence") or {}).get("psp_directory"),
    }


def load_inventory(roms_dir: Path) -> list[dict[str, Any]]:
    """One record per manifest entry: provenance, reference answers, and the
    parsed summary when the ROM file is present. Identical files are grouped
    under `same_as` so a view can show distinct images once."""
    entries = json.loads((roms_dir / "manifest.json").read_text(encoding="utf-8"))["roms"]
    records: list[dict[str, Any]] = []
    first_by_sha: dict[str, str] = {}
    for entry in entries:
        path = roms_dir / entry["file"]
        record: dict[str, Any] = {
            "file": entry["file"],
            "path": str(path),
            "present": path.is_file(),
            "card": entry.get("card"),
            "source": entry.get("source", {}),
            "downloaded": entry.get("downloaded"),
            "ref_resizable_bar": entry.get("resizable_bar"),
            "ref_bar0": entry.get("bar0"),
            "manifest_part_number": entry.get("part_number"),
            "manifest_version": entry.get("version"),
            "manifest_sha256": entry.get("sha256"),
            "notes": entry.get("notes"),
            "summary": None,
            "sha256_matches": None,
            "same_as": None,
        }
        if record["present"]:
            info = describe(path.read_bytes())
            record["summary"] = summary(info)
            record["sha256_matches"] = info["sha256"] == entry.get("sha256")
        sha = entry.get("sha256")
        if sha in first_by_sha:
            record["same_as"] = first_by_sha[sha]
        elif sha:
            first_by_sha[sha] = entry["file"]
        records.append(record)
    return records


def compare(rom_a: bytes, rom_b: bytes) -> dict[str, Any]:
    """Field-by-field and byte-level differences between two ROM images."""
    a, b = describe(rom_a), describe(rom_b)
    sa, sb = summary(a), summary(b)
    identity = [
        {"field": k, "a": sa[k], "b": sb[k]}
        for k in sa if sa[k] != sb[k]
    ]
    ppa, ppb = a["powerplay"], b["powerplay"]
    pp_fields = [
        {"field": k, "a": ppa.get(k), "b": ppb.get(k)}
        for k in sorted(set(ppa) | set(ppb))
        if k not in PP_LOCATION_FIELDS and ppa.get(k) != ppb.get(k)
    ]
    pp_bytes = None
    if ppa.get("found") and ppb.get("found"):
        size = min(ppa["structure_size"], ppb["structure_size"])
        ta = rom_a[ppa["offset"]:ppa["offset"] + size]
        tb = rom_b[ppb["offset"]:ppb["offset"] + size]
        pp_bytes = {
            "size_a": ppa["structure_size"],
            "size_b": ppb["structure_size"],
            "differing_bytes": sum(x != y for x, y in zip(ta, tb)),
        }
    fwa, fwb = a["atom"]["firmware_info"], b["atom"]["firmware_info"]
    firmware = [
        {"field": k, "a": fwa.get(k), "b": fwb.get(k)}
        for k in sorted(set(fwa) | set(fwb)) if fwa.get(k) != fwb.get(k)
    ]
    ta = {t["name"]: t["revision"] for t in a["atom"]["data_tables"]["tables"]}
    tb = {t["name"]: t["revision"] for t in b["atom"]["data_tables"]["tables"]}
    data_tables = [
        {"field": name, "a": ta.get(name), "b": tb.get(name)}
        for name in sorted(set(ta) | set(tb)) if ta.get(name) != tb.get(name)
    ]
    psa = {e["type"]: e["size"] for e in a["atom"]["psp_directory"].get("entries", [])}
    psb = {e["type"]: e["size"] for e in b["atom"]["psp_directory"].get("entries", [])}
    psp = [
        {"field": f"type {t} size", "a": psa.get(t), "b": psb.get(t)}
        for t in sorted(set(psa) | set(psb)) if psa.get(t) != psb.get(t)
    ]
    image_len_a = sum(i["length_bytes"] for i in a["images"])
    image_len_b = sum(i["length_bytes"] for i in b["images"])
    common = min(image_len_a, image_len_b)
    return {
        "identical": rom_a == rom_b,
        "a": {"part_number": a["part_number"], "version": a["version"], "sha256": a["sha256"]},
        "b": {"part_number": b["part_number"], "version": b["version"], "sha256": b["sha256"]},
        "identity_differences": identity,
        "powerplay_differences": pp_fields,
        "powerplay_bytes": pp_bytes,
        "firmware_info_differences": firmware,
        "data_table_differences": data_tables,
        "psp_entry_differences": psp,
        "image_bytes": {
            "length_a": image_len_a,
            "length_b": image_len_b,
            "differing_bytes_in_common_length": sum(
                x != y for x, y in zip(rom_a[:common], rom_b[:common])),
        },
    }
