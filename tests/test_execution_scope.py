from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
ASSETS = SKILL_ROOT / "assets"
sys.path.insert(0, str(SCRIPTS))

import verify_execution_scope as scope_verifier  # noqa: E402


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ExecutionScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="logo-scope-tests-")
        self.root = Path(self.temporary.name)
        self.allowed = self.root / "allowed"
        self.protected = self.root / "protected"
        self.protected_icons = self.root / "protected-icons"
        self.evidence = self.root / "evidence"
        self.allowed.mkdir()
        self.protected.mkdir()
        self.protected_icons.mkdir()
        self.evidence.mkdir()
        (self.protected / "sentinel.txt").write_text("unchanged\n", encoding="utf-8")
        (self.protected_icons / "icon.svg").write_text("<svg/>\n", encoding="utf-8")
        self.nonce = "scope-test-nonce-0001"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def capture(self, phase: str) -> Path:
        output = self.evidence / f"{phase}.json"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "capture_execution_snapshot.py"),
                "--phase",
                phase,
                "--session-nonce",
                self.nonce,
                "--root",
                f"authorized:{self.allowed}",
                "--root",
                f"protected:{self.protected}",
                "--root",
                f"protected:{self.protected_icons}",
                "--output",
                str(output),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return output

    def report(self, before: Path, after: Path, observed: list[Path]) -> Path:
        payload = {
            "schema_version": 2,
            "session_scope": "scope-test",
            "session_nonce": self.nonce,
            "assurance": "strict",
            "status": "snapshot_consistency_validated",
            "evidence_method": ["output-root-sandbox", "before-after-snapshot"],
            "authorized_write_roots": [str(self.allowed)],
            "protected_roots": [str(self.protected), str(self.protected_icons)],
            "observed_written_paths": [str(path) for path in observed],
            "evidence_artifacts": [
                {"kind": "before-snapshot", "path": str(before), "sha256": file_hash(before)},
                {"kind": "after-snapshot", "path": str(after), "sha256": file_hash(after)},
            ],
            "project_state_used": False,
            "product_code_modified": False,
            "notes": [],
        }
        path = self.evidence / "execution-scope-report.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def verify(self, report: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report),
                "--protected-root",
                str(self.protected),
                "--protected-root",
                str(self.protected_icons),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )

    def test_strict_snapshot_proves_only_authorized_write(self) -> None:
        before = self.capture("before")
        asset = self.allowed / "asset.svg"
        asset.write_text("<svg/>\n", encoding="utf-8")
        after = self.capture("after")
        report = self.report(before, after, [asset])
        result = self.verify(report)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["scope_status"], "snapshot_consistency_validated")
        self.assertEqual(report["scope_claim"], "snapshot-consistency-only")

    def test_strict_snapshot_rejects_omitted_protected_write(self) -> None:
        before = self.capture("before")
        asset = self.allowed / "asset.svg"
        asset.write_text("<svg/>\n", encoding="utf-8")
        (self.protected / "sentinel.txt").write_text("modified\n", encoding="utf-8")
        after = self.capture("after")
        report = self.report(before, after, [asset])
        result = self.verify(report)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("machine-computed persistent-state diff", result.stdout)

    def test_strict_snapshot_rejects_after_evidence_inside_assessed_root(self) -> None:
        before = self.capture("before")
        asset = self.allowed / "asset.svg"
        asset.write_text("<svg/>\n", encoding="utf-8")
        after = self.allowed / "after.json"
        captured = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "capture_execution_snapshot.py"),
                "--phase",
                "after",
                "--session-nonce",
                self.nonce,
                "--root",
                f"authorized:{self.allowed}",
                "--root",
                f"protected:{self.protected}",
                "--root",
                f"protected:{self.protected_icons}",
                "--output",
                str(after),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(captured.returncode, 0, captured.stdout + captured.stderr)
        report = self.report(before, after, [asset])
        result = self.verify(report)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("evidence artifact must be outside", result.stdout)

    def test_strict_snapshot_rejects_scope_report_inside_assessed_root(self) -> None:
        before = self.capture("before")
        asset = self.allowed / "asset.svg"
        asset.write_text("<svg/>\n", encoding="utf-8")
        after = self.capture("after")
        external_report = self.report(before, after, [asset])
        inside_report = self.allowed / "execution-scope-report.json"
        inside_report.write_bytes(external_report.read_bytes())
        result = self.verify(inside_report)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("scope report must be outside", result.stdout)

    def test_baseline_self_report_cannot_claim_verified(self) -> None:
        schema = json.loads((ASSETS / "execution-scope-report-schema.json").read_text(encoding="utf-8"))
        report = {
            "schema_version": 2,
            "session_scope": "scope-test",
            "session_nonce": self.nonce,
            "assurance": "baseline",
            "status": "persistent_state_verified",
            "evidence_method": ["output-root-sandbox"],
            "authorized_write_roots": [str(self.allowed)],
            "protected_roots": [str(self.protected)],
            "observed_written_paths": [],
            "evidence_artifacts": [],
            "project_state_used": False,
            "product_code_modified": False,
        }
        with self.assertRaises(ValidationError):
            Draft202012Validator(schema).validate(report)

    def test_symlink_alias_into_project_state_is_rejected(self) -> None:
        state = self.root / ".omx" / "state"
        state.mkdir(parents=True)
        alias = self.root / "innocent-alias"
        alias.symlink_to(state, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "lexically or physically reference project .omx state"):
            scope_verifier.resolved_absolute(str(alias / "evidence.json"), "evidence")

        lexical = state / ".." / "state" / "evidence.json"
        with self.assertRaisesRegex(ValueError, "lexically or physically reference project .omx state"):
            scope_verifier.resolved_absolute(str(lexical), "evidence")


if __name__ == "__main__":
    unittest.main()
