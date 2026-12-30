# ROM set: PowerPlay values agree with the reference table (2026-12-28)

**Command:** `python3 -m vbios_inspect parse roms/<file>` (via `vbios_inspect.cli.describe`)
at commit `d52cada`, PowerPlay offsets from the Linux v6.18 amdgpu headers.
**Kind:** inference from the ROM files. Nothing was flashed or run on a card.
The V420 details are in `2026-12-28-v420-powerplay.md`.

## Distinct images

Five files, three distinct images: `276180.rom` and `278241.rom` (TechPowerUp)
and `32G_UEFI.rom` (Reddit r/LocalLLaMA comment `n1xdg6r`) are byte-identical,
SHA-256 `d750545c…5e261`.

| Image | PCIR device | AtomBIOS subsystem | Images | Max PCIe (levels) | `SocketPowerLimitAc0` | Top GFX / UCLK |
| --- | --- | --- | --- | --- | --- | --- |
| `113-D1631711-100` (275395) | 0x66a1 | 0x1002:0x0834 | legacy only | Gen 4 (Gen1 x16, Gen4 x16) | 225 W | 1725 / 1000 MHz |
| `113-D163A1XT-045` (276180 = 278241 = 32G_UEFI) | 0x66a3 | 0x106b:0x0201 | legacy + EFI | Gen 3 (Gen1 x16, Gen3 x16) | 300 W | 1730 / 1000 MHz |
| `113-D1640200-043` (V420) | 0x66a0 | 0x1002:0x081e | legacy + EFI | Gen 4 (Gen1 x16, Gen4 x16) | 178 W | 1800 / 1000 MHz |

## Against the reference table (evilJazz gist, revision 24)

All three images agree with the gist on max PCIe Gen (4 / 3 / 4), power cap
(225 / 300 / 178 W) and max SCLK / MCLK (1725 / 1730 / 1800, all 1000 MHz).
They also agree on UEFI: the gist lists `113-D1631711-100` as legacy only, and
that image is the only one without an EFI image.

Three distinct images now support the assumed mapping of "max PCIe Gen" and
"power cap" to the highest PCIe link level and `SocketPowerLimitAc0`. Whether
to enforce the comparison in `verify` is a separate decision; it remains
report-only for now.

## Open

- Both images with an EFI part have an EFI PCI checksum byte that doesn't sum
  to zero (V420 and Pro VII); the legacy images' checksums are valid. Likely
  normal for AMD's signed EFI images; unresolved.
- `113-D1631700-111` (TechPowerUp 274474), the recommended MI50 compute image,
  had not been checked yet; see `2026-12-30-274474-powerplay.md`.
- Resizable BAR support is not visible in any file; it remains the reference
  table's answer until confirmed on a flashed card.
