"""Check every ROM in roms/ against roms/manifest.json.

The manifest is the provenance record and the source of each ROM's known
answer. Verification fails when:

- a .rom file in roms/ has no manifest entry, or an entry names a missing file;
- the file's size or SHA-256 differs from the manifest (swapped or corrupted);
- the part number or version string parsed from the file differs from the
  manifest;
- an entry lacks a required provenance field, or a field has the wrong form;
- an entry's part number is in reference/known-vbios.json, but its version,
  Resizable BAR answer, BAR0 size or TechPowerUp ID contradicts that table.

Nothing is downloaded: verification reads only the checked-out files.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from vbios_inspect.parse import parse_rom

SCHEMA = "mi50-vbios-manifest-v1"
REQUIRED = {
    "file": str,
    "source": dict,
    "part_number": str,
    "version": str,
    "sha256": str,
    "size_bytes": int,
    "downloaded": str,
    "card": str,
    "resizable_bar": bool,
    "bar0": str,
}
SOURCE_REQUIRED = {"site": str, "id": str}
REFERENCE = Path(__file__).resolve().parents[1] / "reference/known-vbios.json"
SHA256_RE = re.compile(r"[0-9a-f]{64}")
FILE_RE = re.compile(r"[A-Za-z0-9._-]+\.rom")


def load(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ValueError(f"{path}: schema must be {SCHEMA!r}")
    if not isinstance(document.get("roms"), list):
        raise ValueError(f"{path}: 'roms' must be a list")
    return document


def check_fields(entry: dict[str, Any], where: str) -> list[str]:
    errors = []
    for key, kind in REQUIRED.items():
        if key not in entry:
            errors.append(f"{where}: missing {key}")
        elif not isinstance(entry[key], kind) or (kind is int and isinstance(entry[key], bool)):
            errors.append(f"{where}: {key} must be {kind.__name__}")
    source = entry.get("source")
    if isinstance(source, dict):
        for key, kind in SOURCE_REQUIRED.items():
            if not isinstance(source.get(key), kind) or not source.get(key):
                errors.append(f"{where}: source.{key} must be a non-empty {kind.__name__}")
    if isinstance(entry.get("file"), str) and not FILE_RE.fullmatch(entry["file"]):
        errors.append(f"{where}: file must be a plain .rom name inside roms/")
    if isinstance(entry.get("sha256"), str) and not SHA256_RE.fullmatch(entry["sha256"]):
        errors.append(f"{where}: sha256 must be 64 lowercase hex digits")
    if isinstance(entry.get("downloaded"), str):
        try:
            date.fromisoformat(entry["downloaded"])
        except ValueError:
            errors.append(f"{where}: downloaded must be an ISO date (YYYY-MM-DD)")
    return errors


def load_reference(path: Path = REFERENCE) -> dict[str, dict[str, Any]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    return {item["part_number"]: item for item in document["vbios"]}


def check_reference(entry: dict[str, Any], where: str, reference: dict[str, dict[str, Any]]) -> list[str]:
    known = reference.get(entry.get("part_number", ""))
    if not known:
        return []
    errors = []
    for key in ("version", "resizable_bar", "bar0"):
        if key in entry and entry[key] != known[key]:
            errors.append(f"{where}: {key} {entry[key]!r} contradicts reference {known[key]!r} for {known['part_number']}")
    source = entry.get("source") if isinstance(entry.get("source"), dict) else {}
    if "techpowerup" in str(source.get("site", "")).lower() and source.get("id") not in known["techpowerup_ids"]:
        errors.append(f"{where}: TechPowerUp id {source.get('id')!r} is not one listed for {known['part_number']} "
                      f"({', '.join(known['techpowerup_ids']) or 'none'})")
    return errors


def verify(roms_dir: Path, reference_path: Path = REFERENCE, allow_missing: bool = False) -> list[str]:
    """Return every problem found; an empty list means the ROM set is verified.

    allow_missing=True checks the manifest's own fields and reference answers
    without the ROM files, for a public checkout where the ROMs are kept
    local and git-ignored. Any ROM file that *is* present is still checked
    in full, and an unlisted ROM file is still an error.
    """
    try:
        reference = load_reference(reference_path)
    except (OSError, ValueError, KeyError) as exc:
        return [f"{reference_path}: {exc}"]
    manifest_path = roms_dir / "manifest.json"
    try:
        document = load(manifest_path)
    except (OSError, ValueError) as exc:
        return [str(exc)]
    errors: list[str] = []
    listed: dict[str, dict[str, Any]] = {}
    for index, entry in enumerate(document["roms"]):
        where = f"roms[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        errors.extend(check_fields(entry, where))
        errors.extend(check_reference(entry, where, reference))
        name = entry.get("file")
        if isinstance(name, str):
            if name in listed:
                errors.append(f"{where}: {name} is listed twice")
            listed[name] = entry

    on_disk = {path.name for path in roms_dir.glob("*.rom")}
    for name in sorted(on_disk - listed.keys()):
        errors.append(f"roms/{name}: not in manifest.json")
    if not allow_missing:
        for name in sorted(listed.keys() - on_disk):
            errors.append(f"roms/{name}: listed in manifest.json but missing")

    for name in sorted(on_disk & listed.keys()):
        entry, path = listed[name], roms_dir / name
        if path.is_symlink() or not path.is_file():
            errors.append(f"roms/{name}: must be a regular file, not a link")
            continue
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != entry.get("size_bytes"):
            errors.append(f"roms/{name}: size {len(data)} != manifest {entry.get('size_bytes')}")
        if digest != entry.get("sha256"):
            errors.append(f"roms/{name}: sha256 {digest} != manifest {entry.get('sha256')}")
        parsed = parse_rom(data)
        if not parsed["signature_ok"]:
            errors.append(f"roms/{name}: no 0x55AA ROM signature")
        for key in ("part_number", "version"):
            if parsed[key] != entry.get(key):
                errors.append(f"roms/{name}: parsed {key} {parsed[key]!r} != manifest {entry.get(key)!r}")
    return errors
