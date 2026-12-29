"""Opt-in Fabric transport. Only explicitly authorized targets receive inputs."""

import json
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path

from lower import invoke, reference
from mncs_fabric.api import FabricClient
from mncs_fabric.artifacts import build_manifest
from mncs_fabric.bundles import build_bundle_archive
from mncs_fabric.models import validate_job_plan


def dispatch(client, root, worker, packet, device):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / "request"
        folder.mkdir()
        extra = (
            ("fold.bin", "fold.frag", "fold.vert", "fold_wire.py")
            if (root / "fold.bin").exists()
            else ("map.glsl",)
        )
        if (root / "ieee4.spv").exists():
            extra = (
                "ieee_wire.py",
                "ieee4.spv",
                f"strict{packet[0]}.spv",
                "ieee8.spv" if packet[0] == 8 else "promoted.spv",
            )
        else:
            extra = ("product.spv", "vc4.py", *extra)
        for name in ("vulkan.py", "device_job.py", *extra):
            shutil.copyfile(root / name, folder / name)
        (folder / "input.bin").write_bytes(packet)
        (folder / "target.json").write_text(json.dumps(device))
        manifest = build_manifest(folder)
        identity = manifest["manifest_identity"]
        archive = Path(temp) / "request.zip"
        if build_bundle_archive(folder, archive).category != "PASS":
            raise RuntimeError("bundle failed")
        plan = validate_job_plan(
            {
                "schema_version": "mncs-fabric.job-plan.v0.1",
                "job_id": "gpu:" + secrets.token_hex(12),
                "candidate_identity": identity,
                "evaluator_identity": None,
                "artifact_manifest_identity": identity,
                "argv": ["@python", "device_job.py"],
                "working_directory": ".",
                "timeout_seconds": 50,
                "output_limit_bytes": 16384,
                "environment": {},
                "required_capabilities": ["python"],
                "result_paths": [],
                "network_policy": "DECLARED_OFFLINE",
            }
        )
        (envelope,) = client.execute(
            plan, manifest, worker_id=worker, execution_bundle_archive=archive
        )
        record = envelope["record"]
        print(
            worker,
            "probe" if device is None else "execute",
            envelope["receipt_identity"],
            record["outcome"],
            file=sys.stderr,
        )
        if (
            envelope["disposition"] != "EXECUTED"
            or envelope["worker_identity"] != worker
            or record["worker_identity"] != worker
            or record["artifact_manifest_identity"] != identity
            or record["job_identity"] != plan["job_identity"]
            or record["outcome"] != "PASS"
            or record["exit_code"] != 0
            or record["stdout"]["truncated"]
        ):
            raise RuntimeError("unverified Fabric execution")
        return json.loads(record["stdout"]["captured_utf8"])


def sessions(client, authorized):
    return {
        row["worker_id"]: (
            row["membership_id"],
            row["session_generation"],
            row["session_id"],
        )
        for row in client.workers()
        if row["worker_id"] in authorized
        and row["available"]
        and row["capability_observation_fresh"]
        and "python" in row["capabilities"]
    }


def run(root, vm, workers, packet, expected):
    if not 1 <= len(workers) <= 8 or not (root / "choose_current.json").is_file():
        raise SystemExit(
            "require 1–8 authorized workers and a Fabric-enabled map bundle"
        )
    client = FabricClient.connect(
        Path.home() / ".local/state/mncs-fabric/controller.sock"
    )
    try:
        probe = bytes([2, 1, 2, 3, 4, 5, 6, 7, 8])
        if (root / "fold.bin").exists():
            probe = bytes(
                [
                    4,
                    2,
                    0,
                    144,
                    136,
                    0,
                    0,
                    120,
                    132,
                    1,
                    1,
                    160,
                    128,
                    3,
                    2,
                    128,
                    136,
                    2,
                    3,
                    1,
                    0,
                ]
            )
        ieee = (root / "ieee4.spv").exists()
        if ieee:
            w = packet[0]
            probe = (
                bytes([w, 1, 2, 2, 1, 0, 1, 2, 0, 0, 0, 0])
                + bytes(w)
                + (1).to_bytes(w, "little") * 2
                + bytes(5 * w)
            )
        answer = reference(vm, root, probe)
        current = sessions(client, workers)
        candidates = []
        for worker in sorted(current):
            started = time.monotonic()
            for row, data in dispatch(client, root, worker, probe, None):
                if bytes.fromhex(data) != answer:
                    if ieee:
                        print("Failed precision probe", worker, row, file=sys.stderr)
                        continue
                    raise SystemExit("incorrect GPU probe on " + worker)
                candidates.append((worker, row, started))
        active = sessions(client, workers)
        rows = bytearray()
        for worker, device, started in candidates:
            age = min(255, int(time.monotonic() - started))
            rows.extend((device[1], int(active.get(worker) == current[worker]), age))
            if ieee:
                rows.append(packet[0])
        policy = ("choose_ieee", packet[:1]) if ieee else ("choose_current",)
        index = invoke(vm, root, *policy, bytes(rows), module="mncs.fabric.gpu.v1")[
            "Integer"
        ]["value"]
        if index == 128:
            raise SystemExit(69)
        worker, row, started = candidates[index]
        if (
            sessions(client, workers).get(worker) != current[worker]
            or time.monotonic() - started >= 120
        ):
            raise SystemExit("GPU session changed or expired")
        result = dispatch(client, root, worker, packet, row)
        if (
            result != [[row, expected.hex()]]
            or sessions(client, workers).get(worker) != current[worker]
        ):
            raise SystemExit("GPU result or session mismatch")
        print("verified", worker, row, file=sys.stderr)
        return bytes.fromhex(result[0][1])
    finally:
        client.close()
