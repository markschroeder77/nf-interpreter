//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//

// ESP32 implementation of the deployment confirmation watchdog hooks (nanoCLR side).
// See MCUboot/docs/confirmation-timeout.md.
//
// The timer runs in the esp_timer task, so the expiry callback may call
// esp_restart() directly. Expiry resets the chip; MCUboot then sees the
// unconfirmed test image and reverts the deployment. On ESP32 a nanoCLR soft
// reboot is also a chip reset (CPU_Reset() calls esp_restart()), so the timer
// does not need to survive CLR restarts.

#include <stdint.h>

#include <esp32_idf.h>
#include <freertos/semphr.h>

#include <MCUboot_StartupPolicy.h>

static esp_timer_handle_t s_confirmTimer = NULL;
static bool s_confirmTimerRunning = false;

static SemaphoreHandle_t confirm_lock()
{
    // Function-local static initialization is thread-safe in C++11, so two
    // tasks cannot create different mutexes during the first call.
    static StaticSemaphore_t buffer;
    static SemaphoreHandle_t lock = xSemaphoreCreateMutexStatic(&buffer);

    return lock;
}

void nf_mcuboot_confirm_lock(void)
{
    SemaphoreHandle_t lock = confirm_lock();

    if (lock != NULL)
    {
        xSemaphoreTake(lock, portMAX_DELAY);
    }
}

void nf_mcuboot_confirm_unlock(void)
{
    SemaphoreHandle_t lock = confirm_lock();

    if (lock != NULL)
    {
        xSemaphoreGive(lock);
    }
}

static void ConfirmTimerExpired(void *arg)
{
    (void)arg;

    s_confirmTimerRunning = false;

    // deployment wasn't confirmed in time: reset so MCUboot reverts it
    esp_restart();
}

bool nf_mcuboot_confirm_timer_start(uint32_t seconds)
{
    if (seconds == 0 || s_confirmTimerRunning)
    {
        return false;
    }

    if (s_confirmTimer == NULL)
    {
        esp_timer_create_args_t createArgs = {};
        createArgs.callback = ConfirmTimerExpired;
        createArgs.arg = NULL;
        createArgs.dispatch_method = ESP_TIMER_TASK;
        createArgs.name = "nf_ifu_confirm";

        if (esp_timer_create(&createArgs, &s_confirmTimer) != ESP_OK)
        {
            s_confirmTimer = NULL;
            return false;
        }
    }

    const uint64_t timeoutUs = static_cast<uint64_t>(seconds) * 1000000ULL;

    if (esp_timer_start_once(s_confirmTimer, timeoutUs) != ESP_OK)
    {
        return false;
    }

    s_confirmTimerRunning = true;
    return true;
}

void nf_mcuboot_confirm_timer_stop(void)
{
    if (s_confirmTimer != NULL && s_confirmTimerRunning)
    {
        (void)esp_timer_stop(s_confirmTimer);
        s_confirmTimerRunning = false;
    }
}
