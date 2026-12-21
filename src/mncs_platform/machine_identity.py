"""Bounded Linux machine identity provider using an MNCS value application.

Linux path access stays here. Validation and fingerprint computation run in the
Platform-owned MNCS application over typed, bounded stdin.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "mncs.platform.machine-identity-value/1"
PROVIDER_ID = "linux.machine-id+mncs-native/0.1"
MAX_MACHINE_ID_BYTES = 64
MAX_INPUT_BYTES = 1024
MAX_OUTPUT_BYTES = 512
APPLICATION = Path(__file__).resolve().parents[2] / "apps" / "platform-machine-identity.json"


def _fact(status: str, value: str | None = None) -> dict[str, Any]:
    fact: dict[str, Any] = {"status": status, "value": value}
    if status == "observed":
        fact["source"] = "machine-id-sha256-128"
    return fact


def _read_machine_id(path: Path) -> tuple[bytes | None, str | None]:
    """Read one regular machine-id file without following its final symlink."""

    nofollow = getattr(os, "O_NOFOLLOW", None)
    if nofollow is None:
        return None, "unavailable"
    descriptor: int | None = None
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | nofollow | getattr(os, "O_CLOEXEC", 0) | os.O_NONBLOCK,
        )
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None, "unavailable"
        chunks: list[bytes] = []
        remaining = MAX_MACHINE_ID_BYTES + 1
        while remaining:
            chunk = os.read(descriptor, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MAX_MACHINE_ID_BYTES:
            return None, "unavailable"
        return data, None
    except FileNotFoundError:
        return None, "unknown"
    except OSError:
        return None, "unavailable"
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _application_result(
    data: bytes,
    *,
    binary: str,
    library: str,
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    if not data or len(data) > MAX_INPUT_BYTES:
        return _fact("unavailable")
    try:
        result = subprocess.run(
            [
                binary,
                "run-app",
                str(APPLICATION),
                "--library",
                library,
                "--step-budget",
                "2000000",
                "--no-cache",
            ],
            input=data,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return _fact("unavailable")
    if result.returncode != 0 or result.stderr or len(result.stdout) > 64:
        return _fact("unavailable")
    try:
        decoded = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _fact("unavailable")
    if not isinstance(decoded, dict) or set(decoded) != {"status", "value"}:
        return _fact("unavailable")
    status, value = decoded.get("status"), decoded.get("value")
    if status == "observed" and isinstance(value, str) and len(value) == 32:
        if all(character in "0123456789abcdef" for character in value):
            return _fact("observed", value)
    if status == "unknown" and value is None:
        return _fact("unknown")
    if status == "unavailable" and value is None:
        return _fact("unavailable")
    return _fact("unavailable")


def observe(
    path: Path = Path("/etc/machine-id"),
    *,
    binary: str | None = None,
    library: str | None = None,
) -> dict[str, Any]:
    """Return one bounded fact; never include raw machine-id bytes."""

    data, read_status = _read_machine_id(path)
    if read_status is not None:
        fact = _fact(read_status)
    else:
        selected_binary = binary or os.environ.get("MNCS_BIN")
        selected_library = library or os.environ.get("MNCS_LIBRARY_PATH")
        if not selected_binary or not selected_library:
            fact = _fact("unavailable")
        else:
            fact = _application_result(
                data or b"",
                binary=selected_binary,
                library=selected_library,
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "provider": PROVIDER_ID,
        "machine_identity": fact,
    }


def main() -> int:
    record = observe()
    payload = json.dumps(record, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    if not payload or len(payload) + 1 > MAX_OUTPUT_BYTES:
        print("machine-identity-output-bound-exceeded", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(payload + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
