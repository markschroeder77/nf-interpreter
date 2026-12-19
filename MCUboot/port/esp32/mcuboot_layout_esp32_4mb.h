//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//
// GENERATED FILE - DO NOT EDIT.
// Source: targets/ESP32/_IDF/esp32/partitions_nanoclr_mcuboot_4mb.csv
// Generator: MCUboot/tools/esp32_layout.py
//

#ifndef NF_MCUBOOT_LAYOUT_ESP32_4MB_H
#define NF_MCUBOOT_LAYOUT_ESP32_4MB_H

// Flash layout shared by the MCUboot bootloader and the nanoCLR runtime port.
// MCUboot move-swap reserves the last 4096-byte sector of every slot for its
// trailer.  *USABLE_SIZE is the value to pass to mcusign as --slot-size; it is
// NOT the physical partition size.  The image header and TLV are part of that
// usable area.

#define NF_MCUBOOT_FLASH_SIZE 0x00400000U
#define NF_MCUBOOT_BOOTLOADER_OFFSET 0x00001000U
#define NF_MCUBOOT_PARTITION_TABLE_OFFSET 0x00020000U
#define NF_MCUBOOT_FLASH_SECTOR_SIZE 0x00001000U
#define NF_MCUBOOT_SLOT_TRAILER_SIZE 0x00001000U

#define NF_MCUBOOT_PARTITION_LABEL_IMG0_PRI "primary"
#define NF_MCUBOOT_PARTITION_LABEL_IMG0_SEC "secondary"
#define NF_MCUBOOT_PARTITION_LABEL_IMG1_PRI "deploy_0"
#define NF_MCUBOOT_PARTITION_LABEL_IMG1_SEC "deploy_1"

#define NF_MCUBOOT_SLOT_IMG0_PRI_OFF 0x00030000U
#define NF_MCUBOOT_SLOT_IMG0_PRI_SIZE 0x00188000U
#define NF_MCUBOOT_SLOT_IMG0_PRI_USABLE_SIZE (NF_MCUBOOT_SLOT_IMG0_PRI_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE)
// 1601536 bytes usable per slot (1564 KiB), including header and TLV.

#define NF_MCUBOOT_SLOT_IMG0_SEC_OFF 0x001B8000U
#define NF_MCUBOOT_SLOT_IMG0_SEC_SIZE 0x00188000U
#define NF_MCUBOOT_SLOT_IMG0_SEC_USABLE_SIZE (NF_MCUBOOT_SLOT_IMG0_SEC_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE)
// 1601536 bytes usable per slot (1564 KiB), including header and TLV.

#define NF_MCUBOOT_SLOT_IMG1_PRI_OFF 0x00346000U
#define NF_MCUBOOT_SLOT_IMG1_PRI_SIZE 0x0005D000U
#define NF_MCUBOOT_SLOT_IMG1_PRI_USABLE_SIZE (NF_MCUBOOT_SLOT_IMG1_PRI_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE)
// 376832 bytes usable per slot (368 KiB), including header and TLV.

#define NF_MCUBOOT_SLOT_IMG1_SEC_OFF 0x003A3000U
#define NF_MCUBOOT_SLOT_IMG1_SEC_SIZE 0x0005D000U
#define NF_MCUBOOT_SLOT_IMG1_SEC_USABLE_SIZE (NF_MCUBOOT_SLOT_IMG1_SEC_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE)
// 376832 bytes usable per slot (368 KiB), including header and TLV.

#endif // NF_MCUBOOT_LAYOUT_ESP32_4MB_H
