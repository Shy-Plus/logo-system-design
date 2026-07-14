from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "verify_session_checkpoint.py"
SCHEMA_PATH = SKILL_ROOT / "assets" / "session-checkpoint-schema.json"
FIXTURES = SKILL_ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import verify_session_checkpoint as checkpoint_verifier  # noqa: E402
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
HASHES = {name: character * 64 for name, character in {
    "prompt": "1",
    "board": "2",
    "symbol": "3",
    "wordmark": "4",
    "approval": "5",
}.items()}
COVERAGE_KEYS = (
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


def coverage() -> dict[str, object]:
    return {
        key: {
            "status": "unknown",
            "value": None,
            "evidence": None,
            "evidence_source": None,
            "confidence": None,
        }
        for key in COVERAGE_KEYS
    }


def computed_ambiguity(checkpoint: dict[str, object]) -> float:
    uncertainty = Decimal("0")
    for record in checkpoint["coverage_ledger"].values():
        status = record["status"]
        if status == "unknown":
            component = Decimal("1")
        elif status == "not_applicable":
            component = Decimal("0")
        else:
            confidence = Decimal(str(record["confidence"]))
            component = Decimal("1") - confidence
            if status == "inferred":
                component = Decimal("1") - confidence * Decimal("0.5")
        uncertainty += component
    return float((uncertainty / Decimal(14)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def mark_intake_ready(checkpoint: dict[str, object]) -> None:
    checkpoint["coverage_ledger"] = {
        key: {
            "status": "known",
            "value": f"Confirmed {key}",
            "evidence": "Confirmed during the test intake",
            "evidence_source": "user-message",
            "confidence": 1.0,
        }
        for key in COVERAGE_KEYS
    }
    checkpoint["intake_readiness"] = {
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


def sync_incomplete_intake_readiness(checkpoint: dict[str, object]) -> None:
    unresolved = [
        key for key in COVERAGE_KEYS if checkpoint["coverage_ledger"][key]["status"] == "unknown"
    ]
    checkpoint["intake_readiness"].update({
        "ambiguity_score": computed_ambiguity(checkpoint),
        "decision_maker_confirmed": checkpoint["coverage_ledger"]["decision_mechanism"]["status"] == "known",
        "non_goals_confirmed": checkpoint["coverage_ledger"]["non_goals"]["status"] == "known",
        "delivery_contract_confirmed": checkpoint["coverage_ledger"]["delivery_requirements"]["status"] == "known",
        "coverage_complete": not unresolved,
        "blocking_unknowns": unresolved,
        "ready": False,
})


def strategic_profiles() -> list[dict[str, str]]:
    return [
        {
            "direction_id": "A",
            "brand_role": "guide",
            "value_emphasis": "clarity",
            "emotional_tone": "calm",
            "construction_family": "negative-space",
        },
        {
            "direction_id": "B",
            "brand_role": "challenger",
            "value_emphasis": "transformation",
            "emotional_tone": "bold",
            "construction_family": "modular-system",
        },
        {
            "direction_id": "C",
            "brand_role": "operator",
            "value_emphasis": "control",
            "emotional_tone": "precise",
            "construction_family": "geometric-letterform",
        },
    ]


def differentiation_matrix(items: list[dict[str, object]]) -> list[dict[str, object]]:
    by_id = {item["id"]: item for item in items}
    profiles = {item["direction_id"]: item for item in strategic_profiles()}
    fields = ("strategy", "proposition", "metaphor", "construction_methods")
    structured_fields = ("brand_role", "value_emphasis", "emotional_tone", "construction_family")
    return [
        {
            "pair": f"{left}-{right}",
            "structured_distinct_dimensions": [
                field for field in structured_fields if profiles[left][field] != profiles[right][field]
            ],
            "distinct_dimensions": [field for field in fields if by_id[left][field] != by_id[right][field]],
            "rationale": f"{left} and {right} use distinct strategy and construction evidence.",
        }
        for left, right in (("A", "B"), ("A", "C"), ("B", "C"))
    ]


def semantic_review() -> dict[str, object]:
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
            {
                "pair": pair,
                "overlap": "low",
                "verdict": "pass",
                "rationale": f"{pair} differs in controlled strategy axes and semantic intent.",
            }
            for pair in ("A-B", "A-C", "B-C")
        ],
    }


def semantic_input_sha256(batch: dict[str, object]) -> str:
    payload = {
        "batch_id": batch["batch_id"],
        "created_at": batch["created_at"],
        "directions": batch["directions"],
        "strategic_profiles": batch["strategic_profiles"],
        "differentiation_matrix": batch["differentiation_matrix"],
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def semantic_artifact_payload(batch: dict[str, object]) -> dict[str, object]:
    review = batch["semantic_review"]
    return {
        "schema_version": 1,
        "batch_id": batch["batch_id"],
        "review_input_sha256": review["review_input_sha256"],
        "reviewed_at": review["reviewed_at"],
        "reviewer_kind": review["reviewer_kind"],
        "assurance": review["assurance"],
        "identity_assurance": review["identity_assurance"],
        "limitations": review["limitations"],
        "pair_checks": review["pair_checks"],
    }


def base_checkpoint(route: str = "new-brand", phase: str = "intake") -> dict[str, object]:
    checkpoint = {
        "schema_version": 2,
        "session_scope": {
            "storage": "codex-thread-goal",
            "shared_project_state_allowed": False,
            "session_id": "session-a",
        },
        "brand_id": "brand-a",
        "route": route,
        "phase": phase,
        "coverage_ledger": coverage(),
        "coverage_revisions": [],
        "intake_readiness": {
            "schema_version": 2,
            "ambiguity_formula": "coverage-confidence-v1",
            "assessed_at": "2026-07-13T09:00:00+08:00",
            "ambiguity_score": 1.0,
            "decision_maker_confirmed": False,
            "non_goals_confirmed": False,
            "delivery_contract_confirmed": False,
            "coverage_complete": False,
            "blocking_unknowns": list(COVERAGE_KEYS),
            "ready": False,
        },
        "capability_report": {
            "local": {
                "status": "available",
                "implementation": "test",
                "version": None,
                "reason": "",
                "source": "local-script",
            }
        },
        "external_data": {
            "classification": "local-only",
            "authorization": None,
            "authorization_history": [],
            "sanitization_summary": None,
        },
        "gates": {"pending": None, "confirmations": []},
    }
    if phase != "intake":
        mark_intake_ready(checkpoint)
    return checkpoint


def directions() -> list[dict[str, object]]:
    return [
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
            "concept_board_sha256": HASHES["board"],
        }
        for direction_id in ("A", "B", "C")
    ]


def awaiting_direction_checkpoint() -> dict[str, object]:
    checkpoint = base_checkpoint(phase="awaiting_direction_selection")
    checkpoint["directions"] = directions()
    checkpoint["selected_direction_id"] = None
    checkpoint["direction_sets"] = [{
        "batch_id": "batch-1",
        "created_at": "2026-07-13T10:00:00+08:00",
        "status": "active",
        "directions": copy.deepcopy(checkpoint["directions"]),
        "strategic_profiles": strategic_profiles(),
        "differentiation_matrix": differentiation_matrix(checkpoint["directions"]),
        "semantic_review": semantic_review(),
    }]
    checkpoint["direction_decision"] = None
    checkpoint["rejection_history"] = []
    checkpoint["derivation_history"] = []
    checkpoint["gates"]["pending"] = {
        "type": "direction-selection",
        "prompt_sha256": HASHES["prompt"],
        "target_id": "batch-1",
        "displayed_at": "2026-07-13T10:20:00+08:00",
        "displayed_asset_hashes": {"concept_board": HASHES["board"]},
        "displayed_asset_paths": {"concept_board": "/tmp/concept-board.png"},
    }
    return checkpoint


def pending_master() -> dict[str, object]:
    return {
        "symbol_sha256": HASHES["symbol"],
        "wordmark_sha256": HASHES["wordmark"],
        "approval_board_sha256": HASHES["approval"],
        "approval_report_sha256": "6" * 64,
        "symbol_file_path": "/tmp/symbol.svg",
        "wordmark_file_path": "/tmp/wordmark.svg",
        "approval_report_file_path": "/tmp/approval-board.json",
        "displayed_file_path": "/tmp/approval-board.png",
        "displayed_at": "2026-07-13T11:20:00+08:00",
        "primary_colors": ["#123456", "#ABCDEF"],
    }


def direction_confirmation() -> dict[str, object]:
    return {
        "type": "direction-selection",
        "target_id": "A",
        "source": "user-message",
        "confirmed_at": "2026-07-13T10:30:00+08:00",
        "displayed_asset_hashes": {"concept_board": HASHES["board"]},
    }


def master_confirmation(gate_type: str = "master-lock") -> dict[str, object]:
    return {
        "type": gate_type,
        "target_id": "master-v1",
        "source": "structured-input",
        "confirmed_at": "2026-07-13T11:30:00+08:00",
        "displayed_asset_hashes": {
            "symbol": HASHES["symbol"],
            "wordmark": HASHES["wordmark"],
            "approval_board": HASHES["approval"],
        },
    }


def selected_checkpoint(phase: str = "direction_selected") -> dict[str, object]:
    checkpoint = base_checkpoint(phase=phase)
    checkpoint["directions"] = directions()
    checkpoint["selected_direction_id"] = "A"
    checkpoint["direction_sets"] = [{
        "batch_id": "batch-1",
        "created_at": "2026-07-13T10:00:00+08:00",
        "status": "selected",
        "directions": copy.deepcopy(checkpoint["directions"]),
        "strategic_profiles": strategic_profiles(),
        "differentiation_matrix": differentiation_matrix(checkpoint["directions"]),
        "semantic_review": semantic_review(),
    }]
    checkpoint["direction_decision"] = {
        "action": "select",
        "batch_id": "batch-1",
        "source_directions": [{"batch_id": "batch-1", "direction_id": "A"}],
        "result_direction_id": "A",
        "evidence": {
            "source": "user-message",
            "confirmed_at": "2026-07-13T10:30:00+08:00",
            "displayed_asset_hashes": {"concept_board": HASHES["board"]},
        },
    }
    checkpoint["rejection_history"] = []
    checkpoint["derivation_history"] = []
    checkpoint["gates"]["confirmations"] = [direction_confirmation()]
    return checkpoint


def awaiting_master_checkpoint() -> dict[str, object]:
    checkpoint = selected_checkpoint("awaiting_master_lock")
    checkpoint["pending_master"] = pending_master()
    checkpoint["locked_master"] = None
    checkpoint["gates"]["pending"] = {
        "type": "master-lock",
        "prompt_sha256": HASHES["prompt"],
        "target_id": "master-v1",
        "displayed_at": checkpoint["pending_master"]["displayed_at"],
        "displayed_asset_hashes": master_confirmation()["displayed_asset_hashes"],
        "displayed_asset_paths": {"approval_board": "/tmp/approval-board.png"},
    }
    return checkpoint


def locked_checkpoint(route: str = "new-brand") -> dict[str, object]:
    if route == "existing-approved-master":
        checkpoint = base_checkpoint(route=route, phase="master_locked")
        confirmations = [master_confirmation("existing-master-confirmation")]
    else:
        checkpoint = selected_checkpoint("master_locked")
        confirmations = [direction_confirmation(), master_confirmation()]
    checkpoint["pending_master"] = pending_master()
    checkpoint["locked_master"] = {**pending_master(), "confirmed_by_user": True}
    checkpoint["gates"] = {"pending": None, "confirmations": confirmations}
    return checkpoint


class CheckpointStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="checkpoint-state-tests-")
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_cli(
        self,
        checkpoint: dict[str, object],
        previous: dict[str, object] | None = None,
        *,
        snapshot_only: bool = False,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        self.materialize_semantic_reviews(checkpoint)
        if previous is not None:
            self.materialize_semantic_reviews(previous)
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint_path.write_text(json.dumps(checkpoint), encoding="utf-8")
        command = [sys.executable, str(SCRIPT), "--checkpoint", str(checkpoint_path)]
        if previous is not None:
            previous_path = self.root / "previous.json"
            previous_path.write_text(json.dumps(previous), encoding="utf-8")
            command.extend(["--previous", str(previous_path)])
        if snapshot_only:
            command.append("--snapshot-only")
        result = subprocess.run(command, text=True, capture_output=True, timeout=30)
        return result, json.loads(result.stdout)

    def materialize_semantic_reviews(self, checkpoint: dict[str, object], *, force: bool = False) -> None:
        for batch in checkpoint.get("direction_sets", []):
            review = batch.get("semantic_review")
            if not isinstance(review, dict):
                continue
            raw_path = Path(str(review.get("artifact_path", ""))).expanduser()
            if not force and raw_path.is_file() and review.get("review_input_sha256") != "f" * 64:
                continue
            if datetime.fromisoformat(str(review["reviewed_at"])) < datetime.fromisoformat(str(batch["created_at"])):
                review["reviewed_at"] = batch["created_at"]
            input_hash = semantic_input_sha256(batch)
            review.update({"schema_version": 1, "batch_id": batch["batch_id"], "review_input_sha256": input_hash})
            artifact = self.root / f"{batch['batch_id']}-{input_hash[:16]}-semantic-review.json"
            artifact.write_text(
                json.dumps(semantic_artifact_payload(batch), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            review["artifact_path"] = str(artifact.resolve())
            review["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()

    def materialize_master_evidence(self, previous: dict[str, object], current: dict[str, object]) -> None:
        symbol = self.root / "symbol.svg"
        wordmark = self.root / "wordmark.svg"
        symbol.write_bytes((FIXTURES / "locked-symbol.svg").read_bytes())
        wordmark.write_bytes((FIXTURES / "locked-wordmark.svg").read_bytes())
        board = self.root / "approval-board.png"
        report_path = self.root / "approval-board.json"
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"] = {"symbol": str(symbol), "wordmark": str(wordmark)}
        config_path = self.root / "approval-config.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        render = subprocess.run(
            [
                sys.executable,
                str(SKILL_ROOT / "scripts" / "render_master_approval_board.py"),
                "--config",
                str(config_path),
                "--output",
                str(board),
                "--report",
                str(report_path),
            ],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(render.returncode, 0, render.stdout + render.stderr)
        rendered_report = json.loads(report_path.read_text(encoding="utf-8"))
        mark_displayed = subprocess.run(
            [
                sys.executable,
                str(SKILL_ROOT / "scripts" / "render_master_approval_board.py"),
                "--mark-displayed-report",
                str(report_path),
                "--displayed-at",
                rendered_report["rendered_at"],
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(mark_displayed.returncode, 0, mark_displayed.stdout + mark_displayed.stderr)
        approval_report = json.loads(report_path.read_text(encoding="utf-8"))
        master = previous["pending_master"]
        master.update({
            "symbol_sha256": hashlib.sha256(symbol.read_bytes()).hexdigest(),
            "wordmark_sha256": hashlib.sha256(wordmark.read_bytes()).hexdigest(),
            "approval_board_sha256": hashlib.sha256(board.read_bytes()).hexdigest(),
            "symbol_file_path": str(symbol.resolve()),
            "wordmark_file_path": str(wordmark.resolve()),
            "approval_report_file_path": str(report_path.resolve()),
            "displayed_file_path": str(board.resolve()),
            "displayed_at": approval_report["displayed_at"],
            "primary_colors": [color.upper() for color in config["palette"]["primary"]],
        })
        master["approval_report_sha256"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
        current["pending_master"] = copy.deepcopy(master)
        current["locked_master"] = {**copy.deepcopy(master), "confirmed_by_user": True}
        hashes = {
            "symbol": master["symbol_sha256"],
            "wordmark": master["wordmark_sha256"],
            "approval_board": master["approval_board_sha256"],
        }
        previous["gates"]["pending"]["displayed_asset_hashes"] = hashes
        previous["gates"]["pending"]["displayed_asset_paths"] = {"approval_board": str(board.resolve())}
        previous["gates"]["pending"]["displayed_at"] = master["displayed_at"]
        current["gates"]["confirmations"][-1]["displayed_asset_hashes"] = hashes
        current["gates"]["confirmations"][-1]["confirmed_at"] = master["displayed_at"]

    def materialize_direction_evidence(
        self,
        pending: dict[str, object],
        *bound_checkpoints: dict[str, object],
    ) -> Path:
        target_id = pending["gates"]["pending"]["target_id"]
        board = self.root / f"{target_id}-concept-board.png"
        board.write_bytes(f"concept-board:{target_id}".encode("utf-8"))
        board_hash = hashlib.sha256(board.read_bytes()).hexdigest()

        for checkpoint in (pending, *bound_checkpoints):
            for direction in checkpoint.get("directions", []):
                direction["concept_board_sha256"] = board_hash
            if checkpoint.get("direction_sets"):
                for batch in checkpoint["direction_sets"]:
                    for direction in batch["directions"]:
                        direction["concept_board_sha256"] = board_hash
                self.materialize_semantic_reviews(checkpoint, force=True)
            decision = checkpoint.get("direction_decision")
            if decision is not None and decision.get("batch_id") == target_id:
                decision["evidence"]["displayed_asset_hashes"] = {"concept_board": board_hash}
            for rejection in checkpoint.get("rejection_history", []):
                if rejection.get("batch_id") == target_id:
                    rejection["concept_board_sha256"] = board_hash
            for confirmation in checkpoint["gates"]["confirmations"]:
                if confirmation["type"] == "direction-selection":
                    confirmation["displayed_asset_hashes"] = {"concept_board": board_hash}

        pending_gate = pending["gates"]["pending"]
        pending_gate["displayed_asset_hashes"] = {"concept_board": board_hash}
        pending_gate["displayed_asset_paths"] = {"concept_board": str(board.resolve())}
        return board

    def test_schema_requires_exact_coverage_dimensions_and_full_directions(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        Draft202012Validator(SCHEMA, format_checker=FormatChecker()).validate(checkpoint)

        missing_direction_field = copy.deepcopy(checkpoint)
        del missing_direction_field["directions"][0]["proposition"]
        self.assertTrue(list(Draft202012Validator(SCHEMA).iter_errors(missing_direction_field)))

        wrong_coverage = copy.deepcopy(checkpoint)
        wrong_coverage["coverage_ledger"]["dimension_15"] = wrong_coverage["coverage_ledger"].pop("non_goals")
        self.assertTrue(list(Draft202012Validator(SCHEMA).iter_errors(wrong_coverage)))

    def test_schema_rejects_reordered_or_non_abc_directions(self) -> None:
        checkpoint = selected_checkpoint()
        checkpoint["directions"][0]["id"] = "B"
        errors = list(Draft202012Validator(SCHEMA).iter_errors(checkpoint))
        self.assertTrue(errors)

    def test_intake_readiness_blocks_all_unknown_or_ambiguous_exit(self) -> None:
        intake = base_checkpoint()
        result, report = self.run_cli(intake)
        self.assertEqual(result.returncode, 0, report)

        all_unknown_exit = copy.deepcopy(intake)
        all_unknown_exit["phase"] = "research"
        result, report = self.run_cli(all_unknown_exit, intake)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("intake readiness" in error or "cannot leave intake" in error for error in report["errors"]))

        ambiguous_exit = copy.deepcopy(intake)
        mark_intake_ready(ambiguous_exit)
        ambiguous_exit["phase"] = "research"
        ambiguous_exit["intake_readiness"]["ambiguity_score"] = 0.20
        result, report = self.run_cli(ambiguous_exit, intake)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("readiness" in error or "ambiguity_score" in error for error in report["errors"]))

        ready_exit = copy.deepcopy(intake)
        mark_intake_ready(ready_exit)
        ready_exit["phase"] = "research"
        result, report = self.run_cli(ready_exit, intake)
        self.assertEqual(result.returncode, 0, report)

    def test_intake_readiness_cannot_hide_unknown_dimensions(self) -> None:
        checkpoint = base_checkpoint()
        checkpoint["intake_readiness"]["blocking_unknowns"] = []
        result, report = self.run_cli(checkpoint)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("blocking_unknowns" in error for error in report["errors"]))

    def test_intake_readiness_uses_exact_versioned_formula(self) -> None:
        checkpoint = base_checkpoint()
        mark_intake_ready(checkpoint)
        checkpoint["intake_readiness"]["ambiguity_score"] = 0.000001
        result, report = self.run_cli(checkpoint)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("must exactly equal 0.000000" in error for error in report["errors"]))

    def test_inferred_critical_fact_cannot_masquerade_as_user_confirmation(self) -> None:
        checkpoint = base_checkpoint()
        mark_intake_ready(checkpoint)
        checkpoint["coverage_ledger"]["decision_mechanism"] = {
            "status": "inferred",
            "value": "Founder probably decides",
            "evidence": "Agent inference from company size",
            "evidence_source": "system-inference",
            "confidence": 1.0,
        }
        sync_incomplete_intake_readiness(checkpoint)
        checkpoint["intake_readiness"]["decision_maker_confirmed"] = True
        checkpoint["intake_readiness"]["ready"] = True
        result, report = self.run_cli(checkpoint)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("requires known decision_mechanism evidence" in error for error in report["errors"]))

    def test_cli_rejects_project_state_checkpoint_and_nested_absolute_reference(self) -> None:
        project_state = self.root / ".omx" / "state"
        project_state.mkdir(parents=True)
        forbidden_checkpoint = project_state / "checkpoint.json"
        forbidden_checkpoint.write_text(json.dumps(base_checkpoint()), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--checkpoint", str(forbidden_checkpoint)],
            text=True,
            capture_output=True,
            timeout=30,
        )
        report = json.loads(result.stdout)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("checkpoint path must not be stored" in error for error in report["errors"]))

        nested = base_checkpoint()
        nested["coverage_ledger"]["audience"] = {
            "status": "inferred",
            "value": "Teams",
            "evidence": str((self.root / ".omx" / "ultragoal" / "evidence.txt").resolve()),
            "evidence_source": "system-inference",
            "confidence": 0.5,
        }
        sync_incomplete_intake_readiness(nested)
        result, report = self.run_cli(nested)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any(".omx/state or .omx/ultragoal" in error for error in report["errors"]))

        nested["coverage_ledger"]["audience"]["evidence"] = r"C:\project\.omx\state\evidence.txt"
        result, report = self.run_cli(nested)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any(".omx/state or .omx/ultragoal" in error for error in report["errors"]))

    def test_direction_batch_rejects_pairwise_core_clone(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        for field in ("strategy", "proposition", "metaphor", "construction_methods"):
            checkpoint["directions"][1][field] = copy.deepcopy(checkpoint["directions"][0][field])
            checkpoint["direction_sets"][0]["directions"][1][field] = copy.deepcopy(
                checkpoint["direction_sets"][0]["directions"][0][field]
            )
        checkpoint["direction_sets"][0]["strategic_profiles"][1] = {
            **copy.deepcopy(checkpoint["direction_sets"][0]["strategic_profiles"][0]),
            "direction_id": "B",
        }
        checkpoint["direction_sets"][0]["differentiation_matrix"] = differentiation_matrix(
            checkpoint["direction_sets"][0]["directions"]
        )
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(
            any("controlled strategic axes" in error or "cloned directions are invalid" in error for error in report["errors"]),
            report,
        )

    def test_synonym_rewrite_cannot_bypass_controlled_strategic_axes(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        checkpoint["directions"][1].update({
            "strategy": "Dependable navigation",
            "proposition": "Help people find the next best step",
            "metaphor": "Compass",
            "construction_methods": ["Open path"],
        })
        checkpoint["direction_sets"][0]["directions"] = copy.deepcopy(checkpoint["directions"])
        checkpoint["direction_sets"][0]["strategic_profiles"][1] = {
            **copy.deepcopy(checkpoint["direction_sets"][0]["strategic_profiles"][0]),
            "direction_id": "B",
        }
        checkpoint["direction_sets"][0]["differentiation_matrix"] = differentiation_matrix(checkpoint["directions"])
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("controlled strategic axes" in error for error in report["errors"]))

    def test_real_controlled_strategic_differences_pass(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)

    def test_semantic_review_is_required_and_all_pairs_must_be_low_pass(self) -> None:
        missing = awaiting_direction_checkpoint()
        del missing["direction_sets"][0]["semantic_review"]
        result, report = self.run_cli(missing, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("semantic_review" in error for error in report["errors"]))

        high_overlap = awaiting_direction_checkpoint()
        high_overlap["direction_sets"][0]["semantic_review"]["pair_checks"][0].update({
            "overlap": "high",
            "verdict": "fail",
            "rationale": "A and B restate the same promise with synonyms.",
        })
        self.materialize_direction_evidence(high_overlap)
        result, report = self.run_cli(high_overlap, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("semantic overlap review must be low/pass" in error for error in report["errors"]))

        fake_pair = awaiting_direction_checkpoint()
        fake_pair["direction_sets"][0]["semantic_review"]["pair_checks"][1]["pair"] = "A-B"
        result, report = self.run_cli(fake_pair, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("pair_checks" in error or "A-C" in error for error in report["errors"]))

        false_identity_claim = awaiting_direction_checkpoint()
        false_identity_claim["direction_sets"][0]["semantic_review"]["identity_assurance"] = "cryptographically-verified"
        result, report = self.run_cli(false_identity_claim, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("identity_assurance" in error for error in report["errors"]))

    def test_relative_native_and_windows_project_state_paths_are_rejected(self) -> None:
        for value in (
            ".omx/state/checkpoint.json",
            "evidence/.omx/ultragoal/proof.json",
            r".omx\state\checkpoint.json",
            r"evidence\.omx\ultragoal\proof.json",
            r"C:.omx\state\checkpoint.json",
        ):
            with self.subTest(value=value):
                self.assertTrue(checkpoint_verifier.is_prohibited_session_state_path(value))

        checkpoint = awaiting_direction_checkpoint()
        checkpoint["direction_sets"][0]["semantic_review"]["artifact_path"] = r".omx\state\semantic.json"
        errors = checkpoint_verifier.validate_snapshot(checkpoint, verify_external_files=False)
        self.assertTrue(any(".omx/state" in error or ".omx/ultragoal" in error for error in errors), errors)

    def test_semantic_review_artifact_hash_input_hash_and_time_chain_are_enforced(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)

        tampered_artifact = copy.deepcopy(checkpoint)
        artifact_path = Path(tampered_artifact["direction_sets"][0]["semantic_review"]["artifact_path"])
        artifact_path.write_text("{}\n", encoding="utf-8")
        result, report = self.run_cli(tampered_artifact, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("artifact hash differs" in error for error in report["errors"]), report)

        input_mismatch = awaiting_direction_checkpoint()
        self.materialize_direction_evidence(input_mismatch)
        input_mismatch["directions"][0]["proposition"] = "Changed after independent review"
        input_mismatch["direction_sets"][0]["directions"][0]["proposition"] = "Changed after independent review"
        result, report = self.run_cli(input_mismatch, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("review input hash differs" in error for error in report["errors"]), report)

        late_review = awaiting_direction_checkpoint()
        self.materialize_direction_evidence(late_review)
        late_review["direction_sets"][0]["semantic_review"]["reviewed_at"] = "2026-07-14T10:20:00+08:00"
        result, report = self.run_cli(late_review, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("displayed before its semantic review" in error for error in report["errors"]), report)

    def test_direction_differentiation_matrix_must_match_actual_fields(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        checkpoint["direction_sets"][0]["differentiation_matrix"][0]["distinct_dimensions"] = [
            "strategy",
            "metaphor",
        ]
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("differentiation evidence differs" in error for error in report["errors"]))

        forged = awaiting_direction_checkpoint()
        forged["direction_sets"][0]["differentiation_matrix"][0]["structured_distinct_dimensions"] = [
            "brand_role",
            "construction_family",
        ]
        self.materialize_direction_evidence(forged)
        result, report = self.run_cli(forged, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("structured differentiation evidence differs" in error for error in report["errors"]))

    def test_direction_gate_requires_unchanged_real_absolute_concept_board(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        checkpoint["gates"]["pending"]["displayed_asset_paths"] = {
            "concept_board": str((self.root / "missing-concept-board.png").resolve())
        }
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("concept board file is missing" in error for error in report["errors"]))

        board = self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)

        board.write_bytes(b"changed-after-display")
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("concept board changed" in error for error in report["errors"]))

        relative = awaiting_direction_checkpoint()
        relative["gates"]["pending"]["displayed_asset_paths"] = {"concept_board": "concept-board.png"}
        result, report = self.run_cli(relative, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("path must be absolute" in error for error in report["errors"]))

    def test_external_data_defaults_local_only_without_explicit_authorization(self) -> None:
        checkpoint = base_checkpoint()
        checkpoint["external_data"]["classification"] = "public"
        errors = list(Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(checkpoint))
        self.assertTrue(errors)
        result, report = self.run_cli(checkpoint)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("authorization" in error or "local-only" in error for error in report["errors"]))

    def test_public_and_sanitized_external_data_require_scoped_authorization(self) -> None:
        authorization = {
            "source": "user-message",
            "confirmed_at": "2026-07-13T09:00:00+08:00",
            "scope": "brand name and sanitized strategy summary",
        }
        public = base_checkpoint()
        public["external_data"] = {
            "classification": "public",
            "authorization": authorization,
            "authorization_history": [authorization],
            "sanitization_summary": None,
        }
        result, report = self.run_cli(public)
        self.assertEqual(result.returncode, 0, report)

        sanitized = base_checkpoint()
        sanitized["external_data"] = {
            "classification": "sanitized",
            "authorization": authorization,
            "authorization_history": [authorization],
            "sanitization_summary": "Removed brand name and internal product details.",
        }
        result, report = self.run_cli(sanitized)
        self.assertEqual(result.returncode, 0, report)

    def test_coverage_ledger_allows_only_explicit_monotonic_improvement(self) -> None:
        previous = base_checkpoint()
        inferred = copy.deepcopy(previous)
        inferred["coverage_ledger"]["audience"] = {
            "status": "inferred",
            "value": "AI software teams",
            "evidence": "Existing brief",
            "evidence_source": "system-inference",
            "confidence": 0.4,
        }
        sync_incomplete_intake_readiness(inferred)
        result, report = self.run_cli(inferred, previous)
        self.assertEqual(result.returncode, 0, report)

        improved = copy.deepcopy(inferred)
        improved["coverage_ledger"]["audience"]["evidence"] = "Brief plus stakeholder notes"
        improved["coverage_ledger"]["audience"]["confidence"] = 0.7
        sync_incomplete_intake_readiness(improved)
        result, report = self.run_cli(improved, inferred)
        self.assertEqual(result.returncode, 0, report)

        known = copy.deepcopy(improved)
        known["coverage_ledger"]["audience"] = {
            "status": "known",
            "value": "AI software teams",
            "evidence": "Confirmed by the decision maker",
            "evidence_source": "user-message",
            "confidence": 1.0,
        }
        sync_incomplete_intake_readiness(known)
        result, report = self.run_cli(known, improved)
        self.assertEqual(result.returncode, 0, report)

        rewritten = copy.deepcopy(known)
        rewritten["coverage_ledger"]["audience"]["value"] = "Consumers"
        sync_incomplete_intake_readiness(rewritten)
        result, report = self.run_cli(rewritten, known)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("terminal rewrite" in error for error in report["errors"]))

    def test_terminal_coverage_fact_can_change_only_through_append_only_user_revision(self) -> None:
        previous = base_checkpoint()
        mark_intake_ready(previous)
        current = copy.deepcopy(previous)
        prior_record = copy.deepcopy(previous["coverage_ledger"]["audience"])
        replacement = {
            "status": "known",
            "value": "Enterprise design teams",
            "evidence": "User corrected the target audience",
            "evidence_source": "user-message",
            "confidence": 1.0,
        }
        current["coverage_ledger"]["audience"] = replacement
        current["coverage_revisions"].append({
            "dimension": "audience",
            "previous": prior_record,
            "replacement": copy.deepcopy(replacement),
            "reason": "The earlier answer described users too broadly.",
            "source": "user-message",
            "revised_at": "2026-07-13T09:40:00+08:00",
        })
        current["intake_readiness"]["assessed_at"] = "2026-07-13T09:40:01+08:00"
        sync_incomplete_intake_readiness(current)
        current["intake_readiness"]["ready"] = True
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)

        forged = copy.deepcopy(current)
        forged["coverage_revisions"][0]["previous"]["value"] = "Fabricated prior value"
        result, report = self.run_cli(forged, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("exact previous terminal record" in error for error in report["errors"]))

        rewritten_history = copy.deepcopy(current)
        rewritten_history["coverage_revisions"][0]["reason"] = "Rewritten audit reason"
        follow_up = copy.deepcopy(current)
        result, report = self.run_cli(rewritten_history, follow_up)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("coverage_revisions is append-only" in error for error in report["errors"]))

    def test_external_data_can_tighten_or_relax_only_with_append_only_authorization(self) -> None:
        authorization = {
            "source": "user-message",
            "confirmed_at": "2026-07-13T09:00:00+08:00",
            "scope": "sanitized strategy summary",
        }
        local = base_checkpoint(phase="research")
        relaxed = copy.deepcopy(local)
        relaxed["external_data"] = {
            "classification": "sanitized",
            "authorization": authorization,
            "authorization_history": [authorization],
            "sanitization_summary": "Removed brand name and internal details.",
        }
        result, report = self.run_cli(relaxed, local)
        self.assertEqual(result.returncode, 0, report)

        tightened = copy.deepcopy(relaxed)
        tightened["external_data"] = {
            "classification": "local-only",
            "authorization": None,
            "authorization_history": [authorization],
            "sanitization_summary": None,
        }
        result, report = self.run_cli(tightened, relaxed)
        self.assertEqual(result.returncode, 0, report)

        new_authorization = {
            "source": "structured-input",
            "confirmed_at": "2026-07-13T09:30:00+08:00",
            "scope": "public brand name only",
        }
        reopened = copy.deepcopy(tightened)
        reopened["external_data"] = {
            "classification": "public",
            "authorization": new_authorization,
            "authorization_history": [authorization, new_authorization],
            "sanitization_summary": None,
        }
        result, report = self.run_cli(reopened, tightened)
        self.assertEqual(result.returncode, 0, report)

        unauthorized = copy.deepcopy(tightened)
        unauthorized["external_data"] = {
            "classification": "public",
            "authorization": authorization,
            "authorization_history": [authorization],
            "sanitization_summary": None,
        }
        result, report = self.run_cli(unauthorized, tightened)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("new explicit authorization" in error for error in report["errors"]))

        rewritten = copy.deepcopy(reopened)
        rewritten["external_data"]["authorization_history"] = [new_authorization]
        result, report = self.run_cli(rewritten, reopened)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("append-only" in error for error in report["errors"]))

    def test_derivation_preview_uses_batch_qualified_sources_without_selecting(self) -> None:
        checkpoint = awaiting_direction_checkpoint()
        source_batch = copy.deepcopy(checkpoint["direction_sets"][0])
        source_batch["status"] = "superseded"
        derived = directions()
        derived_hash = "7" * 64
        for direction in derived:
            direction["concept_board_sha256"] = derived_hash
        derived[0]["source_directions"] = [
            {"batch_id": "batch-1", "direction_id": "A"},
            {"batch_id": "batch-1", "direction_id": "B"},
        ]
        derived[0]["derived_from"] = "A geometry with B negative-space logic"
        checkpoint["directions"] = derived
        checkpoint["direction_sets"] = [source_batch, {
            "batch_id": "batch-2",
            "created_at": "2026-07-13T10:40:00+08:00",
            "status": "active",
            "directions": copy.deepcopy(derived),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(derived),
            "semantic_review": semantic_review(),
        }]
        checkpoint["derivation_history"] = [{
            "source_directions": [
                {"batch_id": "batch-1", "direction_id": "A"},
                {"batch_id": "batch-1", "direction_id": "B"},
            ],
            "result_direction": {"batch_id": "batch-2", "direction_id": "A"},
            "derived_from": "A geometry with B negative-space logic",
            "source": "user-message",
            "requested_at": "2026-07-13T10:30:00+08:00",
        }]
        checkpoint["gates"]["pending"].update({
            "target_id": "batch-2",
            "displayed_at": "2026-07-13T10:50:00+08:00",
            "displayed_asset_hashes": {"concept_board": derived_hash},
            "displayed_asset_paths": {"concept_board": "/tmp/derived-concept-board.png"},
        })
        self.materialize_direction_evidence(checkpoint)
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)
        self.assertIsNone(checkpoint["direction_decision"])
        self.assertIsNone(checkpoint["selected_direction_id"])

        broken = copy.deepcopy(checkpoint)
        broken["derivation_history"][0]["source_directions"][0] = {
            "batch_id": "batch-2",
            "direction_id": "A",
        }
        result, report = self.run_cli(broken, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("own result" in error for error in report["errors"]))

    def test_cross_batch_same_letter_merge_and_final_decision_bind_exact_derivation(self) -> None:
        previous = awaiting_direction_checkpoint()
        first_batch = copy.deepcopy(previous["direction_sets"][0])
        first_batch["status"] = "superseded"
        second_directions = directions()
        second_batch = {
            "batch_id": "batch-2",
            "created_at": "2026-07-13T10:25:00+08:00",
            "status": "superseded",
            "directions": copy.deepcopy(second_directions),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(second_directions),
            "semantic_review": semantic_review(),
        }
        source_refs = [
            {"batch_id": "batch-1", "direction_id": "A"},
            {"batch_id": "batch-2", "direction_id": "A"},
        ]
        result_directions = directions()
        result_directions[0]["source_directions"] = copy.deepcopy(source_refs)
        result_directions[0]["derived_from"] = "A from two distinct exploration batches"
        previous["directions"] = result_directions
        previous["direction_sets"] = [first_batch, second_batch, {
            "batch_id": "batch-3",
            "created_at": "2026-07-13T10:40:00+08:00",
            "status": "active",
            "directions": copy.deepcopy(result_directions),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(result_directions),
            "semantic_review": semantic_review(),
        }]
        previous["derivation_history"] = [{
            "source_directions": copy.deepcopy(source_refs),
            "result_direction": {"batch_id": "batch-3", "direction_id": "A"},
            "derived_from": "A from two distinct exploration batches",
            "source": "user-message",
            "requested_at": "2026-07-13T10:35:00+08:00",
        }]
        previous["gates"]["pending"].update({
            "target_id": "batch-3",
            "displayed_at": "2026-07-13T10:50:00+08:00",
        })
        self.materialize_direction_evidence(previous)
        result, report = self.run_cli(previous, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)

        current = copy.deepcopy(previous)
        current["phase"] = "direction_selected"
        current["direction_sets"][-1]["status"] = "selected"
        current["selected_direction_id"] = "A"
        current["direction_decision"] = {
            "action": "merge",
            "batch_id": "batch-3",
            "source_directions": copy.deepcopy(source_refs),
            "result_direction_id": "A",
            "derived_from": "A from two distinct exploration batches",
            "evidence": {
                "source": "user-message",
                "confirmed_at": "2026-07-13T11:00:00+08:00",
                "displayed_asset_hashes": copy.deepcopy(previous["gates"]["pending"]["displayed_asset_hashes"]),
            },
        }
        current["gates"] = {
            "pending": None,
            "confirmations": [{
                "type": "direction-selection",
                "target_id": "A",
                "source": "user-message",
                "confirmed_at": "2026-07-13T11:00:00+08:00",
                "displayed_asset_hashes": copy.deepcopy(previous["gates"]["pending"]["displayed_asset_hashes"]),
            }],
        }
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)

        mismatched = copy.deepcopy(current)
        mismatched["direction_decision"]["source_directions"][1] = {
            "batch_id": "batch-2",
            "direction_id": "B",
        }
        result, report = self.run_cli(mismatched, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("merged direction sources" in error or "derivation_history" in error for error in report["errors"]))

    def test_reject_all_decision_requires_rejection_history(self) -> None:
        checkpoint = base_checkpoint(phase="directions")
        checkpoint["directions"] = directions()
        checkpoint["selected_direction_id"] = None
        checkpoint["direction_sets"] = [{
            "batch_id": "batch-1",
            "created_at": "2026-07-13T10:00:00+08:00",
            "status": "rejected",
            "directions": copy.deepcopy(checkpoint["directions"]),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(checkpoint["directions"]),
            "semantic_review": semantic_review(),
        }]
        checkpoint["direction_decision"] = {
            "action": "reject_all",
            "batch_id": "batch-1",
            "reason": "All three feel too generic.",
            "evidence": {
                "source": "user-message",
                "confirmed_at": "2026-07-13T10:30:00+08:00",
                "displayed_asset_hashes": {"concept_board": HASHES["board"]},
            },
        }
        checkpoint["rejection_history"] = [{
            "batch_id": "batch-1",
            "reason": "All three feel too generic.",
            "source": "user-message",
            "rejected_at": "2026-07-13T10:30:00+08:00",
            "concept_board_sha256": HASHES["board"],
        }]
        checkpoint["derivation_history"] = []
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)

        checkpoint["rejection_history"] = []
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("rejection_history" in error for error in report["errors"]))

    def test_reject_all_transition_binds_displayed_batch_hash_source_and_time(self) -> None:
        previous = awaiting_direction_checkpoint()
        current = copy.deepcopy(previous)
        current["phase"] = "directions"
        current["direction_sets"][-1]["status"] = "rejected"
        current["gates"]["pending"] = None
        current["direction_decision"] = {
            "action": "reject_all",
            "batch_id": "batch-1",
            "reason": "All three feel too generic.",
            "evidence": {
                "source": "user-message",
                "confirmed_at": "2026-07-13T10:30:00+08:00",
                "displayed_asset_hashes": {"concept_board": HASHES["board"]},
            },
        }
        current["rejection_history"] = [{
            "batch_id": "batch-1",
            "reason": "All three feel too generic.",
            "source": "user-message",
            "rejected_at": "2026-07-13T10:30:00+08:00",
            "concept_board_sha256": HASHES["board"],
        }]
        self.materialize_direction_evidence(previous, current)
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)

        before_display = copy.deepcopy(current)
        before_display["direction_decision"]["evidence"]["confirmed_at"] = "2026-07-13T10:15:00+08:00"
        before_display["rejection_history"][0]["rejected_at"] = "2026-07-13T10:15:00+08:00"
        result, report = self.run_cli(before_display, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("predates concept-board display" in error for error in report["errors"]))

        wrong_source = copy.deepcopy(current)
        wrong_source["rejection_history"][0]["source"] = "structured-input"
        result, report = self.run_cli(wrong_source, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("source differs" in error for error in report["errors"]))

    def test_selected_direction_must_be_a_recorded_direction(self) -> None:
        checkpoint = selected_checkpoint()
        checkpoint["selected_direction_id"] = "C"
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("direction confirmation target must match selected_direction_id", report["errors"])

    def test_direction_selection_transition_rejects_swapped_displayed_batch(self) -> None:
        previous = awaiting_direction_checkpoint()
        current = selected_checkpoint()
        self.materialize_direction_evidence(previous, current)
        swapped_hash = "8" * 64
        for direction in current["directions"]:
            direction["concept_board_sha256"] = swapped_hash
        current["direction_sets"][0]["directions"] = copy.deepcopy(current["directions"])
        current["direction_decision"]["evidence"]["displayed_asset_hashes"] = {"concept_board": swapped_hash}
        current["gates"]["confirmations"][0]["displayed_asset_hashes"] = {"concept_board": swapped_hash}
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("immutable" in error or "displayed" in error for error in report["errors"]))

    def test_direction_selection_confirmation_must_follow_display(self) -> None:
        previous = awaiting_direction_checkpoint()
        current = selected_checkpoint()
        self.materialize_direction_evidence(previous, current)
        current["direction_decision"]["evidence"]["confirmed_at"] = "2026-07-13T10:10:00+08:00"
        current["gates"]["confirmations"][0]["confirmed_at"] = "2026-07-13T10:10:00+08:00"
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("predates concept-board display" in error for error in report["errors"]))

    def test_direction_and_derivation_histories_are_append_only(self) -> None:
        previous = awaiting_direction_checkpoint()
        current = copy.deepcopy(previous)
        current["direction_sets"][0]["created_at"] = "2026-07-13T10:01:00+08:00"
        self.materialize_direction_evidence(previous, current)
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("direction_sets[0].created_at is immutable" in error for error in report["errors"]))

        derived = awaiting_direction_checkpoint()
        source_batch = copy.deepcopy(derived["direction_sets"][0])
        source_batch["status"] = "superseded"
        next_directions = directions()
        next_directions[0]["source_directions"] = [
            {"batch_id": "batch-1", "direction_id": "A"},
            {"batch_id": "batch-1", "direction_id": "B"},
        ]
        next_directions[0]["derived_from"] = "A plus B"
        derived["directions"] = next_directions
        derived["direction_sets"] = [source_batch, {
            "batch_id": "batch-2",
            "created_at": "2026-07-13T10:40:00+08:00",
            "status": "active",
            "directions": copy.deepcopy(next_directions),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(next_directions),
            "semantic_review": semantic_review(),
        }]
        derived["derivation_history"] = [{
            "source_directions": [
                {"batch_id": "batch-1", "direction_id": "A"},
                {"batch_id": "batch-1", "direction_id": "B"},
            ],
            "result_direction": {"batch_id": "batch-2", "direction_id": "A"},
            "derived_from": "A plus B",
            "source": "user-message",
            "requested_at": "2026-07-13T10:30:00+08:00",
        }]
        derived["gates"]["pending"].update({
            "target_id": "batch-2",
            "displayed_at": "2026-07-13T10:45:00+08:00",
        })
        self.materialize_direction_evidence(derived)
        rewritten = copy.deepcopy(derived)
        rewritten["derivation_history"][0]["derived_from"] = "rewritten provenance"
        rewritten["directions"][0]["derived_from"] = "rewritten provenance"
        rewritten["direction_sets"][1]["directions"] = copy.deepcopy(rewritten["directions"])
        result, report = self.run_cli(rewritten, derived)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("derivation_history is append-only" in error for error in report["errors"]))

        rejected = base_checkpoint(phase="directions")
        rejected["directions"] = directions()
        rejected["selected_direction_id"] = None
        rejected["direction_sets"] = [{
            "batch_id": "batch-1",
            "created_at": "2026-07-13T10:00:00+08:00",
            "status": "rejected",
            "directions": copy.deepcopy(rejected["directions"]),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(rejected["directions"]),
            "semantic_review": semantic_review(),
        }]
        rejected["direction_decision"] = {
            "action": "reject_all",
            "batch_id": "batch-1",
            "reason": "Too generic",
            "evidence": {
                "source": "user-message",
                "confirmed_at": "2026-07-13T10:30:00+08:00",
                "displayed_asset_hashes": {"concept_board": HASHES["board"]},
            },
        }
        rejected["rejection_history"] = [{
            "batch_id": "batch-1",
            "reason": "Too generic",
            "source": "user-message",
            "rejected_at": "2026-07-13T10:30:00+08:00",
            "concept_board_sha256": HASHES["board"],
        }]
        rejected["derivation_history"] = []
        rewritten_rejection = copy.deepcopy(rejected)
        rewritten_rejection["direction_decision"]["reason"] = "Rewritten reason"
        rewritten_rejection["rejection_history"][0]["reason"] = "Rewritten reason"
        result, report = self.run_cli(rewritten_rejection, rejected)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("rejection_history is append-only" in error for error in report["errors"]))

        selected = selected_checkpoint()
        rewritten_confirmation = copy.deepcopy(selected)
        rewritten_confirmation["gates"]["confirmations"][0]["confirmed_at"] = "2026-07-13T10:31:00+08:00"
        rewritten_confirmation["direction_decision"]["evidence"]["confirmed_at"] = "2026-07-13T10:31:00+08:00"
        result, report = self.run_cli(rewritten_confirmation, selected)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("gate confirmations are append-only" in error for error in report["errors"]))

    def test_gate_confirmation_requires_source_time_and_displayed_hashes(self) -> None:
        checkpoint = selected_checkpoint()
        del checkpoint["gates"]["confirmations"][0]["source"]
        del checkpoint["gates"]["confirmations"][0]["displayed_asset_hashes"]
        errors = list(Draft202012Validator(SCHEMA).iter_errors(checkpoint))
        self.assertGreaterEqual(len(errors), 1)

        bad_time = selected_checkpoint()
        bad_time["gates"]["confirmations"][0]["confirmed_at"] = "yesterday"
        result, report = self.run_cli(bad_time, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("RFC 3339" in error for error in report["errors"]))

    def test_master_lock_requires_null_pending_gate_and_exact_displayed_hashes(self) -> None:
        checkpoint = locked_checkpoint()
        checkpoint["gates"]["pending"] = awaiting_master_checkpoint()["gates"]["pending"]
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("null" in error or "gates.pending" in error for error in report["errors"]))

        mismatched = locked_checkpoint()
        mismatched["locked_master"]["approval_board_sha256"] = "f" * 64
        result, report = self.run_cli(mismatched, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("locked_master" in error or "displayed hashes" in error for error in report["errors"]))

    def test_valid_master_lock_transition_preserves_user_displayed_master(self) -> None:
        previous = awaiting_master_checkpoint()
        current = locked_checkpoint()
        self.materialize_master_evidence(previous, current)
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["transition"], {"status": "checked", "from": "awaiting_master_lock", "to": "master_locked"})

    def test_master_lock_transition_rehashes_real_files_and_approval_report(self) -> None:
        previous = awaiting_master_checkpoint()
        current = locked_checkpoint()
        self.materialize_master_evidence(previous, current)
        Path(previous["pending_master"]["symbol_file_path"]).write_text("changed-after-display", encoding="utf-8")
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("symbol file changed" in error for error in report["errors"]))

    def test_master_lock_rejects_self_consistent_blank_board_not_rendered_from_config(self) -> None:
        previous = awaiting_master_checkpoint()
        current = locked_checkpoint()
        self.materialize_master_evidence(previous, current)
        board = Path(previous["pending_master"]["displayed_file_path"])
        report_path = Path(previous["pending_master"]["approval_report_file_path"])
        Image.new("RGB", (64, 64), "white").save(board, format="PNG")
        board_hash = hashlib.sha256(board.read_bytes()).hexdigest()
        approval_report = json.loads(report_path.read_text(encoding="utf-8"))
        approval_report["approval_board_sha256"] = board_hash
        report_path.write_text(json.dumps(approval_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        report_hash = hashlib.sha256(report_path.read_bytes()).hexdigest()
        for master in (previous["pending_master"], current["pending_master"], current["locked_master"]):
            master["approval_board_sha256"] = board_hash
            master["approval_report_sha256"] = report_hash
        previous["gates"]["pending"]["displayed_asset_hashes"]["approval_board"] = board_hash
        current["gates"]["confirmations"][-1]["displayed_asset_hashes"]["approval_board"] = board_hash

        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("rerendered approval board differs" in error for error in report["errors"]))

    def test_master_lock_transition_rejects_swapped_current_master(self) -> None:
        previous = awaiting_master_checkpoint()
        current = locked_checkpoint()
        self.materialize_master_evidence(previous, current)
        replacement = pending_master()
        current["pending_master"] = copy.deepcopy(replacement)
        current["locked_master"] = {**copy.deepcopy(replacement), "confirmed_by_user": True}
        current["gates"]["confirmations"][-1] = master_confirmation()
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("user-displayed pending master" in error for error in report["errors"]))

    def test_master_confirmation_must_follow_display(self) -> None:
        previous = awaiting_master_checkpoint()
        current = locked_checkpoint()
        self.materialize_master_evidence(previous, current)
        current["gates"]["confirmations"][-1]["confirmed_at"] = "2026-07-13T11:00:00+08:00"
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("predates approval-board display" in error for error in report["errors"]))

    def test_master_snapshot_recovery_rehashes_real_files(self) -> None:
        checkpoint = locked_checkpoint()
        checkpoint["pending_master"]["symbol_file_path"] = "/definitely/missing/symbol.svg"
        checkpoint["locked_master"]["symbol_file_path"] = "/definitely/missing/symbol.svg"
        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("file is missing" in error for error in report["errors"]))

    def test_illegal_phase_jump_is_rejected(self) -> None:
        previous = base_checkpoint()
        current = locked_checkpoint()
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertIn("illegal phase transition for new-brand: intake -> master_locked", report["errors"])

    def test_non_intake_requires_previous_unless_explicit_recovery_mode(self) -> None:
        checkpoint = selected_checkpoint()
        result, report = self.run_cli(checkpoint)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("requires --previous" in error for error in report["errors"]))

        result, report = self.run_cli(checkpoint, snapshot_only=True)
        self.assertEqual(result.returncode, 0, report)
        self.assertEqual(report["transition"]["status"], "snapshot-only")

    def test_existing_approved_master_route_never_requires_directions(self) -> None:
        previous = base_checkpoint(route="existing-approved-master", phase="awaiting_existing_master_confirmation")
        previous["pending_master"] = pending_master()
        previous["locked_master"] = None
        previous["gates"]["pending"] = {
            "type": "existing-master-confirmation",
            "prompt_sha256": HASHES["prompt"],
            "target_id": "master-v1",
            "displayed_at": previous["pending_master"]["displayed_at"],
            "displayed_asset_hashes": master_confirmation()["displayed_asset_hashes"],
            "displayed_asset_paths": {"approval_board": "/tmp/approval-board.png"},
        }
        current = locked_checkpoint("existing-approved-master")
        self.materialize_master_evidence(previous, current)
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)

        invalid = copy.deepcopy(current)
        invalid["directions"] = directions()
        result, report = self.run_cli(invalid, snapshot_only=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("existing-approved-master checkpoints must not carry design directions", report["errors"])

    def test_rebrand_uses_the_interview_and_three_direction_state_machine(self) -> None:
        previous = base_checkpoint(route="rebrand")
        current = copy.deepcopy(previous)
        mark_intake_ready(current)
        current["phase"] = "research"
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 0, report)

        skipped = copy.deepcopy(current)
        skipped["phase"] = "awaiting_direction_selection"
        skipped["directions"] = directions()
        skipped["direction_sets"] = [{
            "batch_id": "batch-1",
            "created_at": "2026-07-13T10:00:00+08:00",
            "status": "active",
            "directions": copy.deepcopy(skipped["directions"]),
            "strategic_profiles": strategic_profiles(),
            "differentiation_matrix": differentiation_matrix(skipped["directions"]),
            "semantic_review": semantic_review(),
        }]
        skipped["direction_decision"] = None
        skipped["rejection_history"] = []
        skipped["derivation_history"] = []
        skipped["selected_direction_id"] = None
        skipped["gates"]["pending"] = {
            "type": "direction-selection",
            "prompt_sha256": HASHES["prompt"],
            "target_id": "batch-1",
            "displayed_at": "2026-07-13T10:20:00+08:00",
            "displayed_asset_hashes": {"concept_board": HASHES["board"]},
            "displayed_asset_paths": {"concept_board": "/tmp/concept-board.png"},
        }
        result, report = self.run_cli(skipped, previous)
        self.assertEqual(result.returncode, 2)
        self.assertIn("illegal phase transition for rebrand: intake -> awaiting_direction_selection", report["errors"])

    def test_transition_cannot_change_session_or_locked_master(self) -> None:
        previous = locked_checkpoint()
        current = copy.deepcopy(previous)
        current["phase"] = "production"
        current["session_scope"]["session_id"] = "session-b"
        current["locked_master"]["primary_colors"] = ["#000000"]
        result, report = self.run_cli(current, previous)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(any("session_scope" in error for error in report["errors"]))
        self.assertTrue(any("locked_master is immutable" in error for error in report["errors"]))

    def test_cli_emits_structured_json_for_invalid_input(self) -> None:
        result, report = self.run_cli({"schema_version": 2})
        self.assertEqual(result.returncode, 2)
        self.assertEqual(report["status"], "error")
        self.assertIsInstance(report["errors"], list)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
