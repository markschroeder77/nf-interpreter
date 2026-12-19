# MCUboot Flash Layout — esp32 (Xtensa LX6, original)

MCUboot replaces the ESP-IDF second-stage bootloader. The partition table selects the MCUboot variant CSV.

> **Status:** only the 4 MB layout has been through the layout validator
> (`MCUboot/tools/esp32_layout.py`) and has a generated C header. The other sizes
> below still reflect the original draft and must be validated before use.
>
> **Boot-tested and reconciled:** MCUboot boots nanoCLR with Image 0 primary
> MCUboot slot base `0x2F000` / size `0x181000` (header sector at `0x2F000`,
> app partition `clr_0` starts at `0x30000`) and secondary slot base `0x1B0000`
> / size `0x181000`. Header size is `0x1000`; move-swap reserves a two-sector
> (8 KiB) trailer plus one 4 KiB padding sector, giving usable sizes `0x17E000`
> for Image 0 and `0x5A000` for Image 1. The generated header, runtime flash
> map, session limits and flash planner use these values. See
> `MCUboot/docs/esp32-ifu-port.md`.

## 4 MB layout (validated)

Source of truth: `partitions_nanoclr_mcuboot_4mb.csv`.
Generated constants: `MCUboot/port/esp32/mcuboot_layout_esp32_4mb.h`.

| Range / partition | Type | Subtype | Offset | Size | Purpose |
|-------------------|------|---------|--------|------|---------|
| bootloader | — | — | 0x001000 | 124 KiB max | MCUboot, ends before the partition table |
| partition table | — | — | 0x020000 | 4 KiB | generated from the CSV |
| nvs | data | nvs | 0x021000 | 24 KiB | ESP-IDF NVS |
| phy_init | data | phy | 0x027000 | 4 KiB | RF calibration |
| *unused* | — | — | 0x028000 | 32 KiB | reserved gap before the primary slot |
| clr_0 | app | ota_0 | 0x030000 | 1536 KiB | Image 0 primary — running nanoCLR |
| clr_1 | app | ota_1 | 0x1B0000 | 1536 KiB | Image 0 secondary — nanoCLR staging |
| *unused* | — | — | 0x330000 | 64 KiB | gap that keeps config at 0x340000 |
| config | data | littlefs | 0x340000 | 24 KiB | network, certificates, user configuration |
| deploy_0 | data | 0x84 | 0x346000 | 372 KiB | Image 1 primary — running deployment |
| deploy_1 | data | 0x84 | 0x3A3000 | 372 KiB | Image 1 secondary — deployment staging |

### MCUboot slot geometry

The ESP-IDF partition entries do not equal the MCUboot slots for Image 0. The
CSV documents these values as `CONFIG_ESP_*` comments; the layout generator
parses them and a unit test checks them against
`MCUboot/port/esp32/bootloader.conf`.

| MCUboot slot | Base | Physical size | ESP-IDF partition | Header |
|--------------|------|---------------|-------------------|--------|
| Image 0 primary | 0x02F000 | 0x181000 (1540 KiB) | clr_0 @ 0x030000, 0x180000 | header sector at 0x02F000, app payload starts at 0x030000 |
| Image 0 secondary | 0x1B0000 | 0x181000 (1540 KiB) | clr_1 @ 0x1B0000, 0x180000 | header at start; slot extends one sector past the partition |
| Image 1 primary | 0x346000 | 0x05D000 (372 KiB) | deploy_0 @ 0x346000, 0x05D000 | inside partition |
| Image 1 secondary | 0x3A3000 | 0x05D000 (372 KiB) | deploy_1 @ 0x3A3000, 0x05D000 | inside partition |

The ESP-IDF app image must start on a 64 KiB boundary. Keeping `clr_0` at
`0x30000` therefore puts the 4 KiB MCUboot header for Image 0 primary in the
preceding sector at `0x2F000`.

The partition labels are **`clr_0`, `clr_1`, `deploy_0`, `deploy_1`**. The runtime
flash backend and the partition CSV must use the same names. `clr_0`/`clr_1` are used
instead of `primary`/`secondary` because ESP-IDF's partition generator treats those as
reserved subtype names and warns about them. App partitions must also be 64 KiB aligned,
which is why the slots are 1536 KiB and a 64 KiB gap remains before config.

### Why NVS, PHY and the slots moved

The original draft placed `nvs` at `0x9000` and `phy_init` at `0xF000` while also
reserving up to `0x20000` for MCUboot. That is impossible: a bootloader image over 32 KiB
would overwrite NVS and PHY, and a partition table at `0x10000` splits the reserved area
in two. The largest contiguous bootloader area with the table at `0x10000` was only
60 KiB, which is too tight for a bootloader with MCUboot, ECDSA verification, the ESP
image loader and swap support.

The partition table now sits at `0x20000`, immediately after a **124 KiB** MCUboot area at
`0x1000..0x20000`. NVS and PHY occupy the gap between the table and the primary slot.
The nanoCLR slots shrink from 1600 KiB to 1536 KiB each to pay for the larger bootloader
area and keep both app slots 64 KiB aligned. The `config` partition at `0x340000` and both
deployment slots are **unchanged**.

`CONFIG_BOOTLOADER_OFFSET_IN_FLASH=0x1000` and
`CONFIG_PARTITION_TABLE_OFFSET=0x20000` are required.

**Migration impact:** the first flash of this layout invalidates the old NVS and PHY
contents. Back up the whole flash first, then re-provision RF calibration/NVS as needed.
The `config` LittleFS partition at `0x340000` is not overwritten by flashing the
bootloader, partition table and app slots.

### Bootloader size budget

MCUboot must fit in **124 KiB** (`0x1000..0x20000`) including its ESP image header and
checksum. If the built bootloader is larger, the layout must be redesigned again; it
must not be flashed across the partition table, NVS or PHY.

### Slot capacities and trailer reservation

MCUboot swap-using-move keeps its swap status in a sector-aligned trailer at the
end of every slot. With `MCUBOOT_MAX_IMG_SECTORS=386` and 4-byte write alignment,
`boot_trailer_sz()` is 4680 bytes, which occupies **two 4 KiB sectors (8 KiB)**.
`app_max_size()` also reserves **one 4 KiB padding sector**. None of those twelve
KiB may be written as image data.

| Image | Slot | MCUboot physical slot | Usable (`--slot-size`) | Trailer + padding |
|-------|------|-----------------------|------------------------|-------------------|
| 0 — nanoCLR | clr_0 | 1540 KiB (`0x181000`) | 1528 KiB (`0x17E000`) | 8 KiB + 4 KiB |
| 0 — nanoCLR | clr_1 | 1540 KiB (`0x181000`) | 1528 KiB (`0x17E000`) | 8 KiB + 4 KiB |
| 1 — deployment | deploy_0 | 372 KiB (`0x05D000`) | 360 KiB (`0x05A000`) | 8 KiB + 4 KiB |
| 1 — deployment | deploy_1 | 372 KiB (`0x05D000`) | 360 KiB (`0x05A000`) | 8 KiB + 4 KiB |

The MCUboot header, padding and TLV/signature area are part of the usable size, so the
payload limit is smaller still. Sign nanoCLR with `--slot-size 0x17E000` and deployments
with `--slot-size 0x5A000` (368640 bytes). Signing with the physical slot size silently
accepts images that cannot be installed. The generated header exposes these values as
`NF_MCUBOOT_SLOT_*_USABLE_SIZE`, and the deployment block-storage region stops before
the padding and trailer.

## Image handling

- **Image 0 (nanoCLR):** MCUboot validates the outer, standard MCUboot image, then loads
  and starts the ESP-IDF application payload. nanoCLR always executes from Image 0 primary.
- **Image 1 (deployment):** MCUboot validates and swaps data only; it never jumps to it.
  nanoCLR reads the active deployment from Image 1 primary (`deploy_0`). Both deployment
  slots carry a standard MCUboot envelope because the runtime and Wire Protocol work with
  that format.
- **Debug builds:** primary-slot validation of Image 1 can be disabled so Wire Protocol can
  write a raw deployment. **RTM builds:** validation is enabled and all deployment changes
  use signed images.

## Other sizes — not yet validated

The 2, 8 and 16 MB CSV drafts still have the original layout and may have the same
NVS/bootloader overlap or an unexpected scratch partition. Treat them as templates until
they pass `esp32_layout.py` and have generated headers.

| File | Flash | Draft strategy | Draft slots | Draft deploy_0+1 each | Validated |
|------|-------|----------------|-------------|------------------------|-----------|
| `partitions_nanoclr_mcuboot_2mb.csv` | 2 MB | overwrite-only | 2 × 768 KiB | 212 KiB | no |
| `partitions_nanoclr_mcuboot_4mb.csv` | 4 MB | swap-using-move | 2 × 1536 KiB | 372 KiB | **yes** |
| `partitions_nanoclr_mcuboot_8mb.csv` | 8 MB | swap-using-move | 2 × 2048 KiB | ~1.9 MiB | no |
| `partitions_nanoclr_mcuboot_16mb.csv` | 16 MB | swap-using-move | 2 × 2048 KiB | ~5.9 MiB | no |

## Regenerating the 4 MB header

```powershell
python MCUboot/tools/esp32_layout.py `
  targets/ESP32/_IDF/esp32/partitions_nanoclr_mcuboot_4mb.csv `
  -o MCUboot/port/esp32/mcuboot_layout_esp32_4mb.h
```

Run the tool's tests after changing a CSV:

```powershell
python -m unittest MCUboot.tools.test_esp32_layout -v
```
