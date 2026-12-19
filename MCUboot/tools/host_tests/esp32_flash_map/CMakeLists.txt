cmake_minimum_required(VERSION 3.20)
project(esp32_flash_map_host_test C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_executable(
    esp32_flash_map_host_test
    harness.c
    ../../../port/esp32/flash_map_esp32.c
)

target_include_directories(esp32_flash_map_host_test PRIVATE
    stub
    ../../../../MCUboot/include
    ../../../../MCUboot/port/esp32
)
