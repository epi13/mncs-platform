"""Project a freshly admitted Gen 10 SSA artifact into bounded MNCS map inputs."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def project(artifact):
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
    result = invoke(vm, root, "cpu", (root / "map.bin").read_bytes(), packet)
    data = bytes(v["Byte"] for v in result["Sequence"]["elements"])
    if not data:
        raise ValueError("invalid map request")
    return data


if __name__ == "__main__":
    vm, folder = sys.argv[1:]
    root = Path(folder)
    rows = project(json.loads((root / "source.json").read_bytes()))
    selected = invoke(vm, root, "select_ops", rows)["Sequence"]["elements"]
    code = bytes(v["Byte"] for v in selected)
    if not code:
        raise ValueError("unsupported operation or interval exceeds exact domain")
    words = invoke(vm, root, "lower", code)["Sequence"]["elements"]
    lines = invoke(vm, root, "gles", code)["Sequence"]["elements"]
    if not words or not lines:
        raise ValueError("kernel exceeds the exact arithmetic domain")
    (root / "product.spv").write_bytes(
        b"".join(struct.pack("<I", w["Integer"]["value"]) for w in words)
    )
    (root / "map.glsl").write_bytes(bytes(v["Byte"] for v in lines))
    (root / "map.bin").write_bytes(code)
