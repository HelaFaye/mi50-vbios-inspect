"""Parse the Vega 20 PowerPlay table from a VBIOS ROM image.

Layout source: Linux v6.18, drivers/gpu/drm/amd/
  - include/atomfirmware.h: atom_master_list_of_data_tables_v2_1
    (powerplayinfo is the 16th 16-bit entry, after a 4-byte common header);
  - pm/powerplay/hwmgr/vega20_pptable.h: ATOM_Vega20_POWERPLAYTABLE (packed);
  - pm/powerplay/inc/smu11_driver_if.h: PPTable_t (packed);
  - pm/powerplay/hwmgr/vega20_processpptables.c: format_revision >= 11;
  - pm/powerplay/hwmgr/vega20_hwmgr.c: PcieGenSpeed 0..3 = Gen1..Gen4,
    PcieLaneCount 1..6 = x1, x2, x4, x8, x12, x16.

The byte offsets below were produced by compiling those headers with
tools/vega20_pptable_offsets.c (offsetof), not counted by hand.

Independent cross-check (2026-12-28): upp (github.com/sibradzic/upp, commit
3db7f14, GPL-3.0) generates its own ctypes layout from the kernel headers in
src/upp/atom_gen/vega20_pptable.py. All 29 offsets used here, and the 1730-byte
table size, match it. upp also finds the table through the master data
table's PowerPlayInfo entry, as find_powerplay() does. No upp code is used.

This reads clocks, PCIe link levels and power/thermal limits. It says
nothing about Resizable BAR, which is not part of this table.
"""
from __future__ import annotations

from typing import Any

from vbios_inspect.parse import parse_atom_header, u16

POWERPLAYINFO_INDEX = 15
TABLE_REVISION_VEGA20 = 11
TABLE_SIZE = 1730  # sizeof(ATOM_Vega20_POWERPLAYTABLE)

# offsetof(ATOM_Vega20_POWERPLAYTABLE, ...), Linux v6.18
OFF = {
    "ucTableRevision": 4,
    "usTableSize": 5,
    "ulGoldenPPID": 7,
    "ulGoldenRevision": 11,
    "usFormatID": 15,
    "ulPlatformCaps": 17,
    "ucThermalControllerType": 21,
    "usSmallPowerLimit1": 22,
    "usSmallPowerLimit2": 24,
    "usBoostPowerLimit": 26,
    "usODTurboPowerLimit": 28,
    "usODPowerSavePowerLimit": 30,
    "usSoftwareShutdownTemp": 32,
    "od8.ODSettingsMax": 208,
    "od8.ODSettingsMin": 336,
    "smc.Version": 474,
    "smc.SocketPowerLimitAc0": 486,
    "smc.SocketPowerLimitDc": 502,
    "smc.TdcLimitSoc": 506,
    "smc.TdcLimitGfx": 510,
    "smc.TedgeLimit": 514,
    "smc.ThotspotLimit": 516,
    "smc.ThbmLimit": 518,
    "smc.FreqTableGfx": 826,
    "smc.FreqTableUclk": 922,
    "smc.PcieGenSpeed": 1074,
    "smc.PcieLaneCount": 1076,
    "smc.LclkFreq": 1078,
    "smc.FanMaximumRpm": 1114,
}
NUM_GFXCLK_DPM_LEVELS = 16
NUM_UCLK_DPM_LEVELS = 4
NUM_LINK_LEVELS = 2
# enum ATOM_VEGA20_ODSETTING_ID
OD_GFXCLKFMAX, OD_GFXCLKFMIN, OD_UCLKFMAX, OD_POWERPERCENTAGE = 0, 1, 8, 9
PCIE_GEN = {0: 1, 1: 2, 2: 3, 3: 4}
PCIE_GTS = {0: "2.5GT/s", 1: "5.0GT/s", 2: "8.0GT/s", 3: "16.0GT/s"}
PCIE_WIDTH = {1: 1, 2: 2, 3: 4, 4: 8, 5: 12, 6: 16}


def u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "little")


def find_powerplay(rom: bytes) -> tuple[int | None, str | None]:
    """Return (offset of the PowerPlay table, None) or (None, reason)."""
    atom = parse_atom_header(rom)
    if atom is None:
        return None, "no AtomBIOS ROM header"
    master = atom["master_data_table"]
    entry = master + 4 + 2 * POWERPLAYINFO_INDEX
    if master == 0 or entry + 2 > len(rom):
        return None, f"master data table offset 0x{master:x} is outside the image"
    table = u16(rom, entry)
    if table == 0 or table + TABLE_SIZE > len(rom):
        return None, f"powerplayinfo offset 0x{table:x} is missing or the table would run past the image"
    return table, None


def levels(rom: bytes, offset: int, count: int) -> list[int]:
    return [u16(rom, offset + 2 * i) for i in range(count)]


def parse_powerplay(rom: bytes) -> dict[str, Any]:
    table, reason = find_powerplay(rom)
    if table is None:
        return {"found": False, "reason": reason}
    t = table
    format_revision = rom[t + 2]
    info: dict[str, Any] = {
        "found": True,
        "offset": t,
        "structure_size": u16(rom, t),
        "format_revision": format_revision,
        "content_revision": rom[t + 3],
        "vega20_layout": format_revision >= TABLE_REVISION_VEGA20,
    }
    if not info["vega20_layout"]:
        info["reason"] = f"format_revision {format_revision} < {TABLE_REVISION_VEGA20}: not a Vega 20 table"
        return info
    gen = [rom[t + OFF["smc.PcieGenSpeed"] + i] for i in range(NUM_LINK_LEVELS)]
    width = [rom[t + OFF["smc.PcieLaneCount"] + i] for i in range(NUM_LINK_LEVELS)]
    gfx = [f for f in levels(rom, t + OFF["smc.FreqTableGfx"], NUM_GFXCLK_DPM_LEVELS) if f]
    uclk = [f for f in levels(rom, t + OFF["smc.FreqTableUclk"], NUM_UCLK_DPM_LEVELS) if f]
    od_max = [u32(rom, t + OFF["od8.ODSettingsMax"] + 4 * i) for i in range(32)]
    od_min = [u32(rom, t + OFF["od8.ODSettingsMin"] + 4 * i) for i in range(32)]
    info.update({
        "table_size": u16(rom, t + OFF["usTableSize"]),
        "golden_pp_id": f"0x{u32(rom, t + OFF['ulGoldenPPID']):08x}",
        "golden_revision": u32(rom, t + OFF["ulGoldenRevision"]),
        "platform_caps": f"0x{u32(rom, t + OFF['ulPlatformCaps']):08x}",
        "smu_pptable_version": u32(rom, t + OFF["smc.Version"]),
        "pcie_link_levels": [
            {"gen": PCIE_GEN.get(g), "speed": PCIE_GTS.get(g, f"unknown({g})"),
             "width": PCIE_WIDTH.get(w), "lclk_mhz": u16(rom, t + OFF["smc.LclkFreq"] + 2 * i)}
            for i, (g, w) in enumerate(zip(gen, width))
        ],
        "max_pcie_gen": max((PCIE_GEN[g] for g in gen if g in PCIE_GEN), default=None),
        "socket_power_limit_ac0_w": u16(rom, t + OFF["smc.SocketPowerLimitAc0"]),
        "socket_power_limit_dc_w": u16(rom, t + OFF["smc.SocketPowerLimitDc"]),
        "tdc_limit_gfx_a": u16(rom, t + OFF["smc.TdcLimitGfx"]),
        "tdc_limit_soc_a": u16(rom, t + OFF["smc.TdcLimitSoc"]),
        "temperature_limits_c": {
            "edge": u16(rom, t + OFF["smc.TedgeLimit"]),
            "hotspot": u16(rom, t + OFF["smc.ThotspotLimit"]),
            "hbm": u16(rom, t + OFF["smc.ThbmLimit"]),
            "software_shutdown": u16(rom, t + OFF["usSoftwareShutdownTemp"]),
        },
        "gfxclk_levels_mhz": gfx,
        "uclk_levels_mhz": uclk,
        "overdrive_limits": {
            "gfxclk_mhz": [od_min[OD_GFXCLKFMIN], od_max[OD_GFXCLKFMAX]],
            "uclk_max_mhz": od_max[OD_UCLKFMAX],
            "power_percentage_max": od_max[OD_POWERPERCENTAGE],
        },
        "fan_max_rpm": u16(rom, t + OFF["smc.FanMaximumRpm"]),
    })
    return info


def compare_with_reference(powerplay: dict[str, Any], known: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Compare parsed values with the reference table's columns.

    The mapping of the gist's "power cap" to SocketPowerLimitAc0 and of its
    "max PCIe Gen" to the highest PcieGenSpeed level is an assumption until it
    is confirmed on a real ROM, so differences are reported, not enforced.
    """
    if not known or not powerplay.get("vega20_layout"):
        return []
    rows = []
    for name, parsed, expected in (
        ("max_pcie_gen", powerplay.get("max_pcie_gen"), known.get("max_pcie_gen")),
        ("power_cap_w", powerplay.get("socket_power_limit_ac0_w"), known.get("power_cap_w")),
    ):
        if expected is not None:
            rows.append({"field": name, "parsed": parsed, "reference": expected, "agrees": parsed == expected})
    return rows
