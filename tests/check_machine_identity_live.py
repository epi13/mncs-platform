"""Run the live provider while keeping its correlated identity out of logs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "src/mncs_platform/machine_identity.py")],
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("linux-native-machine-identity-live: FAIL (provider execution)")
        return 1
    if result.returncode != 0 or result.stderr or len(result.stdout) > 512:
        print("linux-native-machine-identity-live: FAIL (provider bounds)")
        return 1
    try:
        record = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("linux-native-machine-identity-live: FAIL (provider JSON)")
        return 1
    fact = record.get("machine_identity") if isinstance(record, dict) else None
    status = fact.get("status") if isinstance(fact, dict) else None
    if (
        not isinstance(record, dict)
        or record.get("schema_version") != "mncs.platform.machine-identity-value/1"
        or record.get("provider") != "linux.machine-id+mncs-native/0.1"
        or status not in {"observed", "unknown", "unavailable"}
    ):
        print("linux-native-machine-identity-live: FAIL (provider schema)")
        return 1
    if status == "observed":
        value = fact.get("value")
        if not isinstance(value, str) or len(value) != 32 or any(
            character not in "0123456789abcdef" for character in value
        ):
            print("linux-native-machine-identity-live: FAIL (identity format)")
            return 1
    elif fact.get("value") is not None:
        print("linux-native-machine-identity-live: FAIL (non-observed value)")
        return 1
    print(f"linux-native-machine-identity-live: PASS (status={status})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
