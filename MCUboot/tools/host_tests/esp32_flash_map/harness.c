#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_flash.h"
#include "esp_flash_encrypt.h"
#include "esp_partition.h"
#include "flash_map_backend/flash_map_backend.h"
#include "sysflash/sysflash.h"

#define FLASH_BYTES (4U * 1024U * 1024U)

static uint8_t g_flash[FLASH_BYTES];
static bool g_encrypted = false;
static unsigned g_erase_bytes = 0;

static esp_partition_t g_partitions[] = {
    {ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_0, 0x30000, 0x180000, "clr_0"},
    {ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_1, 0x1B0000, 0x180000, "clr_1"},
    {ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x84, 0x346000, 0x5D000, "deploy_0"},
    {ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x84, 0x3A3000, 0x5D000, "deploy_1"},
};

esp_flash_t *esp_flash_default_chip = NULL;

esp_err_t esp_flash_set_dangerous_write_protection(esp_flash_t *chip, const bool protect)
{
    (void)chip;
    (void)protect;
    return ESP_OK;
}

bool esp_flash_encryption_enabled(void)
{
    return g_encrypted;
}

const esp_partition_t *esp_partition_find_first(esp_partition_type_t type, esp_partition_subtype_t subtype, const char *label)
{
    for (size_t i = 0; i < sizeof(g_partitions) / sizeof(g_partitions[0]); i++)
    {
        const esp_partition_t *p = &g_partitions[i];
        if (p->type == type && p->subtype == subtype && (label == NULL || strcmp(label, p->label) == 0))
        {
            return p;
        }
    }
    return NULL;
}

esp_err_t esp_partition_read(const esp_partition_t *partition, size_t src_offset, void *dst, size_t size)
{
    if (partition == NULL || src_offset > partition->size || size > partition->size - src_offset)
    {
        return ESP_FAIL;
    }
    memcpy(dst, g_flash + partition->address + src_offset, size);
    return ESP_OK;
}

esp_err_t esp_partition_write(const esp_partition_t *partition, size_t dst_offset, const void *src, size_t size)
{
    if (partition == NULL || dst_offset > partition->size || size > partition->size - dst_offset)
    {
        return ESP_FAIL;
    }
    memcpy(g_flash + partition->address + dst_offset, src, size);
    return ESP_OK;
}

esp_err_t esp_flash_read(esp_flash_t *chip, void *buffer, uint32_t address, uint32_t length)
{
    if (chip != NULL || buffer == NULL || address > FLASH_BYTES || length > FLASH_BYTES - address)
    {
        return ESP_FAIL;
    }
    memcpy(buffer, g_flash + address, length);
    return ESP_OK;
}

esp_err_t esp_flash_write(esp_flash_t *chip, const void *buffer, uint32_t address, uint32_t length)
{
    if (chip != NULL || buffer == NULL || address > FLASH_BYTES || length > FLASH_BYTES - address)
    {
        return ESP_FAIL;
    }
    memcpy(g_flash + address, buffer, length);
    return ESP_OK;
}

esp_err_t esp_flash_write_encrypted(esp_flash_t *chip, uint32_t address, const void *buffer, uint32_t length)
{
    if ((address % 16) != 0 || (length % 16) != 0)
    {
        return ESP_FAIL;
    }
    return esp_flash_write(chip, buffer, address, length);
}

esp_err_t esp_flash_erase_region(esp_flash_t *chip, uint32_t start, uint32_t len)
{
    if (chip != NULL || start > FLASH_BYTES || len > FLASH_BYTES - start || (start % 4096) != 0 || (len % 4096) != 0)
    {
        return ESP_FAIL;
    }
    memset(g_flash + start, 0xFF, len);
    g_erase_bytes += (unsigned)len;
    return ESP_OK;
}

esp_err_t esp_partition_erase_range(const esp_partition_t *partition, size_t offset, size_t size)
{
    if (partition == NULL || offset > partition->size || size > partition->size - offset ||
        (offset % 4096) != 0 || (size % 4096) != 0)
    {
        return ESP_FAIL;
    }
    memset(g_flash + partition->address + offset, 0xFF, size);
    g_erase_bytes += (unsigned)size;
    return ESP_OK;
}

int main(void)
{
    const struct flash_area *area = NULL;
    uint8_t buf[32];
    struct flash_sector sectors[1];
    uint32_t count = 1;

    memset(g_flash, 0xFF, sizeof(g_flash));

    // Partition table mismatch must be rejected before the resolved pointer is cached.
    g_partitions[0].address += 4096;
    assert(flash_area_open(FLASH_AREA_IMAGE_0_PRIMARY, &area) == -ENOENT);
    g_partitions[0].address -= 4096;

    assert(flash_area_open(FLASH_AREA_IMAGE_0_PRIMARY, &area) == 0);
    assert(area->fa_off == 0x2F000 && area->fa_size == 0x181000);
    assert(flash_area_align(area) == 4);
    assert(flash_area_erased_val(area) == 0xFF);

    // Bounds checks, including off+len overflow.
    assert(flash_area_read(area, area->fa_size, buf, 1) == -EINVAL);
    assert(flash_area_read(area, 0, buf, area->fa_size + 1) == -EINVAL);
    assert(flash_area_read(area, UINT32_MAX, buf, 2) == -EINVAL);

    memset(buf, 0xA5, sizeof(buf));
    assert(flash_area_write(area, 0, buf, sizeof(buf)) == 0);
    memset(buf, 0, sizeof(buf));
    assert(flash_area_read(area, 0, buf, sizeof(buf)) == 0);
    assert(buf[0] == 0xA5 && buf[31] == 0xA5);

    // Unencrypted raw flash writes accept arbitrary byte offsets and lengths.
    memset(buf, 0x5A, sizeof(buf));
    assert(flash_area_write(area, 33, buf, 17) == 0);
    memset(buf, 0, sizeof(buf));
    assert(flash_area_read(area, 33, buf, 17) == 0);
    assert(buf[0] == 0x5A && buf[16] == 0x5A);

    // Encrypted writes require 16-byte alignment/length.
    g_encrypted = true;
    assert(flash_area_align(area) == 16);
    assert(flash_area_write(area, 0, buf, 1) == -EINVAL);
    assert(flash_area_write(area, 0, buf, 16) == 0);
    g_encrypted = false;

    // Erase alignment and sector loop.
    g_erase_bytes = 0;
    assert(flash_area_erase(area, 0, 4095) == -EINVAL);
    assert(flash_area_erase(area, 0, 8192) == 0);
    assert(g_erase_bytes == 8192);

    // Sector enumeration contract: one-entry buffer returns -ENOMEM + fill.
    assert(flash_area_get_sectors(FLASH_AREA_IMAGE_1_PRIMARY, &count, sectors) == -ENOMEM);
    assert(count == 1 && sectors[0].fs_off == 0 && sectors[0].fs_size == 4096);

    count = 512;
    struct flash_sector all[512];
    assert(flash_area_get_sectors(FLASH_AREA_IMAGE_1_PRIMARY, &count, all) == 0);
    assert(count == 0x5D000 / 4096);
    assert(all[count - 1].fs_off + all[count - 1].fs_size == 0x5D000);

    assert(flash_area_get_sector(area, area->fa_size - 1, &sectors[0]) == 0);
    assert(sectors[0].fs_off == 0x180000 && sectors[0].fs_size == 4096);
    assert(flash_area_get_sector(area, area->fa_size, &sectors[0]) == -EINVAL);

    assert(flash_area_open(FLASH_AREA_IMAGE_0_PRIMARY, &area) == 0);
    assert(flash_area_id_from_multi_image_slot(1, 1) == FLASH_AREA_IMAGE_1_SECONDARY);
    assert(flash_area_id_from_multi_image_slot(2, 0) == -1);

    puts("flash_map_esp32 host harness: PASS");
    return 0;
}
