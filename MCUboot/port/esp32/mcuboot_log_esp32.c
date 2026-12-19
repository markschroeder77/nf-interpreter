//
// Copyright (c) .NET Foundation and Contributors
// See LICENSE file in the project root for full license information.
//

// MCUboot logging backend for the ESP32 nanoCLR runtime port. The default
// writer is a no-op so MCUboot diagnostics never interfere with Wire Protocol
// on UART0. A board may override nf_mcuboot_log_write() if a dedicated log
// channel is available.

#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>

__attribute__((weak)) void nf_mcuboot_log_write(const char *msg)
{
    (void)msg;
}

void nf_mcuboot_log_emit(const char *prefix, const char *fmt, ...)
{
    char buffer[128];
    char *out = buffer;
    size_t left;
    int len;
    va_list args;

    while (*prefix != '\0' && out < &buffer[sizeof(buffer) - 3U])
    {
        *out++ = *prefix++;
    }

    left = sizeof(buffer) - (size_t)(out - buffer);
    va_start(args, fmt);
    len = vsnprintf(out, left, fmt, args);
    va_end(args);

    if (len > 0)
    {
        if ((size_t)len >= (left - 2U))
        {
            out = &buffer[sizeof(buffer) - 3U];
        }
        else
        {
            out += len;
        }
    }

    *out++ = '\r';
    *out++ = '\n';
    *out = '\0';

    nf_mcuboot_log_write(buffer);
}
