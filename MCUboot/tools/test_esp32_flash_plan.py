#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Tests for the ESP32 MCUboot flash-plan validation."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import esp32_flash_plan as plan  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_4MB = REPO_ROOT / "targets/ESP32/_IDF/esp32/partitions_nanoclr_mcuboot_4mb.csv"


class FlashPlanTests(unittest.TestCase):
    def write_file(self, directory: Path, name: str, content: bytes) -> Path:
        path = directory / name
        path.write_bytes(content)
        return path

    def test_rejects_oversized_slot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_file(Path(directory), "big.bin", plan.MCUBOOT_HEADER_MAGIC + b"\0" * 0x5A000)
            errors = plan.check_artifact(path, 0x5A000, plan.MCUBOOT_HEADER_MAGIC, "deployment image")
            self.assertTrue(any("exceeds" in error for error in errors), errors)

    def test_rejects_raw_image_without_mcuboot_magic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_file(Path(directory), "raw.bin", b"\xe9" + b"\0" * 31)
            errors = plan.check_artifact(path, 0x5A000, plan.MCUBOOT_HEADER_MAGIC, "deployment image")
            self.assertTrue(any("magic" in error for error in errors), errors)

    def test_command_preserves_nvs_phy_and_config(self):
        import esp32_layout

        parsed = esp32_layout.parse_csv(CSV_4MB)
        command = plan.build_command(
            "esptool",
            "COM3",
            Path("boot.bin"),
            Path("part.bin"),
            Path("clr.bin"),
            Path("deploy.bin"),
            parsed,
        )
        self.assertIn("0x1000 boot.bin", command)
        self.assertIn("0x20000 part.bin", command)
        # Signed nanoCLR starts at the MCUboot primary slot base, one header
        # sector before the clr_0 app partition.
        self.assertIn("0x2f000 clr.bin", command)
        self.assertNotIn("0x30000 clr.bin", command)
        self.assertIn("0x346000 deploy.bin", command)
        self.assertNotIn("0x21000", command)
        self.assertNotIn("0x27000", command)
        self.assertNotIn("0x340000", command)

    def test_usable_limits_match_generated_layout(self):
        import esp32_layout

        parsed = esp32_layout.parse_csv(CSV_4MB)
        self.assertEqual(parsed.slot("clr_0").usable_size, 0x17E000)
        self.assertEqual(parsed.slot("deploy_0").usable_size, 0x5A000)


if __name__ == "__main__":
    unittest.main()
