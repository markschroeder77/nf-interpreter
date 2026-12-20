//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//

// MCUboot flash_area_* porting layer for the ESP32 nanoCLR runtime.
//
// This backend is compiled into nanoCLR, not into the MCUboot bootloader. The
// bootloader runs before ESP-IDF storage is available and uses its own
// low-level flash backend; both backends consume the same generated layout
// header so their slot addresses and sizes cannot drift.
//
// All four slots live in internal SPI flash. The ESP-IDF partition table is
// still validated at flash_area_open(), but slot I/O uses the raw flash API:
// an MCUboot slot may include sectors outside its ESP-IDF partition (for
// example the Image 0 primary header sector before clr_0 and the trailer
// sectors past clr_1). MCUboot move-swap reserves the final 8 KiB (two
// sectors) of each slot for its trailer and app_max_size() also reserves one
// padding sector, so the usable image size is 12 KiB below the physical slot.

#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_flash.h"
#include "esp_flash_encrypt.h"
#include "esp_flash_internal.h"
#include "esp_partition.h"

#include <mcuboot_config/mcuboot_config.h>

#if defined(NF_MCUBOOT_LAYOUT_HEADER)
#include NF_MCUBOOT_LAYOUT_HEADER
#else
#include "mcuboot_layout_esp32_4mb.h"
#endif

#include "flash_map_backend/flash_map_backend.h"
#include "sysflash/sysflash.h"

#define FLASH_AREA_TABLE_COUNT (sizeof(s_flash_areas) / sizeof(s_flash_areas[0]))

typedef struct
{
    struct flash_area base;
    esp_partition_type_t partition_type;
    esp_partition_subtype_t partition_subtype;
    const char *partition_label;
    // ESP-IDF partition table entry for this slot. The MCUboot slot may
    // include sectors outside the partition, so only its offset/size are
    // validated here; slot I/O uses base.fa_off/base.fa_size.
    uint32_t partition_off;
    uint32_t partition_size;
    const esp_partition_t *partition;
} nf_esp32_flash_area_t;

static nf_esp32_flash_area_t s_flash_areas[] = {
    {
        .base = {.fa_id = FLASH_AREA_IMAGE_0_PRIMARY,
                 .fa_device_id = FLASH_DEVICE_INTERNAL_FLASH,
                 .fa_off = NF_MCUBOOT_SLOT_IMG0_PRI_OFF,
                 .fa_size = NF_MCUBOOT_SLOT_IMG0_PRI_SIZE},
        .partition_type = ESP_PARTITION_TYPE_APP,
        .partition_subtype = ESP_PARTITION_SUBTYPE_APP_OTA_0,
        .partition_label = NF_MCUBOOT_PARTITION_LABEL_IMG0_PRI,
        .partition_off = NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_OFF,
        .partition_size = NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_SIZE,
    },
    {
        .base = {.fa_id = FLASH_AREA_IMAGE_0_SECONDARY,
                 .fa_device_id = FLASH_DEVICE_INTERNAL_FLASH,
                 .fa_off = NF_MCUBOOT_SLOT_IMG0_SEC_OFF,
                 .fa_size = NF_MCUBOOT_SLOT_IMG0_SEC_SIZE},
        .partition_type = ESP_PARTITION_TYPE_APP,
        .partition_subtype = ESP_PARTITION_SUBTYPE_APP_OTA_1,
        .partition_label = NF_MCUBOOT_PARTITION_LABEL_IMG0_SEC,
        .partition_off = NF_MCUBOOT_SLOT_IMG0_SEC_PARTITION_OFF,
        .partition_size = NF_MCUBOOT_SLOT_IMG0_SEC_PARTITION_SIZE,
    },
    {
        .base = {.fa_id = FLASH_AREA_IMAGE_1_PRIMARY,
                 .fa_device_id = FLASH_DEVICE_INTERNAL_FLASH,
                 .fa_off = NF_MCUBOOT_SLOT_IMG1_PRI_OFF,
                 .fa_size = NF_MCUBOOT_SLOT_IMG1_PRI_SIZE},
        .partition_type = ESP_PARTITION_TYPE_DATA,
        .partition_subtype = (esp_partition_subtype_t)0x84,
        .partition_label = NF_MCUBOOT_PARTITION_LABEL_IMG1_PRI,
        .partition_off = NF_MCUBOOT_SLOT_IMG1_PRI_PARTITION_OFF,
        .partition_size = NF_MCUBOOT_SLOT_IMG1_PRI_PARTITION_SIZE,
    },
    {
        .base = {.fa_id = FLASH_AREA_IMAGE_1_SECONDARY,
                 .fa_device_id = FLASH_DEVICE_INTERNAL_FLASH,
                 .fa_off = NF_MCUBOOT_SLOT_IMG1_SEC_OFF,
                 .fa_size = NF_MCUBOOT_SLOT_IMG1_SEC_SIZE},
        .partition_type = ESP_PARTITION_TYPE_DATA,
        .partition_subtype = (esp_partition_subtype_t)0x84,
        .partition_label = NF_MCUBOOT_PARTITION_LABEL_IMG1_SEC,
        .partition_off = NF_MCUBOOT_SLOT_IMG1_SEC_PARTITION_OFF,
        .partition_size = NF_MCUBOOT_SLOT_IMG1_SEC_PARTITION_SIZE,
    },
};

static_assert(
    NF_MCUBOOT_SLOT_IMG0_PRI_SIZE == NF_MCUBOOT_SLOT_IMG0_SEC_SIZE,
    "MCUboot move-swap requires equal Image 0 slot sizes");
static_assert(
    NF_MCUBOOT_SLOT_IMG1_PRI_SIZE == NF_MCUBOOT_SLOT_IMG1_SEC_SIZE,
    "MCUboot move-swap requires equal Image 1 slot sizes");
static_assert(
    NF_MCUBOOT_SLOT_IMG0_PRI_SIZE / NF_MCUBOOT_FLASH_SECTOR_SIZE <= MCUBOOT_MAX_IMG_SECTORS,
    "Image 0 slot sector count exceeds MCUBOOT_MAX_IMG_SECTORS");
static_assert(
    NF_MCUBOOT_SLOT_IMG0_PRI_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0 &&
        NF_MCUBOOT_SLOT_IMG0_SEC_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0 &&
        NF_MCUBOOT_SLOT_IMG1_PRI_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0 &&
        NF_MCUBOOT_SLOT_IMG1_SEC_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0,
    "all MCUboot slots must be a whole number of flash sectors");
static_assert(
    NF_MCUBOOT_SLOT_TRAILER_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0 &&
        NF_MCUBOOT_SLOT_PADDING_SIZE % NF_MCUBOOT_FLASH_SECTOR_SIZE == 0,
    "the generated layout must reserve whole sectors for the move-swap trailer and padding");
static_assert(
    NF_MCUBOOT_SLOT_IMG0_PRI_USABLE_SIZE == NF_MCUBOOT_SLOT_IMG0_SEC_USABLE_SIZE &&
        NF_MCUBOOT_SLOT_IMG1_PRI_USABLE_SIZE == NF_MCUBOOT_SLOT_IMG1_SEC_USABLE_SIZE,
    "swap-using-move requires equal usable slot sizes per image");
static_assert(
    NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_OFF >= NF_MCUBOOT_SLOT_IMG0_PRI_OFF &&
        NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_OFF + NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_SIZE <=
            NF_MCUBOOT_SLOT_IMG0_PRI_OFF + NF_MCUBOOT_SLOT_IMG0_PRI_SIZE &&
        NF_MCUBOOT_SLOT_IMG0_SEC_PARTITION_OFF >= NF_MCUBOOT_SLOT_IMG0_SEC_OFF &&
        NF_MCUBOOT_SLOT_IMG0_SEC_PARTITION_OFF + NF_MCUBOOT_SLOT_IMG0_SEC_PARTITION_SIZE <=
            NF_MCUBOOT_SLOT_IMG0_SEC_OFF + NF_MCUBOOT_SLOT_IMG0_SEC_SIZE,
    "Image 0 MCUboot slots must contain their ESP-IDF partitions");

static bool flash_area_is_internal(const struct flash_area *area)
{
    return area != NULL && area->fa_device_id == FLASH_DEVICE_INTERNAL_FLASH;
}

static bool flash_area_range_is_valid(const struct flash_area *area, uint32_t off, uint32_t len)
{
    return flash_area_is_internal(area) && off <= area->fa_size && len <= area->fa_size - off;
}

static nf_esp32_flash_area_t *area_from_public(const struct flash_area *area)
{
    if (!flash_area_is_internal(area))
    {
        return NULL;
    }

    for (uint32_t i = 0; i < FLASH_AREA_TABLE_COUNT; i++)
    {
        if (&s_flash_areas[i].base == area)
        {
            return &s_flash_areas[i];
        }
    }

    return NULL;
}

static const esp_partition_t *resolve_partition(nf_esp32_flash_area_t *area)
{
    if (area->partition == NULL)
    {
        const esp_partition_t *partition =
            esp_partition_find_first(area->partition_type, area->partition_subtype, area->partition_label);

        if (partition == NULL)
        {
            return NULL;
        }

        // The compiled-in layout and the flashed partition table must describe
        // the same partition. Refuse to operate on a partition table built
        // from another CSV.
        if (partition->address != area->partition_off || partition->size != area->partition_size)
        {
            return NULL;
        }

        area->partition = partition;
    }

    return area->partition;
}

static bool flash_area_is_erased_sector_aligned(uint32_t value)
{
    return (value % NF_MCUBOOT_FLASH_SECTOR_SIZE) == 0;
}

// ESP-IDF's esp_flash_write/esp_flash_erase_region protect the currently
// running app partition against accidental self-overwrite (and abort() when
// CONFIG_SPI_FLASH_DANGEROUS_WRITE_ABORTS is set). The MCUboot Image 0 primary
// trailer sits at the end of clr_0, the running app partition, so confirming
// nanoCLR (boot_set_confirmed_multi(0) -> boot_write_image_ok) needs the
// low-level flash API while this check is temporarily relaxed. The ranges
// written here are validated against the generated MCUboot layout first.
static void flash_area_set_running_app_protection(bool protect)
{
    (void)esp_flash_set_dangerous_write_protection(esp_flash_default_chip, protect);
}

int flash_area_open(uint8_t id, const struct flash_area **area_outp)
{
    if (area_outp == NULL)
    {
        return -EINVAL;
    }

    for (uint32_t i = 0; i < FLASH_AREA_TABLE_COUNT; i++)
    {
        if (s_flash_areas[i].base.fa_id != id)
        {
            continue;
        }

        if (resolve_partition(&s_flash_areas[i]) == NULL)
        {
            return -ENOENT;
        }

        *area_outp = &s_flash_areas[i].base;
        return 0;
    }

    return -ENOENT;
}

void flash_area_close(const struct flash_area *area)
{
    (void)area;
}

int flash_area_read(const struct flash_area *area, uint32_t off, void *dst, uint32_t len)
{
    if (dst == NULL && len != 0)
    {
        return -EINVAL;
    }

    if (!flash_area_range_is_valid(area, off, len))
    {
        return -EINVAL;
    }

    nf_esp32_flash_area_t *internal_area = area_from_public(area);
    if (internal_area == NULL)
    {
        return -EINVAL;
    }

    if (resolve_partition(internal_area) == NULL)
    {
        return -ENOENT;
    }

    if (len == 0)
    {
        return 0;
    }

    return esp_flash_read(NULL, dst, internal_area->base.fa_off + off, len) == ESP_OK ? 0 : -EIO;
}

int flash_area_write(const struct flash_area *area, uint32_t off, const void *src, uint32_t len)
{
    if (src == NULL && len != 0)
    {
        return -EINVAL;
    }

    if (!flash_area_range_is_valid(area, off, len))
    {
        return -EINVAL;
    }

    // Unencrypted esp_flash_write accepts any offset and length. On-chip flash
    // encryption requires 16-byte aligned encrypted writes on the original ESP32.
    if (esp_flash_encryption_enabled() && ((off % 16U) != 0 || (len % 16U) != 0))
    {
        return -EINVAL;
    }

    nf_esp32_flash_area_t *internal_area = area_from_public(area);
    if (internal_area == NULL)
    {
        return -EINVAL;
    }

    if (resolve_partition(internal_area) == NULL)
    {
        return -ENOENT;
    }

    if (len == 0)
    {
        return 0;
    }

    uint32_t address = internal_area->base.fa_off + off;
    flash_area_set_running_app_protection(false);
    esp_err_t rc = esp_flash_encryption_enabled()
                       ? esp_flash_write_encrypted(NULL, address, src, len)
                       : esp_flash_write(NULL, src, address, len);
    flash_area_set_running_app_protection(true);

    return rc == ESP_OK ? 0 : -EIO;
}

int flash_area_erase(const struct flash_area *area, uint32_t off, uint32_t len)
{
    if (!flash_area_range_is_valid(area, off, len))
    {
        return -EINVAL;
    }

    if (!flash_area_is_erased_sector_aligned(off) || !flash_area_is_erased_sector_aligned(len))
    {
        return -EINVAL;
    }

    nf_esp32_flash_area_t *internal_area = area_from_public(area);
    if (internal_area == NULL)
    {
        return -EINVAL;
    }

    if (resolve_partition(internal_area) == NULL)
    {
        return -ENOENT;
    }

    // Erase one sector at a time so the watchdog can be fed during a slot-wide
    // erase (a 1600 KiB slot contains 400 sectors).
    flash_area_set_running_app_protection(false);

    while (len != 0)
    {
        if (esp_flash_erase_region(NULL, internal_area->base.fa_off + off, NF_MCUBOOT_FLASH_SECTOR_SIZE) != ESP_OK)
        {
            flash_area_set_running_app_protection(true);
            return -EIO;
        }

        off += NF_MCUBOOT_FLASH_SECTOR_SIZE;
        len -= NF_MCUBOOT_FLASH_SECTOR_SIZE;
        MCUBOOT_WATCHDOG_FEED();
    }

    flash_area_set_running_app_protection(true);

    return 0;
}

uint32_t flash_area_align(const struct flash_area *area)
{
    if (!flash_area_is_internal(area))
    {
        return 1U;
    }

    // Raw flash writes require 16-byte alignment for encrypted writes on the
    // original ESP32. Unencrypted internal flash is programmed in 4-byte words.
    return esp_flash_encryption_enabled() ? 16U : 4U;
}

uint8_t flash_area_erased_val(const struct flash_area *area)
{
    (void)area;
    return 0xFFU;
}

static const nf_esp32_flash_area_t *find_area_by_id(uint8_t id)
{
    for (uint32_t i = 0; i < FLASH_AREA_TABLE_COUNT; i++)
    {
        if (s_flash_areas[i].base.fa_id == id)
        {
            return &s_flash_areas[i];
        }
    }

    return NULL;
}

int flash_area_get_sectors(int fa_id, uint32_t *count, struct flash_sector *sectors)
{
    if (count == NULL || (sectors == NULL && *count != 0))
    {
        return -EINVAL;
    }

    const nf_esp32_flash_area_t *area = find_area_by_id((uint8_t)fa_id);
    if (area == NULL)
    {
        return -ENOENT;
    }

    const uint32_t capacity = *count;
    const uint32_t total = area->base.fa_size / NF_MCUBOOT_FLASH_SECTOR_SIZE;
    const uint32_t fill = total < capacity ? total : capacity;

    for (uint32_t i = 0; i < fill; i++)
    {
        sectors[i].fs_off = i * NF_MCUBOOT_FLASH_SECTOR_SIZE;
        sectors[i].fs_size = NF_MCUBOOT_FLASH_SECTOR_SIZE;
    }

    *count = fill;

    // MCUboot probes with a small buffer and treats -ENOMEM as a request for
    // the real sector count. Report the partial fill together with -ENOMEM.
    return total > capacity ? -ENOMEM : 0;
}

int flash_area_get_sector(const struct flash_area *area, uint32_t off, struct flash_sector *sector)
{
    if (sector == NULL || !flash_area_range_is_valid(area, off, 1U))
    {
        return -EINVAL;
    }

    const uint32_t index = off / NF_MCUBOOT_FLASH_SECTOR_SIZE;
    sector->fs_off = index * NF_MCUBOOT_FLASH_SECTOR_SIZE;
    sector->fs_size = NF_MCUBOOT_FLASH_SECTOR_SIZE;
    return 0;
}

int flash_area_id_from_multi_image_slot(int image_index, int slot)
{
    if (slot != 0 && slot != 1)
    {
        return -1;
    }

    if (image_index == 0)
    {
        return slot == 0 ? FLASH_AREA_IMAGE_0_PRIMARY : FLASH_AREA_IMAGE_0_SECONDARY;
    }

    if (image_index == 1)
    {
        return slot == 0 ? FLASH_AREA_IMAGE_1_PRIMARY : FLASH_AREA_IMAGE_1_SECONDARY;
    }

    return -1;
}

int flash_area_id_from_image_slot(int slot)
{
    return flash_area_id_from_multi_image_slot(0, slot);
}
