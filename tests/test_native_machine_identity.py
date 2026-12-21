from __future__ import annotations

import hashlib
import json
import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APPLICATION = ROOT / "apps" / "platform-machine-identity.json"


def required_path(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Environment did not bind {name}")
    return Path(value)


MNCS = required_path("MNCS_BIN")
LIBRARY = required_path("MNCS_LIBRARY_PATH")


class NativeMachineIdentityTests(unittest.TestCase):
    def run_identity(self, data: bytes) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [
                str(MNCS),
                "run-app",
                str(APPLICATION),
                "--library",
                str(LIBRARY),
                "--no-cache",
            ],
            input=data,
            check=False,
            capture_output=True,
            timeout=90,
        )

    def assert_identity(self, data: bytes, expected_status: str, expected_value: str | None) -> None:
        result = self.run_identity(data)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertLessEqual(len(result.stdout), 64)
        self.assertEqual(result.stderr, b"")
        if data.strip():
            self.assertNotIn(data.strip(), result.stdout)
        record = json.loads(result.stdout)
        self.assertEqual(record, {"status": expected_status, "value": expected_value})

    def test_machine_id_is_canonicalized_hashed_and_bounded(self) -> None:
        raw = "0123456789abcdef0123456789abcdef"
        expected = hashlib.sha256(raw.encode("ascii")).hexdigest()[:32]
        self.assert_identity(raw.upper().encode("ascii") + b"\n", "observed", expected)

    def test_uninitialized_and_invalid_identity_inputs_fail_closed(self) -> None:
        self.assert_identity(b"0" * 32, "unknown", None)
        self.assert_identity(b"g" * 32, "unavailable", None)
        self.assert_identity(b"0" * 31, "unavailable", None)
        self.assert_identity(b"0" * 32 + b"\n\n", "unavailable", None)
        self.assert_identity(bytes([0xff]) * 32, "unavailable", None)

    def test_overlong_identity_is_unavailable_and_launcher_stdin_bound_is_enforced(self) -> None:
        overlong_identity = self.run_identity(b"0" * 65)
        self.assertEqual(overlong_identity.returncode, 0, overlong_identity.stderr.decode(errors="replace"))
        self.assertEqual(json.loads(overlong_identity.stdout), {"status": "unavailable", "value": None})

        result = self.run_identity(b"0" * 1025)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"stdin exceeds the 1024-byte bound", result.stderr)

    def test_empty_input_is_unavailable(self) -> None:
        self.assert_identity(b"", "unavailable", None)


if __name__ == "__main__":
    unittest.main()
