from __future__ import annotations

import json
import io
import sys
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mncs_platform import linux_observe as provider


class LinuxMachineObservationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.etc = self.root / "etc"
        self.proc = self.root / "proc"
        self.cgroup = self.root / "sys" / "fs" / "cgroup"
        (self.proc / "self").mkdir(parents=True)
        (self.etc).mkdir()
        (self.cgroup / "slice" / "guest").mkdir(parents=True)
        (self.etc / "os-release").write_text(
            'ID=alpine\nPRETTY_NAME="Alpine Linux v3.25.1"\nVERSION_ID=3.25.1\n',
            encoding="utf-8",
        )
        (self.proc / "meminfo").write_text(
            "MemTotal:       2097152 kB\nMemAvailable:    1048576 kB\n",
            encoding="utf-8",
        )
        (self.proc / "self" / "cgroup").write_text("0::/slice/guest\n", encoding="utf-8")
        group = self.cgroup / "slice" / "guest"
        (group / "cpu.max").write_text("150000 100000\n", encoding="utf-8")
        (group / "memory.max").write_text("1073741824\n", encoding="utf-8")
        (group / "memory.current").write_text("536870912\n", encoding="utf-8")
        self.paths = provider.LinuxPaths(etc=self.etc, proc=self.proc, cgroup=self.cgroup)
        self.patches = [
            patch.object(provider.platform, "machine", return_value="x86_64"),
            patch.object(provider.platform, "libc_ver", return_value=("glibc", "2.38")),
            patch.object(provider.os, "sched_getaffinity", return_value={0, 1, 2, 3}),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.temp.cleanup)

    def test_reads_provider_facts_and_keeps_unprovisioned_identity_unknown(self) -> None:
        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1_797_000_000_000)

        self.assertEqual(snapshot["schema_version"], provider.SCHEMA_VERSION)
        self.assertEqual(snapshot["provider"], provider.PROVIDER_ID)
        self.assertEqual(snapshot["collection_status"], "partial")
        self.assertEqual(snapshot["machine_identity"]["status"], "unknown")
        self.assertIsNone(snapshot["machine_identity"]["value"])
        self.assertEqual(snapshot["operating_system"]["distribution_id"], "alpine")
        self.assertEqual(snapshot["operating_system"]["version"], "3.25.1")
        self.assertEqual(snapshot["architecture"]["value"], "x86_64")
        self.assertEqual(snapshot["libc"]["value"], "gnu")
        self.assertEqual(snapshot["processors"]["schedulable_logical_count"], 4)
        self.assertEqual(snapshot["processors"]["schedulable_logical_count_status"], "observed")
        self.assertEqual(snapshot["processors"]["quota_millicores"], 1500)
        self.assertEqual(snapshot["memory"]["total_bytes"], 2_147_483_648)
        self.assertEqual(snapshot["memory"]["available_bytes"], 1_073_741_824)
        self.assertEqual(snapshot["memory"]["limit_bytes"], 1_073_741_824)
        self.assertEqual(snapshot["memory"]["current_bytes"], 536_870_912)

    def test_only_reports_a_provisioned_identity_and_does_not_claim_uniqueness(self) -> None:
        snapshot = provider.observe(paths=self.paths, instance_id="alpine-candidate-17", captured_at_unix_ms=1)

        self.assertEqual(snapshot["machine_identity"], {
            "status": "configured",
            "value": "alpine-candidate-17",
        })
        self.assertNotIn("unique", json.dumps(snapshot).lower())
        self.assertNotIn("verified", json.dumps(snapshot).lower())

    def test_rejects_malformed_and_oversized_provisioned_identity(self) -> None:
        for value in ("", "../guest", "has space", "x" * 65):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    provider.observe(paths=self.paths, instance_id=value, captured_at_unix_ms=1)

    def test_oversized_kernel_input_is_not_read_or_parsed_without_bound(self) -> None:
        (self.proc / "meminfo").write_text("x" * (provider.MAX_FILE_BYTES + 1), encoding="ascii")

        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)

        self.assertEqual(snapshot["memory"]["total_bytes_status"], "unavailable")
        self.assertIsNone(snapshot["memory"]["total_bytes"])

    def test_invalid_memory_units_and_inconsistent_available_memory_fail_closed(self) -> None:
        (self.proc / "meminfo").write_text(
            "MemTotal: 1024 MB\nMemAvailable: 2048 kB\n", encoding="ascii"
        )

        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)

        self.assertEqual(snapshot["memory"]["total_bytes_status"], "unavailable")
        self.assertEqual(snapshot["memory"]["available_bytes_status"], "unavailable")
        self.assertIsNone(snapshot["memory"]["total_bytes"])
        self.assertIsNone(snapshot["memory"]["available_bytes"])

    def test_unlimited_cgroup_values_are_not_reported_as_zero(self) -> None:
        group = self.cgroup / "slice" / "guest"
        (group / "cpu.max").write_text("max 100000\n", encoding="ascii")
        (group / "memory.max").write_text("max\n", encoding="ascii")

        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)

        self.assertEqual(snapshot["processors"]["quota_status"], "unlimited")
        self.assertIsNone(snapshot["processors"]["quota_millicores"])
        self.assertEqual(snapshot["memory"]["limit_status"], "unlimited")
        self.assertIsNone(snapshot["memory"]["limit_bytes"])

    def test_cgroup_parent_traversal_and_symlink_escape_are_rejected(self) -> None:
        (self.proc / "self" / "cgroup").write_text("0::/../../outside\n", encoding="ascii")

        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)

        self.assertEqual(snapshot["processors"]["quota_status"], "unavailable")
        self.assertEqual(snapshot["processors"]["quota_reason"], "invalid-cgroup-path")

        outside = self.root / "outside"
        outside.mkdir()
        (outside / "cpu.max").write_text("100000 100000\n", encoding="ascii")
        group = self.cgroup / "slice" / "guest"
        (group / "cpu.max").unlink()
        (group / "cpu.max").symlink_to(outside / "cpu.max")
        (self.proc / "self" / "cgroup").write_text("0::/slice/guest\n", encoding="ascii")

        snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)
        self.assertEqual(snapshot["processors"]["quota_reason"], "cgroup-file-escaped")

    def test_render_is_bounded_json_and_fails_instead_of_truncating(self) -> None:
        snapshot = provider.observe(
            paths=self.paths,
            instance_id="g" * 64,
            captured_at_unix_ms=1,
        )

        rendered = provider.render(snapshot)
        self.assertLessEqual(len(rendered), provider.MAX_OUTPUT_BYTES)
        self.assertEqual(json.loads(rendered), snapshot)

        too_large = dict(snapshot)
        too_large["extra"] = "x" * provider.MAX_OUTPUT_BYTES
        with self.assertRaisesRegex(ValueError, "1024-byte"):
            provider.render(too_large)

    def test_output_contains_no_shell_or_host_secret_inventory(self) -> None:
        with patch("subprocess.run", side_effect=AssertionError("provider must not execute a subprocess")):
            snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)
        text = json.dumps(snapshot).lower()
        for forbidden in ("private key", "authorized_keys", "serial number", "shell command"):
            self.assertNotIn(forbidden, text)

    def test_linux_provider_cli_emits_only_json_on_success(self) -> None:
        output = io.BytesIO()
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider, "observe", return_value={"schema_version": provider.SCHEMA_VERSION}), \
             patch.object(provider, "render", return_value=b'{"schema_version":"ok"}\n'), \
             patch.object(provider.sys, "stdout", SimpleNamespace(buffer=output)):
            result = provider.main(["--instance-id", "guest-1"])

        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), b'{"schema_version":"ok"}\n')

    def test_provider_never_silently_claims_libc_or_architecture(self) -> None:
        with patch.object(provider.platform, "machine", return_value="future-cpu"), \
             patch.object(provider.platform, "libc_ver", return_value=("", "")):
            snapshot = provider.observe(paths=self.paths, captured_at_unix_ms=1)

        self.assertEqual(snapshot["architecture"]["status"], "unknown")
        self.assertIsNone(snapshot["architecture"]["value"])
        self.assertEqual(snapshot["libc"]["status"], "unknown")
        self.assertIsNone(snapshot["libc"]["value"])


if __name__ == "__main__":
    unittest.main()
