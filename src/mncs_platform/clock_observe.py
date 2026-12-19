"""Bounded, read-only Linux wall and monotonic clock observation provider."""

from __future__ import annotations

import argparse
import json
import math
import platform
import sys
import time
from typing import Any


SCHEMA_VERSION = "mncs.platform.clock-observation/1"
PROVIDER_ID = "linux.clock_gettime/0.1"
MAX_OUTPUT_BYTES = 1_024
MAX_SIGNED_VALUE = (1 << 63) - 1
MIN_SIGNED_VALUE = -(1 << 63)


def _read_time(clock_id: int, *, allow_negative: bool) -> dict[str, Any]:
    try:
        value = time.clock_gettime_ns(clock_id)
    except AttributeError:
        return {"status": "unavailable", "value_ns": None, "reason": "unsupported-runtime-api"}
    except (OSError, OverflowError, RuntimeError, ValueError):
        return {"status": "unavailable", "value_ns": None, "reason": "read-failed"}
    lower_bound = MIN_SIGNED_VALUE if allow_negative else 0
    if type(value) is not int or not lower_bound <= value <= MAX_SIGNED_VALUE:
        return {"status": "unavailable", "value_ns": None, "reason": "invalid-value"}
    return {"status": "observed", "value_ns": value}


def _read_resolution(clock_id: int) -> dict[str, Any]:
    try:
        seconds = time.clock_getres(clock_id)
    except AttributeError:
        return {"status": "unavailable", "value_ns": None, "reason": "unsupported-runtime-api"}
    except (OSError, OverflowError, RuntimeError, ValueError):
        return {"status": "unavailable", "value_ns": None, "reason": "read-failed"}
    if type(seconds) not in {int, float} or seconds <= 0:
        return {"status": "unavailable", "value_ns": None, "reason": "invalid-resolution"}
    try:
        if not math.isfinite(seconds):
            return {"status": "unavailable", "value_ns": None, "reason": "invalid-resolution"}
        value = round(seconds * 1_000_000_000)
    except OverflowError:
        return {"status": "unavailable", "value_ns": None, "reason": "invalid-resolution"}
    if not 0 < value <= MAX_SIGNED_VALUE:
        return {"status": "unavailable", "value_ns": None, "reason": "invalid-resolution"}
    return {"status": "observed", "value_ns": value}


def observe() -> dict[str, Any]:
    """Read clock values and metadata without changing system time or state."""

    if platform.system() != "Linux":
        raise RuntimeError("linux-required")

    monotonic_start = _read_time(time.CLOCK_MONOTONIC, allow_negative=False)
    wall_time = _read_time(time.CLOCK_REALTIME, allow_negative=True)
    monotonic_end = _read_time(time.CLOCK_MONOTONIC, allow_negative=False)
    wall_resolution = _read_resolution(time.CLOCK_REALTIME)
    monotonic_resolution = _read_resolution(time.CLOCK_MONOTONIC)

    monotonic_status = "observed"
    monotonic_reason = None
    elapsed_ns = None
    start_ns = monotonic_start["value_ns"]
    end_ns = monotonic_end["value_ns"]
    if monotonic_start["status"] != "observed" or monotonic_end["status"] != "observed":
        monotonic_status = "unavailable"
        monotonic_reason = (
            monotonic_start.get("reason")
            or monotonic_end.get("reason")
            or "read-failed"
        )
    elif end_ns < start_ns:
        monotonic_status = "unavailable"
        monotonic_reason = "nonmonotonic-sequence"
        start_ns = None
        end_ns = None
    else:
        elapsed_ns = end_ns - start_ns

    wall_clock: dict[str, Any] = {
        "status": wall_time["status"],
        "unix_time_ns": wall_time["value_ns"],
        "resolution_ns": wall_resolution["value_ns"],
        "resolution_status": wall_resolution["status"],
        "accuracy_ns": None,
        "accuracy_status": "unknown",
        "adjustment_behavior": "may-step-or-slew",
    }
    if "reason" in wall_time:
        wall_clock["reason"] = wall_time["reason"]
    if "reason" in wall_resolution:
        wall_clock["resolution_reason"] = wall_resolution["reason"]

    monotonic_clock: dict[str, Any] = {
        "status": monotonic_status,
        "sample_start_ns": start_ns,
        "sample_end_ns": end_ns,
        "elapsed_between_reads_ns": elapsed_ns,
        "resolution_ns": monotonic_resolution["value_ns"],
        "resolution_status": monotonic_resolution["status"],
        "scope": "current-boot",
        "suspend_behavior": "excluded",
        "step_behavior": "not-affected-by-wall-clock-steps",
        "rate_behavior": "may-be-slewed",
    }
    if monotonic_reason is not None:
        monotonic_clock["reason"] = monotonic_reason
    if "reason" in monotonic_resolution:
        monotonic_clock["resolution_reason"] = monotonic_resolution["reason"]

    collection_status = (
        "complete"
        if wall_time["status"] == "observed"
        and wall_resolution["status"] == "observed"
        and monotonic_status == "observed"
        and monotonic_resolution["status"] == "observed"
        else "partial"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "provider": PROVIDER_ID,
        "collection_status": collection_status,
        "wall_clock": wall_clock,
        "monotonic_clock": monotonic_clock,
    }


def render(observation: dict[str, Any]) -> bytes:
    payload = json.dumps(observation, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(payload) + 1 > MAX_OUTPUT_BYTES:
        raise ValueError("clock observation exceeds the 1024-byte consumer bound")
    return payload + b"\n"


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    if platform.system() != "Linux":
        print("provider-unavailable:linux-required", file=sys.stderr)
        return 2
    try:
        payload = render(observe())
    except RuntimeError as error:
        if str(error) == "linux-required":
            print("provider-unavailable:linux-required", file=sys.stderr)
            return 2
        print("provider-unavailable:clock-read-failed", file=sys.stderr)
        return 2
    except ValueError:
        print("provider-output-invalid:size-bound", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
