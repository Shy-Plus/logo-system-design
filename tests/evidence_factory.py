from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PIL import Image


COVERAGE_KEYS = (
    "business_essence", "audience", "differentiation", "brand_personality", "core_promise",
    "naming_and_language", "historical_assets", "application_contexts", "cultural_boundaries",
    "color_and_typography", "competitor_similarity_risk", "decision_mechanism", "delivery_requirements",
    "non_goals",
)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mark_intake_ready(checkpoint: dict[str, Any], assessed_at: str) -> None:
    checkpoint["coverage_ledger"] = {
        key: {
            "status": "known",
            "value": f"Confirmed {key}",
            "evidence": "Deterministic test intake evidence",
            "evidence_source": "structured-input",
            "confidence": 1.0,
        }
        for key in COVERAGE_KEYS
    }
    checkpoint["intake_readiness"] = {
        "schema_version": 2,
        "ambiguity_formula": "coverage-confidence-v1",
        "assessed_at": assessed_at,
        "ambiguity_score": 0.0,
        "decision_maker_confirmed": True,
        "non_goals_confirmed": True,
        "delivery_contract_confirmed": True,
        "coverage_complete": True,
        "blocking_unknowns": [],
        "ready": True,
    }


def _strategic_profiles() -> list[dict[str, str]]:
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


def _differentiation_matrix(directions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {direction["id"]: direction for direction in directions}
    profiles = {profile["direction_id"]: profile for profile in _strategic_profiles()}
    fields = ("strategy", "proposition", "metaphor", "construction_methods")
    structured_fields = ("brand_role", "value_emphasis", "emotional_tone", "construction_family")
    return [
        {
            "pair": f"{left}-{right}",
            "structured_distinct_dimensions": [
                field for field in structured_fields if profiles[left][field] != profiles[right][field]
            ],
            "distinct_dimensions": [field for field in fields if by_id[left][field] != by_id[right][field]],
            "rationale": f"{left} and {right} intentionally differ across their recorded strategy rubric.",
        }
        for left, right in (("A", "B"), ("A", "C"), ("B", "C"))
    ]


def _semantic_review(reviewed_at: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "batch_id": "pending",
        "artifact_path": "/tmp/pending-semantic-review.json",
        "artifact_sha256": "e" * 64,
        "review_input_sha256": "f" * 64,
        "reviewer_kind": "independent-subagent",
        "reviewed_at": reviewed_at,
        "assurance": "review-recorded",
        "identity_assurance": "declared-reviewer-not-cryptographically-verified",
        "limitations": "The reviewer role is recorded by the session but is not cryptographically authenticated.",
        "pair_checks": [
            {
                "pair": pair,
                "overlap": "low",
                "verdict": "pass",
                "rationale": f"{pair} uses distinct controlled axes and a distinct semantic proposition.",
            }
            for pair in ("A-B", "A-C", "B-C")
        ],
    }


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _bind_semantic_review(batch: dict[str, Any], evidence_root: Path) -> None:
    review = batch["semantic_review"]
    review_input = {
        "batch_id": batch["batch_id"],
        "created_at": batch["created_at"],
        "directions": batch["directions"],
        "strategic_profiles": batch["strategic_profiles"],
        "differentiation_matrix": batch["differentiation_matrix"],
    }
    review["schema_version"] = 1
    review["batch_id"] = batch["batch_id"]
    review["review_input_sha256"] = _canonical_sha256(review_input)
    artifact_payload = {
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
    artifact = evidence_root / f"{batch['batch_id']}-{review['review_input_sha256'][:16]}-semantic-review.json"
    artifact.write_text(json.dumps(artifact_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    review["artifact_path"] = str(artifact.resolve())
    review["artifact_sha256"] = file_sha256(artifact)


def _base(config: dict[str, Any], route: str, session_id: str) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "session_scope": {
            "storage": "codex-task",
            "shared_project_state_allowed": False,
            "session_id": session_id,
        },
        "brand_id": config["brand"]["id"],
        "route": route,
        "phase": "intake",
        "coverage_ledger": {
            key: {
                "status": "unknown",
                "value": None,
                "evidence": None,
                "evidence_source": None,
                "confidence": None,
            }
            for key in COVERAGE_KEYS
        },
        "coverage_revisions": [],
        "intake_readiness": {
            "schema_version": 2,
            "ambiguity_formula": "coverage-confidence-v1",
            "assessed_at": "2026-07-13T08:00:00+08:00",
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
                "implementation": "test-evidence-factory",
                "version": "1",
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


def create_checkpoint_chain(
    *,
    config_path: Path,
    evidence_root: Path,
    approval_board: Path,
    approval_report: Path,
    confirmed_at: str,
    session_id: str,
) -> list[dict[str, str]]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    route = config["design_record"]["route"]
    symbol = Path(config["masters"]["symbol"]).resolve()
    wordmark = Path(config["masters"]["wordmark"]).resolve()
    report = json.loads(approval_report.read_text(encoding="utf-8"))
    primary = [color.upper() for color in config["palette"]["primary"]]
    displayed_at = report["displayed_at"]
    master = {
        "symbol_sha256": file_sha256(symbol),
        "wordmark_sha256": file_sha256(wordmark),
        "approval_board_sha256": file_sha256(approval_board),
        "approval_report_sha256": file_sha256(approval_report),
        "symbol_file_path": str(symbol),
        "wordmark_file_path": str(wordmark),
        "approval_report_file_path": str(approval_report.resolve()),
        "displayed_file_path": str(approval_board.resolve()),
        "displayed_at": displayed_at,
        "primary_colors": primary,
    }
    master_hashes = {
        "symbol": master["symbol_sha256"],
        "wordmark": master["wordmark_sha256"],
        "approval_board": master["approval_board_sha256"],
    }
    checkpoints: list[dict[str, Any]] = []
    current = _base(config, route, session_id)
    checkpoints.append(copy.deepcopy(current))

    if route in {"new-brand", "rebrand"}:
        _mark_intake_ready(
            current,
            (datetime.fromisoformat(report["rendered_at"]) - timedelta(seconds=40)).isoformat(),
        )
        current["phase"] = "research"
        checkpoints.append(copy.deepcopy(current))
        directions = copy.deepcopy(config["design_record"]["directions"])
        concept_board = evidence_root / f"{session_id}-concept-board.png"
        Image.new("RGB", (640, 360), "#E2E8F0").save(concept_board)
        concept_hash = file_sha256(concept_board)
        for direction in directions:
            direction["concept_board_sha256"] = concept_hash
        # Keep the config and checkpoint contract identical for Builder binding.
        config["design_record"]["directions"] = copy.deepcopy(directions)
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        batch = {
            "batch_id": "batch-1",
            "created_at": (datetime.fromisoformat(report["rendered_at"]) - timedelta(seconds=20)).isoformat(),
            "status": "active",
            "directions": copy.deepcopy(directions),
            "strategic_profiles": _strategic_profiles(),
            "differentiation_matrix": _differentiation_matrix(directions),
            "semantic_review": _semantic_review(
                (datetime.fromisoformat(report["rendered_at"]) - timedelta(seconds=15)).isoformat()
            ),
        }
        _bind_semantic_review(batch, evidence_root)
        current.update({
            "phase": "directions",
            "directions": copy.deepcopy(directions),
            "direction_sets": [copy.deepcopy(batch)],
            "direction_decision": None,
            "derivation_history": [],
            "rejection_history": [],
            "selected_direction_id": None,
        })
        checkpoints.append(copy.deepcopy(current))
        concept_displayed = (datetime.fromisoformat(report["rendered_at"]) - timedelta(seconds=10)).isoformat()
        current["phase"] = "awaiting_direction_selection"
        current["gates"]["pending"] = {
            "type": "direction-selection",
            "prompt_sha256": "a" * 64,
            "target_id": "batch-1",
            "displayed_at": concept_displayed,
            "displayed_asset_hashes": {"concept_board": concept_hash},
            "displayed_asset_paths": {"concept_board": str(concept_board.resolve())},
        }
        checkpoints.append(copy.deepcopy(current))
        direction_confirmed = (datetime.fromisoformat(concept_displayed) + timedelta(seconds=1)).isoformat()
        direction_confirmation = {
            "type": "direction-selection",
            "target_id": "A",
            "source": "structured-input",
            "confirmed_at": direction_confirmed,
            "displayed_asset_hashes": {"concept_board": concept_hash},
        }
        current["phase"] = "direction_selected"
        current["gates"] = {"pending": None, "confirmations": [direction_confirmation]}
        current["direction_sets"][0]["status"] = "selected"
        current["selected_direction_id"] = "A"
        current["direction_decision"] = {
            "action": "select",
            "batch_id": "batch-1",
            "source_directions": [{"batch_id": "batch-1", "direction_id": "A"}],
            "result_direction_id": "A",
            "evidence": {
                "source": "structured-input",
                "confirmed_at": direction_confirmed,
                "displayed_asset_hashes": {"concept_board": concept_hash},
            },
        }
        checkpoints.append(copy.deepcopy(current))
        current["phase"] = "master_refinement"
        checkpoints.append(copy.deepcopy(current))
        current["phase"] = "awaiting_master_lock"
        current["pending_master"] = copy.deepcopy(master)
        current["locked_master"] = None
        current["gates"]["pending"] = {
            "type": "master-lock",
            "prompt_sha256": "b" * 64,
            "target_id": "master-v1",
            "displayed_at": displayed_at,
            "displayed_asset_hashes": master_hashes,
            "displayed_asset_paths": {"approval_board": str(approval_board.resolve())},
        }
        checkpoints.append(copy.deepcopy(current))
        master_confirmation_type = "master-lock"
    else:
        _mark_intake_ready(
            current,
            (datetime.fromisoformat(report["rendered_at"]) - timedelta(seconds=40)).isoformat(),
        )
        current["phase"] = "existing_master_audit"
        checkpoints.append(copy.deepcopy(current))
        current["phase"] = "awaiting_existing_master_confirmation"
        current["pending_master"] = copy.deepcopy(master)
        current["locked_master"] = None
        current["gates"]["pending"] = {
            "type": "existing-master-confirmation",
            "prompt_sha256": "b" * 64,
            "target_id": "master-v1",
            "displayed_at": displayed_at,
            "displayed_asset_hashes": master_hashes,
            "displayed_asset_paths": {"approval_board": str(approval_board.resolve())},
        }
        checkpoints.append(copy.deepcopy(current))
        master_confirmation_type = "existing-master-confirmation"

    master_confirmation = {
        "type": master_confirmation_type,
        "target_id": "master-v1",
        "source": "structured-input",
        "confirmed_at": confirmed_at,
        "displayed_asset_hashes": master_hashes,
    }
    prior_confirmations = current["gates"]["confirmations"]
    current["phase"] = "master_locked"
    current["pending_master"] = copy.deepcopy(master)
    current["locked_master"] = {**copy.deepcopy(master), "confirmed_by_user": True}
    current["gates"] = {"pending": None, "confirmations": [*prior_confirmations, master_confirmation]}
    checkpoints.append(copy.deepcopy(current))

    chain: list[dict[str, str]] = []
    for index, checkpoint in enumerate(checkpoints):
        path = evidence_root / f"{session_id}-checkpoint-{index:02d}-{checkpoint['phase']}.json"
        path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
        chain.append({"path": str(path.resolve()), "sha256": file_sha256(path)})
    return chain


def create_routing_audit(
    *,
    evidence_root: Path,
    checkpoint_chain: list[dict[str, str]],
    session_id: str,
) -> dict[str, str]:
    final_checkpoint_path = Path(checkpoint_chain[-1]["path"])
    final_checkpoint = json.loads(final_checkpoint_path.read_text(encoding="utf-8"))
    ended_at = datetime.fromisoformat(final_checkpoint["gates"]["confirmations"][-1]["confirmed_at"])
    started_at = ended_at - timedelta(minutes=1)
    session_nonce = f"routing-{hashlib.sha256(session_id.encode('utf-8')).hexdigest()[:32]}"
    classification = final_checkpoint["external_data"]["classification"]
    audit = {
        "schema_version": 1,
        "checkpoint_sha256": file_sha256(final_checkpoint_path),
        "session_nonce": session_nonce,
        "source": {
            "kind": "self-report",
            "generated_at": ended_at.isoformat(),
            "sequence_complete": True,
            "producer": "test-evidence-factory",
        },
        "session": {
            "id": session_id,
            "started_at": started_at.isoformat(),
            "ended_at": ended_at.isoformat(),
        },
        "data_classification": classification,
        "routing_policy": {
            "mode": "deny-by-default" if classification == "local-only" else "allowlist",
            "allowed_external_routes": [],
            "denied_external_routes": ["web", "imagegen", "external-upload"] if classification == "local-only" else [],
        },
        "counters": {"external_events": 0, "external_dispatches": 0, "denied_external_attempts": 0},
        "events": [],
        "assertions": {"brand_data_sent_external": False, "project_state_used": False},
    }
    # A session may exercise more than one deterministic fixture chain.  Bind
    # the filename to the final checkpoint so later fixture preparation cannot
    # mutate evidence already referenced by an earlier attestation.
    checkpoint_hash = audit["checkpoint_sha256"]
    audit_path = evidence_root / f"{session_id}-routing-audit-{checkpoint_hash[:16]}.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "path": str(audit_path.resolve()),
        "sha256": file_sha256(audit_path),
        "session_nonce": session_nonce,
    }
