#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Tests for the ESP32 MCUboot partition layout generator."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import esp32_layout as layout  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_4MB = REPO_ROOT / "targets/ESP32/_IDF/esp32/partitions_nanoclr_mcuboot_4mb.csv"
HEADER_4MB = REPO_ROOT / "MCUboot/port/esp32/mcuboot_layout_esp32_4mb.h"
BOOTLOADER_CONF = REPO_ROOT / "MCUboot/port/esp32/bootloader.conf"

VALID_CSV = """\
# NOTE: CONFIG_BOOTLOADER_OFFSET_IN_FLASH=0x1000 and CONFIG_PARTITION_TABLE_OFFSET=0x20000
# CONFIG_ESP_IMAGE0_PRIMARY_START_ADDRESS=0x2F000
# CONFIG_ESP_APPLICATION_SIZE=0x181000
# CONFIG_ESP_IMAGE0_SECONDARY_START_ADDRESS=0x1B0000
# CONFIG_ESP_IMAGE1_PRIMARY_START_ADDRESS=0x346000
# CONFIG_ESP_IMAGE1_SECONDARY_START_ADDRESS=0x3A3000
# CONFIG_ESP_IMAGE1_SIZE=0x5D000
nvs,       data, nvs,      0x21000,  0x6000,
phy_init,  data, phy,      0x27000,  0x1000,
clr_0,     app,  ota_0,    0x30000,  0x180000,
clr_1,     app,  ota_1,    0x1B0000, 0x180000,
config,    data, littlefs, 0x340000, 0x6000,
deploy_0,  data, 0x84,     0x346000, 0x5D000,
deploy_1,  data, 0x84,     0x3A3000, 0x5D000,
"""


class LayoutTests(unittest.TestCase):
    def parse_text(self, text: str, name: str = "partitions_nanoclr_mcuboot_4mb.csv") -> layout.Layout:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "esp32" / name
            path.parent.mkdir()
            path.write_text(text, encoding="utf-8")
            return layout.parse_csv(path)

    def test_checked_in_4mb_layout_is_valid(self):
        parsed = layout.parse_csv(CSV_4MB)
        self.assertEqual(layout.validate(parsed), [])
        self.assertEqual(parsed.part("deploy_0").offset, 0x346000)
        self.assertEqual(parsed.part("deploy_0").size, 0x5D000)
        self.assertEqual(parsed.part("clr_0").offset, 0x30000)
        self.assertEqual(parsed.part("clr_1").end, 0x330000)
        self.assertEqual(parsed.part("clr_1").offset % 0x10000, 0)
        self.assertGreaterEqual(parsed.partition_table_offset - parsed.bootloader_offset, 0x1F000)

        self.assertEqual(parsed.header_size, 0x1000)
        self.assertEqual(parsed.slot("clr_0").off, 0x2F000)
        self.assertEqual(parsed.slot("clr_0").size, 0x181000)
        self.assertEqual(parsed.slot("clr_0").usable_size, 0x17E000)
        self.assertEqual(parsed.slot("clr_1").off, 0x1B0000)
        self.assertEqual(parsed.slot("clr_1").size, 0x181000)
        self.assertEqual(parsed.slot("clr_1").usable_size, 0x17E000)
        self.assertEqual(parsed.slot("deploy_0").off, 0x346000)
        self.assertEqual(parsed.slot("deploy_0").size, 0x5D000)
        self.assertEqual(parsed.slot("deploy_0").usable_size, 0x5A000)
        self.assertEqual(parsed.slot("deploy_1").off, 0x3A3000)
        self.assertEqual(parsed.slot("deploy_1").size, 0x5D000)
        self.assertEqual(parsed.slot("deploy_1").usable_size, 0x5A000)

        # The primary slot starts one header sector before clr_0; the secondary
        # slot extends one header sector past clr_1 to stay the same size.
        self.assertEqual(parsed.slot("clr_0").off + parsed.header_size, parsed.part("clr_0").offset)
        self.assertEqual(parsed.slot("clr_1").end, parsed.part("clr_1").end + parsed.header_size)

    def test_checked_in_slot_geometry_matches_bootloader_conf(self):
        parsed = layout.parse_csv(CSV_4MB)
        conf = layout.parse_config(BOOTLOADER_CONF.read_text(encoding="utf-8"))

        expected = {
            "clr_0": ("CONFIG_ESP_IMAGE0_PRIMARY_START_ADDRESS", "CONFIG_ESP_APPLICATION_SIZE"),
            "clr_1": ("CONFIG_ESP_IMAGE0_SECONDARY_START_ADDRESS", "CONFIG_ESP_APPLICATION_SIZE"),
            "deploy_0": ("CONFIG_ESP_IMAGE1_PRIMARY_START_ADDRESS", "CONFIG_ESP_IMAGE1_SIZE"),
            "deploy_1": ("CONFIG_ESP_IMAGE1_SECONDARY_START_ADDRESS", "CONFIG_ESP_IMAGE1_SIZE"),
        }
        for label, (start_key, size_key) in expected.items():
            slot = parsed.slot(label)
            self.assertEqual(conf[start_key], slot.off, f"{label}: {start_key}")
            self.assertEqual(conf[size_key], slot.size, f"{label}: {size_key}")

    def test_nvs_does_not_overlap_bootloader(self):
        parsed = layout.parse_csv(CSV_4MB)
        bootloader_end = parsed.partition_table_offset
        self.assertGreaterEqual(parsed.part("nvs").offset, bootloader_end + layout.PARTITION_TABLE_SIZE)

    def test_checked_in_header_is_current(self):
        result = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("esp32_layout.py")),
                str(CSV_4MB.relative_to(REPO_ROOT)),
                "-o",
                str(HEADER_4MB.relative_to(REPO_ROOT)),
                "--check",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_validator_rejects_bootloader_overlap(self):
        text = VALID_CSV.replace("nvs,       data, nvs,      0x21000,  0x6000,", "nvs,       data, nvs,      0x9000,   0x6000,")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("overlaps" in error for error in errors), errors)

    def test_validator_rejects_unequal_slots(self):
        text = VALID_CSV.replace("clr_1,     app,  ota_1,    0x1B0000, 0x180000,", "clr_1,     app,  ota_1,    0x1B0000, 0x170000,")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("same size" in error or "slot size must equal" in error for error in errors), errors)

    def test_validator_rejects_misaligned_app_slot(self):
        text = VALID_CSV.replace("clr_1,     app,  ota_1,    0x1B0000, 0x180000,", "clr_1,     app,  ota_1,    0x1B8000, 0x180000,")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("64 KiB aligned" in error for error in errors), errors)

    def test_validator_rejects_wrong_label_type(self):
        text = VALID_CSV.replace("clr_0,     app,  ota_0,", "clr_0,     data, ota_0,")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("expected app/ota_0" in error for error in errors), errors)

    def test_validator_requires_known_partition_names(self):
        text = VALID_CSV.replace("clr_0,", "primary,")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("missing required partition 'clr_0'" in error for error in errors), errors)

    def test_validator_rejects_slot_not_covering_header_partition_gap(self):
        text = VALID_CSV.replace("CONFIG_ESP_IMAGE0_PRIMARY_START_ADDRESS=0x2F000", "CONFIG_ESP_IMAGE0_PRIMARY_START_ADDRESS=0x30000")
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("header sector before clr_0" in error for error in errors), errors)

    def test_validator_rejects_slot_overlapping_config(self):
        text = VALID_CSV.replace(
            "CONFIG_ESP_IMAGE0_SECONDARY_START_ADDRESS=0x1B0000",
            "CONFIG_ESP_IMAGE0_SECONDARY_START_ADDRESS=0x330000",
        )
        errors = layout.validate(self.parse_text(text))
        self.assertTrue(any("overlaps config" in error for error in errors), errors)

    def test_generated_header_uses_usable_sizes(self):
        parsed = layout.parse_csv(CSV_4MB)
        header = layout.render_header(parsed, "source.csv")
        self.assertIn("#define NF_MCUBOOT_HEADER_SIZE 0x00001000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_TRAILER_SIZE 0x00002000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_PADDING_SIZE 0x00001000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_IMG0_PRI_OFF 0x0002F000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_IMG0_PRI_SIZE 0x00181000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_OFF 0x00030000U", header)
        self.assertIn("#define NF_MCUBOOT_SLOT_IMG0_PRI_PARTITION_SIZE 0x00180000U", header)
        self.assertIn(
            "#define NF_MCUBOOT_SLOT_IMG1_PRI_USABLE_SIZE "
            "(NF_MCUBOOT_SLOT_IMG1_PRI_SIZE - NF_MCUBOOT_SLOT_TRAILER_SIZE - NF_MCUBOOT_SLOT_PADDING_SIZE)",
            header,
        )
        self.assertIn("#define NF_MCUBOOT_PARTITION_LABEL_IMG0_PRI \"clr_0\"", header)
        self.assertNotIn("\"primary\"", header)


if __name__ == "__main__":
    unittest.main()
