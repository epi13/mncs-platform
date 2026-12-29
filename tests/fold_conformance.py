"""Compare VM evaluation to the example oracle and reject unsafe requests."""

import sys
from pathlib import Path

vm, folder = sys.argv[1:]
root = Path(folder).resolve()
sys.path.insert(0, str(root))
from check_fold import cases, oracle
from fold_wire import layout
from lower import invoke, reference


def require(ok):
    if not ok:
        raise ValueError("fold conformance failure")


for p in cases():
    require(reference(vm, root, p) == oracle(p))
    require(layout(p) * 4 == len(oracle(p)))
p = bytes([2, 1, 0, 144, 136, 0, 0, 120, 132, 1, 1, 1, 0])
bad = [b"", p[:-1], p + b"\0"]
for slot, value in [
    (0, 0),
    (0, 33),
    (1, 0),
    (1, 3),
    (2, 3),
    (5, 2),
    (10, 2),
    (11, 0),
    (12, 2),
]:
    data = bytearray(p)
    data[slot] = value
    bad.append(bytes(data))
for data in bad:
    try:
        layout(data)
    except SystemExit as e:
        require(e.code == 64)
    else:
        raise ValueError("unsafe layout accepted")
    try:
        reference(vm, root, data)
    except ValueError:
        continue
    raise ValueError("unsafe VM request accepted")
for row in (b"gtdivadd", b"nemuladd", b""):
    result = invoke(vm, root, "select_ops", row, module="mncs.compiler.gpu_fold.v1")
    require(not result["Sequence"]["elements"])
print("PASS 36 fold cases, 12 invalid layouts and 3 invalid programs")
