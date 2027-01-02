"""Terminal UI (curses, standard library) over the shared inventory model.

Read-only. Keys: Up/Down or j/k move, Enter opens a ROM, Space marks up to two
ROMs, c compares the marked pair (or the selected ROM with the one marked),
r reloads, Esc or Backspace goes back, q quits. PgUp/PgDn scroll long pages.

The screen logic (App) only needs an object with getmaxyx, erase, addnstr,
refresh and getch, so tests drive it with a fake screen; curses is imported
only by run().
"""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any, Callable

from vbios_inspect.cli import LIST_COLUMNS, format_compare, list_rows
from vbios_inspect.integrations import ToolResult, ToolStatus, discover_tools, run_tool
from vbios_inspect.inventory import compare, describe, load_inventory

KEY_UP, KEY_DOWN, KEY_PPAGE, KEY_NPAGE, KEY_ENTER, KEY_BACKSPACE = (
    259, 258, 339, 338, 343, 263)  # curses key codes, fixed across platforms
ENTER_KEYS = {10, 13, KEY_ENTER}
BACK_KEYS = {27, 127, 8, KEY_BACKSPACE}
FOOTER = {
    "list": "Up/Down move  Enter open  u UPP  a AtomDis  Space mark  c compare  q quit",
    "detail": "Up/Down scroll  u UPP  a AtomDis  Esc back  q quit",
    "compare": "Up/Down scroll  Esc back  q quit",
    "tool": "Up/Down scroll  Esc back  q quit"
}
REF_NOTE = "ReBAR and BAR0 are the reference table's answers, not read from the files."


def table_lines(rows: list[dict[str, str]]) -> tuple[str, list[str]]:
    widths = {k: max([len(t)] + [len(r[k]) for r in rows]) for k, t in LIST_COLUMNS}
    header = "    " + "  ".join(t.ljust(widths[k]) for k, t in LIST_COLUMNS)
    body = ["  ".join(r[k].ljust(widths[k]) for k, _ in LIST_COLUMNS) for r in rows]
    return header.rstrip(), body


def _v(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(str(x) for x in value) or "-"
    return str(value)


def detail_lines(record: dict[str, Any], info: dict[str, Any] | None) -> list[str]:
    src = record.get("source") or {}
    lines = [
        f"File:            {record['file']}",
        f"Card:            {_v(record.get('card'))}",
        f"Source:          {_v(src.get('site'))} {_v(src.get('id'))}",
        f"Downloaded:      {_v(record.get('downloaded'))}",
        f"Manifest SHA-256 {_v(record.get('manifest_sha256'))}",
        "",
        "Reference table (not read from the file)",
        f"  Resizable BAR: {_v(record.get('ref_resizable_bar'))}",
        f"  BAR0:          {_v(record.get('ref_bar0'))}",
    ]
    if record.get("notes"):
        lines += ["", "Notes"] + textwrap.wrap(record["notes"], 76, initial_indent="  ", subsequent_indent="  ")
    if not record.get("present"):
        lines += ["", "The ROM file is not present in this checkout."]
        return lines
    if record.get("same_as"):
        lines += ["", f"Byte-identical to {record['same_as']}."]
    lines += ["", f"SHA-256 matches manifest: {_v(record.get('sha256_matches'))}"]
    if info is None:
        return lines
    atom = info.get("atom_header") or {}
    lines += [
        "",
        "File",
        f"  Part number:   {_v(info.get('part_number'))}",
        f"  Version:       {_v(info.get('version'))}",
        f"  Build date:    {_v(info.get('build_date'))}",
        f"  Size:          {info.get('size_bytes')} bytes",
        f"  Subsystem:     {_v(atom.get('subsystem_vendor'))}:{_v(atom.get('subsystem_id'))}",
        "  Images:",
    ]
    for img in info.get("images", []):
        pcir = img.get("pcir") or {}
        lines.append(f"    @{img['offset']:#x} {pcir.get('code_type', '?')}, device {pcir.get('device', '?')}, "
                     f"{img['length_bytes']} bytes, checksum {'ok' if img.get('checksum_ok') else 'not zero'}")
    pp = info.get("powerplay") or {}
    lines += ["", "PowerPlay"]
    if not pp.get("found"):
        lines.append("  not found")
        return lines + atom_lines(info.get("atom") or {})
    links = ", ".join(f"Gen{l['gen']} x{l['width']}" for l in pp.get("pcie_link_levels", []))
    temps = pp.get("temperature_limits_c") or {}
    lines += [
        f"  PCIe link levels:  {links or '-'}",
        f"  Power AC / DC:     {_v(pp.get('socket_power_limit_ac0_w'))} / {_v(pp.get('socket_power_limit_dc_w'))} W",
        f"  TDC GFX / SOC:     {_v(pp.get('tdc_limit_gfx_a'))} / {_v(pp.get('tdc_limit_soc_a'))} A",
        f"  GFX clock levels:  {_v(pp.get('gfxclk_levels_mhz'))} MHz",
        f"  Memory clock:      {_v(pp.get('uclk_levels_mhz'))} MHz",
        f"  Temperatures:      " + ", ".join(f"{k} {v}" for k, v in temps.items()) + " C",
        f"  Golden PP ID:      {_v(pp.get('golden_pp_id'))} rev {_v(pp.get('golden_revision'))}",
    ]
    for item in info.get("reference_comparison") or []:
        lines.append(f"  vs reference {item['field']}: parsed {item['parsed']}, reference {item['reference']}"
                     f" ({'agrees' if item['agrees'] else 'DIFFERS'})")
    return lines + atom_lines(info.get("atom") or {})


def atom_lines(atom: dict[str, Any]) -> list[str]:
    header = atom.get("rom_header") or {}
    if not header.get("found"):
        return ["", "AtomBIOS", "  ROM header not found"]
    data = atom.get("data_tables") or {}
    command = atom.get("command_tables") or {}
    lines = [
        "",
        "AtomBIOS",
        f"  Config file:       {_v(header.get('config_filename'))}",
        f"  Boot message:      {_v(header.get('bootup_message'))}",
        f"  CRC block:         {_v(header.get('crc_block_value'))} at {header['crc_block_offset']:#x}"
        if header.get("crc_block_offset") else "  CRC block:         -",
        f"  Data tables:       {len(data.get('tables', []))} of 35 present (list rev {_v(data.get('revision'))})",
    ]
    names = [f"{t['name']}({t['revision']})" for t in data.get("tables", [])]
    lines += textwrap.wrap(", ".join(names), 76, initial_indent="    ", subsequent_indent="    ")
    lines.append(f"  Command tables:    {len(command.get('tables', []))} of 81 present")
    fw = atom.get("firmware_info") or {}
    lines += ["", "Firmware info"]
    if not fw.get("found"):
        lines.append("  not found")
    elif not fw.get("decoded"):
        lines.append(f"  revision {fw.get('revision')} (layout not decoded)")
    else:
        lines += [
            f"  Revision:          {fw['revision']}, firmware {fw['firmware_revision']}",
            f"  Boot clocks:       GFX {fw['bootup_sclk_mhz']:g} MHz, memory {fw['bootup_mclk_mhz']:g} MHz",
            f"  Boot voltages:     VDDC {fw['bootup_vddc_mv']}, VDDCI {fw['bootup_vddci_mv']}, "
            f"MVDDC {fw['bootup_mvddc_mv']}, VDDGFX {fw['bootup_vddgfx_mv']} mV",
            f"  Capabilities:      {fw['firmware_capability']} {', '.join(fw['capabilities']) or '(none named)'}",
        ]
        if fw.get("unknown_capability_bits"):
            lines.append(f"    bits not named in atomfirmware.h: {fw['unknown_capability_bits']}")
        lines.append(f"  Cooling:           {fw['cooling']}, memory module id {fw['mem_module_id']}")
    psp = atom.get("psp_directory") or {}
    lines += ["", "PSP directory (structure only; no signature is checked)"]
    if not psp.get("found"):
        lines.append("  not found")
        return lines
    if psp.get("error"):
        lines.append(f"  at {psp['offset']:#x}: {psp['error']}")
        return lines
    lines.append(f"  At {psp['offset']:#x}: {psp['entry_count']} entries, checksum "
                 f"{'ok' if psp['checksum_ok'] else 'MISMATCH'} ({psp['checksum_stored']})")
    lines.append("    #  type    size   address  observed")
    for e in psp.get("entries", []):
        where = f"@{e['address']:#x}" if e["in_rom"] else "outside ROM"
        lines.append(f"    {e['index']:2d} {e['type']} {e['size']:#7x} {where:>9}"
                     + (f"  {'; '.join(e['hints'])}" if e["hints"] else ""))
    ev = atom.get("signing_evidence") or {}
    lines += [
        "  Signing evidence (observations, not verified):",
        f"    $PS1 firmware headers: {ev.get('psp_firmware_headers', 0)}, "
        f"signature-sized blocks: {ev.get('signature_sized_blocks', 0)}, "
        f"key-like blocks: {ev.get('key_like_blocks', 0)}",
        f"    PCI ROM image covered by an entry: {_v(ev.get('image_covered_by_entry'))}",
    ]
    return lines


class App:
    """State machine for the inventory, detail, comparison and tool views."""

    def __init__(
        self,
        roms_dir: Path,
        loader: Callable[[Path], list[dict[str, Any]]] = load_inventory,
        tool_detector: Callable[[], tuple[ToolStatus, ...]] = lambda: discover_tools(probe_versions=False),
        tool_runner: Callable[[str, Path], ToolResult] = run_tool,
    ) -> None:
        self.roms_dir = roms_dir
        self.loader = loader
        self.tool_runner = tool_runner
        self.tools = {tool.tool_id: tool for tool in tool_detector()}
        self.view = "list"
        self.selected = 0
        self.scroll = 0
        self.marked: list[int] = []
        self.page: list[str] = []
        self.message = ""
        self.reload()

    def reload(self) -> None:
        self.records = self.loader(self.roms_dir)
        self.rows = list_rows(self.records)
        self.selected = min(self.selected, max(0, len(self.records) - 1))
        self.marked = [i for i in self.marked if i < len(self.records)]

    def _rom(self, index: int) -> bytes:
        return Path(self.records[index]["path"]).read_bytes()

    def open_detail(self) -> None:
        if not self.records:
            return
        record = self.records[self.selected]
        info = describe(self._rom(self.selected)) if record["present"] else None
        self.page = detail_lines(record, info)
        self.view, self.scroll = "detail", 0

    def open_compare(self) -> None:
        pair = list(self.marked)
        if len(pair) == 1 and self.selected not in pair:
            pair.append(self.selected)
        if len(pair) != 2:
            self.message = "Mark two ROMs with Space (or one, then select another) to compare."
            return
        missing = [self.records[i]["file"] for i in pair if not self.records[i]["present"]]
        if missing:
            self.message = f"Not present in this checkout: {', '.join(missing)}"
            return
        a, b = pair
        result = compare(self._rom(a), self._rom(b))
        self.page = [f"{self.records[a]['file']}  vs  {self.records[b]['file']}", ""] + \
            format_compare(result).splitlines()
        self.view, self.scroll = "compare", 0

    def open_tool(self, tool_id: str) -> None:
        if not self.records or not self.records[self.selected]["present"]:
            self.message = "Select a present ROM before running an external analyzer."
            return
        tool = self.tools.get(tool_id)
        if tool is None or not tool.available:
            self.message = tool.note if tool else f"Unknown tool: {tool_id}"
            return
        rom_path = Path(self.records[self.selected]["path"])
        self.page = [f"Running {tool.label} on {rom_path}..."]
        self.view, self.scroll = "tool", 0
        result = self.tool_runner(tool_id, rom_path)
        status = "PASS" if result.success else "FAIL"
        self.page = [f"{tool.label}: {status}", f"ROM: {rom_path}", ""]
        self.page.extend((result.output or "The tool returned no output.").splitlines())
        if result.error:
            self.page.extend(["", f"Error: {result.error}"])
        if result.returncode is not None:
            self.page.extend(["", f"Exit status: {result.returncode}"])

    def handle(self, key: int) -> bool:
        """Apply one key press. Returns False when the app should exit."""
        self.message = ""
        if key in (ord("q"), ord("Q")):
            return False
        if self.view == "list":
            if key in (KEY_UP, ord("k")):
                self.selected = max(0, self.selected - 1)
            elif key in (KEY_DOWN, ord("j")):
                self.selected = min(len(self.records) - 1, self.selected + 1)
            elif key in ENTER_KEYS:
                self.open_detail()
            elif key in (ord("u"), ord("U")):
                self.open_tool("upp")
            elif key in (ord("a"), ord("A")):
                self.open_tool("atomdis")
            elif key == ord(" "):
                if self.selected in self.marked:
                    self.marked.remove(self.selected)
                else:
                    self.marked = (self.marked + [self.selected])[-2:]
            elif key in (ord("c"), ord("C")):
                self.open_compare()
            elif key in (ord("r"), ord("R")):
                self.reload()
                self.message = "Reloaded."
            return True
        if self.view == "detail" and key in (ord("u"), ord("U")):
            self.open_tool("upp")
        elif self.view == "detail" and key in (ord("a"), ord("A")):
            self.open_tool("atomdis")
        elif key in BACK_KEYS:
            self.view, self.scroll = "list", 0
        elif key in (KEY_UP, ord("k")):
            self.scroll = max(0, self.scroll - 1)
        elif key in (KEY_DOWN, ord("j")):
            self.scroll += 1
        elif key == KEY_PPAGE:
            self.scroll = max(0, self.scroll - 10)
        elif key == KEY_NPAGE:
            self.scroll += 10
        return True

    def lines(self, height: int) -> list[str]:
        """The full screen as text rows, top to bottom."""
        body_height = max(1, height - 3)
        title = f"MI50 VBIOS inspect  |  {self.roms_dir}  |  read-only"
        if self.view == "list":
            header, body = table_lines(self.rows)
            body = [("> " if i == self.selected else "  ") + ("* " if i in self.marked else "  ") + line
                    for i, line in enumerate(body)]
            start = max(0, self.selected - body_height + 2)
            shown = [header] + body[start:start + body_height - 2] + [REF_NOTE]
        else:
            self.scroll = min(self.scroll, max(0, len(self.page) - body_height))
            shown = self.page[self.scroll:self.scroll + body_height]
        shown += [""] * (body_height - len(shown))
        return [line.rstrip() for line in [title] + shown + [self.message, FOOTER[self.view]]]

    def draw(self, screen: Any) -> None:
        height, width = screen.getmaxyx()
        screen.erase()
        for y, text in enumerate(self.lines(height)[:height]):
            try:
                screen.addnstr(y, 0, text, max(0, width - 1))
            except Exception:  # curses raises on the bottom-right cell
                pass
        screen.refresh()


def loop(screen: Any, app: App) -> None:
    while True:
        app.draw(screen)
        if not app.handle(screen.getch()):
            return


def run(roms_dir: Path) -> int:
    import curses  # not available on every platform; only the TUI needs it

    app = App(roms_dir)

    def main(screen: Any) -> None:
        curses.curs_set(0)
        screen.keypad(True)
        loop(screen, app)

    curses.wrapper(main)
    return 0


def dump(roms_dir: Path, height: int = 40) -> str:
    """The list screen as plain text, for scripts and checks without a terminal."""
    return "\n".join(App(roms_dir).lines(height))


__all__ = ["App", "detail_lines", "dump", "loop", "run", "table_lines"]
