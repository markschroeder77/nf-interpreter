#requires -Version 7.0
<#
.SYNOPSIS
Build the experimental ESP32 MCUboot bootloader from MCUboot v2.4.0.

.DESCRIPTION
Clones MCUboot v2.4.0 into build/mcuboot_bootloader/src, applies the IDF 5.5.6
compatibility and standard ESP-IDF image loader patch, then configures and
builds the standalone Espressif port with the nanoFramework 4 MB layout.
Requires ESP-IDF 5.5.6 and its exported toolchain. The result is copied to
build/mcuboot_bootloader/mcuboot_esp32.bin.
#>
param(
    [string]$IdfPath = $env:IDF_PATH,
    [string]$IdfToolsPath = $env:IDF_TOOLS_PATH,
    [string]$KeyPath,
    [string]$WorkDir,
    [string]$McubootTag = "v2.4.0"
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../../../..")).Path
if (-not $IdfPath) {
    throw "Set IDF_PATH or pass -IdfPath pointing at ESP-IDF 5.5.6."
}

$IdfPath = (Resolve-Path $IdfPath).Path
if (-not $IdfToolsPath) {
    $IdfToolsPath = Join-Path (Split-Path $IdfPath -Parent) "espressif"
}
$env:IDF_PATH = $IdfPath
$env:IDF_TOOLS_PATH = $IdfToolsPath

if (-not $KeyPath) {
    $KeyPath = Join-Path $RepoRoot "MCUboot/keys/dev-signing-key.pem"
}
$KeyPath = (Resolve-Path $KeyPath).Path

if (-not $WorkDir) {
    $WorkDir = Join-Path $RepoRoot "build/mcuboot_bootloader"
}
$WorkDir = [IO.Path]::GetFullPath($WorkDir)
$SourceDir = Join-Path $WorkDir "src"
$BuildDir = Join-Path $WorkDir "build"

$Patch = Join-Path $PSScriptRoot "idf-5.5.6.patch"
$ConfigTemplate = Join-Path $RepoRoot "MCUboot/port/esp32/bootloader.conf"
$PubkeyScript = Join-Path $PSScriptRoot "gen_pubkey.py"

if (-not (Test-Path $Patch)) {
    throw "Missing patch: $Patch"
}

# Activate the ESP-IDF toolchain and Python environment in this process.
. (Join-Path $IdfPath "export.ps1") | Out-Null

# Prepare a pristine MCUboot source tree and apply the nanoFramework port.
if (-not (Test-Path (Join-Path $SourceDir ".git"))) {
    New-Item -ItemType Directory -Force $WorkDir | Out-Null
    git clone --depth 1 --branch $McubootTag https://github.com/mcu-tools/mcuboot.git $SourceDir
}
else {
    git -C $SourceDir reset --hard | Out-Null
    git -C $SourceDir clean -fdx | Out-Null
}
git -C $SourceDir apply --check $Patch
git -C $SourceDir apply $Patch

# The upstream v2.4 parser does not quote comment lines. Generate a clean
# config plus the absolute key path for this checkout.
$configLines = Get-Content $ConfigTemplate | Where-Object {
    $_.Trim().Length -gt 0 -and -not $_.TrimStart().StartsWith("#")
}
$generatedConfig = Join-Path $WorkDir "bootloader.generated.conf"
@(
    $configLines
    "CONFIG_ESP_SIGN_KEY_FILE=$($KeyPath -replace '\\', '/')"
) | Set-Content -Encoding ascii $generatedConfig

$cmake = Get-Command cmake -ErrorAction Stop
& $cmake.Source `
    -S (Join-Path $SourceDir "boot/espressif") `
    -B $BuildDir `
    -G Ninja `
    "-DMCUBOOT_TARGET=esp32" `
    "-DESP_HAL_PATH=$($IdfPath -replace '\\', '/')" `
    "-DCMAKE_TOOLCHAIN_FILE=$((Join-Path $SourceDir 'boot/espressif/tools/toolchain-esp32.cmake') -replace '\\', '/')" `
    "-DMCUBOOT_CONFIG_FILE=$generatedConfig" `
    "-DNF_MCUBOOT_PUBKEY_SCRIPT=$PubkeyScript"
if ($LASTEXITCODE -ne 0) {
    throw "MCUboot CMake configure failed."
}

& $cmake.Source --build $BuildDir --parallel
if ($LASTEXITCODE -ne 0) {
    throw "MCUboot build failed."
}

$bin = Join-Path $BuildDir "mcuboot_esp32.bin"
$output = Join-Path $WorkDir "mcuboot_esp32.bin"
Copy-Item -Force $bin $output

$size = (Get-Item $output).Length
$limit = 0x1F000
Write-Host ("MCUboot bootloader: {0} ({1} bytes, 0x{1:x}); limit {2} bytes" -f $output, $size, $limit)
if ($size -gt $limit) {
    throw "MCUboot bootloader exceeds the 0x1F000-byte reservation."
}
