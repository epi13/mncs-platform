"""Run with VM executable, artifact directory and optional OpenCL executable."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

vm, directory, *provider = sys.argv[1:]


def call(fn, *args):
    encoded = [{"sequence": {"values": [{"byte": {"value": b}} for b in arg]}}
               for arg in args]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "args"
        path.write_text(json.dumps(encoded))
        raw = subprocess.check_output([
            vm, "run", "--artifact", Path(directory) / (fn + ".json"),
            "--callable", "mncs.platform.compute.v1::" + fn, "--args", path
        ], timeout=30)
    result = json.loads(raw)
    if result["outcome"]["kind"] != "completed":
        raise ValueError(result["outcome"])
    return result["record"]["returned"][0]


def check(condition):
    if not condition:
        raise ValueError("compute conformance failed")


def run(packet, code):
    result = subprocess.run(provider, input=packet, stdout=subprocess.PIPE, timeout=10)
    check(result.returncode == code)
    return result.stdout


for packet in (b"", b"\0", b"!", b"\1\2", b"\1\2\3\4"):
    check(not call("verify", packet, b"")["Boolean"])
    if provider:
        check(run(packet, 64) == b"")

for packet, expected in [
    (bytes([1, 255, 255]), bytes([255])),
    (bytes([2, 1, 2, 3, 4, 5, 6, 7, 8]), bytes([19, 22, 43, 50])),
    (bytes([2, 0, 255, 1, 0, 1, 2, 3, 0]), bytes([255, 0, 1, 2])),
]:
    cpu = call("multiply_cpu", packet)["Sequence"]["elements"]
    check(bytes(v["Byte"] for v in cpu) == expected)
    check(call("verify", packet, expected)["Boolean"])
    check(not call("verify", packet, expected[:-1])["Boolean"])
    check(not call("verify", packet, bytes([expected[0] ^ 1]) + expected[1:])["Boolean"])
    if provider:
        check(run(packet, 0) == expected)

if provider:
    for n in (3, 17, 32):
        matrix = bytes(i % 256 for i in range(n*n))
        identity = bytes(int(i % (n+1) == 0) for i in range(n*n))
        check(run(bytes([n]) + matrix + identity, 0) == matrix)
print("PASS VM CPU + verification" + (" + provider" if provider else ""))

for kinds, expected in [
    ([], 128), ([4, 0, 255], 128), ([1, 2, 4], 1), ([2, 2], 0),
    ([6, 5, 3], 2), ([6, 5], 1), ([6], 0),
]:
    check(call("choose", bytes(kinds))["Integer"]["value"] == expected)
print("PASS automatic selection")
