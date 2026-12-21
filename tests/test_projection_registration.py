"""Registration checks for the ambient project-view projection."""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_json(relative: str) -> dict:
    value = json.loads((ROOT / relative).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AssertionError(f"{relative} must contain a JSON object")
    return value


class ProjectionRegistrationTests(unittest.TestCase):
    def test_native_machine_identity_application_is_registered_with_conformance(self) -> None:
        manifest = load_json(".mncs/project.json")
        descriptor = load_json("apps/platform-machine-identity.json")
        conformance = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "native-machine-identity-conformance"
        )

        self.assertEqual(conformance.get("covers"), [
            "machine-identity-native-value",
            "machine-identity-value",
            "mncs-platform:machine-identity-native",
        ])
        self.assertEqual(conformance["command"].get("toolchains"), {
            "MNCS_BIN": {
                "repository": "mncs-language",
                "path": "target/release/mncs",
            },
            "MNCS_LIBRARY_PATH": {
                "repository": "mncs-stdlib",
                "path": "library",
            },
        })
        self.assertEqual(descriptor.get("application_identity"), "mncs.platform.machine_identity")
        self.assertEqual(descriptor.get("module"), "mncs.platform.machine_identity")
        self.assertEqual(descriptor.get("required_capabilities"), [])
        source = ROOT / descriptor["source"].replace("../", "")
        self.assertTrue(source.is_file(), f"native machine identity source is missing: {source}")

    def test_native_machine_identity_provider_is_a_bounded_composition(self) -> None:
        manifest = load_json(".mncs/project.json")
        provider = next(
            item for item in manifest["contracts"]["provides"]
            if item.get("contract") == "machine-identity-value"
        )
        self.assertEqual(provider.get("version"), "1")
        self.assertEqual(provider.get("effects"), ["read"])
        self.assertEqual(provider.get("output_limit_bytes"), 512)
        self.assertEqual(provider.get("invocation"), {
            "kind": "python",
            "path": "src/mncs_platform/machine_identity.py",
            "timeout_seconds": 20,
            "toolchains": {
                "MNCS_BIN": {
                    "repository": "mncs-language",
                    "path": "target/release/mncs",
                },
                "MNCS_LIBRARY_PATH": {
                    "repository": "mncs-stdlib",
                    "path": "library",
                },
            },
        })
        live = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "linux-native-machine-identity-live"
        )
        self.assertEqual(live.get("covers"), ["machine-identity-value"])
        self.assertEqual(live["command"]["argv"], [
            "python3", "tests/check_machine_identity_live.py",
        ])

    def test_machine_observation_provider_has_a_bounded_read_only_invocation(self) -> None:
        manifest = load_json(".mncs/project.json")
        provider = next(
            item for item in manifest["contracts"]["provides"]
            if item.get("contract") == "machine-observation"
        )

        self.assertEqual(provider.get("version"), "1")
        self.assertEqual(provider.get("effects"), ["read"])
        self.assertEqual(provider.get("fingerprint_sources"), [
            "src/mncs_platform/linux_observe.py",
        ])
        self.assertEqual(provider.get("invocation"), {
            "kind": "python",
            "path": "src/mncs_platform/linux_observe.py",
            "timeout_seconds": 10,
        })
        live_test = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "linux-machine-observation-live"
        )
        self.assertEqual(live_test.get("covers"), ["machine-observation"])
        self.assertEqual(live_test.get("command"), {
            "argv": ["python3", "src/mncs_platform/linux_observe.py"],
            "timeout_seconds": 10,
        })

    def test_clock_observation_provider_and_checks_are_declared(self) -> None:
        manifest = load_json(".mncs/project.json")
        provider = next(
            item for item in manifest["contracts"]["provides"]
            if item.get("contract") == "clock-observation"
        )

        self.assertEqual(provider.get("version"), "1")
        self.assertEqual(provider.get("stability"), "experimental")
        self.assertEqual(provider.get("effects"), ["read"])
        self.assertEqual(provider.get("fingerprint_sources"), [
            "src/mncs_platform/clock_observe.py",
        ])
        self.assertEqual(provider.get("invocation"), {
            "kind": "python",
            "path": "src/mncs_platform/clock_observe.py",
            "timeout_seconds": 10,
        })
        live_test = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "linux-clock-observation-live"
        )
        self.assertEqual(live_test.get("covers"), ["clock-observation"])
        self.assertEqual(live_test.get("command"), {
            "argv": ["python3", "src/mncs_platform/clock_observe.py"],
            "timeout_seconds": 10,
        })
        conformance = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "linux-clock-observation-conformance"
        )
        self.assertEqual(conformance.get("covers"), ["clock-observation"])
        self.assertEqual(conformance.get("command"), {
            "argv": [
                "python3", "-m", "unittest", "discover", "-s", "tests",
                "-p", "test_linux_clock_observation.py",
            ],
            "timeout_seconds": 30,
        })

    def test_project_view_provider_is_a_required_consumed_contract(self) -> None:
        manifest = load_json(".mncs/project.json")
        inventory = load_json(".mncs/projections.json")
        consumes = {
            item["contract"]: item
            for item in manifest["contracts"]["consumes"]
        }

        projections = inventory.get("projections", [])
        self.assertTrue(projections, "the semantic projection inventory must not be empty")
        for projection in projections:
            provider = projection.get("provider_capability")
            self.assertIsInstance(provider, str)
            provider_contract = provider.replace(":", ".", 1)
            self.assertIn(provider_contract, consumes)
            dependency = consumes[provider_contract]
            self.assertEqual(dependency.get("envelope"), {"op": "exact", "version": "1"})
            self.assertIs(dependency.get("required"), True)

    def test_required_projection_health_gate_is_a_read_only_dependency(self) -> None:
        manifest = load_json(".mncs/project.json")
        inventory = load_json(".mncs/projections.json")
        consumes = {
            item["contract"]: item
            for item in manifest["contracts"]["consumes"]
        }

        dependency = consumes["mncs-doctor.projection-health"]
        self.assertEqual(dependency.get("envelope"), {"op": "exact", "version": "1"})
        self.assertIs(dependency.get("required"), True)
        self.assertIn("read-only", dependency.get("scope", ""))
        self.assertEqual(dependency.get("evidence_refs"), [".mncs/projections.json"])

        projection = next(
            item for item in inventory["projections"]
            if item.get("id") == "mncs-platform:project-view"
        )
        self.assertIs(projection.get("verification", {}).get("required"), True)
        self.assertIn("projection-health", next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "platform-project-view-registration"
        )["covers"])

    def test_language_and_stdlib_inputs_are_protected_read_only(self) -> None:
        manifest = load_json(".mncs/project.json")
        environment = load_json(".mncs/project-environment.json")
        intent = environment["intent"]
        self.assertEqual(environment["workspace_scope"]["repositories"], [
            "mncs-platform", "mncs-language", "mncs-stdlib",
        ])
        self.assertEqual(intent["repositories"], ["mncs-platform"])
        self.assertEqual(intent["protected_repositories"], [
            "mncs-language", "mncs-stdlib",
        ])

        tests = manifest["contracts"]["tests"]
        contract = next(
            item for item in tests
            if item.get("test") == "platform-project-view-registration"
        )
        command = contract["command"]
        self.assertEqual(command.get("toolchains"), {
            "MNCS_BIN": {
                "repository": "mncs-language",
                "path": "target/release/mncs",
            },
            "MNCS_LIBRARY_PATH": {
                "repository": "mncs-stdlib",
                "path": "library",
            },
        })

    def test_project_view_registration_has_full_suite_timeout(self) -> None:
        manifest = load_json(".mncs/project.json")
        registration = next(
            item for item in manifest["contracts"]["tests"]
            if item.get("test") == "platform-project-view-registration"
        )
        self.assertEqual(registration["command"].get("timeout_seconds"), 120)

    def test_selected_language_runtime_is_executable(self) -> None:
        configured = os.environ.get("MNCS_BIN")
        self.assertTrue(configured, "Environment must bind the declared MNCS_BIN toolchain")
        binary = Path(configured)
        self.assertTrue(binary.is_file(), f"selected MNCS binary is missing: {binary}")
        self.assertTrue(os.access(binary, os.X_OK), f"selected MNCS binary is not executable: {binary}")

        result = subprocess.run(
            [str(binary), "--version"], capture_output=True, text=True,
            timeout=10, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        self.assertIn("mncs", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
