#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

# append target Esp32 nanoCLR source files
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/WireProtocol_MonitorCommands.c)
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/CLR_Startup_Thread.c) 
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetPAL.c) 
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/nanoHAL.cpp)

# append target HAL source files
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetHAL_Power.c)

# append target PAL source files
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetPAL_Events.cpp)
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetPAL_Time.cpp)

# append other CLR core files
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/Memory.cpp)

# append nanoCRT
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/nanoCRT.cpp)

# append nanoHAL
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetHAL.cpp)

list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetHAL_Time.cpp)

# append nanoHAL
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetRandom.cpp)

list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetPAL_I2c.cpp)
list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/targetPAL_Ledc.cpp)

# MCUboot / In-Field Update runtime integration. ESP32 builds these sources
# directly into nanoCLR because the target is produced through the ESP-IDF CMake
# project rather than the generic nf_mcuboot_port static library.
if(NF_FEATURE_HAS_MCUBOOT)
    list(APPEND TARGET_ESP32_IDF_NANOCLR_SOURCES
        ${CMAKE_SOURCE_DIR}/MCUboot/port/esp32/flash_map_esp32.c
        ${CMAKE_SOURCE_DIR}/MCUboot/port/esp32/mcuboot_log_esp32.c
        ${CMAKE_SOURCE_DIR}/MCUboot/common/MCUboot_ImageSlotInfo.c
        ${CMAKE_SOURCE_DIR}/MCUboot/common/MCUboot_Runtime.c
        ${CMAKE_SOURCE_DIR}/MCUboot/common/MCUboot_StartupPolicy.c
        ${CMAKE_SOURCE_DIR}/MCUboot/common/MCUboot_Image.c
        ${CMAKE_SOURCE_DIR}/MCUboot/common/MCUboot_UpdateSession.cpp
        ${CMAKE_CURRENT_SOURCE_DIR}/../_common/mcuboot_confirm_timer.cpp
        ${CMAKE_CURRENT_SOURCE_DIR}/../_common/mcuboot_esp32_session_lock.cpp
        ${mcuboot_SOURCE_DIR}/boot/bootutil/src/bootutil_public.c
        ${mcuboot_SOURCE_DIR}/boot/bootutil/src/bootutil_misc.c
        ${mcuboot_SOURCE_DIR}/ext/tinycrypt/lib/source/sha256.c
        ${mcuboot_SOURCE_DIR}/ext/tinycrypt/lib/source/utils.c
    )

    # Upstream MCUboot/tinycrypt code is not built with nanoFramework's -Werror.
    set_source_files_properties(
        ${mcuboot_SOURCE_DIR}/boot/bootutil/src/bootutil_public.c
        ${mcuboot_SOURCE_DIR}/boot/bootutil/src/bootutil_misc.c
        ${mcuboot_SOURCE_DIR}/ext/tinycrypt/lib/source/sha256.c
        ${mcuboot_SOURCE_DIR}/ext/tinycrypt/lib/source/utils.c
        PROPERTIES COMPILE_OPTIONS "-Wno-error;-Wno-unused-parameter;-Wno-sign-compare;-Wno-missing-field-initializers"
    )
endif()

# make var global
set(TARGET_ESP32_IDF_NANOCLR_SOURCES ${TARGET_ESP32_IDF_NANOCLR_SOURCES} CACHE INTERNAL "make global")

# append target nanoCLR include directory
list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${CMAKE_CURRENT_SOURCE_DIR})
list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${CMAKE_CURRENT_BINARY_DIR})
list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${CMAKE_SOURCE_DIR}/src/CLR/Core)

# append PAL include directory
list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${CMAKE_SOURCE_DIR}/src/PAL/Include)

# append Runtime.Native include directory
list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${CMAKE_SOURCE_DIR}/src/CLR/Runtime.Native)

if(NF_FEATURE_HAS_MCUBOOT)
    list(APPEND TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS
        ${CMAKE_SOURCE_DIR}/MCUboot/include
        ${CMAKE_SOURCE_DIR}/MCUboot/port/esp32
        ${mcuboot_SOURCE_DIR}/boot/bootutil/include
        ${mcuboot_SOURCE_DIR}/ext/mbedtls-asn1/include
        ${mcuboot_SOURCE_DIR}/ext/tinycrypt/lib/include
        ${CMAKE_SOURCE_DIR}/src
    )
endif()

# make var global
set(TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS ${TARGET_ESP32_IDF_NANOCLR_INCLUDE_DIRS} CACHE INTERNAL "make global")
