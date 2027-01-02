"""AtomBIOS tables, firmware info and PSP directory, with synthetic ROMs only."""
from __future__ import annotations

import random
import struct
import unittest

from vbios_inspect.atomtables import COMMAND_TABLES, DATA_TABLES, describe_atom, fletcher32
from vbios_inspect.inventory import compare, describe
from vbios_inspect.tui import detail_lines
from tests.test_powerplay import MASTER, put16, put32, rom_with_powerplay

ATOM = 0x300          # synthetic_rom's AtomBIOS ROM header
COMMAND = 0x1800
FIRMWARE = 0x3400
PSP = 0x4000
LEGACY_LENGTH = 64 * 1024


def put_str(rom: bytearray, offset: int, text: bytes) -> None:
    rom[offset:offset + len(text) + 1] = text + b"\0"


def psp_entry(etype: int, size: int, address: int, mode: int = 0) -> bytes:
    return struct.pack("<BBHIQ", etype, 0, 0, size, address | (mode << 62))


def rom_with_atom(caps: int = 0x204, psp: bool = True, entries: list[bytes] | None = None) -> bytearray:
    rom = bytearray(rom_with_powerplay())
    rom[ATOM + 2], rom[ATOM + 3] = 2, 2
    put16(rom, ATOM + 12, 0x3000)
    put_str(rom, 0x3000, b"D16TEST.001")
    put16(rom, ATOM + 16, 0x3100)
    put_str(rom, 0x3100, b"\r\nSynthetic Vega20   test\r\n")
    put16(rom, ATOM + 14, 0x3200)
    put32(rom, 0x3200, 0xDEADBEEF)
    put16(rom, ATOM + 30, COMMAND)
    put32(rom, ATOM + 36, PSP if psp else 0)
    # master data list (rom_with_powerplay put it at MASTER with powerplayinfo)
    rom[MASTER + 2], rom[MASTER + 3] = 2, 1
    put16(rom, MASTER + 4 + 2 * DATA_TABLES.index("firmwareinfo"), FIRMWARE)
    # master command list with asic_init only
    put16(rom, COMMAND, 4 + 2 * len(COMMAND_TABLES))
    rom[COMMAND + 2], rom[COMMAND + 3] = 2, 1
    put16(rom, COMMAND + 4, 0x1900)
    put16(rom, 0x1900, 8)
    rom[0x1902], rom[0x1903] = 1, 1
    # firmware info v3.2
    put16(rom, FIRMWARE, 72)
    rom[FIRMWARE + 2], rom[FIRMWARE + 3] = 3, 2
    put32(rom, FIRMWARE + 4, 0x1004002B)
    put32(rom, FIRMWARE + 8, 30000)
    put32(rom, FIRMWARE + 12, 100000)
    put32(rom, FIRMWARE + 16, caps)
    for offset, mv in ((28, 1081), (30, 850), (32, 1213), (34, 800)):
        put16(rom, FIRMWARE + offset, mv)
    rom[FIRMWARE + 37] = 0
    # PSP directory payloads
    rom[0x20000:0x20440] = b"\x01\x00\x00\x00" + bytes(range(256)) * 4 + bytes(0x440 - 4 - 1024)
    rom[0x21000:0x21100] = bytes(range(256))
    rom[0x22000:0x23000] = b"GPUINIT " + bytes(8) + b"$PS1" + bytes(0x1000 - 20)
    if entries is None:
        entries = [
            psp_entry(0x00, 0x440, 0x20000),
            psp_entry(0x04, LEGACY_LENGTH, 0),
            psp_entry(0x05, 0x100, 0x21000),
            psp_entry(0x2D, 0x1000, 0x22000),
            psp_entry(0x40, 0x1000, 0x200000),   # beyond the 1 MiB ROM
        ]
    table = struct.pack("<I", len(entries)) + struct.pack("<I", 0) + b"".join(entries)
    rom[PSP:PSP + 4] = b"$PSP"
    rom[PSP + 4:PSP + 8] = struct.pack("<I", fletcher32(table))
    rom[PSP + 8:PSP + 8 + len(table)] = table
    return rom


def naive_fletcher32(data: bytes) -> tuple[int, int]:
    """One word at a time, reduced mod 65535 every step (independent of the
    batched folding in fletcher32). Returns both sums mod 65535."""
    s1 = s2 = 0xFFFF % 65535
    for (word,) in struct.iter_unpack("<H", data):
        s1 = (s1 + word) % 65535
        s2 = (s2 + s1) % 65535
    return s1, s2


class Fletcher32Tests(unittest.TestCase):
    def test_matches_naive_reference(self) -> None:
        rng = random.Random(6)
        for length in (0, 2, 16, 718, 720, 722, 4096, 65534):
            data = bytes(rng.randrange(256) for _ in range(length))
            value = fletcher32(data)
            self.assertEqual(((value & 0xFFFF) % 65535, (value >> 16) % 65535), naive_fletcher32(data), length)

    def test_all_ones_words(self) -> None:
        value = fletcher32(b"\xff" * 1000)
        self.assertEqual(((value & 0xFFFF) % 65535, (value >> 16) % 65535), naive_fletcher32(b"\xff" * 1000))


class AtomTablesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rom = bytes(rom_with_atom())
        self.atom = describe_atom(self.rom, [LEGACY_LENGTH])

    def test_name_lists_match_generated_layout(self) -> None:
        self.assertEqual(len(DATA_TABLES), 35)
        self.assertEqual(len(COMMAND_TABLES), 81)
        self.assertEqual(DATA_TABLES.index("powerplayinfo"), 15)   # what powerplay.py relies on
        self.assertEqual(DATA_TABLES.index("firmwareinfo"), 4)
        self.assertEqual(COMMAND_TABLES[0], "asic_init")

    def test_rom_header(self) -> None:
        header = self.atom["rom_header"]
        self.assertTrue(header["found"])
        self.assertEqual(header["config_filename"], "D16TEST.001")
        self.assertEqual(header["bootup_message"], "Synthetic Vega20 test")
        self.assertEqual(header["crc_block_value"], "0xdeadbeef")
        self.assertEqual(header["psp_directory_offset"], PSP)

    def test_master_tables(self) -> None:
        data = {t["name"]: t for t in self.atom["data_tables"]["tables"]}
        self.assertEqual(self.atom["data_tables"]["revision"], "2.1")
        self.assertEqual(data["firmwareinfo"]["revision"], "3.2")
        self.assertIn("powerplayinfo", data)
        command = self.atom["command_tables"]["tables"]
        self.assertEqual([(t["name"], t["revision"]) for t in command], [("asic_init", "1.1")])

    def test_firmware_info(self) -> None:
        fw = self.atom["firmware_info"]
        self.assertTrue(fw["decoded"])
        self.assertEqual(fw["firmware_revision"], "0x1004002b")
        self.assertEqual((fw["bootup_sclk_mhz"], fw["bootup_mclk_mhz"]), (300.0, 1000.0))
        self.assertEqual(fw["capabilities"], ["SRAM_ECC"])
        self.assertEqual(fw["unknown_capability_bits"], "0x00000004")
        self.assertEqual(fw["bootup_vddc_mv"], 1081)
        self.assertEqual(fw["cooling"], "air")

    def test_psp_directory_and_hints(self) -> None:
        psp = self.atom["psp_directory"]
        self.assertTrue(psp["found"])
        self.assertTrue(psp["checksum_ok"])
        self.assertEqual(psp["entry_count"], 5)
        hints = {e["type"]: e["hints"] for e in psp["entries"]}
        self.assertIn("AMD public key size, v1", hints["0x00"])
        self.assertIn("covers PCI ROM image exactly", hints["0x04"])
        self.assertIn("RSA-2048 signature size", hints["0x05"])
        self.assertIn("$PS1 firmware header", hints["0x2d"])
        self.assertIn("tag 'GPUINIT'", hints["0x2d"])
        beyond = psp["entries"][4]
        self.assertFalse(beyond["in_rom"])
        self.assertEqual(beyond["hints"], [])

    def test_signing_evidence_is_never_verified(self) -> None:
        ev = self.atom["signing_evidence"]
        self.assertEqual(ev, {
            "psp_directory": True, "psp_firmware_headers": 1, "image_covered_by_entry": True,
            "signature_sized_blocks": 1, "key_like_blocks": 1, "verified": False,
        })

    def test_checksum_mismatch(self) -> None:
        rom = bytearray(self.rom)
        rom[PSP + 16 + 4] ^= 0x01          # first entry's size
        psp = describe_atom(bytes(rom), [LEGACY_LENGTH])["psp_directory"]
        self.assertFalse(psp["checksum_ok"])
        self.assertFalse(describe_atom(bytes(rom), [LEGACY_LENGTH])["signing_evidence"]["psp_directory"])

    def test_malformed_psp_directory(self) -> None:
        rom = bytearray(self.rom)
        rom[PSP + 8:PSP + 12] = struct.pack("<I", 100000)
        psp = describe_atom(bytes(rom), [LEGACY_LENGTH])["psp_directory"]
        self.assertFalse(psp["valid"])
        self.assertIn("does not fit", psp["error"])
        rom[PSP:PSP + 4] = b"NOPE"
        self.assertFalse(describe_atom(bytes(rom), [LEGACY_LENGTH])["psp_directory"]["found"])

    def test_no_psp_and_no_atom_header(self) -> None:
        rom = bytes(rom_with_atom(psp=False))
        atom = describe_atom(rom, [LEGACY_LENGTH])
        self.assertFalse(atom["psp_directory"]["found"])
        self.assertFalse(atom["signing_evidence"]["psp_directory"])
        broken = bytearray(rom)
        broken[ATOM + 4:ATOM + 8] = b"XXXX"
        atom = describe_atom(bytes(broken), [LEGACY_LENGTH])
        self.assertFalse(atom["rom_header"]["found"])
        self.assertFalse(atom["firmware_info"]["found"])

    def test_truncated_rom_does_not_crash(self) -> None:
        for size in (0, 0x49, 0x320, PSP + 10, 0x20100):
            describe_atom(self.rom[:size], [LEGACY_LENGTH])

    def test_describe_compare_and_detail_text(self) -> None:
        info = describe(self.rom)
        self.assertIn("atom", info)
        other = bytes(rom_with_atom(caps=0x200))
        result = compare(self.rom, other)
        fields = {d["field"]: d for d in result["firmware_info_differences"]}
        self.assertEqual((fields["firmware_capability"]["a"], fields["firmware_capability"]["b"]),
                         ("0x00000204", "0x00000200"))
        record = {"file": "x.rom", "present": True, "sha256_matches": True, "same_as": None}
        text = "\n".join(detail_lines(record, info))
        self.assertIn("PSP directory (structure only; no signature is checked)", text)
        self.assertIn("Signing evidence (observations, not verified)", text)
        self.assertIn("bits not named in atomfirmware.h: 0x00000004", text)
        self.assertTrue(all(len(line) <= 80 for line in detail_lines(record, info)[10:]))


if __name__ == "__main__":
    unittest.main()
