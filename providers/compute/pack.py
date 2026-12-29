"""Serialize the returned MNCS words, without translating shader semantics."""

import json
import struct
import sys

result = json.load(sys.stdin)
if result["outcome"]["kind"] != "completed":
    raise SystemExit(result["outcome"])
words = result["record"]["returned"][0]["Sequence"]["elements"]
sys.stdout.buffer.write(
    b"".join(struct.pack("<I", w["Integer"]["value"]) for w in words)
)
