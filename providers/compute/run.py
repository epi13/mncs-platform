"""Transport only. The admitted MNCS artifacts own arithmetic and verification."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def invoke(fn, *values):
    request = [
        {"sequence": {"values": [{"byte": {"value": b}} for b in value]}}
        for value in values
    ]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "args"
        path.write_text(json.dumps(request))
        result = json.loads(
            subprocess.check_output(
                [
                    args.vm,
                    "run",
                    "--artifact",
                    args.bundle / (fn + ".json"),
                    "--callable",
                    "mncs.platform.compute.v1::" + fn,
                    "--args",
                    path,
                ],
                timeout=60,
            )
        )
    if result["outcome"]["kind"] != "completed":
        raise SystemExit(str(result["outcome"]))
    return result["record"]["returned"][0]


def execute(command):
    result = subprocess.run(
        command, input=packet, stdout=subprocess.PIPE, timeout=10, check=True
    )
    if mapped:
        if result.stdout != expected:
            if ieee and not args.provider:
                raise ValueError("device disagreed with MNCS reference")
            raise SystemExit("invalid map result")
        return result.stdout
    if (
        len(result.stdout) > 1024
        or not invoke("verify", packet, result.stdout)["Boolean"]
    ):
        raise SystemExit("invalid provider result")
    return result.stdout


def cpu():
    if mapped:
        print("MNCS VM CPU", file=sys.stderr)
        return expected
    output = bytes(
        v["Byte"] for v in invoke("multiply_cpu", packet)["Sequence"]["elements"]
    )
    if not output:
        raise SystemExit(64)
    print("MNCS VM CPU", file=sys.stderr)
    return output


def automatic():
    candidates = []
    vk = [sys.executable, str(args.bundle / "vulkan.py")]
    try:
        rows = json.loads(subprocess.check_output(vk + ["--list"], timeout=10))
        for index, kind, _ in rows:
            candidates.append((kind, vk + [str(index)]))
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print("Vulkan unavailable", error, file=sys.stderr)
    cl = args.bundle / "product-cl"
    if not mapped and cl.is_file():
        candidates.append((5, [cl.resolve()]))
    if not ieee and Path("/sys/bus/platform/drivers/vc4-drm").exists():
        candidates.append((6, [sys.executable, str(args.bundle / "vc4.py")]))
    while candidates:
        index = invoke("choose", bytes(kind for kind, _ in candidates))["Integer"][
            "value"
        ]
        if index == 128:
            break
        _, command = candidates.pop(index)
        try:
            return execute(command)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            print("Device failed", error, file=sys.stderr)
    if args.require_gpu:
        raise SystemExit(69)
    return cpu()


parser = argparse.ArgumentParser()
parser.add_argument("bundle", type=Path, help="trusted local compute bundle")
parser.add_argument("--vm", default="mncs-vm")
modes = parser.add_mutually_exclusive_group()
modes.add_argument("--provider", type=Path, help="trusted one-shot executable")
modes.add_argument("--cpu", action="store_true")
modes.add_argument(
    "--fabric-worker",
    action="append",
    help="authorized map destination, repeat to allow scheduling",
)
modes.add_argument(
    "--require-gpu", action="store_true", help="disable automatic CPU fallback"
)
parser.add_argument(
    "--accelerator", action="store_true", help="request OpenCL accelerator class"
)
args = parser.parse_args()
if args.accelerator and not args.provider:
    parser.error("--accelerator requires --provider")
packet = sys.stdin.buffer.read(2050)
if not packet or len(packet) > 2049:
    raise SystemExit(64)
fold = (args.bundle / "fold.bin").exists()
ieee = (args.bundle / "ieee4.spv").exists()
if sum([ieee, fold, (args.bundle / "map.bin").exists()]) > 1:
    raise SystemExit("ambiguous compute bundle")
assets = (
    (
        "ieee4.spv",
        "ieee8.spv",
        "strict4.spv",
        "strict8.spv",
        "promoted.spv",
        "ieee_wire.py",
        "cpu.json",
    )
    if ieee
    else (
        (
            "fold.bin",
            "fold.frag",
            "fold.vert",
            "fold_wire.py",
            "cpu.json",
            "source.json",
        )
        if fold
        else ("map.bin", "map.glsl", "cpu.json", "source.json")
    )
)
parts = [(args.bundle / name).is_file() for name in assets]
if any(parts) and not all(parts):
    raise SystemExit("incomplete map bundle")
mapped = all(parts)
if mapped:
    from lower import reference

    expected = reference(args.vm, args.bundle, packet)
if args.fabric_worker:
    if not mapped:
        parser.error("Fabric scheduling requires a map bundle")
    from fleet import run

    output = run(args.bundle, args.vm, args.fabric_worker, packet, expected)
elif args.provider:
    command = [args.provider.resolve(strict=True)]
    if args.accelerator:
        command.append("accelerator")
    try:
        output = execute(command)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except subprocess.TimeoutExpired:
        raise SystemExit(124)
else:
    output = cpu() if args.cpu else automatic()
sys.stdout.buffer.write(output)
