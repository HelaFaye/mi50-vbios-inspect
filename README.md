# mi50-vbios-inspect

Read-only inspection of AMD Vega 20 (MI50 / MI60 / Radeon Pro VII) VBIOS ROM
images, with a provenance-checked ROM set. Companion to
[mi50-arm](https://github.com/HelaFaye/mi50-arm), where the RK3588 needs a
VBIOS with Resizable BAR so BAR0 can be shrunk to 256 MiB.

## Layout

- `vbios_inspect/`: ROM structure parser (`parse.py`), Vega 20 PowerPlay
  parser (`powerplay.py`), manifest checker (`manifest.py`), the shared model
  every front-end uses (`inventory.py`: ROM list and comparison), CLI
  (`cli.py`), terminal UI (`tui.py`, curses) and optional Qt UI (`gui.py`).
- `tools/vega20_pptable_offsets.c`: regenerates the PowerPlay offsets from
  the Linux amdgpu headers.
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
python3 -m vbios_inspect tui                     # browse and compare in a terminal (curses; --dump prints text)
python3 -m vbios_inspect gui                     # the same in a Qt window (pip install -r requirements-gui.txt)
python3 -m vbios_inspect verify                  # every ROM against roms/manifest.json
python3 -m unittest discover -s tests -t .
```

Python 3.10+, standard library only, except the optional Qt UI, which needs
PyQt6 (GPL-3.0; versions pinned in `requirements-gui.txt`).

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
