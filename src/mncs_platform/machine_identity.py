"""Bounded Linux machine identity provider using MNCS applications.

The registered provider safely opens one Linux file in Python, then delegates
value validation and fingerprinting to MNCS over bounded stdin. A separate
experimental MNCS filesystem call exercises the same logic behind an explicit
root-bound filesystem grant.
"""

from __future__ import annotations

import json
import os
import selectors
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "mncs.platform.machine-identity-value/1"
PROVIDER_ID = "linux.machine-id+mncs-native/0.1"
MAX_MACHINE_ID_BYTES = 64
MAX_INPUT_BYTES = 1024
MAX_APPLICATION_OUTPUT_BYTES = 64
MAX_FILESYSTEM_APPLICATION_OUTPUT_BYTES = 4 * 1024 * 1024
MAX_OUTPUT_BYTES = 512
APPLICATION = Path(__file__).resolve().parents[2] / "apps" / "platform-machine-identity.json"
FILESYSTEM_APPLICATION = (
    Path(__file__).resolve().parents[2]
    / "programs"
    / "platform-machine-identity-filesystem.mncs"
)
FILESYSTEM_MODULE = "mncs.platform.machine_identity_filesystem"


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


def _run_bounded_application(
    arguments: list[str],
    data: bytes,
    *,
    timeout_seconds: int | float,
    max_output_bytes: int = MAX_APPLICATION_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[bytes] | None:
    """Run one MNCS application with bounded output and a hard deadline.

    `communicate()` buffers both pipes until process exit. This reader drains
    them incrementally and terminates the invocation as soon as stdout exceeds
    its declared result bound or stderr emits anything.
    """

    deadline = time.monotonic() + max(0.0, timeout_seconds)
    try:
        process = subprocess.Popen(
            arguments,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            close_fds=True,
        )
    except OSError:
        return None

    assert process.stdin is not None
    assert process.stdout is not None
    assert process.stderr is not None
    selector = selectors.DefaultSelector()
    output = bytearray()
    input_offset = 0
    timed_out_or_overflowed = False

    def close_registered(stream: Any) -> None:
        try:
            selector.unregister(stream)
        except (KeyError, ValueError):
            pass
        try:
            stream.close()
        except OSError:
            pass

    def terminate_invocation() -> None:
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    try:
        for stream in (process.stdout, process.stderr):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, "read")
        os.set_blocking(process.stdin.fileno(), False)
        if data:
            selector.register(process.stdin, selectors.EVENT_WRITE, "write")
        else:
            close_registered(process.stdin)

        while selector.get_map() or process.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out_or_overflowed = True
                break
            for key, _ in selector.select(remaining):
                stream = key.fileobj
                if key.data == "write":
                    try:
                        input_offset += os.write(
                            stream.fileno(), data[input_offset : input_offset + 1024]
                        )
                    except (BrokenPipeError, OSError):
                        timed_out_or_overflowed = True
                        break
                    if input_offset == len(data):
                        close_registered(stream)
                    continue

                try:
                    chunk = os.read(stream.fileno(), 4096)
                except OSError:
                    timed_out_or_overflowed = True
                    break
                if not chunk:
                    close_registered(stream)
                    continue
                if stream is process.stderr:
                    # Any diagnostic makes the provider result unavailable.
                    timed_out_or_overflowed = True
                    break
                if len(output) + len(chunk) > max_output_bytes:
                    timed_out_or_overflowed = True
                    break
                output.extend(chunk)
            if timed_out_or_overflowed:
                break

        if timed_out_or_overflowed or input_offset != len(data):
            terminate_invocation()
            return None

        try:
            returncode = process.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            terminate_invocation()
            return None
        return subprocess.CompletedProcess(arguments, returncode, bytes(output), b"")
    finally:
        for stream in (process.stdin, process.stdout, process.stderr):
            close_registered(stream)
        selector.close()
        if process.poll() is None:
            terminate_invocation()


def _application_result(
    data: bytes,
    *,
    binary: str,
    library: str,
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    if not data or len(data) > MAX_INPUT_BYTES:
        return _fact("unavailable")
    result = _run_bounded_application(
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
        data,
        timeout_seconds=timeout_seconds,
    )
    if result is None:
        return _fact("unavailable")
    if (
        result.returncode != 0
        or result.stderr
        or len(result.stdout) > MAX_APPLICATION_OUTPUT_BYTES
    ):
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


def _filesystem_application_result(
    root: Path,
    *,
    binary: str,
    library: str,
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    """Run the filesystem-backed MNCS experiment under one explicit root.

    `mncs call` emits its effect provenance with the returned value. The report
    is held in memory only, capped at four MiB, and reduced to the application
    result before returning. Raw file contents are never returned by the MNCS
    application; its filesystem read provenance can contain a content digest,
    so the complete report must not be logged or persisted.
    """

    arguments = [
        binary,
        "call",
        str(FILESYSTEM_APPLICATION),
        "--module",
        FILESYSTEM_MODULE,
        "--function",
        "observe",
        "--args-json",
        "[]",
        "--library",
        library,
        "--library",
        str(FILESYSTEM_APPLICATION.parent),
        "--step-budget",
        "2000000",
        "--no-cache",
        "--grant-fs",
        f"fs_root={root}",
    ]
    result = _run_bounded_application(
        arguments,
        b"",
        timeout_seconds=timeout_seconds,
        max_output_bytes=MAX_FILESYSTEM_APPLICATION_OUTPUT_BYTES,
    )
    if result is None or result.returncode != 0 or result.stderr:
        return _fact("unavailable")
    try:
        report = json.loads(result.stdout)
        if not isinstance(report, dict) or report.get("status") != "returned":
            return _fact("unavailable")
        call = report.get("call")
        if not isinstance(call, dict) or call.get("status") != "returned":
            return _fact("unavailable")
        returned = call.get("returned")
        if (
            not isinstance(returned, list)
            or len(returned) != 1
            or not isinstance(returned[0], dict)
        ):
            return _fact("unavailable")
        sequence = returned[0].get("sequence")
        values = sequence.get("values") if isinstance(sequence, dict) else None
        if not isinstance(values, list) or len(values) > MAX_APPLICATION_OUTPUT_BYTES:
            return _fact("unavailable")
        output = bytearray()
        for item in values:
            encoded_byte = item.get("byte") if isinstance(item, dict) else None
            value = encoded_byte.get("value") if isinstance(encoded_byte, dict) else None
            if type(value) is not int or not 0 <= value <= 255:
                return _fact("unavailable")
            output.append(value)
        decoded = json.loads(bytes(output))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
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
