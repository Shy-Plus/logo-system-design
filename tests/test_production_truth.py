from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_factory import create_checkpoint_chain, create_routing_audit


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
FIXTURES = SKILL_ROOT / "tests" / "fixtures"


def bind_semantic_review(batch: dict[str, object], evidence_root: Path) -> None:
    review = batch["semantic_review"]
    review_input = {
        "batch_id": batch["batch_id"],
        "created_at": batch["created_at"],
        "directions": batch["directions"],
        "strategic_profiles": batch["strategic_profiles"],
        "differentiation_matrix": batch["differentiation_matrix"],
    }
    input_hash = hashlib.sha256(
        json.dumps(review_input, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()
    review.update({"schema_version": 1, "batch_id": batch["batch_id"], "review_input_sha256": input_hash})
    artifact_payload = {
        "schema_version": 1,
        "batch_id": batch["batch_id"],
        "review_input_sha256": input_hash,
        "reviewed_at": review["reviewed_at"],
        "reviewer_kind": review["reviewer_kind"],
        "assurance": review["assurance"],
        "identity_assurance": review["identity_assurance"],
        "limitations": review["limitations"],
        "pair_checks": review["pair_checks"],
    }
    artifact = evidence_root / f"{batch['batch_id']}-{input_hash[:16]}-semantic-review.json"
    artifact.write_text(json.dumps(artifact_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    review["artifact_path"] = str(artifact.resolve())
    review["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()


def rewrite_chain_as_cross_batch_merge(
    checkpoint_chain: list[dict[str, str]],
    config_path: Path,
) -> None:
    """Turn the standard direction chain into a same-letter, cross-batch merge chain."""
    config = json.loads(config_path.read_text(encoding="utf-8"))
    final_checkpoint = json.loads(Path(checkpoint_chain[-1]["path"]).read_text(encoding="utf-8"))
    final_directions = copy.deepcopy(final_checkpoint["directions"])
    source_directions = [
        {"batch_id": "batch-1", "direction_id": "A"},
        {"batch_id": "batch-2", "direction_id": "A"},
    ]
    derived_from = "A from two distinct exploration batches"
    final_directions[0]["source_directions"] = copy.deepcopy(source_directions)
    final_directions[0]["derived_from"] = derived_from
    render_time = datetime.fromisoformat(
        json.loads(Path(final_checkpoint["locked_master"]["approval_report_file_path"]).read_text(encoding="utf-8"))["rendered_at"]
    )
    derivation = {
        "source_directions": copy.deepcopy(source_directions),
        "result_direction": {"batch_id": "batch-3", "direction_id": "A"},
        "derived_from": derived_from,
        "source": "structured-input",
        "requested_at": (render_time - timedelta(seconds=17)).isoformat(),
    }
    base_directions = copy.deepcopy(final_directions)
    base_directions[0].pop("source_directions")
    base_directions[0].pop("derived_from")

    for record in checkpoint_chain:
        path = Path(record["path"])
        checkpoint = json.loads(path.read_text(encoding="utf-8"))
        if "directions" not in checkpoint:
            continue
        selected = checkpoint["phase"] not in {"directions", "awaiting_direction_selection"}
        differentiation_matrix = copy.deepcopy(checkpoint["direction_sets"][0]["differentiation_matrix"])
        strategic_profiles = copy.deepcopy(checkpoint["direction_sets"][0]["strategic_profiles"])
        semantic_review = copy.deepcopy(checkpoint["direction_sets"][0]["semantic_review"])
        checkpoint["directions"] = copy.deepcopy(final_directions)
        checkpoint["direction_sets"] = [
            {
                "batch_id": "batch-1",
                "created_at": (render_time - timedelta(seconds=20)).isoformat(),
                "status": "superseded",
                "directions": copy.deepcopy(base_directions),
                "strategic_profiles": copy.deepcopy(strategic_profiles),
                "differentiation_matrix": copy.deepcopy(differentiation_matrix),
                "semantic_review": copy.deepcopy(semantic_review),
            },
            {
                "batch_id": "batch-2",
                "created_at": (render_time - timedelta(seconds=18)).isoformat(),
                "status": "superseded",
                "directions": copy.deepcopy(base_directions),
                "strategic_profiles": copy.deepcopy(strategic_profiles),
                "differentiation_matrix": copy.deepcopy(differentiation_matrix),
                "semantic_review": copy.deepcopy(semantic_review),
            },
            {
                "batch_id": "batch-3",
                "created_at": (render_time - timedelta(seconds=16)).isoformat(),
                "status": "selected" if selected else "active",
                "directions": copy.deepcopy(final_directions),
                "strategic_profiles": copy.deepcopy(strategic_profiles),
                "differentiation_matrix": copy.deepcopy(differentiation_matrix),
                "semantic_review": copy.deepcopy(semantic_review),
            },
        ]
        evidence_root = Path(checkpoint["direction_sets"][0]["semantic_review"]["artifact_path"]).expanduser().resolve().parent
        for batch in checkpoint["direction_sets"]:
            bind_semantic_review(batch, evidence_root)
        checkpoint["derivation_history"] = [copy.deepcopy(derivation)]
        if checkpoint["phase"] == "awaiting_direction_selection":
            checkpoint["gates"]["pending"]["target_id"] = "batch-3"
        if selected:
            confirmation = next(
                item for item in checkpoint["gates"]["confirmations"] if item["type"] == "direction-selection"
            )
            checkpoint["selected_direction_id"] = "A"
            checkpoint["direction_decision"] = {
                "action": "merge",
                "batch_id": "batch-3",
                "source_directions": copy.deepcopy(source_directions),
                "result_direction_id": "A",
                "derived_from": derived_from,
                "evidence": {
                    "source": confirmation["source"],
                    "confirmed_at": confirmation["confirmed_at"],
                    "displayed_asset_hashes": copy.deepcopy(confirmation["displayed_asset_hashes"]),
                },
            }
        else:
            checkpoint["selected_direction_id"] = None
            checkpoint["direction_decision"] = None
        path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
        record["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()

    config["design_record"]["directions"] = copy.deepcopy(final_directions)
    config["design_record"]["selected_direction_id"] = "A"
    config["design_record"]["direction_decision"] = copy.deepcopy(
        json.loads(Path(checkpoint_chain[-1]["path"]).read_text(encoding="utf-8"))["direction_decision"]
    )
    config["design_record"]["derivation_history"] = [copy.deepcopy(derivation)]
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")


class ProductionTruthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="logo-production-truth-")
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def config(self) -> dict[str, object]:
        value = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        value["masters"]["symbol"] = str(FIXTURES / "locked-symbol.svg")
        value["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        return value

    def run_build(
        self,
        config: dict[str, object],
        name: str = "package",
        approval_offset_seconds: int = 2,
        cross_batch_merge: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        config_path = self.root / f"{name}.json"
        board = self.root / f"{name}-approval.png"
        approval_report = self.root / f"{name}-approval.json"
        route = config.get("design_record", {}).get("route", "existing-approved-master")
        if route in {"new-brand", "rebrand"}:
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
            "route": route,
            "strategy_summary": "Explicit test strategy and approval chain.",
            "directions": directions,
            "selected_direction_id": selected,
            "approval": {
                "status": status,
                "source": "structured-input",
                "approved_at": "1970-01-01T00:00:00+00:00",
                "approval_board_sha256": "0" * 64,
            },
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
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
            return render
        rendered_at = datetime.fromisoformat(json.loads(approval_report.read_text(encoding="utf-8"))["rendered_at"])
        displayed_at = (rendered_at + timedelta(seconds=1)).isoformat()
        approved_at = (rendered_at + timedelta(seconds=approval_offset_seconds)).isoformat()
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
            return marked
        board_hash = hashlib.sha256(board.read_bytes()).hexdigest()
        config["design_record"]["approval"]["approval_board_sha256"] = board_hash
        config["design_record"]["approval"]["approved_at"] = approved_at
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        symbol = Path(config["masters"]["symbol"])
        wordmark = Path(config["masters"]["wordmark"])
        checkpoint_chain = create_checkpoint_chain(
            config_path=config_path,
            evidence_root=self.root,
            approval_board=board,
            approval_report=approval_report,
            confirmed_at=approved_at,
            session_id=name,
        )
        if cross_batch_merge:
            rewrite_chain_as_cross_batch_merge(checkpoint_chain, config_path)
        else:
            project = json.loads(config_path.read_text(encoding="utf-8"))
            final_checkpoint = json.loads(Path(checkpoint_chain[-1]["path"]).read_text(encoding="utf-8"))
            project["design_record"]["direction_decision"] = copy.deepcopy(final_checkpoint.get("direction_decision"))
            project["design_record"]["derivation_history"] = copy.deepcopy(final_checkpoint.get("derivation_history", []))
            config_path.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
        attestation = {
            "schema_version": 1,
            "session_scope": {"storage": "codex-task", "shared_project_state_allowed": False, "session_id": name},
            "brand_id": config["brand"]["id"],
            "route": route,
            "symbol": {"path": str(symbol), "sha256": hashlib.sha256(symbol.read_bytes()).hexdigest()},
            "wordmark": {"path": str(wordmark), "sha256": hashlib.sha256(wordmark.read_bytes()).hexdigest()},
            "approval_board": {"path": str(board), "sha256": board_hash},
            "approval_report": {"path": str(approval_report), "sha256": hashlib.sha256(approval_report.read_bytes()).hexdigest()},
            "checkpoint_chain": checkpoint_chain,
            "routing_audit": create_routing_audit(
                evidence_root=self.root,
                checkpoint_chain=checkpoint_chain,
                session_id=name,
            ),
            "primary_colors": [color.upper() for color in config["palette"]["primary"]],
            "confirmation": {"source": "structured-input", "confirmed_at": approved_at},
            "confirmed_by_user": True,
        }
        attestation_path = self.root / f"{name}-master-lock-attestation.json"
        attestation_path.write_text(json.dumps(attestation, ensure_ascii=False), encoding="utf-8")
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "build_brand_package.py"),
                "--config",
                str(config_path),
                "--master-lock-attestation",
                str(attestation_path),
                "--output",
                str(self.root / name),
            ],
            text=True,
            capture_output=True,
            timeout=240,
        )

    def test_environment_probe_never_creates_final_output(self) -> None:
        output = self.root / "planned-final-output"
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "inspect_brand_environment.py"), "--output", str(output)],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(output.exists())

    def test_live_text_master_is_rejected_and_staging_is_cleaned(self) -> None:
        live_text = self.root / "live-text.svg"
        live_text.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 30"><text x="0" y="20">LOGO</text></svg>',
            encoding="utf-8",
        )
        config = self.config()
        config["masters"]["wordmark"] = str(live_text)
        result = self.run_build(config, "live-text-package")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("convert the production wordmark to outlines", result.stdout)
        self.assertFalse((self.root / "live-text-package").exists())
        self.assertFalse(list(self.root.glob(".live-text-package.staging-*")))

    def test_declared_primary_must_exist_in_locked_svg(self) -> None:
        config = self.config()
        config["palette"]["primary"] = ["#FF0000"]
        result = self.run_build(config, "color-drift-package")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not grounded in the locked SVG masters", result.stdout)

    def test_master_confirmation_must_follow_real_approval_board_display(self) -> None:
        result = self.run_build(
            self.config(),
            "predated-confirmation-package",
            approval_offset_seconds=0,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confirmation predates approval-board display", result.stdout)
        self.assertFalse((self.root / "predated-confirmation-package").exists())

    def test_exact_svg_approval_board_records_all_lock_hashes(self) -> None:
        config_path = self.root / "approval.json"
        config_path.write_text(json.dumps(self.config(), ensure_ascii=False), encoding="utf-8")
        board = self.root / "master-approval.png"
        report = self.root / "master-approval.json"
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "render_master_approval_board.py"), "--config", str(config_path), "--output", str(board), "--report", str(report)],
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["source"], "exact-local-svg-render")
        self.assertEqual(data["display_path"], str(board.resolve()))
        self.assertIsNone(data["displayed_at"])
        for field in ("symbol_sha256", "wordmark_sha256", "palette_sha256", "approval_board_sha256"):
            self.assertRegex(data[field], r"^[a-f0-9]{64}$")
        rendered_at = datetime.fromisoformat(data["rendered_at"])
        displayed_at = (rendered_at + timedelta(seconds=1)).isoformat()
        marked = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "render_master_approval_board.py"),
                "--mark-displayed-report",
                str(report),
                "--displayed-at",
                displayed_at,
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(marked.returncode, 0, marked.stdout + marked.stderr)
        marked_data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(marked_data["displayed_at"], displayed_at)
        self.assertRegex(json.loads(marked.stdout)["approval_report_sha256"], r"^[a-f0-9]{64}$")

    def test_hidden_file_is_rejected_by_verifier(self) -> None:
        config = self.config()
        config["profile"] = "compact"
        build = self.run_build(config, "hidden-package")
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        self.assertEqual(json.loads(build.stdout)["atlas_pages"], 5)
        package = self.root / "hidden-package"
        manifest = json.loads((package / "资产清单.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["profile"]["resolved"]["atlas_sections"], ["cover", "logo-family", "color", "layout", "usage"])
        (package / ".undeclared").write_text("hidden drift", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(package)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("package file set differs", result.stdout)

    def test_rebrand_route_builds_and_verifies_with_three_directions(self) -> None:
        config = self.config()
        config["profile"] = "compact"
        config["design_record"] = {"route": "rebrand"}
        build = self.run_build(config, "rebrand-package")
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        package = self.root / "rebrand-package"
        manifest = json.loads((package / "资产清单.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["design_record"]["route"], "rebrand")
        self.assertEqual([item["id"] for item in manifest["design_record"]["directions"]], ["A", "B", "C"])
        self.assertEqual(manifest["master_lock_attestation"]["route"], "rebrand")
        self.assertEqual(manifest["master_lock_attestation"]["approval_report"]["source"], "exact-local-svg-render")
        self.assertEqual(
            manifest["master_lock_attestation"]["displayed_at"],
            manifest["master_lock_attestation"]["approval_report"]["displayed_at"],
        )
        verify = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(package)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_cross_batch_same_letter_merge_survives_build_and_independent_verification(self) -> None:
        config = self.config()
        config["profile"] = "compact"
        config["design_record"] = {"route": "rebrand"}
        build = self.run_build(config, "cross-batch-merge-package", cross_batch_merge=True)
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        package = self.root / "cross-batch-merge-package"
        manifest = json.loads((package / "资产清单.json").read_text(encoding="utf-8"))
        design = manifest["design_record"]
        expected_sources = [
            {"batch_id": "batch-1", "direction_id": "A"},
            {"batch_id": "batch-2", "direction_id": "A"},
        ]
        self.assertEqual(design["direction_decision"]["action"], "merge")
        self.assertEqual(design["direction_decision"]["source_directions"], expected_sources)
        self.assertEqual(design["directions"][0]["source_directions"], expected_sources)
        self.assertEqual(design["derivation_history"][0]["result_direction"], {"batch_id": "batch-3", "direction_id": "A"})
        verify = subprocess.run(
            [sys.executable, str(SCRIPTS / "verify_brand_package.py"), "--package", str(package)],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_english_compact_alias_uses_immutable_localized_contracts(self) -> None:
        config = self.config()
        config["profile"] = "compact"
        config["brand"]["language"] = "en-US"
        build = self.run_build(config, "english-compact-package")
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        package = self.root / "english-compact-package"
        manifest = json.loads((package / "brand-asset-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["profile"]["requested"], "compact")
        self.assertEqual(manifest["profile"]["id"], "compact-v1")
        self.assertEqual(manifest["locale"]["contract_id"], "en-US-v1")
        self.assertEqual(manifest["provenance"], {"skill": "logo-system-design", "version": "1.1.0", "author": "Shy"})
        self.assertEqual(manifest["credits"], {"visible": False})
        guide = next(package.glob("*-brand-integration-guide.md")).read_text(encoding="utf-8")
        self.assertFalse(re.search(r"[\u4e00-\u9fff]", guide), guide)
        self.assertIn("Available sizes: 16/32/48 px", guide)
        self.assertNotIn("Logo System Design by Shy", guide)
        pdf = next(package.glob("*-brand-guidelines.pdf"))
        self.assertEqual(PdfReader(str(pdf)).metadata.title, "LUMA Brand Identity System")

    def test_zh_cn_customer_asset_filenames_do_not_leak_english_role_tokens(self) -> None:
        config = self.config()
        config["profile"] = "compact"
        build = self.run_build(config, "zh-localized-package")
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        customer_paths = [
            path.relative_to(self.root / "zh-localized-package").as_posix().lower()
            for path in (self.root / "zh-localized-package").rglob("*")
            if path.is_file()
        ]
        forbidden = ("-master.", "tray-template", "social-avatar", "horizontal-lockup", "vertical-lockup")
        self.assertFalse(
            [path for path in customer_paths if any(token in path for token in forbidden)],
            customer_paths,
        )


if __name__ == "__main__":
    unittest.main()
