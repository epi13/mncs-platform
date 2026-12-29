"""Exercise the admitted IEEE VM against fixtures independent of the VM."""

import sys
from pathlib import Path

from check_ieee import vectors
from lower import reference

root = Path(__file__).resolve().parent
vm = sys.argv[1]
for width in (4, 8):
    cases = list(vectors(width))
    for name, packet, expected in cases:
        if reference(vm, root, packet) != expected:
            raise SystemExit(f"failed {width} {name}")
    # No result is permitted from any lane on fault.
    for program in (
        [8, 0, 0, 0],
        [9, 0, 1, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 5, 8, 0, 0],
        [6, 1, 0, 0],
    ):
        packet = (
            bytes([width, 1, 4, len(program) // 4, *program])
            + bytes(width)
            + (8).to_bytes(width, "little")
            + bytes(6 * width)
        )
        try:
            reference(vm, root, packet)
        except ValueError as error:
            if str(error) != "invalid map request":
                raise
        else:
            raise SystemExit("accepted invalid program")
    print(width * 8, "passed", len(cases), "groups and 4 rejection cases")
