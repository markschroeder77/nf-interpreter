# MCUboot Flash Layout — esp32 (Xtensa LX6, original)

MCUboot replaces the ESP-IDF second-stage bootloader. The partition table selects the MCUboot variant CSV.

> **Status:** only the 4 MB layout has been through the layout validator
> (`MCUboot/tools/esp32_layout.py`) and has a generated C header. The other sizes
> below still reflect the original draft and must be validated before use.
>
> **Boot-tested update:** MCUboot boots nanoCLR with Image 0 primary base
> `0x2F000` / size `0x181000` and secondary base `0x1B0000` / size `0x181000`,
> header size `0x1000` and two 4 KiB trailer sectors. The partition table still
> starts `clr_0` at `0x30000` (64 KiB aligned) and `clr_1` at `0x1B0000`.
> See `MCUboot/docs/esp32-ifu-port.md`; the table below and the generated
> runtime header still need reconciliation to that boot-tested layout.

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

MCUboot swap-using-move stores its swap status in the last 4 KiB sector of every slot.
That sector is reserved and must not be written as image data.

| Image | Slot | Physical | Usable (`--slot-size`) | Reserved trailer |
|-------|------|----------|------------------------|------------------|
| 0 — nanoCLR | clr_0 | 1536 KiB | 1532 KiB | last 4 KiB |
| 0 — nanoCLR | clr_1 | 1536 KiB | 1532 KiB | last 4 KiB |
| 1 — deployment | deploy_0 | 372 KiB | 368 KiB | last 4 KiB |
| 1 — deployment | deploy_1 | 372 KiB | 368 KiB | last 4 KiB |

The MCUboot header, padding and TLV/signature area are part of the usable size, so the
payload limit is smaller still. Sign deployment images with
`--slot-size 376832` (368 KiB); signing with the physical 372 KiB silently accepts images
that cannot be installed. The generated header exposes these values as
`NF_MCUBOOT_SLOT_*_USABLE_SIZE` and the deployment block-storage region stops before the
trailer.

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
