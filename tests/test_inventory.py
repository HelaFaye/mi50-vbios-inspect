"""Shared model and the list/compare commands, with synthetic ROMs only."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from vbios_inspect.cli import main
from vbios_inspect.inventory import compare, load_inventory
from vbios_inspect.manifest import SCHEMA
from tests.test_powerplay import rom_with_powerplay
from tests.test_vbios_inspect import entry


def run(argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue()


class InventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name)
        self.a = rom_with_powerplay()
        self.b = rom_with_powerplay("113-D1631711-100", "016.004.000.064.016969", power=250)
        (self.roms / "a.rom").write_bytes(self.a)
        (self.roms / "b.rom").write_bytes(self.b)
        (self.roms / "a-copy.rom").write_bytes(self.a)
        entries = [
            entry("a.rom", self.a),
            entry("b.rom", self.b, "113-D1631711-100", "016.004.000.064.016969", resizable_bar=False, bar0="16 GiB"),
            entry("a-copy.rom", self.a),
            entry("absent.rom", b"not present"),
        ]
        (self.roms / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "roms": entries}))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_inventory_records(self) -> None:
        records = {r["file"]: r for r in load_inventory(self.roms)}
        a = records["a.rom"]
        self.assertTrue(a["present"])
        self.assertTrue(a["sha256_matches"])
        self.assertIsNone(a["same_as"])
        self.assertEqual(a["summary"]["part_number"], "113-D1631700-111")
        self.assertEqual(a["summary"]["power_ac_w"], 225)
        self.assertEqual(a["summary"]["max_pcie_gen"], 4)  # speed code 3 = Gen 4
        self.assertEqual(a["summary"]["top_gfx_mhz"], 1725)
        self.assertTrue(a["ref_resizable_bar"])
        self.assertEqual(records["a-copy.rom"]["same_as"], "a.rom")
        self.assertFalse(records["absent.rom"]["present"])
        self.assertIsNone(records["absent.rom"]["summary"])

    def test_sha_mismatch_is_reported(self) -> None:
        (self.roms / "a.rom").write_bytes(self.b)
        records = {r["file"]: r for r in load_inventory(self.roms)}
        self.assertFalse(records["a.rom"]["sha256_matches"])
        code, out = run(["list", str(self.roms)])
        self.assertEqual(code, 0)
        self.assertIn("SHA-256 MISMATCH", out)

    def test_list_table(self) -> None:
        code, out = run(["list", str(self.roms)])
        self.assertEqual(code, 0)
        self.assertIn("ReBAR (ref)", out)
        self.assertIn("same as a.rom", out)
        self.assertIn("missing", out)
        self.assertIn("reference table's answers", out)

    def test_list_json(self) -> None:
        code, out = run(["list", str(self.roms), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)), 4)

    def test_compare_identical(self) -> None:
        result = compare(self.a, self.a)
        self.assertTrue(result["identical"])
        self.assertEqual(result["identity_differences"], [])
        self.assertEqual(result["powerplay_differences"], [])

    def test_compare_differences(self) -> None:
        result = compare(self.a, self.b)
        self.assertFalse(result["identical"])
        fields = {d["field"] for d in result["identity_differences"]}
        self.assertIn("part_number", fields)
        self.assertIn("power_ac_w", fields)
        pp = {d["field"]: d for d in result["powerplay_differences"]}
        self.assertEqual((pp["socket_power_limit_ac0_w"]["a"], pp["socket_power_limit_ac0_w"]["b"]), (225, 250))
        self.assertNotIn("offset", pp)
        self.assertGreater(result["powerplay_bytes"]["differing_bytes"], 0)

    def test_compare_command(self) -> None:
        code, out = run(["compare", str(self.roms / "a.rom"), str(self.roms / "b.rom")])
        self.assertEqual(code, 0)
        self.assertIn("socket_power_limit_ac0_w: 225 -> 250", out)
        code, out = run(["compare", str(self.roms / "a.rom"), str(self.roms / "a-copy.rom")])
        self.assertIn("Identical files.", out)
        code, out = run(["compare", str(self.roms / "a.rom"), str(self.roms / "b.rom"), "--json"])
        self.assertFalse(json.loads(out)["identical"])


if __name__ == "__main__":
    unittest.main()
