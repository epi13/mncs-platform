"""Independent float32 oracle for the provided greater/multiply/add example."""

import json
import struct
import subprocess
import sys
from pathlib import Path


def cases():
    for n in (1, 2, 7, 16, 32):
        for width in sorted({1, n, 4 if n % 4 == 0 else n}):
            for mode in range(3):
                count = n // width
                p = bytearray([n, width, mode])
                for i in range(n):
                    p.extend(
                        (
                            (i * 43 + 11) % 256,
                            (i * 71 + 239) % 256,
                            (i * 3 + 1) % n,
                            (n - 1 - i // 2) % n,
                        )
                    )
                p.extend(reversed(range(count)))
                yield bytes(p)
    yield bytes([2, 2, 0, 144, 128, 0, 0, 112, 144, 1, 1, 0])
    yield bytes([2, 1, 0, 128, 128, 0, 0, 0, 0, 1, 1, 0, 1])
    yield bytes([32, 32, 0] + [255, 0, 0, 0] * 32 + [0])


def oracle(p):
    n, w, mode = p[:3]
    result = [0.0] * (n // w)
    for g, dst in enumerate(p[3 + 4 * n :]):
        group = []
        for i in range(g * w, (g + 1) * w):
            a = (p[3 + 4 * p[5 + 4 * i]] - 128) / 16
            b = (p[4 + 4 * p[6 + 4 * i]] - 128) / 16
            group.append(a * b if a > b else a + b)
        result[dst] = (sum, min, max)[mode](group)
    return b"".join(struct.pack("<f", v if v else 0.0) for v in result)


def batch():
    """Retain one Vulkan instance. Device, memory and pipeline are per case."""
    import vulkan as vk

    if not vk.fold:
        raise ValueError("expected a fold bundle")
    instance = vk.create(
        "Instance", vk.ptr(vk.info(1, vk.U(), vk.P(), vk.U(), vk.P(), vk.U(), vk.P()))
    )
    passed = 0
    try:
        for _, kind, name, gpu, family in vk.devices(instance):
            if kind not in (1, 2, 3):
                continue
            for i, p in enumerate(cases()):
                if vk.dispatch(gpu, family, p) != oracle(p):
                    raise ValueError((name, i))
            print("PASS", name, i + 1, flush=True)
            passed += 1
    finally:
        vk.vk("DestroyInstance", instance, None)
    return 0 if passed else 69


def main():
    if sys.argv[1:] == ["--batch"]:
        return batch()
    root = Path(__file__).resolve().parent
    pi = sys.argv[1:] == ["--vc4"]
    cmd = [sys.executable, str(root / ("vc4.py" if pi else "vulkan.py"))]
    if pi:
        rows = [[0, 6, "VC4"]]
    else:
        listing = subprocess.run(
            cmd + ["--list"], capture_output=True, check=False, timeout=10
        )
        if listing.returncode:
            print(listing.stderr.decode(), file=sys.stderr)
            return listing.returncode
        rows = json.loads(listing.stdout)
    passed = 0
    for idx, kind, name in rows:
        if kind not in (1, 2, 3, 6):
            continue
        for i, p in enumerate(cases()):
            r = subprocess.run(
                cmd + [str(idx)], input=p, capture_output=True, timeout=10, check=False
            )
            if r.returncode or r.stdout != oracle(p):
                print(
                    "FAIL",
                    name,
                    i,
                    p[:10].hex(),
                    r.stdout[:20].hex(),
                    oracle(p)[:20].hex(),
                    r.stderr[:500],
                    flush=True,
                )
                return 1
        print("PASS", name, i + 1, flush=True)
        passed += 1
    return 0 if passed else 69


if __name__ == "__main__":
    sys.exit(main())
