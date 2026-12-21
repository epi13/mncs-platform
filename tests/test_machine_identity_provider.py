from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mncs_platform import machine_identity


class NativeMachineIdentityProviderTests(unittest.TestCase):
    def observe(self, path: Path) -> dict[str, object]:
        binary = os.environ.get("MNCS_BIN")
        library = os.environ.get("MNCS_LIBRARY_PATH")
        self.assertTrue(binary, "Environment did not bind MNCS_BIN")
        self.assertTrue(library, "Environment did not bind MNCS_LIBRARY_PATH")
        return machine_identity.observe(path, binary=binary, library=library)

    def observe_filesystem(self, root: Path) -> dict[str, object]:
        binary = os.environ.get("MNCS_BIN")
        library = os.environ.get("MNCS_LIBRARY_PATH")
        self.assertTrue(binary, "Environment did not bind MNCS_BIN")
        self.assertTrue(library, "Environment did not bind MNCS_LIBRARY_PATH")
        return machine_identity._filesystem_application_result(
            root, binary=binary, library=library
        )

    def test_valid_regular_file_uses_native_application_and_omits_raw_value(self) -> None:
        raw = "0123456789abcdef0123456789abcdef"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "machine-id"
            path.write_text(raw + "\n", encoding="ascii")
            record = self.observe(path)

        fact = record["machine_identity"]
        self.assertEqual(record["schema_version"], "mncs.platform.machine-identity-value/1")
        self.assertEqual(record["provider"], "linux.machine-id+mncs-native/0.1")
        self.assertEqual(fact, {
            "status": "observed",
            "value": hashlib.sha256(raw.encode("ascii")).hexdigest()[:32],
            "source": "machine-id-sha256-128",
        })
        self.assertNotIn(raw.encode("ascii"), json.dumps(record).encode("ascii"))

    def test_uninitialized_malformed_and_oversized_values_fail_closed(self) -> None:
        cases = (
            (b"0" * 32, "unknown"),
            (b"z" * 32, "unavailable"),
            (b"0" * 32 + b"\n\n", "unavailable"),
            (b"1" * 65, "unavailable"),
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "machine-id"
            for payload, expected in cases:
                with self.subTest(expected=expected, size=len(payload)):
                    path.write_bytes(payload)
                    self.assertEqual(self.observe(path)["machine_identity"]["status"], expected)

    def test_symlink_directory_and_missing_file_do_not_become_observed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            valid = root / "valid"
            valid.write_bytes(b"0123456789abcdef0123456789abcdef")
            link = root / "link"
            link.symlink_to(valid)
            self.assertEqual(self.observe(link)["machine_identity"]["status"], "unavailable")
            self.assertEqual(self.observe(root)["machine_identity"]["status"], "unavailable")
            self.assertEqual(self.observe(root / "missing")["machine_identity"]["status"], "unknown")

    def test_filesystem_application_uses_one_bounded_root_grant(self) -> None:
        raw = "0123456789abcdef0123456789abcdef"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "machine-id"
            path.write_text(raw + "\n", encoding="ascii")
            record = self.observe_filesystem(root)
            self.assertEqual(record, {
                "status": "observed",
                "value": hashlib.sha256(raw.encode("ascii")).hexdigest()[:32],
                "source": "machine-id-sha256-128",
            })
            self.assertNotIn(raw.encode("ascii"), json.dumps(record).encode("ascii"))

            path.write_bytes(b"0" * 32)
            self.assertEqual(self.observe_filesystem(root)["status"], "unknown")
            path.write_bytes(b"z" * 32)
            self.assertEqual(self.observe_filesystem(root)["status"], "unavailable")
            path.write_bytes(b"1" * 65)
            self.assertEqual(self.observe_filesystem(root)["status"], "unavailable")

            path.unlink()
            self.assertEqual(self.observe_filesystem(root)["status"], "unknown")
            outside = root.parent / f"{root.name}-outside"
            outside.write_text(raw, encoding="ascii")
            try:
                path.symlink_to(outside)
                self.assertEqual(self.observe_filesystem(root)["status"], "unavailable")
            finally:
                path.unlink(missing_ok=True)
                outside.unlink(missing_ok=True)

            path.mkdir()
            self.assertEqual(self.observe_filesystem(root)["status"], "unavailable")

    def run_fake_application(
        self,
        body: str,
        *,
        timeout_seconds: float = 1.0,
    ) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as temporary:
            binary = Path(temporary) / "fake-mncs"
            binary.write_text(
                f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8"
            )
            binary.chmod(0o755)
            return machine_identity._application_result(
                b"0123456789abcdef0123456789abcdef\n",
                binary=str(binary),
                library=temporary,
                timeout_seconds=timeout_seconds,
            )

    def test_application_output_is_captured_with_the_declared_bound(self) -> None:
        self.assertEqual(
            self.run_fake_application(
                "import sys\nsys.stdout.write('{\"status\":\"observed\",\"value\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"}')\n"
            ),
            {
                "status": "observed",
                "value": "a" * 32,
                "source": "machine-id-sha256-128",
            },
        )

    def test_application_output_overflow_and_diagnostics_fail_closed(self) -> None:
        oversized_stdout = self.run_fake_application(
            "import sys\nsys.stdout.buffer.write(b'x' * 1048576)\n"
        )
        oversized_stderr = self.run_fake_application(
            "import sys\nsys.stderr.buffer.write(b'x' * 1048576)\n"
        )
        self.assertEqual(oversized_stdout["status"], "unavailable")
        self.assertEqual(oversized_stderr["status"], "unavailable")

    def test_large_filesystem_call_report_is_stopped_at_its_bound(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            binary = Path(temporary) / "fake-mncs"
            binary.write_text(
                f"#!{sys.executable}\nimport sys\nsys.stdout.buffer.write(b'x' * 1048576)\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            result = machine_identity._run_bounded_application(
                [str(binary)],
                b"",
                timeout_seconds=1,
                max_output_bytes=1024,
            )
        self.assertIsNone(result)

    def test_application_timeout_fails_closed(self) -> None:
        result = self.run_fake_application(
            "import time\ntime.sleep(1)\n", timeout_seconds=0.05
        )
        self.assertEqual(result["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
