"""AtomBIOS tables, firmware info and the PSP directory of a Vega 20 VBIOS.

Read-only, from documented layouts:
- The ROM header fields, master data/command table lists and firmware info
  come from the Linux v6.18 amdgpu header atomfirmware.h (tag commit
  7d0a66e4bb90). tools/atom_table_offsets.c prints them; regenerate there,
  never hand-edit an offset or a name.
- The PSP directory header and entry layout, and its Fletcher-32 checksum over
  everything from num_entries on, follow coreboot util/amdfwtool/amdfwtool.h
  and amdfwtool.c (tag 25.12, commit fc37085ddbb9). That tool targets AMD CPU
  firmware; the same layout and a matching checksum appear in Vega 20 VBIOS
  images, but the GPU entry types are undocumented, so they stay numeric.

What this module does not do: verify any signature, or say whether an image
enables Resizable BAR. Entry sizes and headers that look like keys or
signatures are reported as observations (`hints`), not as checked facts.
"""
from __future__ import annotations

import struct
from typing import Any

ATOM_HEADER_POINTER = 0x48

# atom_rom_header_v2_2 (byte offsets from the AtomBIOS ROM header)
ROM_CONFIG_FILENAME = 12
ROM_CRC_BLOCK = 14
ROM_BOOTUP_MESSAGE = 16
ROM_MASTER_COMMAND = 30
ROM_MASTER_DATA = 32
ROM_PSP_DIRECTORY = 36
ROM_HEADER_SIZE = 40

# atom_master_list_of_*_v2_1, in header order (index = offsetof / 2)
DATA_TABLES = (
    "utilitypipeline", "multimedia_info", "smc_dpm_info", "sw_datatable3", "firmwareinfo",
    "sw_datatable5", "lcd_info", "sw_datatable7", "smu_info", "sw_datatable9", "sw_datatable10",
    "vram_usagebyfirmware", "gpio_pin_lut", "sw_datatable13", "gfx_info", "powerplayinfo",
    "sw_datatable16", "sw_datatable17", "sw_datatable18", "sw_datatable19", "sw_datatable20",
    "sw_datatable21", "displayobjectinfo", "indirectioaccess", "umc_info", "sw_datatable25",
    "sw_datatable26", "dce_info", "vram_info", "sw_datatable29", "integratedsysteminfo",
    "asic_profiling_info", "voltageobject_info", "sw_datatable33", "sw_datatable34",
)
COMMAND_TABLES = (
    "asic_init", "cmd_function1", "cmd_function2", "cmd_function3", "digxencodercontrol",
    "cmd_function5", "cmd_function6", "cmd_function7", "cmd_function8", "cmd_function9",
    "setengineclock", "setmemoryclock", "setpixelclock", "enabledisppowergating", "cmd_function14",
    "cmd_function15", "cmd_function16", "cmd_function17", "cmd_function18", "cmd_function19",
    "cmd_function20", "cmd_function21", "cmd_function22", "cmd_function23", "cmd_function24",
    "cmd_function25", "cmd_function26", "cmd_function27", "cmd_function28", "cmd_function29",
    "cmd_function30", "cmd_function31", "cmd_function32", "cmd_function33", "blankcrtc",
    "enablecrtc", "cmd_function36", "cmd_function37", "cmd_function38", "cmd_function39",
    "cmd_function40", "getsmuclockinfo", "selectcrtc_source", "cmd_function43", "cmd_function44",
    "cmd_function45", "setdceclock", "getmemoryclock", "getengineclock", "setcrtc_usingdtdtiming",
    "externalencodercontrol", "cmd_function51", "cmd_function52", "cmd_function53",
    "processi2cchanneltransaction", "cmd_function55", "cmd_function56", "cmd_function57",
    "cmd_function58", "cmd_function59", "computegpuclockparam", "cmd_function61", "cmd_function62",
    "dynamicmemorysettings", "memorytraining", "cmd_function65", "cmd_function66", "setvoltage",
    "cmd_function68", "readefusevalue", "cmd_function70", "cmd_function71", "cmd_function72",
    "cmd_function73", "cmd_function74", "cmd_function75", "dig1transmittercontrol",
    "cmd_function77", "processauxchanneltransaction", "cmd_function79", "getvoltageinfo",
)

FIRMWAREINFO_INDEX = DATA_TABLES.index("firmwareinfo")

# atom_firmware_info_v3_1 .. v3_4 share these offsets
FW = {
    "firmware_revision": 4, "bootup_sclk_in10khz": 8, "bootup_mclk_in10khz": 12,
    "firmware_capability": 16, "bootup_vddc_mv": 28, "bootup_vddci_mv": 30,
    "bootup_mvddc_mv": 32, "bootup_vddgfx_mv": 34, "mem_module_id": 36, "coolingsolution_id": 37,
}
FW_CAPABILITIES = {  # enum atombios_firmware_capability
    0x00000001: "FIRMWARE_POSTED",
    0x00000002: "GPU_VIRTUALIZATION",
    0x00000040: "WMI_SUPPORT",
    0x00000080: "HWEMU_ENABLE",
    0x00000100: "HWEMU_UMC_CFG",
    0x00000200: "SRAM_ECC",
    0x00000400: "ENABLE_2STAGE_BIST_TRAINING",
    0x00008000: "ENABLE_2ND_USB20PORT",
    0x00020000: "DYNAMIC_BOOT_CFG_ENABLE",
}
COOLING = {0: "air", 1: "liquid"}  # enum atom_cooling_solution_id

PSP_COOKIE = b"$PSP"
PSP_HEADER_SIZE = 16
PSP_ENTRY_SIZE = 16
PSP_MAX_ENTRIES = 256  # sanity bound; real directories hold a few dozen
PSP_FIRMWARE_MAGIC = b"$PS1"  # AMD PSP firmware header magic, at offset 0x10


def _u16(rom: bytes, offset: int) -> int | None:
    return struct.unpack_from("<H", rom, offset)[0] if 0 <= offset <= len(rom) - 2 else None


def _u32(rom: bytes, offset: int) -> int | None:
    return struct.unpack_from("<I", rom, offset)[0] if 0 <= offset <= len(rom) - 4 else None


def _cstr(rom: bytes, offset: int | None, limit: int = 128) -> str | None:
    if not offset or offset >= len(rom):
        return None
    end = rom.find(b"\0", offset, offset + limit)
    text = rom[offset:end if end != -1 else offset + limit].decode("latin-1")
    return " ".join(text.split()) or None


def _atom_header(rom: bytes) -> int | None:
    offset = _u16(rom, ATOM_HEADER_POINTER)
    if offset is None or offset + ROM_HEADER_SIZE > len(rom) or rom[offset + 4:offset + 8] != b"ATOM":
        return None
    return offset


def fletcher32(data: bytes) -> int:
    """Fletcher-32 over little-endian 16-bit words, as AMD PSP directories use."""
    c0 = c1 = 0xFFFF
    words = struct.unpack_from(f"<{len(data) // 2}H", data)
    for start in range(0, len(words), 359):
        for word in words[start:start + 359]:
            c0 += word
            c1 += c0
        c0 = (c0 & 0xFFFF) + (c0 >> 16)
        c1 = (c1 & 0xFFFF) + (c1 >> 16)
    c0 = (c0 & 0xFFFF) + (c0 >> 16)
    c1 = (c1 & 0xFFFF) + (c1 >> 16)
    return (c1 << 16) | c0


def rom_header(rom: bytes) -> dict[str, Any]:
    atom = _atom_header(rom)
    if atom is None:
        return {"found": False}
    crc_offset = _u16(rom, atom + ROM_CRC_BLOCK) or 0
    crc = _u32(rom, crc_offset) if crc_offset else None
    return {
        "found": True,
        "offset": atom,
        "config_filename": _cstr(rom, _u16(rom, atom + ROM_CONFIG_FILENAME)),
        "bootup_message": _cstr(rom, _u16(rom, atom + ROM_BOOTUP_MESSAGE)),
        "crc_block_offset": crc_offset or None,
        "crc_block_value": f"{crc:#010x}" if crc is not None else None,
        "psp_directory_offset": _u32(rom, atom + ROM_PSP_DIRECTORY) or None,
    }


def _table_list(rom: bytes, list_offset: int | None, names: tuple[str, ...]) -> dict[str, Any]:
    if not list_offset or list_offset + 4 > len(rom):
        return {"found": False, "tables": []}
    tables = []
    for index, name in enumerate(names):
        offset = _u16(rom, list_offset + 4 + 2 * index)
        if not offset:
            continue
        size = _u16(rom, offset)
        tables.append({
            "index": index,
            "name": name,
            "offset": offset,
            "size": size,
            "revision": f"{rom[offset + 2]}.{rom[offset + 3]}" if offset + 4 <= len(rom) else None,
            "in_rom": size is not None and offset + size <= len(rom),
        })
    return {
        "found": True,
        "offset": list_offset,
        "revision": f"{rom[list_offset + 2]}.{rom[list_offset + 3]}",
        "tables": tables,
    }


def master_tables(rom: bytes) -> dict[str, Any]:
    atom = _atom_header(rom)
    if atom is None:
        return {"data": {"found": False, "tables": []}, "command": {"found": False, "tables": []}}
    return {
        "data": _table_list(rom, _u16(rom, atom + ROM_MASTER_DATA), DATA_TABLES),
        "command": _table_list(rom, _u16(rom, atom + ROM_MASTER_COMMAND), COMMAND_TABLES),
    }


def firmware_info(rom: bytes, data_tables: dict[str, Any]) -> dict[str, Any]:
    entry = next((t for t in data_tables.get("tables", []) if t["index"] == FIRMWAREINFO_INDEX), None)
    if entry is None or not entry["in_rom"] or entry["size"] < FW["coolingsolution_id"] + 1:
        return {"found": False}
    if not entry["revision"].startswith("3."):
        return {"found": True, "revision": entry["revision"], "decoded": False}
    base = entry["offset"]
    caps = _u32(rom, base + FW["firmware_capability"]) or 0
    known = 0
    names = []
    for bit, name in FW_CAPABILITIES.items():
        if caps & bit:
            names.append(name)
            known |= bit
    cooling = rom[base + FW["coolingsolution_id"]]
    return {
        "found": True,
        "decoded": True,
        "revision": entry["revision"],
        "firmware_revision": f"{_u32(rom, base + FW['firmware_revision']):#010x}",
        "bootup_sclk_mhz": _u32(rom, base + FW["bootup_sclk_in10khz"]) / 100,
        "bootup_mclk_mhz": _u32(rom, base + FW["bootup_mclk_in10khz"]) / 100,
        "firmware_capability": f"{caps:#010x}",
        "capabilities": names,
        "unknown_capability_bits": f"{caps & ~known:#010x}" if caps & ~known else None,
        "bootup_vddc_mv": _u16(rom, base + FW["bootup_vddc_mv"]),
        "bootup_vddci_mv": _u16(rom, base + FW["bootup_vddci_mv"]),
        "bootup_mvddc_mv": _u16(rom, base + FW["bootup_mvddc_mv"]),
        "bootup_vddgfx_mv": _u16(rom, base + FW["bootup_vddgfx_mv"]),
        "mem_module_id": rom[base + FW["mem_module_id"]],
        "cooling": COOLING.get(cooling, f"unknown ({cooling})"),
    }


def _entry_hints(rom: bytes, address: int, size: int, image_lengths: list[int]) -> list[str]:
    data = rom[address:address + size]
    hints = []
    if address == 0 and data[:2] == b"\x55\xaa":
        covered = [n for n in image_lengths if n == size]
        hints.append("covers PCI ROM image" + (" exactly" if covered else ""))
    if data[0x10:0x14] == PSP_FIRMWARE_MAGIC:
        hints.append("$PS1 firmware header")
    if len(data) >= 8 and all(32 <= c < 127 for c in data[:8]):
        hints.append(f"tag {data[:8].decode('ascii').strip()!r}")
    if size in (0x100, 0x200) and len(set(data)) > 64:
        hints.append(f"RSA-{size * 8} signature size")
    if size == 0x440 and data[:4] == b"\x01\x00\x00\x00":
        hints.append("AMD public key size, v1")
    if data and set(data) <= {0x00, 0xFF}:
        hints.append("blank")
    return hints


def psp_directory(rom: bytes, header: dict[str, Any], image_lengths: list[int]) -> dict[str, Any]:
    offset = header.get("psp_directory_offset")
    if not offset or offset + PSP_HEADER_SIZE > len(rom):
        return {"found": False}
    if rom[offset:offset + 4] != PSP_COOKIE:
        return {"found": False, "offset": offset, "cookie": rom[offset:offset + 4].hex()}
    stored, count, info = struct.unpack_from("<III", rom, offset + 4)
    if count > PSP_MAX_ENTRIES or offset + PSP_HEADER_SIZE + PSP_ENTRY_SIZE * count > len(rom):
        return {"found": True, "offset": offset, "entry_count": count, "valid": False,
                "error": "entry table does not fit in the ROM"}
    body = rom[offset + 8:offset + PSP_HEADER_SIZE + PSP_ENTRY_SIZE * count]
    computed = fletcher32(body)
    entries = []
    for i in range(count):
        etype, subprog, flags, size, raw = struct.unpack_from("<BBHIQ", rom, offset + PSP_HEADER_SIZE + PSP_ENTRY_SIZE * i)
        address, mode = raw & ((1 << 62) - 1), raw >> 62
        in_rom = mode == 0 and address + size <= len(rom)
        entries.append({
            "index": i,
            "type": f"{etype:#04x}",
            "subprog": subprog,
            "flags": f"{flags:#06x}",
            "size": size,
            "address": address,
            "address_mode": mode,
            "in_rom": in_rom,
            "hints": _entry_hints(rom, address, size, image_lengths) if in_rom else [],
        })
    return {
        "found": True,
        "offset": offset,
        "entry_count": count,
        "additional_info": f"{info:#010x}",
        "checksum_stored": f"{stored:#010x}",
        "checksum_computed": f"{computed:#010x}",
        "checksum_ok": stored == computed,
        "entries": entries,
    }


def signing_evidence(psp: dict[str, Any]) -> dict[str, Any]:
    """Counts of structural signs of AMD signing. Observations only: nothing
    here checks a signature, and AMD's key and signed-region rules are not
    public."""
    entries = psp.get("entries") or []
    def has(text: str) -> int:
        return sum(1 for e in entries if any(text in h for h in e["hints"]))
    return {
        "psp_directory": bool(psp.get("found") and psp.get("checksum_ok")),
        "psp_firmware_headers": has("$PS1"),
        "image_covered_by_entry": has("covers PCI ROM image") > 0,
        "signature_sized_blocks": has("signature size"),
        "key_like_blocks": has("public key"),
        "verified": False,
    }


def describe_atom(rom: bytes, image_lengths: list[int]) -> dict[str, Any]:
    header = rom_header(rom)
    tables = master_tables(rom)
    psp = psp_directory(rom, header, image_lengths) if header.get("found") else {"found": False}
    return {
        "rom_header": header,
        "data_tables": tables["data"],
        "command_tables": tables["command"],
        "firmware_info": firmware_info(rom, tables["data"]),
        "psp_directory": psp,
        "signing_evidence": signing_evidence(psp),
    }
