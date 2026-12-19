# ESP32 In-Field Update port — design and bring-up status

Target: classic ESP32-D0WDQ6 **revision 1.0**, 4 MB flash, ESP-IDF **5.5.6**.
Goal: support `nanoFramework.Runtime.InFieldUpdate` (deployment first, then
paired nanoCLR + deployment updates) without changing the managed library.

## Architecture

- MCUboot replaces the ESP-IDF second-stage bootloader at `0x1000`.
- Image 0 is nanoCLR. MCUboot validates, swaps and starts it. nanoCLR always
  executes from Image 0 primary (`clr_0`).
- Image 1 is the deployment. MCUboot only validates and swaps it; it never
  executes it. nanoCLR reads the active deployment from Image 1 primary
  (`deploy_0`); Image 1 secondary (`deploy_1`) is staging only.
- Both images use the standard MCUboot header/TLV envelope expected by the
  managed IFU library and `mcusign`.
- The payload of Image 0 is a normal ESP-IDF application image. The ESP32
  bootloader must validate the outer MCUboot envelope and then start the inner
  ESP-IDF app. It must not require a second, Espressif-specific load header.
- Swap strategy is **using move**. The MCUboot trailer is sector-aligned;
  with `MCUBOOT_MAX_IMG_SECTORS=386` it occupies two 4 KiB sectors, and
  move-swap's `app_max_size()` also reserves one 4 KiB padding sector.
- The nanoCLR side and the bootloader use separate flash backends:
  nanoCLR uses raw `esp_flash` I/O after validating the flashed ESP-IDF
  partition entries, while the bootloader uses low-level flash APIs before
  ESP-IDF starts. Slot addresses come from one generated layout header.
  Raw flash I/O is needed because an MCUboot slot includes sectors outside its
  ESP-IDF partition (the Image 0 primary header sector before `clr_0` and the
  trailer sectors past `clr_1`).

### Flash layout (4 MB)

The draft layout was not flashable as written: NVS at `0x9000` and PHY at
`0xF000` sat inside the range reserved for MCUboot, and the partition table at
`0x10000` split that range. The corrected layout reserves 124 KiB for MCUboot,
moves the partition table to `0x20000`, and shrinks each nanoCLR slot to
1536 KiB. ESP-IDF requires app partitions to be 64 KiB aligned, so the second
slot cannot start at `0x1B8000`; a 64 KiB gap is left before config so the
config and deployment offsets remain unchanged.

| Range / partition | Offset | Size |
|-------------------|--------|------|
| MCUboot | 0x001000 | 0x01F000 (124 KiB max) |
| partition table | 0x020000 | 0x001000 |
| nvs | 0x021000 | 0x006000 |
| phy_init | 0x027000 | 0x001000 |
| gap | 0x028000 | 0x008000 |
| clr_0 (Image 0) | 0x030000 | 0x180000 (1536 KiB) |
| clr_1 (Image 0) | 0x1B0000 | 0x180000 |
| gap | 0x330000 | 0x010000 |
| config (LittleFS) | 0x340000 | 0x006000 |
| deploy_0 (Image 1) | 0x346000 | 0x05D000 (372 KiB) |
| deploy_1 (Image 1) | 0x3A3000 | 0x05D000 |

Generated layout: `MCUboot/port/esp32/mcuboot_layout_esp32_4mb.h`.
Validation/generation tool: `MCUboot/tools/esp32_layout.py`.

**Initial migration warning:** NVS and PHY move, so their previous contents are
lost when the new partition table is flashed. Back up the full flash first.
The config partition at `0x340000` is not overwritten.

## Why not the upstream Espressif MCUboot port as-is

Checked against upstream MCUboot `v2.5.0` and `v2.4.0`:

- **`v2.5.0` requires ESP-IDF 6.0.0.** Its standalone build rejects IDF 5.5.6
  and references 31 source/include paths that do not exist in 5.5.6.
- **`v2.4.0` is the practical base for IDF 5.5.6.** It still uses the IDF 5.x
  component layout; only a few path/name drifts and the exact version check
  need patching.
- **Upstream's app loader is not compatible with a normal ESP-IDF app.** It
  expects an `esp_image_load_header_t` (magic `0xace637d3`) with one contiguous
  IRAM range, one DRAM range and I/O mapping performed by the application. A
  standard `mcusign`-signed nanoCLR contains an ESP-IDF image (magic `0xE9`,
  multiple segments) and relies on the bootloader to map DROM/IROM.
- **Upstream assumes ESP32 revision 3 / ECO3.** For revision 1.0, the
  `sdkconfig.h` revision defaults and `ESP_MIN_REVISION` need a deliberate
  override. Hardware secure boot/flash encryption paths should stay disabled
  on this board during bring-up.
- Upstream's 4 MB example layout does not match nanoFramework's slots.

Recommended bootloader path (implemented below):

1. Base the bootloader scaffolding on MCUboot `v2.4.0` `boot/espressif`,
   back-ported to IDF 5.5.6 and revision 1.0.
2. Keep MCUboot bootutil, ECDSA/tinycrypt and the flash backend for
   verification and moving swaps.
3. Replace the upstream app loader with an IDF 5.5.6 standard-image loader
   that maps DROM/IROM, copies RAM segments and enters the existing nanoCLR
   application from `slot + MCUboot header size`.
4. Confirm the bootloader fits in **124 KiB** before proceeding. If it does
   not, the layout must be redesigned, not flashed across NVS.

The v2.4.0 Espressif port now builds against IDF 5.5.6 with the compatibility
patch and a standard ESP-IDF application loader. `start_cpu0_image()` constructs
a one-entry bootloader state pointing at `slot + ih_hdr_size` and calls IDF's
`bootloader_utility_load_boot_image()`, so the normal ESP-IDF image in the
MCUboot payload is loaded, mapped and entered. Flash encryption is disabled.

Build the binary with:

```powershell
MCUboot/port/esp32/bootloader/build_bootloader.ps1 `
  -IdfPath <esp-idf-5.5.6> -IdfToolsPath <espressif-tools>
```

It produces `build/mcuboot_bootloader/mcuboot_esp32.bin` (41,216 bytes,
`0xa100`, well below the 124 KiB ceiling), built with minimum chip revision 1.

### Hardware bring-up status — MCUboot boots nanoCLR

The bootloader, partition table and signed nanoCLR were backed up and flashed
on the revision-1.0 board. MCUboot validates the ECDSA-signed image, loads the
ESP-IDF application using `bootloader_utility_load_boot_image()` and starts
nanoCLR. `nanoff --listdevices` reports `ESP32_REV0_MCUBOOT @ COM3` after the
boot completes.

Bring-up fixes that made this work:

- Matched the v2.4 linker memory map to IDF 5.5 (`dram_seg` must stay clear of
  the ROM stack; DRAM/IROM use the IDF 5.5 regions).
- Caught `.dram1.*` sections as DRAM data; leaving them out produced an
  unaligned segment that the ROM loader could not boot.
- Reduced `MCUBOOT_MAX_IMG_SECTORS` to 386 to fit the trailer in two sectors
  and avoid a DRAM overflow.
- Gave Image 1 its own size (`CONFIG_ESP_IMAGE1_SIZE=0x5D000`); the upstream
  port reused Image 0's size and read past the end of flash.
- Made the boot decision single-image (`boot_go_for_image_id(..., 0)`) and
  initialised boot state in that API. Image 1 is not required for booting.
- **Image 0 header placement:** the ESP32 MMU page size is 64 KiB. A standard
  ESP-IDF image only loads when its physical start is 64 KiB aligned. The
  bootloader therefore places the 0x1000-byte MCUboot header in the sector
  before the app partition:
  - Image 0 primary MCUboot slot: base `0x2F000`, size `0x181000`
  - Image 0 secondary MCUboot slot: base `0x1B0000`, size `0x181000`
  - partition `clr_0` stays at `0x30000` (application starts at the 64 KiB
    boundary after the header sector), partition size `0x180000`
  - signer header size is `0x1000`; usable signer size is `0x17E000`
    (physical 0x181000 minus 2-sector trailer and 1-sector primary padding).
- The watchdog is set to 30 s because software SHA-256 validation of the
  1.5 MB image takes about 9 s on this bootloader build.
- A 64 KiB aligned app currently also needs DAC disabled in the MCUboot
  defconfig to stay under the usable image size.

**Reconciled layout metadata:** `mcuboot_layout_esp32_4mb.h` now specifies
both the MCUboot slot base/size and the ESP-IDF partition offset/size:

- Image 0 primary MCUboot slot base `0x2F000`, size `0x181000`; partition
  `clr_0` at `0x30000`, size `0x180000`; header sector `0x1000`.
- Image 0 secondary MCUboot slot base `0x1B0000`, size `0x181000`; partition
  `clr_1` at `0x1B0000`, size `0x180000`.
- Image 1 primary/secondary MCUboot slots match `deploy_0`/`deploy_1`
  (`0x346000`/`0x3A3000`, size `0x5D000`).
- Trailer reservation is two 4 KiB sectors (`0x2000`) plus one 4 KiB padding
  sector (`0x1000`), giving usable signer sizes **`0x17E000`** (1528 KiB) for
  Image 0 and **`0x5A000`** (360 KiB) for Image 1.

The runtime flash map uses the MCUboot slot geometry and validates the flashed
ESP-IDF partition entries separately; the flash planner flashes the signed CLR
at `0x2F000` and enforces the usable limits above.

## Implemented on the `feature/esp32-ifu` branch

- Validated 4 MB MCUboot partition CSV with non-overlapping bootloader,
  partition table, NVS/PHY and slots.
- Layout generator and unit tests; generated C header with MCUboot slot base
  addresses and sizes, ESP-IDF partition offsets/sizes, and usable slot sizes.
  MCUboot slot base configuration is documented in the CSV and checked against
  `MCUboot/port/esp32/bootloader.conf` by a unit test.
- Host-side test harness for the runtime flash backend with ESP-IDF stubs
  (`MCUboot/tools/host_tests/esp32_flash_map`); passes with MSVC C11 `/W4 /WX`.
- Bench flash planner (`MCUboot/tools/esp32_flash_plan.py`) that checks artifact
  sizes/MCUboot magic and prints an esptool command that leaves NVS, PHY and
  config untouched.
- Production nanoCLR flash backend (`MCUboot/port/esp32/flash_map_esp32.c`)
  that validates the flashed partition table entries against the generated
  layout and performs slot read/write/erase through raw `esp_flash`, exercising
  bounds checks, sector enumeration and encrypted-write alignment.
- Runtime integration into the ESP32 build via `FindMCUboot` and
  `targets/ESP32/_nanoCLR/CMakeLists.txt` (disabled for normal builds).
- FreeRTOS implementation of session locking and the deployment confirmation
  watchdog (`esp_timer`, resets via `esp_restart` on expiry).
- Startup trailer snapshot in `app_main`; session registry reset on CLR
  init/uninit.
- ESP32 block storage uses `clr_0` / `deploy_0` and exposes only the usable
  deployment area, so Wire Protocol and debugger writes cannot erase the
  MCUboot trailer or padding sector.
- Fixed move-swap usable-size accounting: `Ifu_UsableSize()` now subtracts the
  two-sector trailer and one padding sector from the generated layout, and TLV
  parsing is bounded to the usable area.
- Dedicated `ESP32_REV0_MCUBOOT` defconfig/preset and IDF sdkconfig with the
  MCUboot layout, offsets and IFU API. Other ESP32 presets are unchanged.
- Automatic signing of the ESP-IDF application image into
  `nanoCLR.signed.bin` after the IDF build. The unsigned `nanoCLR.bin` starts
  with the ESP image header `0xE9`; the signed image starts with the MCUboot
  header and carries the complete ESP-IDF image as its payload at the chosen
  header offset.

## Build verification on the host

With ESP-IDF 5.5.6 and the ESP32 toolchain installed locally, the
`ESP32_REV0_MCUBOOT` preset configures and builds. The current debug nanoCLR
signed image is 1561878 bytes (`0x17d516`), leaving `0xaea` bytes below the
usable Image 0 slot of `0x17E000` (1528 KiB). That is tight: the full default
API set leaves less than 1% physical slot headroom. A production target should
disable unused APIs or keep a representative app size check in CI.

Generated signed image verification: bytes at offset 0 are `3D B8 F3 96`
(MCUboot magic) and bytes at offset `0x1000` are `E9 ...` (the unchanged
ESP-IDF application header).

## Not implemented yet

- Flashing script and documented restore procedure as a supported tool.
- Deployment IFU hardware tests: `GetImageList`/`GetStatus`, staged deployment
  update, reboot/confirm, rollback on failure.
- CLR + deployment paired-update testing (`RequestUpdate`).
- Production-size/signing cleanup and reducing the ~9 s verification time.
- Serial recovery (SMP/mcumgr) as a later extra.

## Next steps

1. Test deployment-only IFU end to end: status/image list, start/resume/write/
   complete, reboot into testing, confirm, and failure/rollback paths.
2. Test paired CLR + deployment updates and confirmation timeout.
3. Pair the bootloader build into the repository/CI and run the failure-mode
   test sequence.
