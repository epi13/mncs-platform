from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mncs_platform import clock_observe as provider


class LinuxClockObservationTests(unittest.TestCase):
    def test_reads_wall_and_boot_scoped_monotonic_clock_with_resolution(self) -> None:
        readings = iter((100, 1_800_000_000_123_456_789, 145))
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider.time, "clock_gettime_ns", side_effect=lambda _: next(readings)) as gettime, \
             patch.object(provider.time, "clock_getres", return_value=1e-9):
            observation = provider.observe()

        self.assertEqual(observation["schema_version"], provider.SCHEMA_VERSION)
        self.assertEqual(observation["provider"], provider.PROVIDER_ID)
        self.assertEqual(observation["collection_status"], "complete")
        self.assertEqual(observation["wall_clock"], {
            "status": "observed",
            "unix_time_ns": 1_800_000_000_123_456_789,
            "resolution_ns": 1,
            "resolution_status": "observed",
            "accuracy_ns": None,
            "accuracy_status": "unknown",
            "adjustment_behavior": "may-step-or-slew",
        })
        self.assertEqual(observation["monotonic_clock"]["sample_start_ns"], 100)
        self.assertEqual(observation["monotonic_clock"]["sample_end_ns"], 145)
        self.assertEqual(observation["monotonic_clock"]["elapsed_between_reads_ns"], 45)
        self.assertEqual(observation["monotonic_clock"]["scope"], "current-boot")
        self.assertEqual(observation["monotonic_clock"]["suspend_behavior"], "excluded")
        self.assertEqual(observation["monotonic_clock"]["rate_behavior"], "may-be-slewed")
        self.assertEqual(gettime.call_args_list, [
            call(provider.time.CLOCK_MONOTONIC),
            call(provider.time.CLOCK_REALTIME),
            call(provider.time.CLOCK_MONOTONIC),
        ])

    def test_clock_read_failure_is_reported_without_fabricated_values(self) -> None:
        readings = iter((OSError("hidden detail"), 1_800_000_000_000, 12))

        def gettime(_: int) -> int:
            value = next(readings)
            if isinstance(value, BaseException):
                raise value
            return value

        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider.time, "clock_gettime_ns", side_effect=gettime), \
             patch.object(provider.time, "clock_getres", return_value=1e-9):
            observation = provider.observe()

        self.assertEqual(observation["collection_status"], "partial")
        self.assertEqual(observation["monotonic_clock"]["status"], "unavailable")
        self.assertIsNone(observation["monotonic_clock"]["sample_start_ns"])
        self.assertEqual(observation["monotonic_clock"]["sample_end_ns"], 12)
        self.assertEqual(observation["monotonic_clock"]["reason"], "read-failed")
        self.assertNotIn("hidden detail", json.dumps(observation))

    def test_missing_runtime_clock_api_is_reported_as_unavailable(self) -> None:
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider.time, "clock_gettime_ns", side_effect=AttributeError), \
             patch.object(provider.time, "clock_getres", return_value=1e-9):
            observation = provider.observe()

        self.assertEqual(observation["collection_status"], "partial")
        self.assertEqual(observation["wall_clock"]["status"], "unavailable")
        self.assertEqual(observation["wall_clock"]["reason"], "unsupported-runtime-api")
        self.assertEqual(observation["monotonic_clock"]["reason"], "unsupported-runtime-api")

    def test_nonmonotonic_sequence_is_rejected(self) -> None:
        readings = iter((200, 1_800_000_000_000, 199))
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider.time, "clock_gettime_ns", side_effect=lambda _: next(readings)), \
             patch.object(provider.time, "clock_getres", return_value=1e-9):
            observation = provider.observe()

        monotonic = observation["monotonic_clock"]
        self.assertEqual(monotonic["status"], "unavailable")
        self.assertEqual(monotonic["reason"], "nonmonotonic-sequence")
        self.assertIsNone(monotonic["sample_start_ns"])
        self.assertIsNone(monotonic["sample_end_ns"])
        self.assertIsNone(monotonic["elapsed_between_reads_ns"])

    def test_invalid_resolution_is_explicit_and_does_not_claim_completeness(self) -> None:
        readings = iter((10, 1_800_000_000_000, 11))
        resolutions = iter((0.0, 1e-9))
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider.time, "clock_gettime_ns", side_effect=lambda _: next(readings)), \
             patch.object(provider.time, "clock_getres", side_effect=lambda _: next(resolutions)):
            observation = provider.observe()

        self.assertEqual(observation["collection_status"], "partial")
        self.assertEqual(observation["wall_clock"]["resolution_status"], "unavailable")
        self.assertIsNone(observation["wall_clock"]["resolution_ns"])
        self.assertEqual(observation["wall_clock"]["resolution_reason"], "invalid-resolution")

    def test_non_linux_provider_fails_explicitly_without_reading_clocks(self) -> None:
        with patch.object(provider.platform, "system", return_value="FreeBSD"), \
             patch.object(provider.time, "clock_gettime_ns") as gettime:
            with self.assertRaisesRegex(RuntimeError, "linux-required"):
                provider.observe()
        gettime.assert_not_called()

    def test_render_is_bounded_json_and_fails_instead_of_truncating(self) -> None:
        observation = provider.observe()
        rendered = provider.render(observation)
        self.assertLessEqual(len(rendered), provider.MAX_OUTPUT_BYTES)
        self.assertEqual(json.loads(rendered), observation)

        too_large = dict(observation)
        too_large["extra"] = "x" * provider.MAX_OUTPUT_BYTES
        with self.assertRaisesRegex(ValueError, "1024-byte"):
            provider.render(too_large)

    def test_cli_emits_only_json_on_success(self) -> None:
        output = io.BytesIO()
        with patch.object(provider.platform, "system", return_value="Linux"), \
             patch.object(provider, "observe", return_value={"schema_version": provider.SCHEMA_VERSION}), \
             patch.object(provider, "render", return_value=b'{"schema_version":"ok"}\n'), \
             patch.object(provider.sys, "stdout", SimpleNamespace(buffer=output)):
            result = provider.main([])

        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), b'{"schema_version":"ok"}\n')

    def test_cli_reports_unsupported_host_without_json_on_stdout(self) -> None:
        output = io.BytesIO()
        error = io.StringIO()
        with patch.object(provider.platform, "system", return_value="FreeBSD"), \
             patch.object(provider.sys, "stdout", SimpleNamespace(buffer=output)), \
             patch.object(provider.sys, "stderr", error):
            result = provider.main([])

        self.assertEqual(result, 2)
        self.assertEqual(output.getvalue(), b"")
        self.assertEqual(error.getvalue(), "provider-unavailable:linux-required\n")


if __name__ == "__main__":
    unittest.main()
