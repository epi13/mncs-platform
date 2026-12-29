"""Independent fixtures for raw IEEE programs. No CPU fallback."""

import struct
import sys


def vectors(w):
    fmt = "<f" if w == 4 else "<d"

    def f(v):
        return struct.pack(fmt, v)

    def bits(v):
        return v.to_bytes(w, "little")

    z = f(0.0)
    halt = (0, 0, 0, 0)

    def packet(code, lanes, fuel=32):
        return (
            bytes([w, len(lanes), fuel, len(code)])
            + b"".join(bytes(i) for i in code)
            + b"".join(b"".join(l).ljust(8 * w, b"\0") for l in lanes)
        )

    inf = f(float("inf"))
    nan = bits(0x7FC00000 if w == 4 else 0x7FF8000000000000)
    maximum = bits(0x7F7FFFFF if w == 4 else 0x7FEFFFFFFFFFFFFF)
    tiny = bits(1)
    frac = 23 if w == 4 else 52
    for name, op, rows in [
        (
            "addition",
            1,
            [
                (f(1.25), f(-4), f(-2.75)),
                (f(1), f(2 ** (-frac - 1)), f(1)),
                (maximum, maximum, inf),
                (f(-0.0), f(-0.0), f(-0.0)),
            ],
        ),
        (
            "subtraction",
            2,
            [
                (f(-3.5), f(2.25), f(-5.75)),
                (inf, inf, nan),
                (f(1 + 2**-frac), f(1), f(2**-frac)),
            ],
        ),
        (
            "multiplication",
            3,
            [
                (f(-1.5), f(-2.5), f(3.75)),
                (z, inf, nan),
                (maximum, f(1), maximum),
                (z, f(-4), f(-0.0)),
            ],
        ),
        (
            "division",
            4,
            [
                (f(1), f(3), f(1 / 3)),
                (f(4), f(-0.0), f(-float("inf"))),
                (z, z, nan),
                (f(-1), inf, f(-0.0)),
            ],
        ),
        ("subnormal-add", 1, [(tiny, tiny, bits(2))]),
        (
            "underflow",
            3,
            [
                (bits(1 << frac), f(0.5), bits(1 << (frac - 1))),
                (bits(3), f(0.5), bits(2)),
            ],
        ),
        ("nan", 1, [(nan, f(1), nan)]),
    ]:
        yield (
            name,
            packet([(op, 0, 1, 2), halt], [(z, a, b) for a, b, _ in rows]),
            b"".join(v for _, _, v in rows),
        )
    yield (
        "loop",
        packet(
            [(1, 0, 0, 1), (6, 0, 0, 2), halt], [(z, f(0.25), f(1)), (z, f(0.25), f(2))]
        ),
        f(1) + f(2),
    )
    yield (
        "jump",
        packet(
            [(7, 3, 1, 2), (5, 0, 1, 0), (8, 4, 0, 0), (5, 0, 3, 0), halt],
            [(z, f(1), f(2), f(4)), (z, f(2), f(2), f(4))],
        ),
        f(1) + f(4),
    )
    yield (
        "pointer",
        packet(
            [(11, 4, 1, 2), (10, 0, 4, 3), (9, 0, 4, 0), halt],
            [(z, bits(5), bits(2), f(-2.75))],
        ),
        f(-2.75),
    )
    yield (
        "copy-bits",
        packet([(5, 0, 1, 0), halt], [(z, tiny), (z, bits(2 ** (8 * w) - 1))]),
        tiny + bits(2 ** (8 * w) - 1),
    )


def main():
    import vulkan as vk

    instance = vk.instance_for_compute()
    failures = 0
    tested = 0
    try:
        for _, kind, name, gpu, family in vk.devices(instance):
            if kind not in (1, 2, 3):
                continue
            for w in (4, 8):
                if w == 8 and not vk.supports_double(gpu):
                    print(name, "f64 unavailable", flush=True)
                    continue
                ok = 0
                for case, p, want in vectors(w):
                    got = vk.dispatch(gpu, family, p)
                    if got != want:
                        print(
                            name,
                            w * 8,
                            case,
                            "got",
                            got.hex(),
                            "expected",
                            want.hex(),
                            flush=True,
                        )
                        failures += 1
                    else:
                        ok += 1
                print(name, w * 8, "passed", ok, flush=True)
                tested += 1
    finally:
        vk.vk("DestroyInstance", instance, None)
    return 1 if failures else 0 if tested else 69


if __name__ == "__main__":
    sys.exit(main())
