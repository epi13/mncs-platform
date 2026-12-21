"""Bounded, read-only Linux machine observation provider.

This module implements the experimental ``machine-observation/1`` contract.
It reads a fixed set of kernel and OS interfaces, never starts a subprocess,
never writes to the host, and emits one bounded JSON record.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import platform
import re
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any


SCHEMA_VERSION = "mncs.platform.machine-observation/1"
PROVIDER_ID = "linux.procfs/0.1"
MAX_FILE_BYTES = 65_536
MAX_CGROUP_FILE_BYTES = 4_096
MAX_OUTPUT_BYTES = 1_024
MAX_SIGNED_VALUE = (1 << 63) - 1
INSTANCE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}\Z")
MACHINE_ID_PATTERN = re.compile(r"[0-9a-fA-F]{32}\Z")
MAX_MACHINE_ID_BYTES = 128


@dataclass(frozen=True)
class LinuxPaths:
    """Fixed OS roots; injectable only to keep conformance tests hermetic."""

    etc: Path = Path("/etc")
    proc: Path = Path("/proc")
    cgroup: Path = Path("/sys/fs/cgroup")


def _fact(
    status: str,
    value: Any = None,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"status": status, "value": value}
    if reason is not None:
        result["reason"] = reason
    return result


def _read_bounded(path: Path, limit: int) -> tuple[str | None, str | None]:
    """Read at most ``limit + 1`` bytes and return a stable failure code."""

    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except FileNotFoundError:
        return None, "missing"
    except PermissionError:
        return None, "permission-denied"
    except IsADirectoryError:
        return None, "not-a-file"
    except OSError:
        return None, "read-failed"
    if len(data) > limit:
        return None, "too-large"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "invalid-encoding"


def _parse_os_release(text: str) -> tuple[dict[str, str] | None, str | None]:
    """Parse the small allowlist of data fields used by this contract."""

    allowed = {"ID", "VERSION_ID"}
    result: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw = stripped.split("=", 1)
        if key not in allowed:
            continue
        if key in result:
            return None, "duplicate-field"
        raw = raw.strip()
        if not raw:
            value = ""
        elif raw[0] in "\"'":
            quote = raw[0]
            if len(raw) < 2 or raw[-1] != quote:
                return None, "malformed-value"
            if quote == '"':
                try:
                    value = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    return None, "malformed-value"
            else:
                value = raw[1:-1]
        else:
            if any(character.isspace() for character in raw):
                return None, "malformed-value"
            value = raw
        if not isinstance(value, str) or len(value) > 128 or any(
            ord(character) < 32 or ord(character) == 127 for character in value
        ):
            return None, "malformed-value"
        result[key] = value
    return result, None


def _operating_system(paths: LinuxPaths) -> dict[str, Any]:
    text, error = _read_bounded(paths.etc / "os-release", MAX_FILE_BYTES)
    if error is not None or text is None:
        return {
            "status": "unavailable",
            "distribution_id": None,
            "version": None,
            "source": "os-release",
            "reason": error or "missing",
        }
    fields, error = _parse_os_release(text)
    if error is not None or fields is None:
        return {
            "status": "unavailable",
            "distribution_id": None,
            "version": None,
            "source": "os-release",
            "reason": error or "invalid-data",
        }
    distribution_id = fields.get("ID") or None
    version = fields.get("VERSION_ID") or None
    return {
        "status": "observed" if distribution_id else "partial",
        "distribution_id": distribution_id,
        "version": version,
        "source": "os-release",
        **({} if distribution_id else {"reason": "distribution-id-missing"}),
    }


def _architecture() -> dict[str, Any]:
    try:
        machine = platform.machine().strip().lower()
    except (OSError, RuntimeError):
        machine = ""
    aliases = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
        "riscv64": "riscv64",
        "i386": "x86",
        "i486": "x86",
        "i586": "x86",
        "i686": "x86",
    }
    value = aliases.get(machine)
    if value is None and machine.startswith("armv"):
        value = "arm32"
    return {
        "status": "observed" if value is not None else "unknown",
        "value": value,
        "source": "uname",
        **({} if value is not None else {"reason": "unrecognized-architecture"}),
    }


def _libc() -> dict[str, Any]:
    try:
        name, version = platform.libc_ver()
    except (OSError, RuntimeError):
        name, version = "", ""
    lowered = name.lower()
    if lowered in {"glibc", "gnu libc"}:
        value = "gnu"
    elif lowered == "musl":
        value = "musl"
    else:
        value = None
    clean_version = version[:32] if version and all(
        character.isalnum() or character in ".-_+" for character in version[:32]
    ) else None
    return {
        "status": "observed" if value is not None else "unknown",
        "value": value,
        "version": clean_version,
        "source": "runtime-libc",
        **({} if value is not None else {"reason": "runtime-did-not-report"}),
    }


def _logical_processor_count() -> dict[str, Any]:
    get_affinity = getattr(os, "sched_getaffinity", None)
    if get_affinity is None:
        return _fact("unavailable", None, reason="unsupported")
    try:
        count = len(get_affinity(0))
    except (OSError, PermissionError):
        return _fact("unavailable", None, reason="read-failed")
    if count <= 0:
        return _fact("unavailable", None, reason="invalid-data")
    return _fact("observed", count)


def _parse_memory_info(text: str) -> tuple[int | None, int | None, str | None]:
    found: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0].rstrip(":") not in {"MemTotal", "MemAvailable"}:
            continue
        key = parts[0].rstrip(":")
        if key in found or len(parts) != 3 or parts[2] != "kB":
            return None, None, "invalid-data"
        try:
            value = int(parts[1], 10)
        except ValueError:
            return None, None, "invalid-data"
        if value < 0 or value > MAX_SIGNED_VALUE // 1024:
            return None, None, "invalid-data"
        found[key] = value * 1024
    total = found.get("MemTotal")
    available = found.get("MemAvailable")
    if total is None or total <= 0:
        return None, None, "required-field-missing"
    if available is None or available > total:
        return total, None, "invalid-or-missing-available"
    return total, available, None


def _memory_info(paths: LinuxPaths) -> tuple[dict[str, Any], dict[str, Any]]:
    text, error = _read_bounded(paths.proc / "meminfo", MAX_FILE_BYTES)
    if error is not None or text is None:
        unavailable = error or "read-failed"
        return (
            _fact("unavailable", None, reason=unavailable),
            _fact("unavailable", None, reason=unavailable),
        )
    total, available, reason = _parse_memory_info(text)
    total_fact = (
        _fact("observed", total)
        if total is not None
        else _fact("unavailable", None, reason=reason or "invalid-data")
    )
    available_fact = (
        _fact("observed", available)
        if available is not None
        else _fact("unavailable", None, reason=reason or "invalid-data")
    )
    return total_fact, available_fact


def _inside(parent: Path, child: Path) -> bool:
    return child == parent or parent in child.parents


def _cgroup_directory(paths: LinuxPaths) -> tuple[Path | None, str | None]:
    text, error = _read_bounded(paths.proc / "self" / "cgroup", 16_384)
    if error is not None or text is None:
        return None, error or "read-failed"
    unified = [line[3:] for line in text.splitlines() if line.startswith("0::")]
    if not unified:
        return None, "not-unified-cgroup-v2"
    if len(unified) != 1:
        return None, "invalid-cgroup-membership"
    relative = unified[0]
    if "\x00" in relative or not relative.startswith("/"):
        return None, "invalid-cgroup-path"
    raw_parts = relative.split("/")[1:]
    if any(part in {"", ".", ".."} for part in raw_parts):
        if raw_parts == [""]:
            raw_parts = []
        else:
            return None, "invalid-cgroup-path"
    try:
        root = paths.cgroup.resolve(strict=True)
        candidate = root.joinpath(*raw_parts).resolve(strict=True)
    except OSError:
        return None, "missing-cgroup-directory"
    if not _inside(root, candidate):
        return None, "cgroup-path-escaped"
    if not candidate.is_dir():
        return None, "not-a-directory"
    return candidate, None


def _read_cgroup_file(
    directory: Path,
    cgroup_root: Path,
    filename: str,
) -> tuple[str | None, str | None]:
    try:
        root = cgroup_root.resolve(strict=True)
        path = (directory / filename).resolve(strict=True)
    except OSError:
        return None, "missing"
    if not _inside(root, path):
        return None, "cgroup-file-escaped"
    return _read_bounded(path, MAX_CGROUP_FILE_BYTES)


def _mountinfo_unescape(value: str) -> str | None:
    """Decode the four octal escapes used by Linux mountinfo paths."""
    decoded: list[str] = []
    index = 0
    allowed = {"040", "011", "012", "134"}
    while index < len(value):
        character = value[index]
        if character != "\\":
            decoded.append(character)
            index += 1
            continue
        escape = value[index + 1:index + 4]
        if len(escape) != 3 or escape not in allowed:
            return None
        decoded.append(chr(int(escape, 8)))
        index += 4
    result = "".join(decoded)
    return None if "\x00" in result else result


def _absolute_path_parts(value: str) -> tuple[str, ...] | None:
    """Return normalized path components without accepting traversal."""
    if "\x00" in value or not value.startswith("/"):
        return None
    parts = value.split("/")[1:]
    if parts == [""]:
        return ()
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return tuple(parts)


def _cgroup_v1_directory(
    paths: LinuxPaths, controller: str,
) -> tuple[Path | None, Path | None, str | None]:
    """Resolve one v1 controller path through its kernel mount record.

    Membership and mount roots must map into one controller mount below the
    injected cgroup root. Ambiguous mounts, malformed paths, and escapes stay
    unavailable.
    """
    membership_text, error = _read_bounded(
        paths.proc / "self" / "cgroup", 16_384,
    )
    if error is not None or membership_text is None:
        return None, None, error or "read-failed"

    memberships: list[str] = []
    for line in membership_text.splitlines():
        if not line:
            continue
        fields = line.split(":", 2)
        if len(fields) != 3 or not fields[0].isdigit():
            return None, None, "invalid-cgroup-membership"
        controllers = {item for item in fields[1].split(",") if item}
        if controller in controllers:
            memberships.append(fields[2])
    if not memberships:
        return None, None, "v1-controller-not-listed"
    if len(memberships) != 1:
        return None, None, "ambiguous-v1-controller-membership"

    relative_parts = _absolute_path_parts(memberships[0])
    if relative_parts is None:
        return None, None, "invalid-cgroup-path"

    mountinfo, error = _read_bounded(paths.proc / "self" / "mountinfo", MAX_FILE_BYTES)
    if error is not None or mountinfo is None:
        return None, None, error or "read-failed"
    try:
        cgroup_root = paths.cgroup.resolve(strict=True)
    except OSError:
        return None, None, "missing-cgroup-root"

    candidates: list[tuple[Path, Path]] = []
    mismatched_root = False
    for line in mountinfo.splitlines():
        left, separator, right = line.partition(" - ")
        if not separator:
            continue
        left_fields = left.split()
        right_fields = right.split()
        if (len(left_fields) < 6 or len(right_fields) < 3
                or right_fields[0] != "cgroup"):
            continue
        super_options = set(right_fields[2].split(","))
        if controller not in super_options:
            continue

        mount_root_text = _mountinfo_unescape(left_fields[3])
        mountpoint_text = _mountinfo_unescape(left_fields[4])
        if mount_root_text is None or mountpoint_text is None:
            return None, None, "invalid-mountinfo-path"
        mount_root_parts = _absolute_path_parts(mount_root_text)
        if (mount_root_parts is None
                or _absolute_path_parts(mountpoint_text) is None):
            return None, None, "invalid-mountinfo-path"

        if relative_parts[:len(mount_root_parts)] == mount_root_parts:
            mapped_parts = relative_parts[len(mount_root_parts):]
        elif not relative_parts:
            # A cgroup namespace can expose its own root as "/" while
            # mountinfo retains the host hierarchy root.
            mapped_parts = ()
        else:
            mismatched_root = True
            continue

        mountpoint = Path(mountpoint_text)
        try:
            resolved_mountpoint = mountpoint.resolve(strict=True)
        except OSError:
            continue
        if not _inside(cgroup_root, resolved_mountpoint):
            return None, None, "cgroup-mount-escaped"
        try:
            candidate = resolved_mountpoint.joinpath(*mapped_parts).resolve(strict=True)
        except OSError:
            continue
        if not _inside(resolved_mountpoint, candidate):
            return None, None, "cgroup-path-escaped"
        if candidate.is_dir():
            candidates.append((candidate, resolved_mountpoint))

    if not candidates:
        if mismatched_root:
            return None, None, "cgroup-root-mismatch"
        return None, None, "v1-controller-mount-missing"
    if mismatched_root:
        return None, None, "ambiguous-v1-controller-mount"
    unique = {(str(directory), str(root)) for directory, root in candidates}
    if len(unique) != 1:
        return None, None, "ambiguous-v1-controller-mount"
    directory_text, mountpoint_text = next(iter(unique))
    return Path(directory_text), Path(mountpoint_text), None


def _cpu_quota_v2(directory: Path, root: Path) -> dict[str, Any]:
    cpu_text, error = _read_cgroup_file(directory, root, "cpu.max")
    if error is not None or cpu_text is None:
        return _fact("unavailable", None, reason=error or "read-failed")
    fields = cpu_text.split()
    if len(fields) == 2 and fields[0] == "max":
        try:
            period = int(fields[1], 10)
        except ValueError:
            period = 0
        return (
            _fact("unlimited", None) if period > 0
            else _fact("unavailable", None, reason="invalid-data")
        )
    if len(fields) != 2:
        return _fact("unavailable", None, reason="invalid-data")
    try:
        quota = int(fields[0], 10)
        period = int(fields[1], 10)
    except ValueError:
        quota, period = -1, 0
    if quota < 0 or period <= 0 or quota > MAX_SIGNED_VALUE // 1000:
        return _fact("unavailable", None, reason="invalid-data")
    return _fact("observed", quota * 1000 // period)


def _memory_v2(directory: Path, root: Path, filename: str) -> dict[str, Any]:
    raw, error = _read_cgroup_file(directory, root, filename)
    if error is not None or raw is None:
        return _fact("unavailable", None, reason=error or "read-failed")
    value = raw.strip()
    if filename == "memory.max" and value == "max":
        return _fact("unlimited", None)
    try:
        amount = int(value, 10)
    except ValueError:
        amount = -1
    if amount < 0 or amount > MAX_SIGNED_VALUE:
        return _fact("unavailable", None, reason="invalid-data")
    return _fact("observed", amount)


def _v1_failure_fact(error: str) -> dict[str, Any]:
    status = (
        "unsupported"
        if error in {"v1-controller-not-listed", "v1-controller-mount-missing"}
        else "unavailable"
    )
    return _fact(status, None, reason=error)


def _cpu_quota_v1(paths: LinuxPaths) -> dict[str, Any]:
    directory, root, error = _cgroup_v1_directory(paths, "cpu")
    if error is not None or directory is None or root is None:
        return _v1_failure_fact(error or "v1-controller-mount-missing")
    quota_text, error = _read_cgroup_file(directory, root, "cpu.cfs_quota_us")
    if error is not None or quota_text is None:
        return _fact("unavailable", None, reason=error or "read-failed")
    period_text, error = _read_cgroup_file(directory, root, "cpu.cfs_period_us")
    if error is not None or period_text is None:
        return _fact("unavailable", None, reason=error or "read-failed")
    try:
        quota = int(quota_text.strip(), 10)
        period = int(period_text.strip(), 10)
    except ValueError:
        return _fact("unavailable", None, reason="invalid-data")
    if quota == -1 and period > 0:
        return _fact("unlimited", None)
    if quota < 0 or period <= 0 or quota > MAX_SIGNED_VALUE // 1000:
        return _fact("unavailable", None, reason="invalid-data")
    return _fact("observed", quota * 1000 // period)


def _memory_v1(paths: LinuxPaths, filename: str) -> dict[str, Any]:
    directory, root, error = _cgroup_v1_directory(paths, "memory")
    if error is not None or directory is None or root is None:
        return _v1_failure_fact(error or "v1-controller-mount-missing")
    v1_filename = (
        "memory.limit_in_bytes" if filename == "memory.max"
        else "memory.usage_in_bytes"
    )
    raw, error = _read_cgroup_file(directory, root, v1_filename)
    if error is not None or raw is None:
        return _fact("unavailable", None, reason=error or "read-failed")
    try:
        amount = int(raw.strip(), 10)
    except ValueError:
        amount = -1
    if amount < 0 or amount > MAX_SIGNED_VALUE:
        return _fact("unavailable", None, reason="invalid-data")
    if filename == "memory.max" and amount >= MAX_SIGNED_VALUE - (1 << 20):
        return _fact("unlimited", None)
    return _fact("observed", amount)


def _cgroup_observations(paths: LinuxPaths) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    directory, error = _cgroup_directory(paths)
    if error not in {None, "not-unified-cgroup-v2", "missing-cgroup-directory"}:
        unavailable = _fact("unavailable", None, reason=error)
        return unavailable, unavailable, unavailable

    if directory is None:
        return (
            _cpu_quota_v1(paths),
            _memory_v1(paths, "memory.max"),
            _memory_v1(paths, "memory.current"),
        )

    cpu_fact = _cpu_quota_v2(directory, paths.cgroup)
    limit_fact = _memory_v2(directory, paths.cgroup, "memory.max")
    current_fact = _memory_v2(directory, paths.cgroup, "memory.current")
    if cpu_fact.get("reason") == "missing":
        cpu_fact = _cpu_quota_v1(paths)
    if limit_fact.get("reason") == "missing":
        limit_fact = _memory_v1(paths, "memory.max")
    if current_fact.get("reason") == "missing":
        current_fact = _memory_v1(paths, "memory.current")
    return cpu_fact, limit_fact, current_fact


def _validate_instance_id(instance_id: str | None) -> str | None:
    if instance_id is None:
        return None
    if not INSTANCE_ID_PATTERN.fullmatch(instance_id):
        raise ValueError("instance ID must be 1-64 safe ASCII characters")
    return instance_id


def _machine_identity(paths: LinuxPaths, instance_id: str | None) -> dict[str, Any]:
    """Observe a bounded fingerprint of the installed Linux machine ID."""

    configured_id = _validate_instance_id(instance_id)
    if configured_id is not None:
        return _fact("configured", configured_id)

    nofollow = getattr(os, "O_NOFOLLOW", None)
    if nofollow is None:
        return _fact("unavailable", None, reason="machine-id-nofollow-unsupported")

    descriptor: int | None = None
    try:
        descriptor = os.open(
            paths.etc / "machine-id",
            os.O_RDONLY | nofollow | getattr(os, "O_CLOEXEC", 0) | os.O_NONBLOCK,
        )
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return _fact("unavailable", None, reason="machine-id-not-regular")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            data = stream.read(MAX_MACHINE_ID_BYTES + 1)
    except FileNotFoundError:
        return _fact("unknown", None, reason="machine-id-missing")
    except PermissionError:
        return _fact("unavailable", None, reason="machine-id-permission-denied")
    except OSError as error:
        reason = "machine-id-symlink" if error.errno == errno.ELOOP else "machine-id-read-failed"
        return _fact("unavailable", None, reason=reason)
    finally:
        if descriptor is not None:
            os.close(descriptor)

    if len(data) > MAX_MACHINE_ID_BYTES:
        return _fact("unavailable", None, reason="machine-id-too-large")
    try:
        value = data.decode("ascii")
    except UnicodeDecodeError:
        return _fact("unavailable", None, reason="machine-id-invalid-encoding")
    if value.endswith("\n"):
        value = value[:-1]
    if not MACHINE_ID_PATTERN.fullmatch(value):
        return _fact("unavailable", None, reason="machine-id-invalid-data")
    normalized = value.lower()
    if normalized == "0" * 32:
        return _fact("unknown", None, reason="machine-id-uninitialized")

    fingerprint = hashlib.sha256(normalized.encode("ascii")).hexdigest()[:32]
    return {
        "status": "observed",
        "value": fingerprint,
        "source": "machine-id-sha256-128",
    }


def observe(
    *,
    paths: LinuxPaths = LinuxPaths(),
    instance_id: str | None = None,
    captured_at_unix_ms: int | None = None,
) -> dict[str, Any]:
    """Collect one bounded snapshot without asserting readiness or identity uniqueness."""

    configured_id = _validate_instance_id(instance_id)
    if captured_at_unix_ms is None:
        captured_at_unix_ms = time.time_ns() // 1_000_000
    if type(captured_at_unix_ms) is not int or not 0 <= captured_at_unix_ms <= MAX_SIGNED_VALUE:
        raise ValueError("capture timestamp must be a nonnegative signed 64-bit integer")

    identity = _machine_identity(paths, configured_id)
    operating_system = _operating_system(paths)
    architecture = _architecture()
    libc = _libc()
    processor_count = _logical_processor_count()
    cpu_quota, memory_limit, memory_current = _cgroup_observations(paths)
    memory_total, memory_available = _memory_info(paths)

    required_facts = (
        identity["status"] in {"configured", "observed"},
        operating_system["status"] == "observed",
        architecture["status"] == "observed",
        libc["status"] == "observed",
        processor_count["status"] == "observed",
        memory_total["status"] == "observed",
        memory_available["status"] == "observed",
        cpu_quota["status"] in {"observed", "unlimited"},
        memory_limit["status"] in {"observed", "unlimited"},
        memory_current["status"] == "observed",
    )
    completeness = "complete" if all(required_facts) else "partial"

    return {
        "schema_version": SCHEMA_VERSION,
        "provider": PROVIDER_ID,
        "captured_at_unix_ms": captured_at_unix_ms,
        "collection_status": completeness,
        "machine_identity": identity,
        "operating_system": operating_system,
        "architecture": architecture,
        "libc": libc,
        "processors": {
            "status": processor_count["status"],
            "source": "affinity+cgroup",
            "schedulable_logical_count": processor_count["value"],
            "quota_millicores": cpu_quota["value"],
            "quota_status": cpu_quota["status"],
            **({} if "reason" not in cpu_quota else {"quota_reason": cpu_quota["reason"]}),
        },
        "memory": {
            "status": "observed"
            if memory_total["status"] == "observed" and memory_available["status"] == "observed"
            else "partial",
            "source": "meminfo+cgroup",
            "total_bytes": memory_total["value"],
            "total_bytes_status": memory_total["status"],
            "available_bytes": memory_available["value"],
            "available_bytes_status": memory_available["status"],
            "limit_bytes": memory_limit["value"],
            "limit_status": memory_limit["status"],
            "current_bytes": memory_current["value"],
            "current_bytes_status": memory_current["status"],
        },
    }


def render(snapshot: dict[str, Any]) -> bytes:
    """Serialize without truncation and enforce the current MNCS stdin bound."""

    payload = json.dumps(snapshot, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(payload) + 1 > MAX_OUTPUT_BYTES:
        raise ValueError("observation exceeds the 1024-byte MNCS consumer bound")
    return payload + b"\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--instance-id",
        help="optional provisioned non-secret identifier; never generated or checked for uniqueness",
    )
    args = parser.parse_args(argv)
    if platform.system() != "Linux":
        print("provider-unavailable:linux-required", file=sys.stderr)
        return 2
    try:
        payload = render(observe(instance_id=args.instance_id))
    except ValueError as error:
        # Keep diagnostics bounded and avoid echoing identifiers or file contents.
        message = str(error)
        if message.startswith("instance ID"):
            print("provider-input-invalid:instance-id", file=sys.stderr)
        elif message.startswith("capture timestamp"):
            print("provider-input-invalid:timestamp", file=sys.stderr)
        else:
            print("provider-output-invalid:size-bound", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
