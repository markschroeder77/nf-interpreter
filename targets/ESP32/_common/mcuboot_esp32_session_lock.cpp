//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//

// FreeRTOS implementation of the update-session registry lock for ESP32.
// MCUboot_UpdateSession.cpp holds this lock only while inspecting or updating
// its in-RAM registry; flash I/O runs outside it.

#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

static SemaphoreHandle_t session_lock()
{
    // Thread-safe C++11 function-local initialization.
    static StaticSemaphore_t buffer;
    static SemaphoreHandle_t lock = xSemaphoreCreateMutexStatic(&buffer);

    return lock;
}

// MCUboot_UpdateSession.cpp declares these with C linkage. Defining them inside
// extern "C" makes these strong definitions replace its weak no-op defaults.
extern "C"
{
    void Ifu_SessionLock(void)
    {
        SemaphoreHandle_t lock = session_lock();

        if (lock != NULL)
        {
            xSemaphoreTake(lock, portMAX_DELAY);
        }
    }

    void Ifu_SessionUnlock(void)
    {
        SemaphoreHandle_t lock = session_lock();

        if (lock != NULL)
        {
            xSemaphoreGive(lock);
        }
    }
}
