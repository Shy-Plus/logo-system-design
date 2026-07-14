from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_factory import create_routing_audit  # noqa: E402


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
FIXTURES = SKILL_ROOT / "tests" / "fixtures"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint_differentiation_matrix(directions: list[dict[str, object]]) -> list[dict[str, object]]:
    by_id = {direction["id"]: direction for direction in directions}
    profiles = {profile["direction_id"]: profile for profile in checkpoint_strategic_profiles()}
    fields = ("strategy", "proposition", "metaphor", "construction_methods")
    structured_fields = ("brand_role", "value_emphasis", "emotional_tone", "construction_family")
    return [
        {
            "pair": f"{left}-{right}",
            "structured_distinct_dimensions": [
                field for field in structured_fields if profiles[left][field] != profiles[right][field]
            ],
            "distinct_dimensions": [field for field in fields if by_id[left][field] != by_id[right][field]],
            "rationale": f"{left} and {right} are intentionally differentiated test directions.",
        }
        for left, right in (("A", "B"), ("A", "C"), ("B", "C"))
    ]


def checkpoint_strategic_profiles() -> list[dict[str, str]]:
    return [
        {"direction_id": "A", "brand_role": "guide", "value_emphasis": "clarity", "emotional_tone": "calm", "construction_family": "negative-space"},
        {"direction_id": "B", "brand_role": "challenger", "value_emphasis": "transformation", "emotional_tone": "bold", "construction_family": "modular-system"},
        {"direction_id": "C", "brand_role": "operator", "value_emphasis": "control", "emotional_tone": "precise", "construction_family": "geometric-letterform"},
    ]


def checkpoint_semantic_review() -> dict[str, object]:
    return {
        "schema_version": 1,
        "batch_id": "batch-1",
        "artifact_path": "/tmp/semantic-review.json",
        "artifact_sha256": "e" * 64,
        "review_input_sha256": "f" * 64,
        "reviewer_kind": "independent-subagent",
        "reviewed_at": "2026-07-13T10:10:00+08:00",
        "assurance": "review-recorded",
        "identity_assurance": "declared-reviewer-not-cryptographically-verified",
        "limitations": "Session role declaration is not cryptographic proof of reviewer identity.",
        "pair_checks": [
            {"pair": pair, "overlap": "low", "verdict": "pass", "rationale": f"{pair} differs in controlled strategy axes."}
            for pair in ("A-B", "A-C", "B-C")
        ],
    }


def write_master_locked_checkpoint(
    path: Path,
    config: dict[str, object],
    *,
    route: str,
    board: Path,
    approval_report: Path,
    displayed_at: str,
    confirmed_at: str,
) -> list[dict[str, str]]:
    coverage_keys = (
        "business_essence", "audience", "differentiation", "brand_personality", "core_promise",
        "naming_and_language", "historical_assets", "application_contexts", "cultural_boundaries",
        "color_and_typography", "competitor_similarity_risk", "decision_mechanism", "delivery_requirements",
        "non_goals",
    )
    master = {
        "symbol_sha256": file_sha256(Path(config["masters"]["symbol"])),
        "wordmark_sha256": file_sha256(Path(config["masters"]["wordmark"])),
        "approval_board_sha256": file_sha256(board),
        "approval_report_sha256": file_sha256(approval_report),
        "symbol_file_path": config["masters"]["symbol"],
        "wordmark_file_path": config["masters"]["wordmark"],
        "approval_report_file_path": str(approval_report),
        "displayed_file_path": str(board),
        "displayed_at": displayed_at,
        "primary_colors": [color.upper() for color in config["palette"]["primary"]],
    }
    checkpoint = {
        "schema_version": 2,
        "session_scope": {
            "storage": "codex-task", "shared_project_state_allowed": False, "session_id": "brand-tools-test",
        },
        "brand_id": config["brand"]["id"],
        "route": route,
        "phase": "master_locked",
        "coverage_ledger": {
            key: {
                "status": "known",
                "value": f"Confirmed {key}",
                "evidence": "Confirmed fixture intake",
                "evidence_source": "structured-input",
                "confidence": 1.0,
            }
            for key in coverage_keys
        },
        "intake_readiness": {
            "schema_version": 2,
            "ambiguity_formula": "coverage-confidence-v1",
            "assessed_at": "2026-07-13T09:00:00+08:00",
            "ambiguity_score": 0.0,
            "decision_maker_confirmed": True,
            "non_goals_confirmed": True,
            "delivery_contract_confirmed": True,
            "coverage_complete": True,
            "blocking_unknowns": [],
            "ready": True,
        },
        "capability_report": {
            "local": {
                "status": "available", "implementation": "test", "version": None,
                "reason": "", "source": "local-script",
            }
        },
        "external_data": {
            "classification": "local-only", "authorization": None,
            "authorization_history": [], "sanitization_summary": None,
        },
        "pending_master": master,
        "locked_master": {**master, "confirmed_by_user": True},
        "gates": {
            "pending": None,
            "confirmations": [{
                "type": "existing-master-confirmation" if route == "existing-approved-master" else "master-lock",
                "target_id": "master-v1",
                "source": "structured-input",
                "confirmed_at": confirmed_at,
                "displayed_asset_hashes": {
                    "symbol": master["symbol_sha256"],
                    "wordmark": master["wordmark_sha256"],
                    "approval_board": master["approval_board_sha256"],
                },
            }],
        },
    }
    if route in {"new-brand", "rebrand"}:
        directions = config["design_record"]["directions"]
        selected = config["design_record"]["selected_direction_id"]
        direction_confirmed_at = (datetime.fromisoformat(displayed_at) - timedelta(minutes=1)).isoformat()
        direction_hash = next(item["concept_board_sha256"] for item in directions if item["id"] == selected)
        checkpoint.update({
            "directions": directions,
            "selected_direction_id": selected,
            "direction_sets": [{
                "batch_id": "batch-1", "created_at": direction_confirmed_at,
                "status": "selected", "directions": directions,
                "strategic_profiles": checkpoint_strategic_profiles(),
                "differentiation_matrix": checkpoint_differentiation_matrix(directions),
                "semantic_review": checkpoint_semantic_review(),
            }],
            "direction_decision": {
                "action": "select", "batch_id": "batch-1",
                "source_directions": [{"batch_id": "batch-1", "direction_id": selected}],
                "result_direction_id": selected,
                "evidence": {
                    "source": "structured-input", "confirmed_at": direction_confirmed_at,
                    "displayed_asset_hashes": {"concept_board": direction_hash},
                },
            },
            "rejection_history": [],
            "derivation_history": [],
        })
        checkpoint["gates"]["confirmations"].insert(0, {
            "type": "direction-selection", "target_id": selected, "source": "structured-input",
            "confirmed_at": direction_confirmed_at,
            "displayed_asset_hashes": {"concept_board": direction_hash},
        })
    if route != "existing-approved-master":
        raise ValueError("this fixture helper currently models the existing-approved-master route")
    base = copy.deepcopy(checkpoint)
    for field in ("pending_master", "locked_master"):
        base.pop(field, None)
    base["gates"] = {"pending": None, "confirmations": []}
    intake = copy.deepcopy(base)
    intake["phase"] = "intake"
    audit = copy.deepcopy(base)
    audit["phase"] = "existing_master_audit"
    awaiting = copy.deepcopy(base)
    awaiting["phase"] = "awaiting_existing_master_confirmation"
    awaiting["pending_master"] = copy.deepcopy(master)
    awaiting["gates"] = {
        "pending": {
            "type": "existing-master-confirmation",
            "prompt_sha256": "f" * 64,
            "target_id": "master-v1",
            "displayed_at": displayed_at,
            "displayed_asset_hashes": {
                "symbol": master["symbol_sha256"],
                "wordmark": master["wordmark_sha256"],
                "approval_board": master["approval_board_sha256"],
            },
            "displayed_asset_paths": {"approval_board": str(board)},
        },
        "confirmations": [],
    }
    records = []
    for index, snapshot in enumerate((intake, audit, awaiting, checkpoint), start=1):
        snapshot_path = path.with_name(f"{path.stem}-{index}-{snapshot['phase']}{path.suffix}")
        snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        records.append({"path": str(snapshot_path), "sha256": file_sha256(snapshot_path)})
    return records


def prepare_build_inputs(config_path: Path, evidence_root: Path, route: str | None = None) -> Path:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for field in ("symbol", "wordmark"):
        master = Path(config["masters"][field])
        if not master.is_absolute():
            candidate = (config_path.parent / master).resolve()
            master = candidate if candidate.is_file() else (FIXTURES / master.name).resolve()
        config["masters"][field] = str(master)
    board = evidence_root / f"{config_path.stem}-approval.png"
    approval_report = evidence_root / f"{config_path.stem}-approval.json"
    selected_route = route or config.get("design_record", {}).get("route") or "existing-approved-master"
    source = "structured-input"
    if selected_route in {"new-brand", "rebrand"}:
        directions = [
            {
                "id": direction_id,
                "strategy": f"Strategy {direction_id}",
                "proposition": f"Proposition {direction_id}",
                "metaphor": f"Metaphor {direction_id}",
                "construction_methods": [f"Method {direction_id}"],
                "tradeoffs": f"Tradeoffs {direction_id}",
                "similarity_risk": f"Risk {direction_id}",
                "score": 4,
                "prompt_sha256": direction_id.lower() * 64,
                "concept_board_sha256": "c" * 64,
            }
            for direction_id in ("A", "B", "C")
        ]
        status = "approved"
        selected = "A"
    else:
        directions = []
        status = "imported-approved-master"
        selected = None
    config["design_record"] = {
        "route": selected_route,
        "strategy_summary": "Explicit user-approved master evidence for deterministic packaging.",
        "directions": directions,
        "selected_direction_id": selected,
        "approval": {
            "status": status,
            "source": source,
            "approved_at": "1970-01-01T00:00:00+00:00",
            "approval_board_sha256": "0" * 64,
        },
    }
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    render = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "render_master_approval_board.py"),
            "--config",
            str(config_path),
            "--output",
            str(board),
            "--report",
            str(approval_report),
        ],
        text=True,
        capture_output=True,
        timeout=90,
    )
    if render.returncode != 0:
        raise RuntimeError(render.stdout + render.stderr)
    rendered_at = datetime.fromisoformat(json.loads(approval_report.read_text(encoding="utf-8"))["rendered_at"])
    displayed_at = (rendered_at + timedelta(seconds=1)).isoformat()
    approved_at = (rendered_at + timedelta(seconds=2)).isoformat()
    marked = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "render_master_approval_board.py"),
            "--mark-displayed-report",
            str(approval_report),
            "--displayed-at",
            displayed_at,
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )
    if marked.returncode != 0:
        raise RuntimeError(marked.stdout + marked.stderr)
    board_hash = file_sha256(board)
    config["design_record"]["approval"]["approval_board_sha256"] = board_hash
    config["design_record"]["approval"]["approved_at"] = approved_at
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    checkpoint_path = evidence_root / f"{config_path.stem}-checkpoint.json"
    checkpoint_chain = write_master_locked_checkpoint(
        checkpoint_path,
        config,
        route=selected_route,
        board=board,
        approval_report=approval_report,
        displayed_at=displayed_at,
        confirmed_at=approved_at,
    )
    attestation = {
        "schema_version": 1,
        "session_scope": {
            "storage": "codex-task",
            "shared_project_state_allowed": False,
            "session_id": "brand-tools-test",
        },
        "brand_id": config["brand"]["id"],
        "route": selected_route,
        "symbol": {"path": config["masters"]["symbol"], "sha256": file_sha256(Path(config["masters"]["symbol"]))},
        "wordmark": {"path": config["masters"]["wordmark"], "sha256": file_sha256(Path(config["masters"]["wordmark"]))},
        "approval_board": {"path": str(board), "sha256": board_hash},
        "approval_report": {"path": str(approval_report), "sha256": file_sha256(approval_report)},
        "checkpoint_chain": checkpoint_chain,
        "routing_audit": create_routing_audit(
            evidence_root=evidence_root,
            checkpoint_chain=checkpoint_chain,
            session_id="brand-tools-test",
        ),
        "primary_colors": [color.upper() for color in config["palette"]["primary"]],
        "confirmation": {"source": source, "confirmed_at": approved_at},
        "confirmed_by_user": True,
    }
    attestation_path = evidence_root / f"{config_path.stem}-master-lock-attestation.json"
    attestation_path.write_text(json.dumps(attestation, ensure_ascii=False, indent=2), encoding="utf-8")
    return attestation_path


def build_command(config_path: Path, output: Path, evidence_root: Path, route: str | None = None) -> list[str]:
    try:
        attestation = prepare_build_inputs(config_path, evidence_root, route)
    except RuntimeError:
        # Negative config/SVG tests must still reach the builder so the same
        # production validator, not the approval-board helper, reports the fault.
        attestation = evidence_root / f"{config_path.stem}-invalid-input-attestation.json"
        attestation.write_text("{}", encoding="utf-8")
    return [
        sys.executable,
        str(SCRIPTS / "build_brand_package.py"),
        "--config",
        str(config_path),
        "--master-lock-attestation",
        str(attestation),
        "--output",
        str(output),
    ]


class BrandToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="logo-system-design-tests-")
        cls.root = Path(cls.temporary.name)
        cls.package = cls.root / "brand-package"
        cls.report = cls.root / "verification-report.json"
        cls.config_path = cls.root / "approved-master-project.json"
        cls.config_path.write_text((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"), encoding="utf-8")
        cls.attestation_path = prepare_build_inputs(cls.config_path, cls.root)
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(cls.config_path),
                "--master-lock-attestation",
                str(cls.attestation_path),
                "--output",
                str(cls.package),
            ],
            text=True,
            capture_output=True,
            timeout=180,
        )
        if result.returncode != 0:
            raise RuntimeError(f"fixture build failed\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    @staticmethod
    def rewrite_zip(
        package: Path,
        manifest_path: Path,
        manifest: dict[str, object],
        *,
        member_modes: dict[str, int] | None = None,
    ) -> None:
        archive_path = next(package.glob("*.zip"))
        root = str(manifest["package_root"])
        assets = manifest["assets"]
        assert isinstance(assets, list)
        members = [
            manifest_path,
            *[
                package / str(asset["path"])
                for asset in assets
                if isinstance(asset, dict) and asset.get("include_in_zip") is True
            ],
        ]
        archive_path.unlink()
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(members, key=lambda item: item.relative_to(package).as_posix()):
                member = f"{root}/{path.relative_to(package).as_posix()}"
                info = zipfile.ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (member_modes or {}).get(member, 0o100644) << 16
                info.create_system = 3
                archive.writestr(info, path.read_bytes())

    def test_complete_package_verifies(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_brand_package.py"),
                "--package",
                str(self.package),
                "--report",
                str(self.report),
            ],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["atlas_pages"], 9)
        self.assertEqual(report["pdf_pages"], 9)
        self.assertEqual(report["pdf_rendered_pages"], 9)
        self.assertFalse(report["script_scope"]["project_state_used"])
        self.assertTrue(report["script_scope"]["session_checkpoint_read"])
        self.assertFalse(report["script_scope"]["undeclared_writes"])
        self.assertEqual(report["verification_snapshot"]["assurance"], "private-nofollow-stable-copy")
        self.assertFalse(report["verification_snapshot"]["source_reopened_after_snapshot"])
        build_report = json.loads(next(self.package.glob("*报告.json")).read_text(encoding="utf-8"))
        self.assertEqual(build_report["reproducibility"]["byte_determinism_scope"], "same locked inputs and identical toolchain signature")
        self.assertRegex(build_report["toolchain"]["font"]["sha256"], r"^[a-f0-9]{64}$")
        self.assertTrue(build_report["toolchain"]["renderer"]["name"])
        self.assertTrue(all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in self.package.rglob("*") if path.is_file()))
        self.assertTrue(all(stat.S_IMODE(path.stat().st_mode) == 0o700 for path in self.package.rglob("*") if path.is_dir()))

    def test_parallel_same_brand_builds_are_isolated_and_deterministic(self) -> None:
        outputs = [self.root / "parallel-a", self.root / "parallel-b"]
        processes = [
            subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPTS / "build_brand_package.py"),
                    "--config",
                    str(self.config_path),
                    "--master-lock-attestation",
                    str(self.attestation_path),
                    "--output",
                    str(output),
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for output in outputs
        ]
        for process in processes:
            stdout, stderr = process.communicate(timeout=180)
            self.assertEqual(process.returncode, 0, stdout + stderr)
        relative_files = sorted(path.relative_to(outputs[0]) for path in outputs[0].rglob("*") if path.is_file())
        self.assertTrue(relative_files)
        self.assertEqual(relative_files, sorted(path.relative_to(outputs[1]) for path in outputs[1].rglob("*") if path.is_file()))
        for relative in relative_files:
            first_hash = hashlib.sha256((outputs[0] / relative).read_bytes()).hexdigest()
            second_hash = hashlib.sha256((outputs[1] / relative).read_bytes()).hexdigest()
            self.assertEqual(first_hash, second_hash, str(relative))

    def test_same_output_directory_has_one_atomic_winner(self) -> None:
        output = self.root / "same-output"
        processes = [
            subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPTS / "build_brand_package.py"),
                    "--config",
                    str(self.config_path),
                    "--master-lock-attestation",
                    str(self.attestation_path),
                    "--output",
                    str(output),
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(2)
        ]
        results = [(*process.communicate(timeout=180), process.returncode) for process in processes]
        self.assertEqual(sorted(result[2] for result in results), [0, 2])
        loser_output = next(stdout + stderr for stdout, stderr, returncode in results if returncode != 0)
        self.assertTrue(
            "must not already exist" in loser_output
            or "claimed by another build" in loser_output
            or "publication destination already exists" in loser_output,
            loser_output,
        )
        verify = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(output)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_english_package_manifest_is_supported(self) -> None:
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["brand"]["language"] = "en-US"
        config["brand"]["display_name"] = "LUMA示例✨"
        config["masters"]["symbol"] = str(FIXTURES / "locked-symbol.svg")
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        config_path = self.root / "english-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        package = self.root / "english-package"
        build = subprocess.run(
            build_command(config_path, package, self.root),
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        self.assertTrue((package / "brand-asset-manifest.json").is_file())
        atlas_names = [path.name for path in (package / "guideline-atlas").glob("*.png")]
        self.assertEqual(len(atlas_names), 9)
        self.assertTrue(all("brand-identity-system" in name for name in atlas_names))
        verify = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(package)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_manifest_tamper_is_rejected(self) -> None:
        tampered = self.root / "tampered"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["assets"][0]["sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hash mismatch", result.stdout)

    def test_blank_reordered_and_duplicated_pdf_pages_are_rejected(self) -> None:
        variants = ("blank", "reordered", "duplicated")
        for variant in variants:
            with self.subTest(variant=variant):
                tampered = self.root / f"pdf-{variant}"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                profile = manifest["profile"]["resolved"]
                atlas_records = sorted(
                    (asset for asset in manifest["assets"] if asset["role"] == "guideline-atlas"),
                    key=lambda asset: int(asset["layout"].removeprefix("page-")),
                )
                atlas_paths = [tampered / asset["path"] for asset in atlas_records]
                if variant == "reordered":
                    atlas_paths[0], atlas_paths[1] = atlas_paths[1], atlas_paths[0]
                elif variant == "duplicated":
                    atlas_paths[1] = atlas_paths[0]

                pdf_path = next(tampered.glob("*.pdf"))
                document = pdf_canvas.Canvas(
                    str(pdf_path),
                    pagesize=(profile["atlas_width"], profile["atlas_height"]),
                    pageCompression=1,
                    invariant=1,
                )
                document.setTitle(
                    f"{manifest['brand']['display_name']} {manifest['locale']['resolved_contract']['pdf']['title_suffix']}"
                )
                document.setAuthor("Shy")
                for atlas_path in atlas_paths:
                    if variant != "blank":
                        document.drawImage(
                            ImageReader(str(atlas_path)),
                            0,
                            0,
                            width=profile["atlas_width"],
                            height=profile["atlas_height"],
                            preserveAspectRatio=False,
                            mask="auto",
                        )
                    document.showPage()
                document.save()
                pdf_asset = next(asset for asset in manifest["assets"] if asset["role"] == "brand-guidelines-pdf")
                pdf_asset["sha256"] = file_sha256(pdf_path)
                manifest_path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                self.rewrite_zip(tampered, manifest_path, manifest)

                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("does not match guideline atlas", result.stdout)

    def test_self_consistent_blank_atlas_and_pdf_are_rejected_by_derivation_replay(self) -> None:
        tampered = self.root / "blank-atlas-and-pdf"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        profile = manifest["profile"]["resolved"]
        atlas_records = sorted(
            (asset for asset in manifest["assets"] if asset["role"] == "guideline-atlas"),
            key=lambda asset: int(asset["layout"].removeprefix("page-")),
        )
        for asset in atlas_records:
            atlas_path = tampered / asset["path"]
            Image.new(
                "RGB",
                (profile["atlas_width"], profile["atlas_height"]),
                manifest["palette"]["dark"],
            ).save(atlas_path)
            asset["sha256"] = file_sha256(atlas_path)

        pdf_path = next(tampered.glob("*.pdf"))
        document = pdf_canvas.Canvas(
            str(pdf_path),
            pagesize=(profile["atlas_width"], profile["atlas_height"]),
            pageCompression=1,
            invariant=1,
        )
        document.setTitle(
            f"{manifest['brand']['display_name']} {manifest['locale']['resolved_contract']['pdf']['title_suffix']}"
        )
        document.setAuthor("Shy")
        for asset in atlas_records:
            document.drawImage(
                ImageReader(str(tampered / asset["path"])),
                0,
                0,
                width=profile["atlas_width"],
                height=profile["atlas_height"],
            )
            document.showPage()
        document.save()
        next(asset for asset in manifest["assets"] if asset["role"] == "brand-guidelines-pdf")["sha256"] = file_sha256(pdf_path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.rewrite_zip(tampered, manifest_path, manifest)

        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("pixels differ from deterministic replay", result.stdout)

    def test_atlas_overview_and_integration_guide_require_deterministic_replay(self) -> None:
        for role in ("atlas-overview", "integration-guide"):
            with self.subTest(role=role):
                tampered = self.root / f"replay-{role}"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                asset = next(item for item in manifest["assets"] if item["role"] == role)
                path = tampered / asset["path"]
                if role == "atlas-overview":
                    Image.new("RGB", (1920, 1280), manifest["palette"]["dark"]).save(path)
                    expected = "pixels differ from deterministic replay"
                else:
                    path.write_text(path.read_text(encoding="utf-8") + "\nattacker rewrite\n", encoding="utf-8")
                    expected = "asset bytes differ from deterministic replay"
                asset["sha256"] = file_sha256(path)
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                self.rewrite_zip(tampered, manifest_path, manifest)
                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(expected, result.stdout)

    def test_active_pdf_content_is_rejected_before_render_acceptance(self) -> None:
        tampered = self.root / "active-pdf"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        pdf_asset = next(asset for asset in manifest["assets"] if asset["role"] == "brand-guidelines-pdf")
        pdf_path = tampered / pdf_asset["path"]
        reader = PdfReader(str(pdf_path))
        writer = PdfWriter()
        writer.clone_document_from_reader(reader)
        writer.add_js("app.alert('active')")
        with pdf_path.open("wb") as output:
            writer.write(output)
        pdf_asset["sha256"] = file_sha256(pdf_path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.rewrite_zip(tampered, manifest_path, manifest)
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("forbidden", result.stdout)

    def test_routing_classification_must_match_packaged_checkpoint_proof(self) -> None:
        tampered = self.root / "routing-classification"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["master_lock_attestation"]["routing_audit"]["data_classification"] = "public"
        build_asset = next(asset for asset in manifest["assets"] if asset["role"] == "build-report")
        build_path = tampered / build_asset["path"]
        build_report = json.loads(build_path.read_text(encoding="utf-8"))
        build_report["master_lock_attestation"] = manifest["master_lock_attestation"]
        build_path.write_text(json.dumps(build_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        build_asset["sha256"] = file_sha256(build_path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.rewrite_zip(tampered, manifest_path, manifest)
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("routing summary classification differs", result.stdout)

    def test_locale_contract_cannot_replace_installed_trusted_registry_entry(self) -> None:
        tampered = self.root / "forged-locale"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["locale"]["resolved_contract"]["pdf"]["title_suffix"] = "Attacker Controlled"
        manifest["locale"]["contract_sha256"] = hashlib.sha256(
            json.dumps(
                manifest["locale"]["resolved_contract"],
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("not trusted", result.stdout)

    def test_self_consistent_blank_approval_board_and_checkpoint_proof_are_rejected(self) -> None:
        tampered = self.root / "blank-approval-proof"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assets = manifest["assets"]
        board_asset = next(asset for asset in assets if asset["role"] == "master-approval-board")
        report_asset = next(asset for asset in assets if asset["role"] == "master-approval-report")
        proof_asset = next(asset for asset in assets if asset["role"] == "session-checkpoint-proof")
        build_report_asset = next(asset for asset in assets if asset["role"] == "build-report")
        board_path = tampered / board_asset["path"]
        Image.new("RGB", (1920, 1080), "#F4F2EC").save(board_path)
        board_hash = file_sha256(board_path)
        board_asset["sha256"] = board_hash

        attestation = manifest["master_lock_attestation"]
        attestation["approval_board_sha256"] = board_hash
        manifest["design_record"]["approval"]["approval_board_sha256"] = board_hash
        attestation["approval_report"]["approval_board_sha256"] = board_hash
        synthetic_report_hash = "a" * 64
        attestation["approval_report_sha256"] = synthetic_report_hash
        packaged_report = {
            "schema_version": 1,
            "source_report_sha256": synthetic_report_hash,
            **attestation["approval_report"],
        }
        report_path = tampered / report_asset["path"]
        report_path.write_text(json.dumps(packaged_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        report_asset["sha256"] = file_sha256(report_path)

        proof_path = tampered / proof_asset["path"]
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
        for snapshot in proof["snapshots"]:
            for field in ("pending_master", "locked_master"):
                master = snapshot.get(field)
                if master:
                    master["approval_board_sha256"] = board_hash
                    master["approval_report_sha256"] = synthetic_report_hash
            pending = snapshot.get("gates", {}).get("pending")
            if pending and "approval_board" in pending.get("displayed_asset_hashes", {}):
                pending["displayed_asset_hashes"]["approval_board"] = board_hash
            for confirmation in snapshot.get("gates", {}).get("confirmations", []):
                if "approval_board" in confirmation.get("displayed_asset_hashes", {}):
                    confirmation["displayed_asset_hashes"]["approval_board"] = board_hash
        source_hashes = [
            hashlib.sha256(
                json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
            ).hexdigest()
            for snapshot in proof["snapshots"]
        ]
        proof["source_checkpoint_sha256"] = source_hashes
        proof["checkpoint_chain_sha256"] = hashlib.sha256(
            json.dumps(source_hashes, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).hexdigest()
        proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        proof_asset["sha256"] = file_sha256(proof_path)
        attestation["checkpoint_chain_sha256"] = proof["checkpoint_chain_sha256"]
        attestation["master_locked_checkpoint_sha256"] = source_hashes[-1]
        attestation["routing_audit"]["checkpoint_sha256"] = source_hashes[-1]

        build_report_path = tampered / build_report_asset["path"]
        build_report = json.loads(build_report_path.read_text(encoding="utf-8"))
        build_report["design_record"] = manifest["design_record"]
        build_report["master_lock_attestation"] = attestation
        build_report_path.write_text(json.dumps(build_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        build_report_asset["sha256"] = file_sha256(build_report_path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.rewrite_zip(tampered, manifest_path, manifest)

        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("approval board pixels differ from deterministic replay", result.stdout)

    def test_packaged_approval_evidence_is_bound_to_attestation(self) -> None:
        for variant in ("board-dimensions", "report-content"):
            with self.subTest(variant=variant):
                tampered = self.root / f"approval-evidence-{variant}"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("清单/*清单.json"), None) or next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                role = "master-approval-board" if variant == "board-dimensions" else "master-approval-report"
                asset = next(item for item in manifest["assets"] if item["role"] == role)
                asset_path = tampered / asset["path"]
                if variant == "board-dimensions":
                    Image.new("RGB", (64, 64), "white").save(asset_path)
                    asset.update({"width": 64, "height": 64, "mode": "RGB", "transparent": False})
                    expected = "must be 1920x1080"
                else:
                    packaged_report = json.loads(asset_path.read_text(encoding="utf-8"))
                    packaged_report["locale"]["resolved"] = "forged"
                    asset_path.write_text(json.dumps(packaged_report, ensure_ascii=False), encoding="utf-8")
                    expected = "differs from the attested approval report"
                asset["sha256"] = file_sha256(asset_path)
                manifest_path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                self.rewrite_zip(tampered, manifest_path, manifest)
                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(expected, result.stdout)

    def test_forged_combined_master_hash_is_rejected(self) -> None:
        tampered = self.root / "forged-master-hash"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for asset in manifest["assets"]:
            asset["source_master_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match the locked SVG masters", result.stdout)

    def test_manifest_role_format_and_background_semantics_are_enforced(self) -> None:
        mutations = {
            "format": lambda manifest: next(asset for asset in manifest["assets"] if asset["role"] == "source-master").__setitem__("format", "png"),
            "role": lambda manifest: next(asset for asset in manifest["assets"] if asset["role"] == "symbol-png").__setitem__("role", "favicon"),
            "background": lambda manifest: next(asset for asset in manifest["assets"] if asset["role"] == "guideline-atlas").__setitem__("background", manifest["palette"]["light"]),
        }
        for label, mutate in mutations.items():
            with self.subTest(mutation=label):
                tampered = self.root / f"semantic-{label}"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                mutate(manifest)
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)

    def test_non_empty_output_is_not_overwritten(self) -> None:
        target = self.root / "non-empty"
        target.mkdir()
        (target / "user-file.txt").write_text("keep", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(self.config_path),
                "--master-lock-attestation",
                str(self.attestation_path),
                "--output",
                str(target),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((target / "user-file.txt").read_text(encoding="utf-8"), "keep")

    def test_builder_rehashes_attested_master_files_before_production(self) -> None:
        symbol = self.root / "attested-symbol.svg"
        wordmark = self.root / "attested-wordmark.svg"
        shutil.copy2(FIXTURES / "locked-symbol.svg", symbol)
        shutil.copy2(FIXTURES / "locked-wordmark.svg", wordmark)
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"] = {"symbol": str(symbol), "wordmark": str(wordmark)}
        config_path = self.root / "attested-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        attestation = prepare_build_inputs(config_path, self.root)
        symbol.write_text(symbol.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(config_path),
                "--master-lock-attestation",
                str(attestation),
                "--output",
                str(self.root / "changed-attestation-output"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("attested symbol hash differs from the current file", result.stdout)
        self.assertFalse((self.root / "changed-attestation-output").exists())

    def test_builder_rejects_self_consistent_blank_approval_board(self) -> None:
        config_path = self.root / "blank-board-project.json"
        config_path.write_text(
            (FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        attestation_path = prepare_build_inputs(config_path, self.root)
        attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
        board_path = Path(attestation["approval_board"]["path"])
        report_path = Path(attestation["approval_report"]["path"])

        Image.new("RGB", (1920, 1080), "white").save(board_path)
        board_hash = file_sha256(board_path)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["approval_board_sha256"] = board_hash
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report_hash = file_sha256(report_path)

        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["design_record"]["approval"]["approval_board_sha256"] = board_hash
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

        for record in attestation["checkpoint_chain"]:
            checkpoint_path = Path(record["path"])
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            for master_field in ("pending_master", "locked_master"):
                master = checkpoint.get(master_field)
                if master:
                    master["approval_board_sha256"] = board_hash
                    master["approval_report_sha256"] = report_hash
            pending = checkpoint.get("gates", {}).get("pending")
            if pending and "approval_board" in pending.get("displayed_asset_hashes", {}):
                pending["displayed_asset_hashes"]["approval_board"] = board_hash
            for confirmation in checkpoint.get("gates", {}).get("confirmations", []):
                if "approval_board" in confirmation.get("displayed_asset_hashes", {}):
                    confirmation["displayed_asset_hashes"]["approval_board"] = board_hash
            checkpoint_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
            record["sha256"] = file_sha256(checkpoint_path)

        attestation["approval_board"]["sha256"] = board_hash
        attestation["approval_report"]["sha256"] = report_hash
        routing_path = Path(attestation["routing_audit"]["path"])
        routing_audit = json.loads(routing_path.read_text(encoding="utf-8"))
        routing_audit["checkpoint_sha256"] = attestation["checkpoint_chain"][-1]["sha256"]
        routing_path.write_text(json.dumps(routing_audit, ensure_ascii=False, indent=2), encoding="utf-8")
        attestation["routing_audit"]["sha256"] = file_sha256(routing_path)
        attestation_path.write_text(json.dumps(attestation, ensure_ascii=False, indent=2), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(config_path),
                "--master-lock-attestation",
                str(attestation_path),
                "--output",
                str(self.root / "blank-board-output"),
            ],
            text=True,
            capture_output=True,
            timeout=90,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("approval board pixels differ from a fresh render", result.stdout)

    def test_builder_rejects_reordered_checkpoint_history(self) -> None:
        config_path = self.root / "reordered-checkpoints-project.json"
        config_path.write_text(
            (FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        attestation_path = prepare_build_inputs(config_path, self.root)
        attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
        chain = attestation["checkpoint_chain"]
        attestation["checkpoint_chain"] = [chain[0], chain[2], chain[1], chain[3]]
        attestation_path.write_text(json.dumps(attestation, ensure_ascii=False, indent=2), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(config_path),
                "--master-lock-attestation",
                str(attestation_path),
                "--output",
                str(self.root / "reordered-checkpoints-output"),
            ],
            text=True,
            capture_output=True,
            timeout=90,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("transition is invalid", result.stdout)

    def test_builder_rejects_nested_project_state_evidence_paths(self) -> None:
        for variant in ("approval-board", "checkpoint", "routing-audit"):
            with self.subTest(variant=variant):
                config_path = self.root / f"project-state-{variant}.json"
                config_path.write_text(
                    (FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                attestation_path = prepare_build_inputs(config_path, self.root)
                attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
                state_root = self.root / variant / ".omx" / "state"
                state_root.mkdir(parents=True)
                if variant == "approval-board":
                    source = Path(attestation["approval_board"]["path"])
                    hidden = state_root / "approval.png"
                    shutil.copy2(source, hidden)
                    attestation["approval_board"]["path"] = str(hidden)
                elif variant == "checkpoint":
                    source = Path(attestation["checkpoint_chain"][1]["path"])
                    hidden = state_root / "checkpoint.json"
                    shutil.copy2(source, hidden)
                    attestation["checkpoint_chain"][1]["path"] = str(hidden)
                else:
                    source = Path(attestation["routing_audit"]["path"])
                    hidden = state_root / "routing-audit.json"
                    shutil.copy2(source, hidden)
                    attestation["routing_audit"]["path"] = str(hidden)
                attestation_path.write_text(json.dumps(attestation, ensure_ascii=False, indent=2), encoding="utf-8")
                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS / "build_brand_package.py"),
                        "--config",
                        str(config_path),
                        "--master-lock-attestation",
                        str(attestation_path),
                        "--output",
                        str(self.root / f"project-state-{variant}-output"),
                    ],
                    text=True,
                    capture_output=True,
                    timeout=90,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("project .omx state", result.stdout)

    def test_builder_rejects_symlink_alias_into_project_state(self) -> None:
        state_root = self.root / "alias-case" / ".omx" / "state"
        state_root.mkdir(parents=True)
        hidden_attestation = state_root / "master-lock-attestation.json"
        shutil.copy2(self.attestation_path, hidden_attestation)
        alias = self.root / "innocent-session-evidence"
        alias.symlink_to(state_root, target_is_directory=True)
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(self.config_path),
                "--master-lock-attestation",
                str(alias / hidden_attestation.name),
                "--output",
                str(self.root / "symlink-state-output"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("project .omx state", result.stdout)

    def test_builder_requires_routing_audit_bound_to_final_checkpoint(self) -> None:
        config_path = self.root / "routing-binding-project.json"
        config_path.write_text(
            (FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        attestation_path = prepare_build_inputs(config_path, self.root)
        attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
        routing_path = Path(attestation["routing_audit"]["path"])
        routing = json.loads(routing_path.read_text(encoding="utf-8"))
        routing["checkpoint_sha256"] = "0" * 64
        routing_path.write_text(json.dumps(routing, ensure_ascii=False, indent=2), encoding="utf-8")
        attestation["routing_audit"]["sha256"] = file_sha256(routing_path)
        attestation_path.write_text(json.dumps(attestation, ensure_ascii=False, indent=2), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(config_path),
                "--master-lock-attestation",
                str(attestation_path),
                "--output",
                str(self.root / "routing-binding-output"),
            ],
            text=True,
            capture_output=True,
            timeout=90,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("routing audit is invalid", result.stdout)

    def test_unsafe_svg_is_rejected(self) -> None:
        unsafe = self.root / "unsafe.svg"
        unsafe.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><script>alert(1)</script></svg>',
            encoding="utf-8",
        )
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"]["symbol"] = str(unsafe)
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        config_path = self.root / "unsafe-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        result = subprocess.run(
            build_command(config_path, self.root / "unsafe-output", self.root),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("forbidden SVG element", result.stdout)

    def test_duplicate_svg_ids_are_rejected(self) -> None:
        duplicate = self.root / "duplicate.svg"
        duplicate.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            '<path id="same" d="M0 0h5v5z"/><path id="same" d="M5 5h5v5z"/></svg>',
            encoding="utf-8",
        )
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"]["symbol"] = str(duplicate)
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        config_path = self.root / "duplicate-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        result = subprocess.run(
            build_command(config_path, self.root / "duplicate-output", self.root),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate SVG id", result.stdout)

    def test_remote_svg_reference_is_rejected(self) -> None:
        remote = self.root / "remote.svg"
        remote.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            '<rect width="10" height="10" style="fill:url(https://example.com/a.png)"/></svg>',
            encoding="utf-8",
        )
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"]["symbol"] = str(remote)
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        config_path = self.root / "remote-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        result = subprocess.run(
            build_command(config_path, self.root / "remote-output", self.root),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stdout, "unsafe SVG URL|forbidden SVG style")

    def test_local_and_data_svg_references_are_rejected(self) -> None:
        elements = {
            "local": '<image href="/tmp/local-secret.png"/>',
            "relative": '<image href="../../private.png"/>',
            "data": '<image href="data:image/svg+xml;base64,PHN2Zy8+"/>',
            "xlink": '<image xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="/tmp/local-secret.png"/>',
        }
        for label, element in elements.items():
            with self.subTest(reference=label):
                unsafe = self.root / f"{label}-reference.svg"
                unsafe.write_text(
                    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{element}</svg>',
                    encoding="utf-8",
                )
                config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
                config["masters"]["symbol"] = str(unsafe)
                config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
                config_path = self.root / f"{label}-reference-project.json"
                config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
                result = subprocess.run(
                    build_command(config_path, self.root / f"{label}-reference-output", self.root),
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unsafe external reference", result.stdout)

    def test_dynamic_svg_references_and_xml_base_are_rejected(self) -> None:
        elements = {
            "dynamic-href": '<rect id="target" width="10" height="10"/><set href="#target" attributeName="href" to="https://example.com/asset.svg"/>',
            "xml-base": '<g xml:base="https://example.com/"><use href="#shape"/></g><path id="shape" d="M0 0h10v10z"/>',
        }
        for label, element in elements.items():
            with self.subTest(reference=label):
                unsafe = self.root / f"{label}.svg"
                unsafe.write_text(
                    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{element}</svg>',
                    encoding="utf-8",
                )
                config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
                config["masters"]["symbol"] = str(unsafe)
                config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
                config_path = self.root / f"{label}-project.json"
                config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
                result = subprocess.run(
                    build_command(config_path, self.root / f"{label}-output", self.root),
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertTrue(
                    "forbidden SVG element" in result.stdout or "forbidden xml:base" in result.stdout,
                    result.stdout,
                )

    def test_verifier_rejects_dynamic_svg_references_and_xml_base(self) -> None:
        mutations = {
            "dynamic-href": '<set href="#target" attributeName="href" to="https://example.com/asset.svg"/>',
            "xml-base": '<g xml:base="https://example.com/"/>',
        }
        for label, payload in mutations.items():
            with self.subTest(reference=label):
                tampered = self.root / f"verify-{label}"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                asset = next(item for item in manifest["assets"] if item["role"] == "vector-variant")
                path = tampered / asset["path"]
                svg = path.read_text(encoding="utf-8").replace("</svg>", f"{payload}</svg>")
                path.write_text(svg, encoding="utf-8")
                asset["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                self.rewrite_zip(tampered, manifest_path, manifest)
                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertTrue(
                    "forbidden SVG element" in result.stdout or "forbidden SVG xml:base" in result.stdout,
                    result.stdout,
                )

    def test_svg_processing_instructions_and_doctype_are_rejected(self) -> None:
        documents = {
            "stylesheet": '<?xml version="1.0"?><?xml-stylesheet type="text/css" href="https://evil.example/remote.css"?>'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0h10v10z"/></svg>',
            "stylesheet-no-declaration": '<?xml-stylesheet type="text/css" href="https://evil.example/remote.css"?>'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0h10v10z"/></svg>',
            "doctype": '<!DOCTYPE svg SYSTEM "https://evil.example/remote.dtd">'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0h10v10z"/></svg>',
        }
        for label, document in documents.items():
            with self.subTest(document=label):
                unsafe = self.root / f"{label}-document.svg"
                unsafe.write_text(document, encoding="utf-8")
                config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
                config["masters"]["symbol"] = str(unsafe)
                config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
                config_path = self.root / f"{label}-document-project.json"
                config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
                build = subprocess.run(
                    build_command(config_path, self.root / f"{label}-document-output", self.root),
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertNotEqual(build.returncode, 0, build.stdout)
                self.assertIn("forbidden XML", build.stdout)

                tampered = self.root / f"verify-{label}-document"
                shutil.copytree(self.package, tampered)
                manifest_path = next(tampered.glob("*清单.json"))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                asset = next(item for item in manifest["assets"] if item["role"] == "vector-variant")
                path = tampered / asset["path"]
                original = path.read_text(encoding="utf-8")
                prefix = document[: document.index("<svg")]
                path.write_text(prefix + original, encoding="utf-8")
                asset["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                self.rewrite_zip(tampered, manifest_path, manifest)
                verify = subprocess.run(
                    [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertNotEqual(verify.returncode, 0, verify.stdout)
                self.assertIn("forbidden XML", verify.stdout)

    def test_traversal_brand_name_is_rejected(self) -> None:
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["brand"]["display_name"] = "../escape"
        config_path = self.root / "traversal-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        result = subprocess.run(
            build_command(config_path, self.root / "traversal-output", self.root),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsafe path character", result.stdout)

    def test_malformed_config_and_empty_path_fail_nonzero(self) -> None:
        malformed = self.root / "malformed.json"
        malformed.write_text("{not-json", encoding="utf-8")
        malformed_result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(malformed),
                "--master-lock-attestation",
                str(self.attestation_path),
                "--output",
                str(self.root / "malformed-output"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(malformed_result.returncode, 0)
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"]["symbol"] = str(FIXTURES / "locked-symbol.svg")
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        config_path = self.root / "no-renderer-project.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        environment = os.environ.copy()
        environment["PATH"] = ""
        renderer_result = subprocess.run(
            build_command(config_path, self.root / "no-renderer-output", self.root),
            text=True,
            capture_output=True,
            timeout=90,
            env=environment,
        )
        self.assertNotEqual(renderer_result.returncode, 0)
        self.assertTrue(
            any(
                reason in renderer_result.stdout
                for reason in (
                    "No accepted SVG renderer",
                    "required executable is unavailable: pdftoppm",
                )
            ),
            renderer_result.stdout,
        )

    def test_extra_zip_member_is_rejected(self) -> None:
        tampered = self.root / "extra-zip-member"
        shutil.copytree(self.package, tampered)
        archive_path = next(tampered.glob("*.zip"))
        with zipfile.ZipFile(archive_path, "a") as archive:
            archive.writestr("unexpected.txt", "extra")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ZIP member order or set differs", result.stdout)

    def test_zip_symlink_member_is_rejected(self) -> None:
        tampered = self.root / "zip-symlink-member"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        guide = next(asset for asset in manifest["assets"] if asset["role"] == "integration-guide")
        member = f"{manifest['package_root']}/{guide['path']}"
        self.rewrite_zip(tampered, manifest_path, manifest, member_modes={member: 0o120777})
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("must be a regular file", result.stdout)

    def test_forged_zip_manifest_member_contract_is_rejected(self) -> None:
        tampered = self.root / "forged-zip-manifest-member"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["zip_contract"]["manifest_member"] = "forged-manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.rewrite_zip(tampered, manifest_path, manifest)
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("manifest_member contract does not match", result.stdout)

    def test_backslash_zip_traversal_is_rejected(self) -> None:
        tampered = self.root / "backslash-zip-member"
        shutil.copytree(self.package, tampered)
        archive_path = next(tampered.glob("*.zip"))
        with zipfile.ZipFile(archive_path, "a") as archive:
            archive.writestr("brand\\..\\evil.txt", "extra")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsafe path separator", result.stdout)

    def test_backslash_manifest_path_is_rejected_by_schema(self) -> None:
        tampered = self.root / "backslash-manifest-path"
        shutil.copytree(self.package, tampered)
        manifest_path = next(tampered.glob("*清单.json"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["assets"][0]["path"] = "folder\\..\\evil.svg"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(tampered)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("manifest schema invalid", result.stdout)

    def test_environment_probe_does_not_claim_orchestrator_capabilities(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "inspect_brand_environment.py")],
            text=True,
            capture_output=True,
            timeout=30,
        )
        report = json.loads(result.stdout)
        self.assertEqual(
            report["orchestrator_capabilities_not_inspected"],
            ["image_generation", "web_research", "structured_input", "independent_review"],
        )
        self.assertNotIn("image_generation", report["capabilities"])

    def test_session_checkpoint_and_scope_report_schemas_enforce_isolation(self) -> None:
        assets = SKILL_ROOT / "assets"
        checkpoint_schema = json.loads((assets / "session-checkpoint-schema.json").read_text(encoding="utf-8"))
        scope_schema = json.loads((assets / "execution-scope-report-schema.json").read_text(encoding="utf-8"))
        coverage = {
            key: {"status": "unknown", "value": None, "evidence": None, "evidence_source": None, "confidence": None}
            for key in (
                "business_essence",
                "audience",
                "differentiation",
                "brand_personality",
                "core_promise",
                "naming_and_language",
                "historical_assets",
                "application_contexts",
                "cultural_boundaries",
                "color_and_typography",
                "competitor_similarity_risk",
                "decision_mechanism",
                "delivery_requirements",
                "non_goals",
            )
        }
        checkpoint = {
            "schema_version": 2,
            "session_scope": {"storage": "codex-thread-goal", "shared_project_state_allowed": False, "session_id": "session-a"},
            "brand_id": "same-brand",
            "route": "new-brand",
            "phase": "intake",
            "coverage_ledger": coverage,
            "intake_readiness": {
                "schema_version": 2,
                "ambiguity_formula": "coverage-confidence-v1",
                "assessed_at": "2026-07-13T09:00:00+08:00",
                "ambiguity_score": 1.0,
                "decision_maker_confirmed": False,
                "non_goals_confirmed": False,
                "delivery_contract_confirmed": False,
                "coverage_complete": False,
                "blocking_unknowns": list(coverage),
                "ready": False,
            },
            "capability_report": {"local": {"status": "available", "implementation": "test", "version": None, "reason": "", "source": "local-script"}},
            "external_data": {
                "classification": "local-only",
                "authorization": None,
                "authorization_history": [],
                "sanitization_summary": None,
            },
            "gates": {"pending": None, "confirmations": []},
        }
        Draft202012Validator(checkpoint_schema).validate(checkpoint)
        second_checkpoint = json.loads(json.dumps(checkpoint))
        second_checkpoint["session_scope"]["session_id"] = "session-b"
        Draft202012Validator(checkpoint_schema).validate(second_checkpoint)
        waiting_checkpoint = json.loads(json.dumps(checkpoint))
        waiting_checkpoint["coverage_ledger"] = {
            key: {
                "status": "known",
                "value": f"Confirmed {key}",
                "evidence": "Confirmed fixture intake",
                "evidence_source": "structured-input",
                "confidence": 1.0,
            }
            for key in coverage
        }
        waiting_checkpoint["intake_readiness"] = {
            "schema_version": 2,
            "ambiguity_formula": "coverage-confidence-v1",
            "assessed_at": "2026-07-13T09:30:00+08:00",
            "ambiguity_score": 0.0,
            "decision_maker_confirmed": True,
            "non_goals_confirmed": True,
            "delivery_contract_confirmed": True,
            "coverage_complete": True,
            "blocking_unknowns": [],
            "ready": True,
        }
        waiting_checkpoint["phase"] = "awaiting_direction_selection"
        waiting_checkpoint["directions"] = [
            {
                "id": direction,
                "strategy": f"strategy-{direction}",
                "proposition": f"proposition-{direction}",
                "metaphor": f"metaphor-{direction}",
                "construction_methods": [f"method-{direction}"],
                "tradeoffs": f"tradeoffs-{direction}",
                "similarity_risk": f"risk-{direction}",
                "score": 4,
                "prompt_sha256": direction.lower() * 64,
                "concept_board_sha256": "d" * 64,
            }
            for direction in ("A", "B", "C")
        ]
        waiting_checkpoint["direction_sets"] = [{
            "batch_id": "batch-1",
            "created_at": "2026-07-13T10:00:00+08:00",
            "status": "active",
            "directions": json.loads(json.dumps(waiting_checkpoint["directions"])),
            "strategic_profiles": checkpoint_strategic_profiles(),
            "differentiation_matrix": checkpoint_differentiation_matrix(waiting_checkpoint["directions"]),
            "semantic_review": checkpoint_semantic_review(),
        }]
        waiting_checkpoint["direction_decision"] = None
        waiting_checkpoint["rejection_history"] = []
        waiting_checkpoint["selected_direction_id"] = None
        waiting_checkpoint["gates"]["pending"] = {
            "type": "direction-selection",
            "prompt_sha256": "d" * 64,
            "target_id": "batch-1",
            "displayed_at": "2026-07-13T10:10:00+08:00",
            "displayed_asset_hashes": {"concept_board": "d" * 64},
            "displayed_asset_paths": {"concept_board": "/tmp/concept-board.png"},
        }
        Draft202012Validator(checkpoint_schema).validate(waiting_checkpoint)
        waiting_checkpoint["selected_direction_id"] = "auto-picked"
        with self.assertRaises(ValidationError):
            Draft202012Validator(checkpoint_schema).validate(waiting_checkpoint)
        scope_report = {
            "schema_version": 2,
            "session_scope": "session-a",
            "session_nonce": "session-a-scope-0001",
            "assurance": "baseline",
            "status": "self_report_validated",
            "evidence_method": ["output-root-sandbox"],
            "authorized_write_roots": ["/tmp/brand-output"],
            "protected_roots": ["/tmp/protected-product"],
            "observed_written_paths": ["/tmp/brand-output/asset.svg"],
            "evidence_artifacts": [],
            "project_state_used": False,
            "product_code_modified": False,
            "notes": [],
        }
        Draft202012Validator(scope_schema).validate(scope_report)
        scope_report["project_state_used"] = True
        with self.assertRaises(ValidationError):
            Draft202012Validator(scope_schema).validate(scope_report)

    def test_scope_verifier_rejects_outside_writes_and_project_state_roots(self) -> None:
        allowed = self.root / "allowed"
        allowed.mkdir()
        evidence_path = allowed / "tool-call-transcript.md"
        evidence_path.write_text("Only the isolated output root was written.\n", encoding="utf-8")
        scope_report = {
            "schema_version": 2,
            "session_scope": "scope-test",
            "session_nonce": "scope-test-nonce-0001",
            "assurance": "baseline",
            "status": "self_report_validated",
            "evidence_method": ["output-root-sandbox"],
            "authorized_write_roots": [str(allowed)],
            "protected_roots": [str(self.root / "protected-product")],
            "observed_written_paths": [str(allowed / "asset.svg"), str(evidence_path)],
            "evidence_artifacts": [],
            "project_state_used": False,
            "product_code_modified": False,
            "notes": [],
        }
        report_path = self.root / "scope-report.json"
        report_path.write_text(json.dumps(scope_report), encoding="utf-8")
        valid = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report_path),
                "--protected-root",
                str(self.root / "protected-product"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        scope_report["observed_written_paths"] = [str(self.root / "outside" / "asset.svg")]
        report_path.write_text(json.dumps(scope_report), encoding="utf-8")
        outside = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report_path),
                "--protected-root",
                str(self.root / "protected-product"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(outside.returncode, 0)
        self.assertIn("outside authorized roots", outside.stdout)
        scope_report["authorized_write_roots"] = [str(self.root / ".omx" / "state")]
        scope_report["observed_written_paths"] = []
        report_path.write_text(json.dumps(scope_report), encoding="utf-8")
        project_state = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report_path),
                "--protected-root",
                str(self.root / "protected-product"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(project_state.returncode, 0)
        self.assertIn("must not lexically or physically reference project .omx state", project_state.stdout)
        scope_report["authorized_write_roots"] = ["/"]
        report_path.write_text(json.dumps(scope_report), encoding="utf-8")
        broad = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report_path),
                "--protected-root",
                str(self.root / "protected-product"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(broad.returncode, 0)
        self.assertIn("too broad", broad.stdout)
        scope_report["authorized_write_roots"] = [str(allowed)]
        scope_report["protected_roots"] = [str(self.root / "fake-protected-root")]
        scope_report["observed_written_paths"] = [str(evidence_path)]
        report_path.write_text(json.dumps(scope_report), encoding="utf-8")
        mismatched = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "verify_execution_scope.py"),
                "--scope-report",
                str(report_path),
                "--protected-root",
                str(self.root / "protected-product"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertNotEqual(mismatched.returncode, 0)
        self.assertIn("differ from trusted", mismatched.stdout)


if __name__ == "__main__":
    unittest.main()
