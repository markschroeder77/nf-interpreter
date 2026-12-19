# ESP32 flash-map host test

Compiles `MCUboot/port/esp32/flash_map_esp32.c` with small ESP-IDF stubs and
exercises it against a fake 4 MB flash. It needs no ESP-IDF install and no
hardware.

It covers partition-table/layout matching, bounds and overflow checks, write
alignment (including encrypted writes), sector-aligned erase, sector
enumeration's `-ENOMEM` partial-fill contract and move-swap trailer location.

```powershell
cmake -S . -B build
cmake --build build
./build/esp32_flash_map_host_test
```

On Windows with Visual Studio installed, a direct compile is also possible:

```bat
call vcvars64.bat
set REPO=..\..\..\..
set INCLUDE=%CD%\stub;%REPO%\MCUboot\include;%REPO%\MCUboot\port\esp32;%INCLUDE%
cl /nologo /std:c11 /W4 /WX /Fe:test.exe harness.c "%REPO%\MCUboot\port\esp32\flash_map_esp32.c"
test.exe
```
