#!/usr/bin/env python3
#
# Copyright (c) .NET Foundation and Contributors
# See LICENSE file in the project root for full license information.
#

"""Emit an MCUboot ECDSA public key as an autogen-pubkey.c replacement."""

from __future__ import annotations

import argparse
from pathlib import Path

from cryptography.hazmat.primitives import serialization


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-k", "--key", type=Path, required=True, help="ECDSA private key PEM")
    parser.add_argument("-o", "--output", type=Path, required=True, help="C file to write")
    args = parser.parse_args()

    private_key = serialization.load_pem_private_key(args.key.read_bytes(), password=None)
    public_key = private_key.public_key()
    der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    lines = ["const unsigned char ecdsa_pub_key[] = {"]
    for offset in range(0, len(der), 12):
        chunk = ", ".join(f"0x{byte:02x}" for byte in der[offset : offset + 12])
        lines.append(f"    {chunk},")
    lines.append("};")
    lines.append(f"const unsigned int ecdsa_pub_key_len = {len(der)};")
    lines.append("")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
