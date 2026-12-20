#ifndef ESP_FLASH_INTERNAL_STUB_H
#define ESP_FLASH_INTERNAL_STUB_H

#include <stdbool.h>
#include "esp_flash.h"

esp_err_t esp_flash_set_dangerous_write_protection(esp_flash_t *chip, const bool protect);

#endif
