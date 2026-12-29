"""Independent conformance oracle for example.mncs only."""

import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
vc4 = sys.argv[1:] == ["--vc4"]
cmd = [sys.executable, str(root / ("vc4.py" if vc4 else "vulkan.py"))]
if vc4:
    rows = [(0, 6, "VC4")]
else:
    listing = subprocess.run(
        cmd + ["--list"], stdout=subprocess.PIPE, timeout=10, check=False
    )
    if listing.returncode:
        sys.exit(listing.returncode)
    rows = json.loads(listing.stdout)
passed = 0
for index, kind, name in rows:
    if kind not in (1, 2, 3, 6):
        continue
    for n in (1, 2, 3, 17, 32):
        a = bytes((i * 7 + 3) % 19 for i in range(n * n))
        b = bytes((i * 11 + 2) % 17 for i in range(n * n))
        if n == 1:
            a = b = bytes([255])
        expected = bytes(min(255, (x + y) * 3 + x * y) for x, y in zip(a, b))
        got = subprocess.check_output(
            cmd + [str(index)], input=bytes([n]) + a + b, timeout=10
        )
        if got != expected:
            raise ValueError((name, n, got[:16], expected[:16]))
    print("PASS", index, name, flush=True)
    passed += 1
sys.exit(0 if passed else 69)
