from __future__ import annotations

import importlib.metadata
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
ASSETS = SKILL_ROOT / "assets"
sys.path.insert(0, str(SCRIPTS))

import inspect_brand_environment as environment  # noqa: E402
import renderer_resolver as renderer  # noqa: E402
from verify_routing_audit import validate_audit  # noqa: E402


class EnvironmentContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.compatibility = json.loads((ASSETS / "compatibility-matrix.json").read_text(encoding="utf-8"))

    def test_unknown_required_package_version_blocks(self) -> None:
        with (
            patch.object(environment.importlib.util, "find_spec", return_value=object()),
            patch.object(
                environment.importlib.metadata,
                "version",
                side_effect=importlib.metadata.PackageNotFoundError("example"),
            ),
        ):
            capability = environment.package_capability("example", "example", required=True, minimum="1.0")
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("cannot be verified", capability["reason"])

    def test_all_renderer_candidates_unavailable_block(self) -> None:
        with (
            patch.object(renderer.importlib.util, "find_spec", return_value=None),
            patch.object(renderer.shutil, "which", return_value=None),
        ):
            capability = renderer.resolve_renderer(self.compatibility)
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("No accepted SVG renderer", capability["reason"])

    def test_unknown_optional_package_version_degrades(self) -> None:
        with (
            patch.object(environment.importlib.util, "find_spec", return_value=object()),
            patch.object(
                environment.importlib.metadata,
                "version",
                side_effect=importlib.metadata.PackageNotFoundError("example"),
            ),
        ):
            capability = environment.package_capability("example", "example", required=False, minimum="1.0")
        self.assertEqual(capability["status"], "degraded")

    def test_language_can_come_from_config_and_matches_builder_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="logo-env-language-") as temporary:
            config = Path(temporary) / "brand.json"
            config.write_text(json.dumps({"brand": {"language": "fr-FR"}}), encoding="utf-8")
            locale = environment.resolve_language(config, None)
        self.assertEqual(locale["requested"], "fr-FR")
        self.assertEqual(locale["resolved"], "en-US")
        self.assertTrue(locale["fallback_applied"])

    def test_language_cli_is_reflected_in_environment_report(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "inspect_brand_environment.py"), "--language", "en-US"],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertIn(result.returncode, {0, 2}, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["locale"]["resolved"], "en-US")
        self.assertIn("platform_runtime", report["capabilities"])
        self.assertIn("secure_package_snapshot", report["capabilities"])
        self.assertEqual(report["renderer_resolution"]["resolver"], "scripts/renderer_resolver.py")
        self.assertIn("Shared resolver", report["renderer_resolution"]["builder_alignment"])

    def test_config_cli_reads_brand_language(self) -> None:
        with tempfile.TemporaryDirectory(prefix="logo-env-config-cli-") as temporary:
            config = Path(temporary) / "brand.json"
            config.write_text(json.dumps({"brand": {"language": "en-US"}}), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "inspect_brand_environment.py"), "--config", str(config)],
                text=True,
                capture_output=True,
                timeout=30,
            )
        self.assertIn(result.returncode, {0, 2}, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["locale"]["requested"], "en-US")
        self.assertEqual(report["locale"]["resolved"], "en-US")
        self.assertTrue(str(report["locale"]["source"]).startswith("config:"))

    def test_macos_minimum_is_enforced(self) -> None:
        with (
            patch.object(environment.platform, "system", return_value="Darwin"),
            patch.object(environment.platform, "mac_ver", return_value=("12.6", ("", "", ""), "")),
            patch.object(environment.platform, "machine", return_value="arm64"),
        ):
            capability = environment.platform_runtime_capability(self.compatibility)
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("minimum 13", capability["reason"])

    def test_windows_minimum_is_enforced(self) -> None:
        with (
            patch.object(environment.platform, "system", return_value="Windows"),
            patch.object(environment.platform, "release", return_value="10"),
            patch.object(environment.platform, "version", return_value="10.0.19045"),
            patch.object(environment.platform, "machine", return_value="AMD64"),
        ):
            capability = environment.platform_runtime_capability(self.compatibility)
        self.assertEqual(capability["status"], "available")

    def test_native_windows_final_verification_requires_posix_runner(self) -> None:
        with patch.object(environment.platform, "system", return_value="Windows"):
            capability = environment.secure_snapshot_capability(self.compatibility)
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("WSL", capability["reason"])

    def test_posix_snapshot_probe_requires_all_dir_fd_operations(self) -> None:
        with (
            patch.object(environment.platform, "system", return_value="Linux"),
            patch.object(environment.os, "supports_dir_fd", set()),
        ):
            capability = environment.secure_snapshot_capability(self.compatibility)
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("dir_fd", capability["reason"])

    def test_linux_requires_minimum_glibc(self) -> None:
        with (
            patch.object(environment.platform, "system", return_value="Linux"),
            patch.object(environment.platform, "libc_ver", return_value=("glibc", "2.30")),
            patch.object(environment.platform, "machine", return_value="x86_64"),
        ):
            capability = environment.platform_runtime_capability(self.compatibility)
        self.assertEqual(capability["status"], "blocked")
        self.assertIn("glibc 2.31", capability["reason"])


class RoutingAuditTests(unittest.TestCase):
    CHECKPOINT_SHA256 = "a" * 64
    SESSION_NONCE = "session-nonce-1234567890"

    @staticmethod
    def local_only_audit() -> dict[str, object]:
        return {
            "schema_version": 1,
            "checkpoint_sha256": RoutingAuditTests.CHECKPOINT_SHA256,
            "session_nonce": RoutingAuditTests.SESSION_NONCE,
            "source": {
                "kind": "self-report",
                "generated_at": "2026-07-13T12:05:00Z",
                "sequence_complete": True,
                "producer": "Codex task",
            },
            "session": {
                "id": "session-1",
                "started_at": "2026-07-13T12:00:00Z",
                "ended_at": "2026-07-13T12:05:00Z",
            },
            "data_classification": "local-only",
            "routing_policy": {
                "mode": "deny-by-default",
                "allowed_external_routes": [],
                "denied_external_routes": ["web", "image-generation"],
            },
            "counters": {
                "external_events": 0,
                "external_dispatches": 0,
                "denied_external_attempts": 1,
            },
            "events": [
                {
                    "timestamp": "2026-07-13T12:01:00Z",
                    "action": "dispatch",
                    "route": "web",
                    "boundary": "external",
                    "decision": "denied",
                    "dispatch_status": "not-dispatched",
                    "data_categories": ["brand-master"],
                }
            ],
            "assertions": {"brand_data_sent_external": False, "project_state_used": False},
        }

    def validate(self, audit: dict[str, object]) -> dict[str, object]:
        return validate_audit(
            audit,
            expected_checkpoint_sha256=self.CHECKPOINT_SHA256,
            expected_session_id="session-1",
            expected_session_nonce=self.SESSION_NONCE,
            expected_data_classification="local-only",
        )

    def test_local_only_deny_by_default_self_report_is_validated_without_overclaim(self) -> None:
        report = self.validate(self.local_only_audit())
        self.assertEqual(report["status"], "valid")
        self.assertEqual(report["assurance"], "self-report-contract-validated")
        self.assertIn("does not independently observe the network", report["limitations"][0])

    def test_local_only_external_dispatch_is_rejected(self) -> None:
        audit = self.local_only_audit()
        audit["routing_policy"]["allowed_external_routes"] = ["web"]  # type: ignore[index]
        audit["counters"]["external_events"] = 1  # type: ignore[index]
        audit["counters"]["external_dispatches"] = 1  # type: ignore[index]
        audit["counters"]["denied_external_attempts"] = 0  # type: ignore[index]
        audit["events"][0]["decision"] = "allowed"  # type: ignore[index]
        audit["events"][0]["dispatch_status"] = "dispatched"  # type: ignore[index]
        audit["events"][0]["data_categories"] = ["public-brand-asset"]  # type: ignore[index]
        audit["events"][0]["payload_classification"] = "public"  # type: ignore[index]
        audit["assertions"]["brand_data_sent_external"] = True  # type: ignore[index]
        report = self.validate(audit)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("local-only" in error for error in report["errors"]))

    def test_counter_mismatch_is_rejected(self) -> None:
        audit = self.local_only_audit()
        audit["counters"]["denied_external_attempts"] = 0  # type: ignore[index]
        report = self.validate(audit)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("denied_external_attempts" in error for error in report["errors"]))

    def test_local_only_rejects_project_state_and_binding_mismatches(self) -> None:
        project_state = self.local_only_audit()
        project_state["assertions"]["project_state_used"] = True  # type: ignore[index]
        report = self.validate(project_state)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("project_state_used=false" in error for error in report["errors"]))

        wrong_session = self.local_only_audit()
        wrong_session["session"]["id"] = "session-2"  # type: ignore[index]
        report = self.validate(wrong_session)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("session.id" in error for error in report["errors"]))

        wrong_checkpoint = self.local_only_audit()
        wrong_checkpoint["checkpoint_sha256"] = "b" * 64
        report = self.validate(wrong_checkpoint)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("checkpoint_sha256" in error for error in report["errors"]))

        wrong_nonce = self.local_only_audit()
        wrong_nonce["session_nonce"] = "different-session-nonce-1234"
        report = self.validate(wrong_nonce)
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("session_nonce" in error for error in report["errors"]))

    def test_public_route_accepts_only_public_payload_categories(self) -> None:
        audit = self.local_only_audit()
        audit["data_classification"] = "public"
        audit["routing_policy"] = {
            "mode": "allowlist",
            "allowed_external_routes": ["web"],
            "denied_external_routes": [],
        }
        audit["counters"] = {"external_events": 1, "external_dispatches": 1, "denied_external_attempts": 0}
        audit["events"] = [{
            "timestamp": "2026-07-13T12:01:00Z",
            "action": "dispatch",
            "route": "web",
            "boundary": "external",
            "decision": "allowed",
            "dispatch_status": "dispatched",
            "data_categories": ["public-reference"],
            "payload_classification": "public",
        }]
        report = validate_audit(
            audit,
            expected_checkpoint_sha256=self.CHECKPOINT_SHA256,
            expected_session_id="session-1",
            expected_session_nonce=self.SESSION_NONCE,
            expected_data_classification="public",
        )
        self.assertEqual(report["status"], "valid", report["errors"])

    def test_sanitized_route_requires_proof_and_rejects_project_state(self) -> None:
        audit = self.local_only_audit()
        audit["data_classification"] = "sanitized"
        audit["routing_policy"] = {
            "mode": "allowlist",
            "allowed_external_routes": ["imagegen"],
            "denied_external_routes": [],
        }
        audit["counters"] = {"external_events": 1, "external_dispatches": 1, "denied_external_attempts": 0}
        audit["events"] = [{
            "timestamp": "2026-07-13T12:01:00Z",
            "action": "dispatch",
            "route": "imagegen",
            "boundary": "external",
            "decision": "allowed",
            "dispatch_status": "dispatched",
            "data_categories": ["sanitized-concept-prompt"],
            "payload_classification": "sanitized",
            "sanitization_proof_sha256": "c" * 64,
        }]
        audit["assertions"] = {"brand_data_sent_external": True, "project_state_used": False}

        def validate_sanitized() -> dict[str, object]:
            return validate_audit(
                audit,
                expected_checkpoint_sha256=self.CHECKPOINT_SHA256,
                expected_session_id="session-1",
                expected_session_nonce=self.SESSION_NONCE,
                expected_data_classification="sanitized",
            )

        self.assertEqual(validate_sanitized()["status"], "valid")
        del audit["events"][0]["sanitization_proof_sha256"]
        self.assertEqual(validate_sanitized()["status"], "invalid")
        audit["events"][0]["sanitization_proof_sha256"] = "c" * 64
        audit["assertions"]["project_state_used"] = True
        report = validate_sanitized()
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("project_state_used=false" in error for error in report["errors"]))

    def test_sanitized_route_rejects_raw_internal_categories_at_schema_boundary(self) -> None:
        audit = self.local_only_audit()
        audit["data_classification"] = "sanitized"
        audit["routing_policy"] = {
            "mode": "allowlist",
            "allowed_external_routes": ["imagegen"],
            "denied_external_routes": [],
        }
        audit["counters"] = {"external_events": 1, "external_dispatches": 1, "denied_external_attempts": 0}
        audit["events"] = [{
            "timestamp": "2026-07-13T12:01:00Z",
            "action": "dispatch",
            "route": "imagegen",
            "boundary": "external",
            "decision": "allowed",
            "dispatch_status": "dispatched",
            "data_categories": ["raw-unreleased-master", "internal-strategy"],
            "payload_classification": "sanitized",
            "sanitization_proof_sha256": "d" * 64,
        }]
        audit["assertions"] = {"brand_data_sent_external": True, "project_state_used": False}
        report = validate_audit(
            audit,
            expected_checkpoint_sha256=self.CHECKPOINT_SHA256,
            expected_session_id="session-1",
            expected_session_nonce=self.SESSION_NONCE,
            expected_data_classification="sanitized",
        )
        self.assertEqual(report["status"], "invalid")
        self.assertTrue(any("raw or unapproved" in error for error in report["errors"]))

    def test_cli_binds_audit_to_exact_checkpoint_and_session_nonce(self) -> None:
        with tempfile.TemporaryDirectory(prefix="routing-audit-binding-") as temporary:
            root = Path(temporary)
            checkpoint = root / "checkpoint.json"
            checkpoint.write_text(
                json.dumps({
                    "session_scope": {"session_id": "session-1"},
                    "external_data": {"classification": "local-only"},
                }),
                encoding="utf-8",
            )
            audit = self.local_only_audit()
            audit["checkpoint_sha256"] = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
            audit_path = root / "routing-audit.json"
            audit_path.write_text(json.dumps(audit), encoding="utf-8")
            command = [
                sys.executable,
                str(SCRIPTS / "verify_routing_audit.py"),
                str(audit_path),
                "--expected-checkpoint",
                str(checkpoint),
                "--expected-session-nonce",
                self.SESSION_NONCE,
            ]
            result = subprocess.run(command, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            wrong_nonce = [*command[:-1], "different-session-nonce-1234"]
            result = subprocess.run(wrong_nonce, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(any("session_nonce" in error for error in json.loads(result.stdout)["errors"]))

            different_checkpoint = root / "different-checkpoint.json"
            different_checkpoint.write_text(checkpoint.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            wrong_checkpoint = [
                *command[: command.index("--expected-checkpoint") + 1],
                str(different_checkpoint),
                "--expected-session-nonce",
                self.SESSION_NONCE,
            ]
            result = subprocess.run(wrong_checkpoint, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(any("checkpoint_sha256" in error for error in json.loads(result.stdout)["errors"]))


if __name__ == "__main__":
    unittest.main()
