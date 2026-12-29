"""Transport only. The admitted MNCS artifacts own arithmetic and verification."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def invoke(fn, *values):
    request = [{"sequence": {"values": [{"byte": {"value": b}} for b in value]}}
               for value in values]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "args"
        path.write_text(json.dumps(request))
        result = json.loads(subprocess.check_output([
            args.vm, "run", "--artifact", args.bundle / (fn + ".json"),
            "--callable", "mncs.platform.compute.v1::" + fn, "--args", path
        ], timeout=60))
    if result["outcome"]["kind"] != "completed":
        raise SystemExit(str(result["outcome"]))
    return result["record"]["returned"][0]


parser = argparse.ArgumentParser()
parser.add_argument("bundle", type=Path)
parser.add_argument("--vm", default="mncs-vm")
parser.add_argument("--provider", type=Path, help="trusted one-shot executable")
parser.add_argument("--accelerator", action="store_true", help="request OpenCL accelerator class")
args = parser.parse_args()
packet = sys.stdin.buffer.read(2050)
if not packet or len(packet) > 2049:
    raise SystemExit(64)
if args.provider:
    command = [args.provider.resolve(strict=True)]
    if args.accelerator:
        command.append("accelerator")
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            output, _ = child.communicate(packet, timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise SystemExit(124)
    if child.returncode:
        raise SystemExit(child.returncode)
    if len(output) > 1024 or not invoke("verify", packet, output)["Boolean"]:
        raise SystemExit("invalid provider result")
else:
    if args.accelerator:
        parser.error("--accelerator requires --provider")
    output = bytes(v["Byte"] for v in invoke("multiply_cpu", packet)["Sequence"]["elements"])
    if not output:
        raise SystemExit(64)
    print("MNCS VM CPU", file=sys.stderr)
sys.stdout.buffer.write(output)
