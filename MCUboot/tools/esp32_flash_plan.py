#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Check ESP32 MCUboot artifacts and print the esptool flash command.

This is a bench bring-up aid. It writes only the MCUboot image, partition
table, nanoCLR primary slot and (optionally) deployment primary slot. NVS, PHY
and the config partition are deliberately not flashed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import esp32_layout as layout  # noqa: E402

MCUBOOT_HEADER_MAGIC = bytes.fromhex("3db8f396")
PARTITION_TABLE_MAGIC = bytes.fromhex("aa50")


def check_artifact(path: Path, limit: int, magic: bytes | None, description: str) -> list[str]:
    errors: list[str] = []

    if not path.is_file():
        return [f"{description}: file not found: {path}"]

    size = path.stat().st_size
    if size == 0:
        errors.append(f"{description}: file is empty: {path}")
    if size > limit:
        errors.append(f"{description}: {size} bytes exceeds the {limit}-byte limit: {path}")

    if magic is not None:
        with path.open("rb") as stream:
            actual = stream.read(len(magic))
        if actual != magic:
            errors.append(
                f"{description}: missing expected magic {magic.hex()} (is this an unsigned/raw image?): {path}"
            )

    return errors


def build_command(
    esptool: str,
    port: str,
    bootloader: Path,
    partition_table: Path,
    clr: Path,
    deployment: Path | None,
    parsed: layout.Layout,
) -> str:
    parts = [
        esptool,
        "--chip",
        "esp32",
        "--port",
        port,
        "--baud",
        "460800",
        "write_flash",
        "--flash_mode",
        "dio",
        "--flash_freq",
        "40m",
        "--flash_size",
        "4MB",
        f"0x{parsed.bootloader_offset:x}",
        str(bootloader),
        f"0x{parsed.partition_table_offset:x}",
        str(partition_table),
        f"0x{parsed.part('primary').offset:x}",
        str(clr),
    ]

    if deployment is not None:
        parts.extend([f"0x{parsed.part('deploy_0').offset:x}", str(deployment)])

    return " ".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True, help="MCUboot 4 MB partition CSV")
    parser.add_argument("--bootloader", type=Path, required=True)
    parser.add_argument("--partition-table", type=Path, required=True)
    parser.add_argument("--clr", type=Path, required=True, help="signed nanoCLR image (MCUboot envelope)")
    parser.add_argument("--deployment", type=Path, help="signed deployment image for deploy_0")
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--esptool", default="esptool")
    args = parser.parse_args()

    try:
        parsed = layout.parse_csv(args.csv)
        errors = layout.validate(parsed)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not errors:
        errors.extend(
            check_artifact(
                args.bootloader,
                parsed.partition_table_offset - parsed.bootloader_offset,
                None,
                "MCUboot bootloader",
            )
        )
        errors.extend(
            check_artifact(
                args.partition_table,
                layout.PARTITION_TABLE_SIZE,
                PARTITION_TABLE_MAGIC,
                "partition table",
            )
        )
        errors.extend(
            check_artifact(
                args.clr,
                parsed.part("primary").size - layout.SECTOR_SIZE,
                MCUBOOT_HEADER_MAGIC,
                "nanoCLR image",
            )
        )

        if args.deployment is not None:
            errors.extend(
                check_artifact(
                    args.deployment,
                    parsed.part("deploy_0").size - layout.SECTOR_SIZE,
                    MCUBOOT_HEADER_MAGIC,
                    "deployment image",
                )
            )

    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1

    print("# NVS, PHY and config (0x340000) are intentionally not written.")
    print("# First use of this layout invalidates NVS/PHY; back up the flash first.")
    print(
        build_command(
            args.esptool,
            args.port,
            args.bootloader,
            args.partition_table,
            args.clr,
            args.deployment,
            parsed,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
