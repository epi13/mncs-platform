"""Exercise the newly built example bundle and reject malformed SSA inputs."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

vm, folder = sys.argv[1:]
root = Path(folder).resolve()
sys.path.insert(0, str(root))
from lower import invoke, project, reference


def check(ok):
    if not ok:
        raise ValueError("map conformance failure")


def original(x, y):
    args = [
        {"integer": {"type": {"bits": 64, "signed": False}, "value": v}} for v in (x, y)
    ]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "args"
        path.write_text(json.dumps(args))
        raw = subprocess.check_output(
            [
                vm,
                "run",
                "--artifact",
                root / "source.json",
                "--callable",
                "mncs.compute.example::blend",
                "--args",
                path,
            ],
            timeout=30,
        )
    return json.loads(raw)["record"]["returned"][0]["Integer"]["value"]


for x, y in [(0, 0), (1, 2), (11, 8), (255, 255)]:
    check(reference(vm, root, bytes([1, x, y])) == bytes([min(255, original(x, y))]))
for code in [[], [1], [1, 0, 2], [4, 0, 0], [3, 1, 1], [2, 0, 0, 2, 2, 2]]:
    for fn in ("lower", "gles"):
        check(not invoke(vm, root, fn, bytes(code))["Sequence"]["elements"])
for packet in [b"", bytes([0]), bytes([33]), bytes([1, 2]), bytes([1, 2, 3, 4])]:
    try:
        reference(vm, root, packet)
    except ValueError:
        continue
    raise ValueError("malformed packet admitted")
artifact = json.loads((root / "source.json").read_bytes())


def selected(artifact):
    elems = invoke(vm, root, "select_ops", project(artifact))["Sequence"]["elements"]
    return bytes(v["Byte"] for v in elems)


check(selected(artifact) == (root / "map.bin").read_bytes())
for node in artifact["code"]["mncs-selected-ssa"]["module"]["nodes"]:
    if node == {"S": "add"}:
        node["S"] = "sub"
check(not selected(artifact))
print("PASS scalar VM parity, malformed programs, packets and unsupported operator")
