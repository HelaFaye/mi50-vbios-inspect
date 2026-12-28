"""Parse the structure of an AMD VBIOS ROM image.

Everything here is derived from public, documented structures: the PCI
expansion ROM header (0x55AA), the PCI Data Structure ("PCIR"), and the
AtomBIOS ROM header that AMD's open Linux driver also reads
(drivers/gpu/drm/amd/include/atombios.h: the header offset is the 16-bit
value at ROM offset 0x48, and the header carries the "ATOM" signature at +4).

What this module does NOT claim: whether the image enables PCIe Resizable
BAR, or which BAR sizes it offers. That setting is in undocumented, signed
AMD data. The known answer for each ROM comes from roms/manifest.json and,
ultimately, from flashing the image and reading the card's own capability.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

ROM_SIGNATURE = b"\x55\xaa"
PCIR_SIGNATURE = b"PCIR"
ATOM_SIGNATURE = b"ATOM"
ATOM_HEADER_POINTER = 0x48
PART_RE = re.compile(rb"113-[A-Z0-9]{4,10}-[A-Z0-9]{2,4}")
VERSION_RE = re.compile(rb"016\.\d{3}\.\d{3}\.\d{3}\.\d{6}")
DATE_RE = re.compile(rb"20\d\d/\d\d/\d\d \d\d:\d\d")
CODE_TYPES = {0x00: "x86 legacy", 0x01: "Open Firmware", 0x02: "PA-RISC", 0x03: "EFI"}


def u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "little")


def u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "little")


def parse_image(rom: bytes, start: int) -> dict[str, Any] | None:
    """Parse one PCI expansion ROM image at `start`, or None if absent."""
    if rom[start:start + 2] != ROM_SIGNATURE or start + 0x1A > len(rom):
        return None
    image: dict[str, Any] = {"offset": start}
    pcir = start + u16(rom, start + 0x18)
    if pcir + 0x18 > len(rom) or rom[pcir:pcir + 4] != PCIR_SIGNATURE:
        image["pcir"] = None
        image["length_bytes"] = rom[start + 2] * 512
        return image
    length = u16(rom, pcir + 0x10) * 512
    code_type = rom[pcir + 0x14]
    image.update({
        "pcir": {
            "offset": pcir,
            "vendor": f"0x{u16(rom, pcir + 4):04x}",
            "device": f"0x{u16(rom, pcir + 6):04x}",
            "class_code": f"0x{int.from_bytes(rom[pcir + 0x0D:pcir + 0x10], 'little'):06x}",
            "revision": f"0x{u16(rom, pcir + 0x12):04x}",
            "code_type": CODE_TYPES.get(code_type, f"0x{code_type:02x}"),
            "last_image": bool(rom[pcir + 0x15] & 0x80),
        },
        "length_bytes": length,
    })
    end = start + length
    if 0 < length and end <= len(rom):
        image["checksum_ok"] = sum(rom[start:end]) % 256 == 0
    else:
        image["checksum_ok"] = None
    return image


def parse_images(rom: bytes) -> list[dict[str, Any]]:
    images, offset = [], 0
    while offset < len(rom):
        image = parse_image(rom, offset)
        if image is None:
            break
        images.append(image)
        pcir = image.get("pcir")
        if not pcir or pcir["last_image"] or image["length_bytes"] <= 0:
            break
        offset += image["length_bytes"]
    return images


def parse_atom_header(rom: bytes) -> dict[str, Any] | None:
    if len(rom) < ATOM_HEADER_POINTER + 2:
        return None
    header = u16(rom, ATOM_HEADER_POINTER)
    if header + 0x22 > len(rom) or rom[header + 4:header + 8] != ATOM_SIGNATURE:
        return None
    # ATOM_ROM_HEADER: common header (4 bytes), "ATOM" (4), BIOS runtime
    # segment (2), protected-mode info offset (2), config filename offset (2),
    # CRC block offset (2), BIOS boot message offset (2), int10 offset (2),
    # PCI bus/dev init code (2), I/O base address (2), subsystem vendor (2),
    # subsystem ID (2), PCI info offset (2), master command table (2),
    # master data table (2).
    return {
        "offset": header,
        "table_format_revision": rom[header + 2],
        "table_content_revision": rom[header + 3],
        "subsystem_vendor": f"0x{u16(rom, header + 0x18):04x}",
        "subsystem_id": f"0x{u16(rom, header + 0x1A):04x}",
        "master_command_table": u16(rom, header + 0x1E),
        "master_data_table": u16(rom, header + 0x20),
    }


def first(pattern: re.Pattern[bytes], rom: bytes) -> str | None:
    match = pattern.search(rom)
    return match.group(0).decode("ascii") if match else None


def parse_rom(rom: bytes) -> dict[str, Any]:
    images = parse_images(rom)
    trailing = rom[sum(i["length_bytes"] for i in images):]
    return {
        "size_bytes": len(rom),
        "sha256": hashlib.sha256(rom).hexdigest(),
        "signature_ok": rom[:2] == ROM_SIGNATURE,
        "images": images,
        "has_efi_image": any((i.get("pcir") or {}).get("code_type") == "EFI" for i in images),
        "padding_is_blank": bool(trailing) and set(trailing) <= {0x00, 0xFF},
        "atom_header": parse_atom_header(rom),
        "part_number": first(PART_RE, rom),
        "version": first(VERSION_RE, rom),
        "build_date": first(DATE_RE, rom),
    }
