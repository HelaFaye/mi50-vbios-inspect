# mi50-vbios-inspect

Read-only inspection of AMD Vega 20 (MI50 / MI60 / Radeon Pro VII) VBIOS ROM
images, with a provenance-checked ROM set. Companion to
[mi50-arm](https://github.com/HelaFaye/mi50-arm), where the RK3588 needs a
VBIOS with Resizable BAR so BAR0 can be shrunk to 256 MiB.

## Layout

- `vbios_inspect/`: ROM structure parser (`parse.py`), Vega 20 PowerPlay
  parser (`powerplay.py`), AtomBIOS tables, firmware info and PSP directory
  (`atomtables.py`), manifest checker (`manifest.py`), the shared model
  every front-end uses (`inventory.py`: ROM list and comparison), CLI
  (`cli.py`), ncurses TUI (`tui.py`), and optional PySide6 desktop UI (`gui.py`).
- `tools/vega20_pptable_offsets.c` and `tools/atom_table_offsets.c`:
  regenerate the PowerPlay and AtomBIOS layouts from the Linux amdgpu headers.
- `reference/known-vbios.json`: the community comparison's VBIOS table
  ([gist](https://gist.github.com/evilJazz/14a4c82a67f2c52a6bb5f9cea02f5e13)),
  used to cross-check each ROM's known answer.
- `roms/`: `manifest.json` (provenance, committed) plus local, git-ignored
  ROM images. See `roms/README.md`.
- `findings/`: derived results, kept apart from the ROMs.
- `tests/`: synthetic ROMs only.

## Use

```bash
python3 -m vbios_inspect parse roms/274474.rom   # structure, identity, PowerPlay limits
python3 -m vbios_inspect list                    # one line per manifest ROM (--json for all fields)
python3 -m vbios_inspect compare roms/274474.rom roms/275395.rom   # how two images differ (--json)
python3 -m vbios_inspect tui                     # ncurses browser; --dump prints text
python3 -m vbios_inspect gui                     # PySide6 desktop UI (pip install -r requirements-gui.txt)
python3 -m vbios_inspect tools                   # detect optional UPP / AtomDis analyzers
python3 -m vbios_inspect external upp ROM.rom    # read-only PowerPlay analysis with UPP
python3 -m vbios_inspect external atomdis ROM.rom # read-only AtomBIOS analysis with AtomDis
python3 -m vbios_inspect verify                  # every ROM against roms/manifest.json
python3 -m unittest discover -s tests -t .
```

Python 3.10+, standard library only, except the optional PySide6 desktop UI,
which is pinned in `requirements-gui.txt`. The ncurses TUI remains standard-library
only. PySide6 is available under LGPLv3, GPLv2/GPLv3 or commercial licensing;
any distributed build must document and satisfy the selected licensing path.

## Optional external analyzers

The shared inventory/parser remains authoritative and works without external
tools. The ncurses TUI and PySide6 desktop UI detect UPP and AtomDis independently
and expose only the analyzer actions available on the host:

- **UPP** extracts a temporary PowerPlay table from the selected ROM and dumps
  its decoded values. The temporary table is deleted when the analysis ends.
- **AtomDis** runs its read-only ROM identity (`i`) and table-list (`l`) commands.

No UPP `set`, `undump`, or ROM `inject` operation is exposed. No AtomDis output
path or hardware-writing command is exposed. Adapters invoke executables without
a shell and apply a timeout. Nothing is vendored or imported from the external
projects.

Install UPP with its upstream instructions or set `MI50_UPP_EXECUTABLE` to its
executable path. Build AtomDis separately and put `atomdis` on `PATH`, or set
`MI50_ATOMDIS_EXECUTABLE`. Run `python -m vbios_inspect tools` to see discovery
status. The TUI accepts `u` for UPP and `a` for AtomDis from the ROM list/detail
view; the desktop UI has an External tools tab.

## What the parser can and can't tell

It reads documented structures:
- the PCI expansion ROM header and images (legacy and EFI);
- the PCIR data, with per-image checksums;
- the AtomBIOS ROM header that the Linux amdgpu driver also reads;
- the part number, version and build date strings.

It also reads the Vega 20 PowerPlay table, using the layouts in Linux v6.18:
- PCIe link levels (generation and width);
- socket power and TDC limits, and temperature limits;
- GFX and memory clock levels;
- overdrive ranges.

It also reads, using Linux v6.18 `atomfirmware.h`:
- the AtomBIOS ROM header's config file name, boot message and CRC block;
- which of the 35 data tables and 81 command tables are present, with revisions;
- the firmware info table: boot clocks and voltages, cooling, and the
  firmware capability flags (bits the header doesn't name are listed as such).

And the PSP directory the ROM header points to, using the layout and
Fletcher-32 checksum of coreboot's `amdfwtool` (tag 25.12):
- each entry's type, size and address, with its checksum checked;
- observations per entry, such as an AMD PSP firmware header (`$PS1`), an
  entry that covers the PCI ROM image, or a block of RSA signature or AMD
  public key size.

Those are signs of AMD signing, reported as `signing_evidence` with
`verified: false`. Nothing here checks a signature: AMD's keys and the rules
for what each signature covers are not public, and the GPU entry types are
undocumented, so they stay numeric.

`parse` compares the highest PCIe generation and the AC power limit with the
reference table's "max PCIe Gen" and "power cap" columns. Differences are
reported, not enforced, until a real ROM confirms that mapping.

It does **not** decide whether an image enables Resizable BAR or which BAR
sizes it offers. That setting sits in undocumented, signed AMD data, and the
MI50 RSA-checks the VBIOS at start-up, so modified images don't run. The known
answer comes from `reference/known-vbios.json`, and is confirmed only by
flashing the image and reading the card's own capability, e.g. with mi50-arm's
`mi50-vbios-identify`.

## Rules

- ROM files only in `roms/`, each with a complete `manifest.json` entry.
- The repository is public: ROM files stay local (`roms/*.rom` is
  git-ignored), and CI fails if one is committed. The manifest is committed.
- CI reads ROMs from the checkout only; nothing is downloaded.
