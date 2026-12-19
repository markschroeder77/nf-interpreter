//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//

// ESP32-specific MCUboot configuration overrides for nanoFramework.
//
// This header is included AFTER mcuboot_config.h to apply ESP32-specific
// configuration values that differ from the generic defaults.
//
// Upgrade strategy: MCUBOOT_SWAP_USING_MOVE
//   Both slots reside in internal SPI flash.
//   No dedicated scratch area is required — MCUboot moves sectors within the
//   flash address space during a swap.
//
// Write alignment: 4 bytes for MCUboot trailer/status and resume boundaries;
// unencrypted raw flash writes accept any byte offset and length. Encrypted
// writes require 16-byte alignment on the original ESP32.

#ifndef MCUBOOT_ESP32_CONFIG_H
#define MCUBOOT_ESP32_CONFIG_H

// Internal SPI flash sector size for all ESP32 variants.
// ESP-IDF erases in units of 4 kB regardless of the physical flash chip.
// MCUboot uses this for sector enumeration in flash_area_get_sectors().
#define MCUBOOT_ESP32_FLASH_SECTOR_SIZE (4 * 1024U)

// Image header size is MCUBOOT_HEADER_SIZE from mcuboot_config.h (Kconfig
// CONFIG_NF_MCUBOOT_HEADER_SIZE; default 0x200, ESP32 uses 0x1000), and must
// match mcusign's --header-size. Do not define a second header-size constant
// here: the 0x20 value belongs to the Espressif loader's own
// esp_image_load_header_t, not to nanoFramework's standard MCUboot envelope.

#endif // MCUBOOT_ESP32_CONFIG_H
