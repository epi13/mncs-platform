"""Bounded Fabric worker transport. No shell or VM is needed on the worker."""

import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
packet = (root / "input.bin").read_bytes()
target = json.loads((root / "target.json").read_bytes())
vk = [sys.executable, str(root / "vulkan.py")]
rows = []
try:
    listing = subprocess.run(
        vk + ["--list"], stdout=subprocess.PIPE, timeout=5, check=False
    )
    if listing.returncode == 0:
        rows = [row for row in json.loads(listing.stdout) if row[1] in (1, 2, 3)]
except subprocess.TimeoutExpired:
    pass
if (
    not (root / "ieee4.spv").exists()
    and Path("/sys/bus/platform/drivers/vc4-drm").exists()
):
    rows.append([0, 6, "VC4"])
answers = []
for row in rows[:4]:
    if target is not None and target != row:
        continue
    cmd = [sys.executable, str(root / "vc4.py")] if row[1] == 6 else vk + [str(row[0])]
    try:
        result = subprocess.run(
            cmd, input=packet, stdout=subprocess.PIPE, timeout=8, check=False
        )
        if result.returncode == 0 and len(result.stdout) <= 1024:
            answers.append([row, result.stdout.hex()])
    except subprocess.TimeoutExpired:
        continue
print(json.dumps(answers))
