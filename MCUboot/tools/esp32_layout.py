#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Validate ESP32 MCUboot partition tables and generate a C layout header.

The partition CSV is the source of truth.  Keeping the C constants derived from
it avoids the label and address drift that otherwise appears between the
partition table, sysflash, flash_map and linker/signing scripts.

The CSV documents the MCUboot slot geometry as CONFIG_ESP_* comments because
the ESP-IDF partition entries only describe the application/data partitions.
On ESP32, an ESP-IDF app image has to start on a 64 KiB boundary, so the MCUboot
header for Image 0 primary lives in the sector before the clr_0 partition.  The
generated slot *_OFF/*_SIZE macros describe the MCUboot slots; the
*_PARTITION_OFF/*_PARTITION_SIZE macros describe the ESP-IDF partitions.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SECTOR_SIZE = 0x1000
PARTITION_TABLE_SIZE = 0x1000

# MCUboot v2.4.0 Espressif port: MCUBOOT_MAX_IMG_SECTORS=386, BOOT_MAX_ALIGN=8
# and 4-byte flash write alignment (flash encryption disabled).
# boot_trailer_sz(4) = 386 * 3 * 4 + 48 = 4680 bytes, which rounds up to two
# 4 KiB sectors.  Swap-using-move's app_max_size() also reserves one sector of
# padding in the primary slot.
MCUBOOT_MAX_IMG_SECTORS = 386
MCUBOOT_SWAP_MOVE_STATE_COUNT = 3
MCUBOOT_WRITE_ALIGN = 4
MCUBOOT_BOOT_MAX_ALIGN = 8
MCUBOOT_BOOT_MAGIC_SIZE = 16
MCUBOOT_TRAILER_RAW_SIZE = (
    MCUBOOT_MAX_IMG_SECTORS * MCUBOOT_SWAP_MOVE_STATE_COUNT * MCUBOOT_WRITE_ALIGN
    + MCUBOOT_BOOT_MAX_ALIGN * 4
    + ((MCUBOOT_BOOT_MAGIC_SIZE + MCUBOOT_BOOT_MAX_ALIGN - 1) // MCUBOOT_BOOT_MAX_ALIGN)
    * MCUBOOT_BOOT_MAX_ALIGN
)
MCUBOOT_SLOT_TRAILER_SIZE = (
    (MCUBOOT_TRAILER_RAW_SIZE + SECTOR_SIZE - 1) // SECTOR_SIZE
) * SECTOR_SIZE
MCUBOOT_SLOT_PADDING_SIZE = SECTOR_SIZE

REQUIRED_PARTITIONS = {
    "clr_0": ("app", "ota_0"),
    "clr_1": ("app", "ota_1"),
    "deploy_0": ("data", "0x84"),
    "deploy_1": ("data", "0x84"),
}

# slot key, partition label, image index, primary, start-address config key,
# slot-size config key.  The config keys are the same ones used by
# MCUboot/port/esp32/bootloader.conf, so the CSV and bootloader cannot drift.
SLOT_CONFIG = (
    (
        "IMG0_PRI",
        "clr_0",
        0,
        True,
        "CONFIG_ESP_IMAGE0_PRIMARY_START_ADDRESS",
        "CONFIG_ESP_APPLICATION_SIZE",
    ),
    (
        "IMG0_SEC",
        "clr_1",
        0,
        False,
        "CONFIG_ESP_IMAGE0_SECONDARY_START_ADDRESS",
        "CONFIG_ESP_APPLICATION_SIZE",
    ),
    (
        "IMG1_PRI",
        "deploy_0",
        1,
        True,
        "CONFIG_ESP_IMAGE1_PRIMARY_START_ADDRESS",
        "CONFIG_ESP_IMAGE1_SIZE",
    ),
    (
        "IMG1_SEC",
        "deploy_1",
        1,
        False,
        "CONFIG_ESP_IMAGE1_SECONDARY_START_ADDRESS",
        "CONFIG_ESP_IMAGE1_SIZE",
    ),
)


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
class Slot:
    key: str
    image: int
    primary: bool
    label: str
    off: int
    size: int
    partition_off: int
    partition_size: int

    @property
    def end(self) -> int:
        return self.off + self.size

    @property
    def usable_size(self) -> int:
        reserved = MCUBOOT_SLOT_TRAILER_SIZE + MCUBOOT_SLOT_PADDING_SIZE
        return self.size - reserved if self.size > reserved else 0


@dataclass(frozen=True)
class Layout:
    variant: str
    flash_size: int
    bootloader_offset: int
    partition_table_offset: int
    partitions: tuple[Partition, ...]
    slots: tuple[Slot, ...]

    def part(self, name: str) -> Partition:
        return next(p for p in self.partitions if p.name == name)

    def slot(self, label: str) -> Slot:
        return next(s for s in self.slots if s.label == label)

    @property
    def header_size(self) -> int:
        return self.part("clr_0").offset - self.slot("clr_0").off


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


def parse_config(text: str) -> dict[str, int]:
    config: dict[str, int] = {}

    for raw_line in text.splitlines():
        for assignment in re.finditer(r"\b(CONFIG_[A-Za-z0-9_]+)=([0-9a-fA-FxXkmKM]+)\b", raw_line):
            try:
                config[assignment.group(1)] = parse_number(assignment.group(2))
            except ValueError:
                pass

    return config


def parse_csv(path: Path) -> Layout:
    match = re.search(r"_(\d+)mb\.csv$", path.name)
    if not match:
        raise ValueError(f"{path}: cannot infer flash size from the file name")

    flash_size = int(match.group(1)) * 1024 * 1024
    text = path.read_text(encoding="utf-8")
    partitions: list[Partition] = []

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

    config = parse_config(text)

    if not partitions:
        raise ValueError(f"{path}: no partition rows found")

    required_config = {
        "CONFIG_BOOTLOADER_OFFSET_IN_FLASH",
        "CONFIG_PARTITION_TABLE_OFFSET",
    }
    for _, _, _, _, start_key, size_key in SLOT_CONFIG:
        required_config.add(start_key)
        required_config.add(size_key)

    missing = sorted(key for key in required_config if key not in config)
    if missing:
        raise ValueError(f"{path}: missing required layout config: {', '.join(missing)}")

    by_name = {p.name: p for p in partitions}
    slots: list[Slot] = []
    for key, label, image, primary, start_key, size_key in SLOT_CONFIG:
        part = by_name.get(label)
        if part is None:
            # Missing partitions are reported by validate(); skip building a slot.
            continue
        slots.append(
            Slot(
                key=key,
                image=image,
                primary=primary,
                label=label,
                off=config[start_key],
                size=config[size_key],
                partition_off=part.offset,
                partition_size=part.size,
            )
        )

    # The variant is the directory immediately above the CSV (esp32, esp32s3, ...).
    return Layout(
        variant=path.parent.name,
        flash_size=flash_size,
        bootloader_offset=config["CONFIG_BOOTLOADER_OFFSET_IN_FLASH"],
        partition_table_offset=config["CONFIG_PARTITION_TABLE_OFFSET"],
        partitions=tuple(partitions),
        slots=tuple(slots),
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

    if len(layout.slots) != len(SLOT_CONFIG):
        errors.append("not all MCUboot slots are defined")

    clr_0_slot = next((slot for slot in layout.slots if slot.label == "clr_0"), None)
    header_size = (clr_0.offset - clr_0_slot.off) if clr_0 is not None and clr_0_slot is not None else 0
    if clr_0 is not None and clr_0_slot is not None:
        if header_size <= 0:
            errors.append("primary MCUboot slot must reserve the header sector before clr_0")
        elif header_size % SECTOR_SIZE != 0:
            errors.append("MCUboot header size must be 4 KiB aligned")

    slot_ranges: list[tuple[str, int, int]] = []
    for slot in layout.slots:
        part = by_name.get(slot.label)
        if part is None:
            continue

        if slot.off % SECTOR_SIZE != 0 or slot.size % SECTOR_SIZE != 0:
            errors.append(f"MCUboot slot {slot.label}: offset and size must be 4 KiB aligned")
        if slot.end > layout.flash_size:
            errors.append(f"MCUboot slot {slot.label}: extends past the end of flash")
        if slot.size <= MCUBOOT_SLOT_TRAILER_SIZE + MCUBOOT_SLOT_PADDING_SIZE:
            errors.append(f"MCUboot slot {slot.label}: too small for trailer and padding")
        if slot.size > MCUBOOT_MAX_IMG_SECTORS * SECTOR_SIZE:
            errors.append(f"MCUboot slot {slot.label}: exceeds MCUBOOT_MAX_IMG_SECTORS")

        if part.offset < slot.off or part.end > slot.end:
            errors.append(f"MCUboot slot {slot.label}: does not contain partition '{slot.label}'")

        if slot.image == 0:
            if header_size > 0 and slot.size != slot.partition_size + header_size:
                errors.append(
                    f"MCUboot slot {slot.label}: Image 0 slot size must equal partition size plus header size"
                )
        else:
            if slot.off != slot.partition_off or slot.size != slot.partition_size:
                errors.append(
                    f"MCUboot slot {slot.label}: Image 1 slot must match partition offset and size"
                )

        # A slot may overlap only its own ESP-IDF partition and no other slot
        # or reserved area.
        for other_name, other_off, other_size in occupied:
            if other_name == slot.label:
                continue
            if slot.off < other_off + other_size and other_off < slot.end:
                errors.append(f"MCUboot slot {slot.label} overlaps {other_name}")
        for other_label, other_off, other_end in slot_ranges:
            if slot.off < other_end and other_off < slot.end:
                errors.append(f"MCUboot slot {slot.label} overlaps MCUboot slot {other_label}")

        slot_ranges.append((slot.label, slot.off, slot.end))

    if len(layout.slots) == len(SLOT_CONFIG):
        if layout.slot("clr_0").size != layout.slot("clr_1").size:
            errors.append("Image 0 MCUboot slot sizes must match")
        if layout.slot("deploy_0").size != layout.slot("deploy_1").size:
            errors.append("Image 1 MCUboot slot sizes must match")

    return errors


def c_define(name: str, value: int) -> str:
    return f"#define {name} 0x{value:08X}U"


def render_header(layout: Layout, source: str) -> str:
    variant = layout.variant
    flash_mb = layout.flash_size // (1024 * 1024)
    guard = f"NF_MCUBOOT_LAYOUT_{variant.upper()}_{flash_mb}MB_H"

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
        f"// MCUboot move-swap reserves a {MCUBOOT_SLOT_TRAILER_SIZE}-byte trailer at the end of every slot,",
        f"// plus one {MCUBOOT_SLOT_PADDING_SIZE}-byte padding sector for a swap.",
        "// *USABLE_SIZE is the value to pass to mcusign as --slot-size; it is NOT",
        "// the physical partition size.  The image header and TLV are part of that",
        "// usable area.",
        "//",
        "// For each slot, *_OFF/*_SIZE describe the MCUboot slot (including MCUboot",
        "// header and reserved trailer) while *_PARTITION_OFF/*_PARTITION_SIZE describe",
        "// the ESP-IDF partition table entry.  They differ for Image 0: the ESP-IDF app",
        "// must start on a 64 KiB boundary and the MCUboot header sits just before it.",
        "",
        c_define("NF_MCUBOOT_FLASH_SIZE", layout.flash_size),
        c_define("NF_MCUBOOT_BOOTLOADER_OFFSET", layout.bootloader_offset),
        c_define("NF_MCUBOOT_PARTITION_TABLE_OFFSET", layout.partition_table_offset),
        c_define("NF_MCUBOOT_FLASH_SECTOR_SIZE", SECTOR_SIZE),
        c_define("NF_MCUBOOT_HEADER_SIZE", layout.header_size),
        c_define("NF_MCUBOOT_SLOT_TRAILER_SIZE", MCUBOOT_SLOT_TRAILER_SIZE),
        c_define("NF_MCUBOOT_SLOT_PADDING_SIZE", MCUBOOT_SLOT_PADDING_SIZE),
        "",
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG0_PRI "{layout.part("clr_0").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG0_SEC "{layout.part("clr_1").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG1_PRI "{layout.part("deploy_0").name}"',
        f'#define NF_MCUBOOT_PARTITION_LABEL_IMG1_SEC "{layout.part("deploy_1").name}"',
        "",
    ]

    for slot in layout.slots:
        prefix = f"NF_MCUBOOT_SLOT_{slot.key}"
        lines.extend(
            [
                c_define(f"{prefix}_OFF", slot.off),
                c_define(f"{prefix}_SIZE", slot.size),
                c_define(f"{prefix}_PARTITION_OFF", slot.partition_off),
                c_define(f"{prefix}_PARTITION_SIZE", slot.partition_size),
                f"#define {prefix}_USABLE_SIZE ({prefix}_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE - NF_MCUBOOT_SLOT_PADDING_SIZE)",
                f"// {slot.usable_size} bytes usable per slot ({slot.usable_size // 1024} KiB), including header and TLV.",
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
