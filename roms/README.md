# roms/

VBIOS ROM images and their provenance record, `manifest.json`. Nothing else
belongs here, so the tooling can be split out or published without the ROMs.

These images are AMD's proprietary firmware and this repository is public,
so the ROM files themselves stay in your local checkout: `.gitignore`
excludes `roms/*.rom`, and CI fails if one is committed anyway. Only
`manifest.json` (provenance and hashes, no firmware) is committed.

- Locally, with the ROMs present: `python3 -m vbios_inspect verify` checks
  every file in full.
- In CI, without them: `python3 -m vbios_inspect verify --allow-missing`
  checks each entry's fields and known answers.

## Adding a ROM

1. Copy the file here under a plain name, e.g. `274474.rom` (TechPowerUp ID).
2. Add an entry to `manifest.json`:

   ```json
   {
     "file": "274474.rom",
     "source": {"site": "TechPowerUp VGA BIOS Collection", "id": "274474",
                "url": "https://www.techpowerup.com/vgabios/274474/274474"},
     "part_number": "113-D1631700-111",
     "version": "016.004.000.056.013522",
     "sha256": "<sha256sum of the file>",
     "size_bytes": 1048576,
     "downloaded": "YYYY-MM-DD",
     "card": "AMD MI50 32 GB (2020)",
     "resizable_bar": true,
     "bar0": "32 GiB",
     "notes": "optional"
   }
   ```

   `python3 -m vbios_inspect parse roms/274474.rom` prints the part number,
   version, size and SHA-256 to copy in.
3. Run `python3 -m vbios_inspect verify`. It fails on:
   - an unlisted file or a missing one;
   - a size or SHA-256 mismatch (a swapped or corrupted file);
   - a part number or version that differs from the file;
   - a missing provenance field;
   - a known answer (Resizable BAR, BAR0, version, TechPowerUp ID) that
     contradicts `reference/known-vbios.json`.

The SHA-256 is taken from the file when it is added; the source publishes no
checksums. From then on CI holds the file to that value.
