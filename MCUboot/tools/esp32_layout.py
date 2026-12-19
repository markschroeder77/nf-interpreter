#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Validate ESP32 MCUboot partition tables and generate a C layout header.

The partition CSV is the source of truth.  Keeping the C constants derived from
it avoids the label and address drift that otherwise appears between the
partition table, sysflash, flash_map and linker/signing scripts.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SECTOR_SIZE = 0x1000
PARTITION_TABLE_SIZE = 0x1000

REQUIRED_PARTITIONS = {
    "clr_0": ("app", "ota_0"),
    "clr_1": ("app", "ota_1"),
    "deploy_0": ("data", "0x84"),
    "deploy_1": ("data", "0x84"),
}


@dataclass(frozen=True)
class Partition:
    name: str
    type: str
    subtype: str
    offset: int
    size: int

    @property
    def end(self) -> int:
        return self.offset + self.size


@dataclass(frozen=True)
class Layout:
    variant: str
    flash_size: int
    bootloader_offset: int
    partition_table_offset: int
    partitions: tuple[Partition, ...]

    def part(self, name: str) -> Partition:
        return next(p for p in self.partitions if p.name == name)


def parse_number(text: str) -> int:
    value = text.strip().lower()
    multiplier = 1

    if value.endswith("k"):
        multiplier = 1024
        value = value[:-1]
    elif value.endswith("m"):
        multiplier = 1024 * 1024
        value = value[:-1]

    return int(value, 0) * multiplier


def parse_csv(path: Path) -> Layout:
    match = re.search(r"_(\d+)mb\.csv$", path.name)
    if not match:
        raise ValueError(f"{path}: cannot infer flash size from the file name")

    flash_size = int(match.group(1)) * 1024 * 1024
    text = path.read_text(encoding="utf-8")
    partitions: list[Partition] = []
    bootloader_offset: int | None = None
    partition_table_offset: int | None = None

    for raw_line in text.splitlines():
        comment = raw_line.find("#")
        if comment != 0:
            line = raw_line if comment < 0 else raw_line[:comment]
            fields = [field.strip() for field in line.split(",")]
            # Partition rows have a trailing comma, producing an empty last field.
            fields = [field for field in fields if field]
            if len(fields) == 5:
                name, type_name, subtype, offset, size = fields
                partitions.append(
                    Partition(
                        name=name,
                        type=type_name,
                        subtype=subtype.lower(),
                        offset=parse_number(offset),
                        size=parse_number(size),
                    )
                )

        match = re.search(r"CONFIG_BOOTLOADER_OFFSET_IN_FLASH=(0x[0-9a-fA-F]+)", raw_line)
        if match:
            bootloader_offset = int(match.group(1), 16)

        match = re.search(r"CONFIG_PARTITION_TABLE_OFFSET=(0x[0-9a-fA-F]+)", raw_line)
        if match:
            partition_table_offset = int(match.group(1), 16)

    if not partitions:
        raise ValueError(f"{path}: no partition rows found")
    if bootloader_offset is None:
        raise ValueError(f"{path}: CONFIG_BOOTLOADER_OFFSET_IN_FLASH is not documented in the CSV")
    if partition_table_offset is None:
        raise ValueError(f"{path}: CONFIG_PARTITION_TABLE_OFFSET is not documented in the CSV")

    # The variant is the directory immediately above the CSV (esp32, esp32s3, ...).
    return Layout(
        variant=path.parent.name,
        flash_size=flash_size,
        bootloader_offset=bootloader_offset,
        partition_table_offset=partition_table_offset,
        partitions=tuple(partitions),
    )


def validate(layout: Layout) -> list[str]:
    errors: list[str] = []
    by_name = {p.name: p for p in layout.partitions}

    if len(by_name) != len(layout.partitions):
        errors.append("partition names are not unique")

    for name, (type_name, subtype) in REQUIRED_PARTITIONS.items():
        part = by_name.get(name)
        if part is None:
            errors.append(f"missing required partition '{name}'")
        elif part.type != type_name or part.subtype != subtype:
            errors.append(
                f"partition '{name}' is {part.type}/{part.subtype}, expected {type_name}/{subtype}"
            )

    if layout.partition_table_offset + PARTITION_TABLE_SIZE > layout.flash_size:
        errors.append("partition table does not fit in flash")
    if layout.bootloader_offset + SECTOR_SIZE > layout.partition_table_offset:
        errors.append("bootloader offset leaves no room for a bootloader image")

    occupied = [
        ("partition table", layout.partition_table_offset, PARTITION_TABLE_SIZE),
        ("reserved bootloader area", layout.bootloader_offset, layout.partition_table_offset - layout.bootloader_offset),
        *((p.name, p.offset, p.size) for p in layout.partitions),
    ]
    for name, offset, size in occupied:
        if offset % SECTOR_SIZE != 0 or size % SECTOR_SIZE != 0:
            errors.append(f"{name}: offset and size must be 4 KiB aligned")
        if offset + size > layout.flash_size:
            errors.append(f"{name}: extends past the end of flash")

    ordered = sorted(occupied, key=lambda item: item[1])
    for previous, current in zip(ordered, ordered[1:]):
        if previous[1] + previous[2] > current[1]:
            errors.append(f"{previous[0]} overlaps {current[0]}")

    clr_0 = by_name.get("clr_0")
    clr_1 = by_name.get("clr_1")
    deploy_0 = by_name.get("deploy_0")
    deploy_1 = by_name.get("deploy_1")

    if clr_0 and clr_1 and clr_0.size != clr_1.size:
        errors.append("clr_0 and clr_1 slots must be the same size for swap-using-move")
    if deploy_0 and deploy_1 and deploy_0.size != deploy_1.size:
        errors.append("deploy_0 and deploy_1 must be the same size for swap-using-move")
    if clr_0 and clr_0.offset < layout.partition_table_offset + PARTITION_TABLE_SIZE:
        errors.append("clr_0 slot starts inside the partition table")

    # ESP-IDF requires app partitions to be 64 KiB aligned.
    for app_part in (clr_0, clr_1):
        if app_part is not None and app_part.offset % 0x10000 != 0:
            errors.append(f"{app_part.name}: app partition offset must be 64 KiB aligned")

    return errors


def c_define(name: str, value: int) -> str:
    return f"#define {name} 0x{value:08X}U"


def render_header(layout: Layout, source: str) -> str:
    variant = layout.variant
    flash_mb = layout.flash_size // (1024 * 1024)
    guard = f"NF_MCUBOOT_LAYOUT_{variant.upper()}_{flash_mb}MB_H"

    slots = (
        ("NF_MCUBOOT_SLOT_IMG0_PRI", "clr_0"),
        ("NF_MCUBOOT_SLOT_IMG0_SEC", "clr_1"),
        ("NF_MCUBOOT_SLOT_IMG1_PRI", "deploy_0"),
        ("NF_MCUBOOT_SLOT_IMG1_SEC", "deploy_1"),
    )

    lines = [
        "//",
        "// Copyright (c) .NET Foundation and Contributors",
        "// See LICENSE file in the project root for full license information.",
        "//",
        "// GENERATED FILE - DO NOT EDIT.",
        f"// Source: {source}",
        "// Generator: MCUboot/tools/esp32_layout.py",
        "//",
        "",
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "// Flash layout shared by the MCUboot bootloader and the nanoCLR runtime port.",
        f"// MCUboot move-swap reserves the last {SECTOR_SIZE}-byte sector of every slot for its",
        "// trailer.  *USABLE_SIZE is the value to pass to mcusign as --slot-size; it is",
        "// NOT the physical partition size.  The image header and TLV are part of that",
        "// usable area.",
        "",
        c_define("NF_MCUBOOT_FLASH_SIZE", layout.flash_size),
        c_define("NF_MCUBOOT_BOOTLOADER_OFFSET", layout.bootloader_offset),
        c_define("NF_MCUBOOT_PARTITION_TABLE_OFFSET", layout.partition_table_offset),
        c_define("NF_MCUBOOT_FLASH_SECTOR_SIZE", SECTOR_SIZE),
        c_define("NF_MCUBOOT_SLOT_TRAILER_SIZE", SECTOR_SIZE),
        "",
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG0_PRI "{layout.part("clr_0").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG0_SEC "{layout.part("clr_1").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG1_PRI "{layout.part("deploy_0").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG1_SEC "{layout.part("deploy_1").name}"',
        "",
    ]

    for prefix, name in slots:
        part = layout.part(name)
        usable = part.size - SECTOR_SIZE
        lines.extend(
            [
                c_define(f"{prefix}_OFF", part.offset),
                c_define(f"{prefix}_SIZE", part.size),
                f"#define {prefix}_USABLE_SIZE ({prefix}_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE)",
                f"// {usable} bytes usable per slot ({usable // 1024} KiB), including header and TLV.",
                "",
            ]
        )

    lines.extend(
        [
            "#endif // " + guard,
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="MCUboot partition CSV")
    parser.add_argument("--output", "-o", type=Path, help="write the generated header here")
    parser.add_argument("--check", action="store_true", help="fail if --output differs from generated content")
    args = parser.parse_args()

    try:
        layout = parse_csv(args.csv)
        errors = validate(layout)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if errors:
        for error in errors:
            print(f"error: {args.csv}: {error}", file=sys.stderr)
        return 1

    source = args.csv.as_posix()
    content = render_header(layout, source)

    if args.output:
        if args.check:
            current = args.output.read_text(encoding="utf-8") if args.output.exists() else ""
            if current.replace("\r\n", "\n") != content:
                print(f"error: {args.output} is out of date; regenerate it with {Path(__file__).name}", file=sys.stderr)
                return 1
        else:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(content, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(content)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
