"""Project a freshly admitted Gen 10 SSA artifact into bounded MNCS map inputs."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def decode(artifact):
    graph = artifact["code"]["mncs-selected-ssa"]["module"]

    def read(index):
        node = graph["nodes"][index]
        if node == "N":
            return None
        if "A" in node:
            return [read(i) for i in node["A"]]
        if "O" in node:
            return {read(k): read(v) for k, v in node["O"]}
        return next(iter(node.values()))

    module = read(graph["root"])
    if module["schema_version"] != "0.5":
        raise ValueError("unsupported SSA version")
    (fn,) = module["functions"]
    return fn


def project(artifact):
    fn = decode(artifact)
    body, error = fn["blocks"]
    if body["path"] != "normal" or error["path"] != "error" or error["instructions"]:
        raise ValueError("only straight-line scalar functions are supported")
    a, b = fn["inputs"]
    (result,) = fn["outputs"]
    u64 = {"integer": {"bits": 64, "signed": False}}
    if any(value["ty"] != u64 for value in (a, b, result)):
        raise ValueError("expected (u64,u64) -> u64")
    regs = [a["identity"], b["identity"]]
    code = bytearray()
    for inst in body["instructions"]:
        (out,) = inst["outputs"]
        if (
            out["ty"] != u64
            or inst["effects"]
            or inst["capability_uses"]
            or inst["contracts"]
            or inst["obligations"]
        ):
            raise ValueError("unsupported instruction metadata")
        kind = inst["kind"]
        if "Constant" in kind and kind["Constant"]["ty"] == u64:
            code.extend(b"lit" + bytes([kind["Constant"]["value"], 0]))
        elif "Integer" in kind and kind["Integer"]["intent"] == "checked":
            op = kind["Integer"]["operator"].encode("ascii")
            if len(op) != 3 or op == b"lit":
                raise ValueError("unsupported checked operator")
            left, right = inst["inputs"]
            code.extend(op + bytes([regs.index(left), regs.index(right)]))
        else:
            raise ValueError("unsupported map instruction")
        regs.append(out["identity"])
    if not 5 <= len(code) <= 40 or body["terminator"] != {
        "Return": {"values": [regs[-1]]}
    }:
        raise ValueError("expected one to eight instructions returning the last value")
    return bytes(code)


def project_fold(artifact):
    """Follow actual SSA edges and preserve operand order at each join."""
    fn = decode(artifact)
    f64 = {"float": {"bits": 64}}
    a, b = fn["inputs"]
    (out,) = fn["outputs"]
    if any(v["ty"] != f64 for v in (a, b, out)):
        raise ValueError("expected (f64,f64) -> f64")
    entry = fn["blocks"][0]
    blocks = {b["identity"]: b for b in fn["blocks"] if b["path"] == "normal"}
    used = {entry["identity"]}

    def one(block, ids):
        (inst,) = block["instructions"]
        if inst["inputs"] != ids or any(
            inst[k] for k in ("effects", "capability_uses", "contracts", "obligations")
        ):
            raise ValueError("expected ordered, pure binary operands")
        (value,) = inst["outputs"]
        return inst["kind"], value

    inputs = [a["identity"], b["identity"]]
    kind, cond = one(entry, inputs)
    branch = entry["terminator"]["ConditionalBranch"]
    if branch["condition"] != cond["identity"]:
        raise ValueError("unexpected predicate")
    predicate = kind["FloatCompare"]["predicate"].encode("ascii")

    def arm(side):
        target = branch[side + "_target"]
        passed = branch[side + "_arguments"]
        expected = inputs
        while target not in used:
            used.add(target)
            block = blocks[target]
            if passed != expected or len(block["parameters"]) != 2:
                raise ValueError("unexpected branch arguments")
            expected = [p["identity"] for p in block["parameters"]]
            term = block["terminator"]
            if block["instructions"]:
                kind, value = one(block, expected)
                if value["ty"] != f64 or term != {
                    "Return": {"values": [value["identity"]]}
                }:
                    raise ValueError("expected direct float return")
                return kind["Float"]["operator"].encode("ascii")
            target = term["Branch"]["target"]
            passed = term["Branch"]["arguments"]
        raise ValueError("cyclic or shared arm")

    yes, no = arm("then"), arm("else")
    if len(used) != len(blocks) or (len(predicate), len(yes), len(no)) != (2, 3, 3):
        raise ValueError("unsupported fold structure")
    return predicate + yes + no


def invoke(vm, root, fn, *values, module="mncs.compiler.gpu_map.v1"):
    args = [
        {"sequence": {"values": [{"byte": {"value": b}} for b in v]}} for v in values
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "args"
        path.write_text(json.dumps(args))
        output = json.loads(
            subprocess.check_output(
                [
                    vm,
                    "run",
                    "--artifact",
                    root / (fn + ".json"),
                    "--callable",
                    module + "::" + fn,
                    "--args",
                    path,
                ],
                timeout=90,
            )
        )
    if output["outcome"]["kind"] != "completed":
        raise ValueError(output["outcome"])
    return output["record"]["returned"][0]


def reference(vm, root, packet):
    if (root / "ieee4.spv").exists():
        if len(packet) > 2048:
            raise ValueError("oversize program")
        result = invoke(vm, root, "cpu", packet, module="mncs.compiler.gpu_ieee.v1")
    elif (root / "fold.bin").exists():
        result = invoke(
            vm,
            root,
            "cpu",
            (root / "fold.bin").read_bytes(),
            packet,
            module="mncs.compiler.gpu_fold.v1",
        )
    else:
        result = invoke(vm, root, "cpu", (root / "map.bin").read_bytes(), packet)
    data = bytes(v["Byte"] for v in result["Sequence"]["elements"])
    if not data:
        raise ValueError("invalid map request")
    return data


if __name__ == "__main__":
    vm, folder, *options = sys.argv[1:]
    fold = options == ["fold"]
    module = "mncs.compiler.gpu_fold.v1" if fold else "mncs.compiler.gpu_map.v1"
    root = Path(folder)
    rows = (project_fold if fold else project)(
        json.loads((root / "source.json").read_bytes())
    )
    selected = invoke(vm, root, "select_ops", rows, module=module)["Sequence"][
        "elements"
    ]
    code = bytes(v["Byte"] for v in selected)
    if not code:
        raise ValueError("unsupported operation or interval exceeds exact domain")
    words = invoke(vm, root, "lower", code, module=module)["Sequence"]["elements"]
    lines = invoke(vm, root, "gles", code, module=module)["Sequence"]["elements"]
    if not words or not lines:
        raise ValueError("kernel exceeds the exact arithmetic domain")
    (root / "product.spv").write_bytes(
        b"".join(struct.pack("<I", w["Integer"]["value"]) for w in words)
    )
    expression = bytes(v["Byte"] for v in lines)
    if fold:
        frag = root / "fold.frag"
        frag.write_bytes(frag.read_bytes().replace(b"/*MNCS*/", expression))
        (root / "fold.bin").write_bytes(code)
    else:
        (root / "map.glsl").write_bytes(expression)
        (root / "map.bin").write_bytes(code)
