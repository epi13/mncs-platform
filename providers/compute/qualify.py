"""Device-by-device qualification. No CPU fallback. Run from the bundle."""

import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
vc4 = sys.argv[1:] == ["--vc4"]
cmd = [sys.executable, str(root / ("vc4.py" if vc4 else "vulkan.py"))]
if vc4:
    rows = [(0, 1, "VC4")]
else:
    listing = subprocess.run(
        cmd + ["--list"], stdout=subprocess.PIPE, timeout=10, check=False
    )
    if listing.returncode:
        sys.exit(listing.returncode)
    rows = json.loads(listing.stdout)
print("inventory", rows, flush=True)
passed = 0
failed = 0
for index, kind, name in rows:
    if kind not in (1, 2, 3):
        continue
    try:
        for n in (1, 2, 3, 17, 32):
            a = bytes((i * 7 + 3) % 6 for i in range(n * n))
            b = bytes((i * 11 + 2) % 7 for i in range(n * n))
            if n == 1:
                a = b = bytes([255])
            expected = bytes(
                min(255, sum(a[i * n + k] * b[k * n + j] for k in range(n)))
                for i in range(n)
                for j in range(n)
            )
            got = subprocess.check_output(
                cmd + [str(index)], input=bytes([n]) + a + b, timeout=10
            )
            if got != expected:
                raise ValueError(
                    f"mismatch at n={n} got {got[:12]} expected {expected[:12]}"
                )
        print("PASS", index, name, flush=True)
        passed += 1
    except (ValueError, subprocess.SubprocessError, OSError) as error:
        print("FAIL", index, name, error, flush=True)
        failed += 1
sys.exit(1 if failed else 0 if passed else 69)
