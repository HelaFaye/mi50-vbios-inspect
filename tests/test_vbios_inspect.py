"""Tests with synthetic ROM images only; no AMD firmware is used."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from vbios_inspect.cli import main
from vbios_inspect.manifest import SCHEMA, verify
from vbios_inspect.parse import parse_rom


def fix_checksum(image: bytearray) -> None:
    image[-1] = (-sum(image[:-1])) % 256


def synthetic_rom(part: str = "113-D1631700-111", version: str = "016.004.000.056.013522",
                  size: int = 1024 * 1024, efi: bool = True) -> bytes:
    legacy = bytearray(64 * 1024)
    legacy[0:3] = b"\x55\xaa" + bytes([len(legacy) // 512])
    legacy[0x18:0x1A] = (0x200).to_bytes(2, "little")
    pcir = 0x200
    legacy[pcir:pcir + 4] = b"PCIR"
    legacy[pcir + 4:pcir + 8] = (0x1002).to_bytes(2, "little") + (0x66A1).to_bytes(2, "little")
    legacy[pcir + 0x0D:pcir + 0x10] = (0x038000).to_bytes(3, "little")
    legacy[pcir + 0x10:pcir + 0x12] = (len(legacy) // 512).to_bytes(2, "little")
    legacy[pcir + 0x14] = 0x00
    legacy[pcir + 0x15] = 0x00 if efi else 0x80
    atom = 0x300
    legacy[0x48:0x4A] = atom.to_bytes(2, "little")
    legacy[atom:atom + 4] = (0x24).to_bytes(2, "little") + bytes([1, 1])
    legacy[atom + 4:atom + 8] = b"ATOM"
    legacy[atom + 0x18:atom + 0x1C] = (0x1002).to_bytes(2, "little") + (0x0834).to_bytes(2, "little")
    legacy[atom + 0x1E:atom + 0x22] = (0x1000).to_bytes(2, "little") + (0x2000).to_bytes(2, "little")
    legacy[0x400:0x400 + len(part)] = part.encode()
    legacy[0x500:0x500 + len(version)] = version.encode()
    legacy[0x600:0x610] = b"2020/01/16 21:38"
    fix_checksum(legacy)
    rom = bytes(legacy)
    if efi:
        image = bytearray(32 * 1024)
        image[0:3] = b"\x55\xaa" + bytes([len(image) // 512])
        image[0x18:0x1A] = (0x40).to_bytes(2, "little")
        image[0x40:0x44] = b"PCIR"
        image[0x44:0x48] = (0x1002).to_bytes(2, "little") + (0x66A1).to_bytes(2, "little")
        image[0x50:0x52] = (len(image) // 512).to_bytes(2, "little")
        image[0x54] = 0x03
        image[0x55] = 0x80
        fix_checksum(image)
        rom += bytes(image)
    return rom + b"\xff" * (size - len(rom))


def entry(name: str, data: bytes, part: str = "113-D1631700-111",
          version: str = "016.004.000.056.013522", **overrides: object) -> dict:
    record = {
        "file": name,
        "source": {"site": "TechPowerUp VGA BIOS Collection", "id": "274474", "url": "https://example.invalid/274474"},
        "part_number": part,
        "version": version,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "downloaded": "2026-12-28",
        "card": "synthetic test image",
        "resizable_bar": True,
        "bar0": "32 GiB",
    }
    record.update(overrides)
    return record


class ParseTests(unittest.TestCase):
    def test_structure_of_legacy_plus_efi_image(self) -> None:
        info = parse_rom(synthetic_rom())
        self.assertTrue(info["signature_ok"])
        self.assertEqual(info["size_bytes"], 1024 * 1024)
        self.assertEqual([i["pcir"]["code_type"] for i in info["images"]], ["x86 legacy", "EFI"])
        self.assertTrue(all(i["checksum_ok"] for i in info["images"]))
        self.assertTrue(info["has_efi_image"])
        self.assertTrue(info["padding_is_blank"])
        self.assertEqual(info["images"][0]["pcir"]["device"], "0x66a1")
        self.assertEqual(info["atom_header"]["subsystem_id"], "0x0834")
        self.assertEqual(info["part_number"], "113-D1631700-111")
        self.assertEqual(info["version"], "016.004.000.056.013522")
        self.assertEqual(info["build_date"], "2020/01/16 21:38")

    def test_legacy_only_and_bad_checksum(self) -> None:
        rom = bytearray(synthetic_rom(efi=False))
        rom[0x700] ^= 0x01
        info = parse_rom(bytes(rom))
        self.assertEqual(len(info["images"]), 1)
        self.assertFalse(info["has_efi_image"])
        self.assertFalse(info["images"][0]["checksum_ok"])

    def test_not_a_rom(self) -> None:
        info = parse_rom(b"\x00" * 4096)
        self.assertFalse(info["signature_ok"])
        self.assertEqual(info["images"], [])
        self.assertIsNone(info["atom_header"])
        self.assertIsNone(info["part_number"])


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name)
        self.a = synthetic_rom()
        self.b = synthetic_rom("113-D1631711-100", "016.004.000.064.016969")
        (self.roms / "a.rom").write_bytes(self.a)
        (self.roms / "b.rom").write_bytes(self.b)
        self.entries = [
            entry("a.rom", self.a),
            entry("b.rom", self.b, "113-D1631711-100", "016.004.000.064.016969", resizable_bar=False, bar0="16 GiB",
                  source={"site": "TechPowerUp VGA BIOS Collection", "id": "275395"}),
        ]
        self.write()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self) -> None:
        (self.roms / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "roms": self.entries}))

    def test_matching_set_verifies(self) -> None:
        self.assertEqual(verify(self.roms), [])

    def test_empty_manifest_verifies(self) -> None:
        for name in ("a.rom", "b.rom"):
            (self.roms / name).unlink()
        self.entries = []
        self.write()
        self.assertEqual(verify(self.roms), [])

    def test_swapped_files_fail(self) -> None:
        (self.roms / "a.rom").write_bytes(self.b)
        (self.roms / "b.rom").write_bytes(self.a)
        errors = " | ".join(verify(self.roms))
        self.assertIn("roms/a.rom: sha256", errors)
        self.assertIn("roms/b.rom: sha256", errors)
        self.assertIn("parsed part_number '113-D1631711-100' != manifest '113-D1631700-111'", errors)

    def test_corrupted_byte_fails(self) -> None:
        data = bytearray(self.a)
        data[0x800] ^= 0xFF
        (self.roms / "a.rom").write_bytes(bytes(data))
        errors = verify(self.roms)
        self.assertEqual(len(errors), 1)
        self.assertIn("roms/a.rom: sha256", errors[0])

    def test_truncated_file_fails_on_size(self) -> None:
        (self.roms / "a.rom").write_bytes(self.a[:512 * 1024])
        self.assertTrue(any("size 524288 != manifest 1048576" in e for e in verify(self.roms)))

    def test_unlisted_and_missing_files_fail(self) -> None:
        (self.roms / "extra.rom").write_bytes(self.a)
        (self.roms / "b.rom").unlink()
        errors = verify(self.roms)
        self.assertIn("roms/extra.rom: not in manifest.json", errors)
        self.assertIn("roms/b.rom: listed in manifest.json but missing", errors)

    def test_known_answer_contradicting_reference_fails(self) -> None:
        self.entries[1]["resizable_bar"] = True
        self.entries[1]["bar0"] = "32 GiB"
        self.entries[0]["source"] = {"site": "TechPowerUp VGA BIOS Collection", "id": "275395"}
        self.write()
        errors = " | ".join(verify(self.roms))
        self.assertIn("resizable_bar True contradicts reference False for 113-D1631711-100", errors)
        self.assertIn("bar0 '32 GiB' contradicts reference '16 GiB'", errors)
        self.assertIn("TechPowerUp id '275395' is not one listed for 113-D1631700-111", errors)

    def test_unlisted_part_number_needs_no_reference(self) -> None:
        data = synthetic_rom("113-D9999999-001", "016.004.000.001.000001")
        (self.roms / "c.rom").write_bytes(data)
        self.entries.append(entry("c.rom", data, "113-D9999999-001", "016.004.000.001.000001",
                                  source={"site": "local dump", "id": "card-1"}))
        self.write()
        self.assertEqual(verify(self.roms), [])

    def test_reference_table_is_well_formed(self) -> None:
        from vbios_inspect.manifest import load_reference
        reference = load_reference()
        self.assertEqual(set(reference), {"113-D163A1XT-045", "113-D1631711-100", "113-D1631700-111", "113-D1640200-043"})
        self.assertFalse(reference["113-D1631711-100"]["resizable_bar"])

    def test_hash_that_matches_but_wrong_part_number_fails(self) -> None:
        self.entries[0]["part_number"] = "113-D1640200-043"
        self.write()
        self.assertTrue(any("parsed part_number" in e for e in verify(self.roms)))

    def test_missing_and_malformed_provenance_fails(self) -> None:
        del self.entries[0]["downloaded"]
        self.entries[1]["source"] = {"site": "TechPowerUp"}
        self.entries[1]["sha256"] = "ABC"
        self.entries[1]["resizable_bar"] = "no"
        self.entries[1]["file"] = "../b.rom"
        self.write()
        errors = " | ".join(verify(self.roms))
        for expected in ("roms[0]: missing downloaded", "source.id must be", "sha256 must be 64",
                         "resizable_bar must be bool", "plain .rom name"):
            self.assertIn(expected, errors)

    def test_duplicate_entries_and_bad_schema_fail(self) -> None:
        self.entries.append(dict(self.entries[0]))
        self.write()
        self.assertTrue(any("listed twice" in e for e in verify(self.roms)))
        (self.roms / "manifest.json").write_text(json.dumps({"schema": "other", "roms": []}))
        self.assertTrue(any("schema must be" in e for e in verify(self.roms)))

    def test_allow_missing_checks_metadata_but_not_absent_files(self) -> None:
        (self.roms / "b.rom").unlink()
        self.assertIn("roms/b.rom: listed in manifest.json but missing", verify(self.roms))
        self.assertEqual(verify(self.roms, allow_missing=True), [])
        self.entries[1]["resizable_bar"] = True
        self.write()
        self.assertTrue(any("contradicts reference" in e for e in verify(self.roms, allow_missing=True)))
        (self.roms / "a.rom").write_bytes(self.b)
        self.assertTrue(any("roms/a.rom: sha256" in e for e in verify(self.roms, allow_missing=True)))
        (self.roms / "extra.rom").write_bytes(self.a)
        self.assertIn("roms/extra.rom: not in manifest.json", verify(self.roms, allow_missing=True))

    def test_cli_exit_codes(self) -> None:
        self.assertEqual(main(["verify", str(self.roms)]), 0)
        (self.roms / "a.rom").write_bytes(self.b)
        self.assertEqual(main(["verify", str(self.roms)]), 1)


if __name__ == "__main__":
    unittest.main()
