"""PowerPlay parser tests with a synthetic ROM (no AMD firmware)."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
import io

from vbios_inspect.cli import describe, main
from vbios_inspect.powerplay import OFF, TABLE_SIZE, compare_with_reference, parse_powerplay
from tests.test_vbios_inspect import synthetic_rom

MASTER = 0x1000
TABLE = 0x2000


def put16(rom: bytearray, offset: int, value: int) -> None:
    rom[offset:offset + 2] = value.to_bytes(2, "little")


def put32(rom: bytearray, offset: int, value: int) -> None:
    rom[offset:offset + 4] = value.to_bytes(4, "little")


def rom_with_powerplay(part: str = "113-D1631700-111", version: str = "016.004.000.056.013522",
                       gen: tuple[int, int] = (1, 3), power: int = 225, revision: int = 11) -> bytes:
    rom = bytearray(synthetic_rom(part, version, efi=False))
    atom = int.from_bytes(rom[0x48:0x4A], "little")
    put16(rom, atom + 0x20, MASTER)                    # master data table
    put16(rom, MASTER, 4 + 35 * 2)
    put16(rom, MASTER + 4 + 2 * 15, TABLE)             # powerplayinfo
    t = TABLE
    put16(rom, t, TABLE_SIZE)
    rom[t + 2], rom[t + 3] = revision, 0
    put16(rom, t + OFF["usTableSize"], TABLE_SIZE)
    put32(rom, t + OFF["ulGoldenPPID"], 0x1234)
    put16(rom, t + OFF["usSoftwareShutdownTemp"], 118)
    put32(rom, t + OFF["smc.Version"], 3)
    put16(rom, t + OFF["smc.SocketPowerLimitAc0"], power)
    put16(rom, t + OFF["smc.TdcLimitGfx"], 300)
    put16(rom, t + OFF["smc.TedgeLimit"], 105)
    put16(rom, t + OFF["smc.ThotspotLimit"], 110)
    put16(rom, t + OFF["smc.ThbmLimit"], 95)
    for i, mhz in enumerate((925, 1400, 1725)):
        put16(rom, t + OFF["smc.FreqTableGfx"] + 2 * i, mhz)
    for i, mhz in enumerate((350, 800, 1000)):
        put16(rom, t + OFF["smc.FreqTableUclk"] + 2 * i, mhz)
    rom[t + OFF["smc.PcieGenSpeed"]:t + OFF["smc.PcieGenSpeed"] + 2] = bytes(gen)
    rom[t + OFF["smc.PcieLaneCount"]:t + OFF["smc.PcieLaneCount"] + 2] = bytes((6, 6))
    put16(rom, t + OFF["smc.LclkFreq"], 619)
    put16(rom, t + OFF["smc.LclkFreq"] + 2, 1074)
    put32(rom, t + OFF["od8.ODSettingsMax"] + 4 * 0, 2000)   # GFXCLKFMAX
    put32(rom, t + OFF["od8.ODSettingsMin"] + 4 * 1, 808)    # GFXCLKFMIN
    put32(rom, t + OFF["od8.ODSettingsMax"] + 4 * 9, 20)     # POWERPERCENTAGE
    return bytes(rom)


class PowerPlayTests(unittest.TestCase):
    def test_fields_are_read_from_kernel_offsets(self) -> None:
        info = parse_powerplay(rom_with_powerplay())
        self.assertTrue(info["found"] and info["vega20_layout"])
        self.assertEqual(info["offset"], TABLE)
        self.assertEqual(info["pcie_link_levels"], [
            {"gen": 2, "speed": "5.0GT/s", "width": 16, "lclk_mhz": 619},
            {"gen": 4, "speed": "16.0GT/s", "width": 16, "lclk_mhz": 1074},
        ])
        self.assertEqual(info["max_pcie_gen"], 4)
        self.assertEqual(info["socket_power_limit_ac0_w"], 225)
        self.assertEqual(info["gfxclk_levels_mhz"], [925, 1400, 1725])
        self.assertEqual(info["uclk_levels_mhz"], [350, 800, 1000])
        self.assertEqual(info["temperature_limits_c"], {"edge": 105, "hotspot": 110, "hbm": 95, "software_shutdown": 118})
        self.assertEqual(info["overdrive_limits"], {"gfxclk_mhz": [808, 2000], "uclk_max_mhz": 0, "power_percentage_max": 20})
        self.assertEqual(info["smu_pptable_version"], 3)

    def test_older_table_revision_is_not_parsed_as_vega20(self) -> None:
        info = parse_powerplay(rom_with_powerplay(revision=8))
        self.assertTrue(info["found"])
        self.assertFalse(info["vega20_layout"])
        self.assertIn("not a Vega 20 table", info["reason"])
        self.assertNotIn("max_pcie_gen", info)

    def test_missing_table_is_reported(self) -> None:
        info = parse_powerplay(synthetic_rom(efi=False))
        self.assertFalse(info["found"])
        self.assertIn("powerplayinfo offset", info["reason"])
        self.assertFalse(parse_powerplay(b"\x00" * 4096)["found"])

    def test_reference_comparison_reports_but_does_not_enforce(self) -> None:
        known = {"max_pcie_gen": 3, "power_cap_w": 300}
        rows = compare_with_reference(parse_powerplay(rom_with_powerplay(gen=(1, 2), power=300)), known)
        self.assertTrue(all(row["agrees"] for row in rows))
        rows = compare_with_reference(parse_powerplay(rom_with_powerplay()), known)
        self.assertEqual([(r["field"], r["agrees"]) for r in rows], [("max_pcie_gen", False), ("power_cap_w", False)])

    def test_describe_uses_the_reference_table(self) -> None:
        info = describe(rom_with_powerplay())
        self.assertEqual(info["part_number"], "113-D1631700-111")
        self.assertEqual(info["reference_comparison"], [
            {"field": "max_pcie_gen", "parsed": 4, "reference": 4, "agrees": True},
            {"field": "power_cap_w", "parsed": 225, "reference": 225, "agrees": True},
        ])

    def test_cli_parse_prints_powerplay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.rom"
            path.write_bytes(rom_with_powerplay())
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["parse", str(path)]), 0)
            self.assertEqual(json.loads(out.getvalue())["powerplay"]["max_pcie_gen"], 4)


if __name__ == "__main__":
    unittest.main()
