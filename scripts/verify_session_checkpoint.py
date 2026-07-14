#!/usr/bin/env python3
"""Validate a logo-system-design checkpoint and an optional phase transition."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path, PureWindowsPath
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


NEW_BRAND_ROUTES = {"new-brand", "rebrand"}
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
DIRECTION_DIFFERENTIATION_FIELDS = (
    "strategy",
    "proposition",
    "metaphor",
    "construction_methods",
)
STRUCTURED_DIRECTION_FIELDS = (
    "brand_role",
    "value_emphasis",
    "emotional_tone",
    "construction_family",
)
AMBIGUITY_FORMULA = "coverage-confidence-v1"
CRITICAL_CONFIRMATION_DIMENSIONS = (
    "decision_mechanism",
    "non_goals",
    "delivery_requirements",
)
PROHIBITED_SESSION_STATE_PARTS = ((".omx", "state"), (".omx", "ultragoal"))
AWAITING_GATE_TYPES = {
    "awaiting_direction_selection": "direction-selection",
    "awaiting_master_lock": "master-lock",
    "awaiting_existing_master_confirmation": "existing-master-confirmation",
}
MASTER_PHASES = {"master_locked", "production", "verification", "packaged"}
POST_DIRECTION_PHASES = {
    "direction_selected",
    "master_refinement",
    "awaiting_master_lock",
    *MASTER_PHASES,
}
ALLOWED_TRANSITIONS = {
    "new-brand": {
        "intake": {"intake", "research"},
        "research": {"research", "directions"},
        "directions": {"directions", "awaiting_direction_selection"},
        "awaiting_direction_selection": {"awaiting_direction_selection", "directions", "direction_selected"},
        "direction_selected": {"direction_selected", "directions", "master_refinement"},
        "master_refinement": {"master_refinement", "awaiting_master_lock"},
        "awaiting_master_lock": {"awaiting_master_lock", "master_refinement", "master_locked"},
        "master_locked": {"master_locked", "production"},
        "production": {"production", "verification"},
        "verification": {"verification", "production", "packaged"},
        "packaged": {"packaged"},
    },
    "rebrand": {},
    "existing-approved-master": {
        "intake": {"intake", "existing_master_audit"},
        "existing_master_audit": {"existing_master_audit", "awaiting_existing_master_confirmation"},
        "awaiting_existing_master_confirmation": {
            "awaiting_existing_master_confirmation",
            "existing_master_audit",
            "master_locked",
        },
        "master_locked": {"master_locked", "production"},
        "production": {"production", "verification"},
        "verification": {"verification", "production", "packaged"},
        "packaged": {"packaged"},
    },
}
ALLOWED_TRANSITIONS["rebrand"] = ALLOWED_TRANSITIONS["new-brand"]


def json_path(parts: list[Any]) -> str:
    if not parts:
        return "$"
    rendered = "$"
    for part in parts:
        rendered += f"[{part}]" if isinstance(part, int) else f".{part}"
    return rendered


def load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {label}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return value


def schema_errors(checkpoint: dict[str, Any]) -> list[str]:
    schema_path = Path(__file__).resolve().parents[1] / "assets" / "session-checkpoint-schema.json"
    schema = load_json(schema_path, "checkpoint schema")
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [
        f"{json_path(list(error.absolute_path))}: {error.message}"
        for error in sorted(validator.iter_errors(checkpoint), key=lambda item: list(item.absolute_path))
    ]


def confirmation_for(checkpoint: dict[str, Any], gate_type: str) -> dict[str, Any] | None:
    matches = [item for item in checkpoint["gates"]["confirmations"] if item["type"] == gate_type]
    if not matches:
        return None
    if len(matches) > 1:
        raise ValueError(f"gate confirmation must be unique for {gate_type}")
    return matches[0]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def master_hashes(master: dict[str, Any]) -> dict[str, str]:
    return {
        "symbol": master["symbol_sha256"],
        "wordmark": master["wordmark_sha256"],
        "approval_board": master["approval_board_sha256"],
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def normalized_direction_value(direction: dict[str, Any], field: str) -> Any:
    """Normalize core direction semantics enough to catch cosmetic clones."""

    def normalize_text(value: Any) -> str:
        normalized = unicodedata.normalize("NFKC", str(value)).casefold()
        return "".join(character for character in normalized if character.isalnum())

    value = direction[field]
    if field == "construction_methods":
        return tuple(sorted(normalize_text(item) for item in value))
    return normalize_text(value)


def direction_differentiation_matrix(
    directions: list[dict[str, Any]],
    strategic_profiles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_id = {direction["id"]: direction for direction in directions}
    profiles_by_id = {profile["direction_id"]: profile for profile in strategic_profiles}
    matrix: list[dict[str, Any]] = []
    for left_id, right_id in (("A", "B"), ("A", "C"), ("B", "C")):
        left = by_id[left_id]
        right = by_id[right_id]
        distinct = [
            field
            for field in DIRECTION_DIFFERENTIATION_FIELDS
            if normalized_direction_value(left, field) != normalized_direction_value(right, field)
        ]
        structured_distinct = [
            field
            for field in STRUCTURED_DIRECTION_FIELDS
            if profiles_by_id[left_id][field] != profiles_by_id[right_id][field]
        ]
        matrix.append(
            {
                "pair": f"{left_id}-{right_id}",
                "structured_distinct_dimensions": structured_distinct,
                "distinct_dimensions": distinct,
            }
        )
    return matrix


def ambiguity_score(coverage_ledger: dict[str, dict[str, Any]]) -> Decimal:
    """Return the versioned 14-dimension uncertainty score exactly to six decimals."""

    uncertainty = Decimal("0")
    for key in COVERAGE_KEYS:
        record = coverage_ledger[key]
        status = record["status"]
        if status == "unknown":
            component = Decimal("1")
        elif status == "not_applicable":
            component = Decimal("0")
        else:
            confidence = Decimal(str(record["confidence"]))
            component = Decimal("1") - confidence
            if status == "inferred":
                component = Decimal("1") - (confidence * Decimal("0.5"))
        uncertainty += component
    return (uncertainty / Decimal(len(COVERAGE_KEYS))).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def is_prohibited_session_state_path(value: str | Path) -> bool:
    text_value = str(value)
    raw = Path(text_value).expanduser()
    windows_path = PureWindowsPath(text_value)
    # Lexical relative paths matter too: session evidence is often recorded
    # before it is resolved against a working directory.  Parse both native
    # and Windows separators on every host, then also inspect the physical
    # native target to catch symlink aliases.
    candidate_parts = [raw.parts, raw.resolve(strict=False).parts, windows_path.parts]
    for parts in candidate_parts:
        lowered = tuple(part.casefold() for part in parts)
        if any(
            lowered[index : index + 2] == prohibited
            for prohibited in PROHIBITED_SESSION_STATE_PARTS
            for index in range(len(lowered) - 1)
        ):
            return True
    return False


def semantic_review_input_sha256(batch: dict[str, Any]) -> str:
    return canonical_sha256(
        {
            "batch_id": batch["batch_id"],
            "created_at": batch["created_at"],
            "directions": batch["directions"],
            "strategic_profiles": batch["strategic_profiles"],
            "differentiation_matrix": batch["differentiation_matrix"],
        }
    )


def semantic_review_artifact_payload(batch: dict[str, Any]) -> dict[str, Any]:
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


def prohibited_nested_evidence_paths(value: Any, parts: tuple[Any, ...] = ()) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            errors.extend(prohibited_nested_evidence_paths(item, (*parts, key)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            errors.extend(prohibited_nested_evidence_paths(item, (*parts, index)))
    elif isinstance(value, str) and is_prohibited_session_state_path(value):
        errors.append(f"{json_path(list(parts))} must not reference project .omx/state or .omx/ultragoal")
    return errors


def parse_timestamp(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an RFC 3339 date-time: {value}") from exc
    require(parsed.tzinfo is not None, f"{field} must include a timezone: {value}")
    return parsed


def validate_real_master_evidence(master: dict[str, Any]) -> None:
    symbol_path = Path(master["symbol_file_path"]).expanduser().resolve()
    wordmark_path = Path(master["wordmark_file_path"]).expanduser().resolve()
    board_path = Path(master["displayed_file_path"]).expanduser().resolve()
    report_path = Path(master["approval_report_file_path"]).expanduser().resolve()
    for path, label in (
        (symbol_path, "symbol"),
        (wordmark_path, "wordmark"),
        (board_path, "approval board"),
        (report_path, "approval report"),
    ):
        require(path.is_file(), f"cannot validate master because {label} file is missing: {path}")
    require(sha256(symbol_path) == master["symbol_sha256"], "symbol file changed after the approval board was displayed")
    require(sha256(wordmark_path) == master["wordmark_sha256"], "wordmark file changed after the approval board was displayed")
    require(sha256(board_path) == master["approval_board_sha256"], "approval board changed after it was displayed")
    require(sha256(report_path) == master["approval_report_sha256"], "approval report changed after it was recorded")
    approval_report = load_json(report_path, "approval report")
    require(approval_report.get("source") == "exact-local-svg-render", "approval report source is not exact-local-svg-render")
    require(approval_report.get("display_path") == str(board_path), "approval report display path differs from checkpoint")
    require(approval_report.get("symbol_sha256") == master["symbol_sha256"], "approval report symbol hash differs from checkpoint")
    require(approval_report.get("wordmark_sha256") == master["wordmark_sha256"], "approval report wordmark hash differs from checkpoint")
    require(approval_report.get("approval_board_sha256") == master["approval_board_sha256"], "approval report board hash differs from checkpoint")
    require(approval_report.get("palette_sha256") == canonical_sha256(master["primary_colors"]), "approval report palette hash differs from checkpoint")
    require(approval_report.get("displayed_at") == master["displayed_at"], "approval report displayed_at differs from checkpoint")
    config_path = Path(str(approval_report.get("config_path", ""))).expanduser()
    require(config_path.is_absolute(), "approval report config_path must be absolute")
    config_path = config_path.resolve()
    require(config_path.is_file(), f"approval report config file is missing: {config_path}")
    render_input_sha256 = approval_report.get("render_input_sha256")
    require(
        isinstance(render_input_sha256, str) and len(render_input_sha256) == 64,
        "approval report render_input_sha256 is missing or invalid",
    )
    renderer_script = Path(__file__).resolve().with_name("render_master_approval_board.py")
    with tempfile.TemporaryDirectory(prefix="checkpoint-approval-rerender-") as temporary:
        rerendered_board = Path(temporary) / "approval-board.png"
        rerendered_report_path = Path(temporary) / "approval-report.json"
        result = subprocess.run(
            [
                sys.executable,
                str(renderer_script),
                "--config",
                str(config_path),
                "--output",
                str(rerendered_board),
                "--report",
                str(rerendered_report_path),
            ],
            text=True,
            capture_output=True,
            timeout=120,
        )
        require(result.returncode == 0, f"cannot deterministically rerender approval board: {result.stderr or result.stdout}")
        rerendered_report = load_json(rerendered_report_path, "rerendered approval report")
        require(
            sha256(rerendered_board) == master["approval_board_sha256"],
            "rerendered approval board differs from the recorded user-displayed board",
        )
        require(
            rerendered_report.get("render_input_sha256") == render_input_sha256,
            "rerendered approval input differs from the recorded approval report",
        )
    parsed_displayed_at = datetime.fromisoformat(str(master["displayed_at"]).replace("Z", "+00:00"))
    require(parsed_displayed_at.tzinfo is not None, "master displayed_at must include a timezone")


def validate_real_direction_evidence(pending_gate: dict[str, Any], expected_hash: str) -> None:
    raw_path = Path(pending_gate["displayed_asset_paths"]["concept_board"]).expanduser()
    require(raw_path.is_absolute(), "direction-selection concept board path must be absolute")
    board_path = raw_path.resolve()
    require(board_path.is_file(), f"cannot validate direction selection because concept board file is missing: {board_path}")
    recorded_hash = pending_gate["displayed_asset_hashes"]["concept_board"]
    require(recorded_hash == expected_hash, "direction-selection gate concept board hash differs from its direction batch")
    require(sha256(board_path) == recorded_hash, "concept board changed after it was displayed")


def validate_semantics(checkpoint: dict[str, Any], *, verify_external_files: bool = True) -> list[str]:
    """Validate invariants that JSON Schema cannot express across fields."""

    errors: list[str] = []

    def check(action: Any) -> None:
        try:
            action()
        except (KeyError, OSError, TypeError, ValueError) as exc:
            errors.append(str(exc))

    def validate_intake_readiness() -> None:
        readiness = checkpoint["intake_readiness"]
        parse_timestamp(readiness["assessed_at"], "intake_readiness.assessed_at")
        require(
            readiness["ambiguity_formula"] == AMBIGUITY_FORMULA,
            f"intake_readiness.ambiguity_formula must be {AMBIGUITY_FORMULA}",
        )
        expected_ambiguity = ambiguity_score(checkpoint["coverage_ledger"])
        require(
            Decimal(str(readiness["ambiguity_score"])) == expected_ambiguity,
            f"intake_readiness.ambiguity_score must exactly equal {expected_ambiguity} under {AMBIGUITY_FORMULA}",
        )
        unknown_dimensions = sorted(
            key for key in COVERAGE_KEYS if checkpoint["coverage_ledger"][key]["status"] == "unknown"
        )
        require(
            sorted(readiness["blocking_unknowns"]) == unknown_dimensions,
            "intake_readiness.blocking_unknowns must exactly list unresolved coverage dimensions",
        )
        require(
            readiness["coverage_complete"] == (not unknown_dimensions),
            "intake_readiness.coverage_complete must reflect whether the 14-dimension ledger has unknowns",
        )
        confirmed_dimensions: dict[str, bool] = {}
        for dimension in CRITICAL_CONFIRMATION_DIMENSIONS:
            record = checkpoint["coverage_ledger"][dimension]
            confirmed_dimensions[dimension] = (
                record["status"] == "known"
                and record["evidence_source"] in {"user-message", "structured-input"}
                and isinstance(record["evidence"], str)
                and bool(record["evidence"].strip())
            )
        require(
            readiness["decision_maker_confirmed"] == confirmed_dimensions["decision_mechanism"],
            "intake_readiness.decision_maker_confirmed requires known decision_mechanism evidence from user-message or structured-input",
        )
        require(
            readiness["non_goals_confirmed"] == confirmed_dimensions["non_goals"],
            "intake_readiness.non_goals_confirmed requires known non_goals evidence from user-message or structured-input",
        )
        require(
            readiness["delivery_contract_confirmed"] == confirmed_dimensions["delivery_requirements"],
            "intake_readiness.delivery_contract_confirmed requires known delivery_requirements evidence from user-message or structured-input",
        )
        expected_ready = (
            readiness["ambiguity_score"] < 0.20
            and readiness["decision_maker_confirmed"]
            and readiness["non_goals_confirmed"]
            and readiness["delivery_contract_confirmed"]
            and readiness["coverage_complete"]
            and not readiness["blocking_unknowns"]
        )
        require(readiness["ready"] == expected_ready, "intake_readiness.ready does not match the readiness contract")
        if checkpoint["phase"] != "intake":
            require(readiness["ready"], f"{checkpoint['phase']} cannot proceed before intake readiness passes")

    def validate_directions() -> None:
        if "directions" not in checkpoint:
            return
        directions = checkpoint["directions"]
        require([item["id"] for item in directions] == ["A", "B", "C"], "directions must be ordered exactly A, B, C")
        hashes = [item["concept_board_sha256"] for item in directions]
        require(len(set(hashes)) == 1, "A/B/C directions must reference the same displayed concept board hash")
        for direction in directions:
            sources = direction.get("source_directions")
            derived_from = direction.get("derived_from")
            require(
                (sources is None) == (derived_from is None),
                f"direction {direction['id']} merge provenance requires both source_directions and derived_from",
            )
            if sources is not None:
                require(len(sources) >= 2, f"direction {direction['id']} merge must cite at least two source directions")
        if checkpoint["phase"] in {"intake", "research"}:
            raise ValueError(f"{checkpoint['phase']} checkpoint must not contain premature design directions")

    def validate_direction_history() -> None:
        route = checkpoint["route"]
        if route == "existing-approved-master":
            for field in ("direction_sets", "direction_decision", "rejection_history", "derivation_history"):
                require(field not in checkpoint, f"existing-approved-master checkpoints must not contain {field}")
            return
        if "directions" not in checkpoint:
            return
        batches = checkpoint["direction_sets"]
        batch_ids = [item["batch_id"] for item in batches]
        require(len(batch_ids) == len(set(batch_ids)), "direction_sets batch_id values must be unique")
        require(batches[-1]["directions"] == checkpoint["directions"], "directions must mirror the latest direction batch")
        for batch in batches:
            profiles = batch["strategic_profiles"]
            require(
                [item["direction_id"] for item in profiles] == ["A", "B", "C"],
                f"direction batch {batch['batch_id']} strategic_profiles must be ordered exactly A, B, C",
            )
            computed_matrix = direction_differentiation_matrix(batch["directions"], profiles)
            recorded_matrix = batch["differentiation_matrix"]
            require(
                [item["pair"] for item in recorded_matrix] == [item["pair"] for item in computed_matrix],
                f"direction batch {batch['batch_id']} differentiation_matrix pair order must be A-B, A-C, B-C",
            )
            for computed, recorded in zip(computed_matrix, recorded_matrix):
                require(
                    len(computed["structured_distinct_dimensions"]) >= 2,
                    f"direction batch {batch['batch_id']} {computed['pair']} must differ in at least two controlled strategic axes; cloned directions are invalid",
                )
                require(
                    recorded["structured_distinct_dimensions"] == computed["structured_distinct_dimensions"],
                    f"direction batch {batch['batch_id']} {computed['pair']} structured differentiation evidence differs from its strategic profiles",
                )
                require(
                    recorded["distinct_dimensions"] == computed["distinct_dimensions"],
                    f"direction batch {batch['batch_id']} {computed['pair']} differentiation evidence differs from its directions",
                )
            semantic_review = batch["semantic_review"]
            reviewed_at = parse_timestamp(
                semantic_review["reviewed_at"],
                f"direction batch {batch['batch_id']} semantic_review.reviewed_at",
            )
            created_at = parse_timestamp(batch["created_at"], f"direction batch {batch['batch_id']} created_at")
            require(reviewed_at >= created_at, f"direction batch {batch['batch_id']} semantic review predates the reviewed batch")
            expected_input_hash = semantic_review_input_sha256(batch)
            require(
                semantic_review["review_input_sha256"] == expected_input_hash,
                f"direction batch {batch['batch_id']} semantic review input hash differs from its directions and strategy evidence",
            )
            require(
                semantic_review["assurance"] == "review-recorded"
                and semantic_review["identity_assurance"]
                == "declared-reviewer-not-cryptographically-verified",
                f"direction batch {batch['batch_id']} semantic review must not claim cryptographic reviewer identity",
            )
            pair_checks = semantic_review["pair_checks"]
            require(
                [item["pair"] for item in pair_checks] == ["A-B", "A-C", "B-C"],
                f"direction batch {batch['batch_id']} semantic review pair order must be A-B, A-C, B-C",
            )
            for pair_check in pair_checks:
                require(
                    pair_check["overlap"] == "low" and pair_check["verdict"] == "pass",
                    f"direction batch {batch['batch_id']} {pair_check['pair']} semantic overlap review must be low/pass before display or selection",
                )
            if verify_external_files:
                raw_artifact = Path(semantic_review["artifact_path"]).expanduser()
                require(raw_artifact.is_absolute(), f"direction batch {batch['batch_id']} semantic review artifact path must be absolute")
                require(
                    not is_prohibited_session_state_path(raw_artifact),
                    f"direction batch {batch['batch_id']} semantic review artifact must not use project .omx state",
                )
                artifact_path = raw_artifact.resolve()
                require(artifact_path.is_file(), f"direction batch {batch['batch_id']} semantic review artifact is missing")
                require(
                    sha256(artifact_path) == semantic_review["artifact_sha256"],
                    f"direction batch {batch['batch_id']} semantic review artifact hash differs",
                )
                artifact = load_json(artifact_path, "semantic review artifact")
                require(
                    artifact == semantic_review_artifact_payload(batch),
                    f"direction batch {batch['batch_id']} semantic review artifact content differs from the checkpoint",
                )
        batch_map = {item["batch_id"]: item for item in batches}
        rejections = checkpoint["rejection_history"]
        rejected_ids = [item["batch_id"] for item in rejections]
        require(len(rejected_ids) == len(set(rejected_ids)), "rejection_history must contain at most one record per batch")
        for rejection in rejections:
            batch = batch_map.get(rejection["batch_id"])
            require(batch is not None, "rejection_history cites an unknown direction batch")
            require(batch["status"] == "rejected", "rejection_history batch must be marked rejected")
            require(
                rejection["concept_board_sha256"] == batch["directions"][0]["concept_board_sha256"],
                "rejection_history concept board hash differs from its batch",
            )
        decision = checkpoint["direction_decision"]
        phase = checkpoint["phase"]
        if phase == "awaiting_direction_selection":
            require(decision is None, "awaiting_direction_selection must not pre-record a user decision")
            require(batches[-1]["status"] == "active", "awaiting direction batch must be active")
            return
        if decision is None:
            require(phase == "directions", f"{phase} requires a direction decision")
            return
        batch = batch_map.get(decision["batch_id"])
        require(batch is not None, "direction_decision cites an unknown direction batch")
        board_hash = batch["directions"][0]["concept_board_sha256"]
        require(
            decision["evidence"]["displayed_asset_hashes"] == {"concept_board": board_hash},
            "direction_decision evidence must preserve the selected batch concept board hash",
        )
        require(
            parse_timestamp(batch["semantic_review"]["reviewed_at"], "semantic review reviewed_at")
            <= parse_timestamp(decision["evidence"]["confirmed_at"], "direction decision confirmed_at"),
            "direction decision predates completion of the cited batch semantic review",
        )
        if decision["action"] == "reject_all":
            require(phase == "directions", "reject_all must return the checkpoint to directions")
            matching = [item for item in rejections if item["batch_id"] == decision["batch_id"]]
            require(len(matching) == 1, "reject_all requires a matching rejection_history record")
            require(matching[0]["reason"] == decision["reason"], "reject_all reason differs from rejection_history")
            require(
                matching[0]["source"] == decision["evidence"]["source"],
                "reject_all source differs from rejection_history",
            )
            require(
                matching[0]["rejected_at"] == decision["evidence"]["confirmed_at"],
                "reject_all confirmation time differs from rejection_history",
            )
            require(batch["status"] == "rejected", "reject_all batch must be marked rejected")
            return
        require(phase in POST_DIRECTION_PHASES, f"{decision['action']} decision is invalid during {phase}")
        require(batch["status"] == "selected", "selected or merged direction batch must be marked selected")
        require(decision["result_direction_id"] == checkpoint["selected_direction_id"], "direction decision result differs from selected_direction_id")
        if decision["action"] == "select":
            expected_source = {
                "batch_id": decision["batch_id"],
                "direction_id": checkpoint["selected_direction_id"],
            }
            require(decision["source_directions"] == [expected_source], "select decision source differs from selected direction")
        else:
            result = next(item for item in checkpoint["directions"] if item["id"] == checkpoint["selected_direction_id"])
            require(result.get("source_directions") == decision["source_directions"], "merged direction sources differ from the decision")
            require(result.get("derived_from") == decision["derived_from"], "merged direction provenance differs from the decision")
            result_ref = {"batch_id": decision["batch_id"], "direction_id": decision["result_direction_id"]}
            matching_derivations = [
                record for record in checkpoint["derivation_history"] if record["result_direction"] == result_ref
            ]
            require(len(matching_derivations) == 1, "merge decision requires exactly one matching derivation_history record")
            derivation = matching_derivations[0]
            require(
                derivation["source_directions"] == decision["source_directions"],
                "merge decision sources differ from derivation_history",
            )
            require(derivation["derived_from"] == decision["derived_from"], "merge decision provenance differs from derivation_history")

    def validate_derivations() -> None:
        if checkpoint["route"] == "existing-approved-master" or "directions" not in checkpoint:
            return
        batches = checkpoint["direction_sets"]
        batch_map = {item["batch_id"]: item for item in batches}
        batch_order = {item["batch_id"]: index for index, item in enumerate(batches)}
        records = checkpoint.get("derivation_history", [])
        result_refs: set[tuple[str, str]] = set()
        for index, record in enumerate(records):
            parse_timestamp(record["requested_at"], f"derivation_history[{index}].requested_at")
            result_ref = record["result_direction"]
            result_key = (result_ref["batch_id"], result_ref["direction_id"])
            require(result_key not in result_refs, "derivation_history must contain at most one record per result direction")
            result_refs.add(result_key)
            result_batch = batch_map.get(result_ref["batch_id"])
            require(result_batch is not None, "derivation result cites an unknown batch")
            result = next(
                (item for item in result_batch["directions"] if item["id"] == result_ref["direction_id"]),
                None,
            )
            require(result is not None, "derivation result cites an unknown direction")
            source_refs: list[dict[str, str]] = []
            for source_ref in record["source_directions"]:
                source_key = (source_ref["batch_id"], source_ref["direction_id"])
                require(source_key != result_key, "derivation source cannot reference its own result")
                source_batch = batch_map.get(source_ref["batch_id"])
                require(source_batch is not None, "derivation source cites an unknown batch")
                require(
                    any(item["id"] == source_ref["direction_id"] for item in source_batch["directions"]),
                    "derivation source cites an unknown direction",
                )
                require(
                    batch_order[source_ref["batch_id"]] < batch_order[result_ref["batch_id"]],
                    "derivation result must be in a later batch than every source direction",
                )
                source_refs.append(source_ref)
            require(result.get("source_directions") == source_refs, "derived result source refs differ from derivation_history")
            require(result.get("derived_from") == record["derived_from"], "derived result explanation differs from derivation_history")
        for batch in batches:
            for direction in batch["directions"]:
                key = (batch["batch_id"], direction["id"])
                if direction.get("source_directions") is not None:
                    require(key in result_refs, "derived direction is missing a batch-qualified derivation_history record")

    def validate_coverage_revisions() -> None:
        revisions = checkpoint.get("coverage_revisions", [])
        for index, revision in enumerate(revisions):
            parse_timestamp(revision["revised_at"], f"coverage_revisions[{index}].revised_at")
            require(
                revision["previous"]["status"] in {"known", "not_applicable"},
                f"coverage_revisions[{index}] may revise only a terminal known/not_applicable fact",
            )
            require(
                revision["replacement"]["status"] in {"known", "not_applicable"},
                f"coverage_revisions[{index}] replacement must remain known/not_applicable",
            )

    def validate_external_data() -> None:
        external_data = checkpoint["external_data"]
        classification = external_data["classification"]
        authorization = external_data["authorization"]
        history = external_data["authorization_history"]
        for index, item in enumerate(history):
            parse_timestamp(item["confirmed_at"], f"external_data.authorization_history[{index}].confirmed_at")
        require(
            len({canonical_sha256(item) for item in history}) == len(history),
            "external data authorization_history must not contain duplicate records",
        )
        for previous_item, current_item in zip(history, history[1:]):
            require(
                parse_timestamp(current_item["confirmed_at"], "external_data authorization confirmed_at")
                >= parse_timestamp(previous_item["confirmed_at"], "external_data authorization confirmed_at"),
                "external data authorization_history must be chronological",
            )
        if authorization is None:
            require(classification == "local-only", "external data without explicit authorization must remain local-only")
            return
        require(classification in {"public", "sanitized"}, "local-only external data must not carry an authorization")
        parse_timestamp(authorization["confirmed_at"], "external data authorization confirmed_at")
        require(bool(history), "public or sanitized external data requires authorization_history")
        require(history[-1] == authorization, "external data authorization must equal the latest authorization_history record")
        if classification == "sanitized":
            require(bool(external_data["sanitization_summary"]), "sanitized external data requires a sanitization summary")

    def validate_route_fields() -> None:
        route = checkpoint["route"]
        phase = checkpoint["phase"]
        selected = checkpoint.get("selected_direction_id")
        if route in NEW_BRAND_ROUTES and phase in POST_DIRECTION_PHASES:
            direction_ids = {item["id"] for item in checkpoint["directions"]}
            require(selected in direction_ids, "selected_direction_id must belong to directions")
        if route == "existing-approved-master":
            require("directions" not in checkpoint, "existing-approved-master checkpoints must not carry design directions")
            require(selected in {None}, "existing-approved-master checkpoints must not select a design direction")
        elif phase in {"intake", "research"}:
            require(selected in {None}, f"{phase} checkpoint must not select a design direction")

    def validate_pending_gate() -> None:
        phase = checkpoint["phase"]
        pending = checkpoint["gates"]["pending"]
        expected = AWAITING_GATE_TYPES.get(phase)
        if expected is None:
            require(pending is None, f"gates.pending must be null during {phase}")
            return
        require(pending is not None, f"{phase} requires a pending gate")
        require(pending["type"] == expected, f"{phase} requires pending gate type {expected}")
        parse_timestamp(pending["displayed_at"], f"{expected} gate displayed_at")
        if expected == "direction-selection":
            board_hash = checkpoint["directions"][0]["concept_board_sha256"]
            require(
                pending["target_id"] == checkpoint["direction_sets"][-1]["batch_id"],
                "direction-selection gate target_id must equal the displayed batch_id",
            )
            require(
                pending["displayed_asset_hashes"] == {"concept_board": board_hash},
                "direction-selection gate must display the recorded concept board hash",
            )
            require(
                set(pending["displayed_asset_paths"]) == {"concept_board"},
                "direction-selection gate must record only the displayed concept-board path",
            )
            require(
                parse_timestamp(checkpoint["direction_sets"][-1]["semantic_review"]["reviewed_at"], "semantic review reviewed_at")
                <= parse_timestamp(pending["displayed_at"], "direction-selection displayed_at"),
                "direction-selection concept board was displayed before its semantic review completed",
            )
            if verify_external_files:
                validate_real_direction_evidence(pending, board_hash)
        else:
            pending_master = checkpoint["pending_master"]
            require(
                pending["displayed_asset_hashes"] == master_hashes(pending_master),
                f"{expected} gate displayed hashes must match pending_master",
            )
            require(
                pending["displayed_asset_paths"].get("approval_board") == pending_master["displayed_file_path"],
                f"{expected} gate approval-board path must match pending_master.displayed_file_path",
            )
            require(
                set(pending["displayed_asset_paths"]) == {"approval_board"},
                f"{expected} gate must record only the approval-board path",
            )
            require(pending["displayed_at"] == pending_master["displayed_at"], f"{expected} gate displayed_at differs from pending_master")

    def validate_confirmations() -> None:
        route = checkpoint["route"]
        phase = checkpoint["phase"]
        selected = checkpoint.get("selected_direction_id")
        confirmations = checkpoint["gates"]["confirmations"]
        for confirmation_item in confirmations:
            parse_timestamp(confirmation_item["confirmed_at"], "gate confirmation confirmed_at")
        if route in NEW_BRAND_ROUTES:
            expected_types = (
                {"direction-selection", "master-lock"}
                if phase in MASTER_PHASES
                else {"direction-selection"}
                if phase in POST_DIRECTION_PHASES
                else set()
            )
        else:
            expected_types = {"existing-master-confirmation"} if phase in MASTER_PHASES else set()
        actual_types = [item["type"] for item in confirmations]
        require(
            len(actual_types) == len(set(actual_types)),
            "gate confirmations must contain at most one record per gate type",
        )
        require(set(actual_types) == expected_types, f"{phase} requires gate confirmation types {sorted(expected_types)}")
        if route in NEW_BRAND_ROUTES and phase in POST_DIRECTION_PHASES:
            confirmation = confirmation_for(checkpoint, "direction-selection")
            require(confirmation is not None, "selected direction requires a recorded user confirmation")
            require(confirmation["target_id"] == selected, "direction confirmation target must match selected_direction_id")
            board_hash = next(item["concept_board_sha256"] for item in checkpoint["directions"] if item["id"] == selected)
            require(
                confirmation["displayed_asset_hashes"] == {"concept_board": board_hash},
                "direction confirmation must preserve the displayed concept board hash",
            )
            decision = checkpoint["direction_decision"]
            require(decision is not None and decision["action"] in {"select", "merge"}, "direction confirmation requires a select or merge decision")
            require(
                {"source": confirmation["source"], "confirmed_at": confirmation["confirmed_at"], "displayed_asset_hashes": confirmation["displayed_asset_hashes"]}
                == decision["evidence"],
                "direction confirmation differs from direction_decision evidence",
            )
        if phase in MASTER_PHASES:
            gate_type = "existing-master-confirmation" if route == "existing-approved-master" else "master-lock"
            confirmation = confirmation_for(checkpoint, gate_type)
            require(confirmation is not None, "locked master requires a recorded user confirmation")
            require(
                confirmation["displayed_asset_hashes"] == master_hashes(checkpoint["locked_master"]),
                "master confirmation displayed hashes must match locked_master",
            )

    def validate_master() -> None:
        phase = checkpoint["phase"]
        master_candidate_phases = {"awaiting_master_lock", "awaiting_existing_master_confirmation", *MASTER_PHASES}
        if phase not in master_candidate_phases:
            require(checkpoint.get("pending_master") is None, f"{phase} checkpoint must not contain a pending master")
            require(checkpoint.get("locked_master") is None, f"{phase} checkpoint must not contain a locked master")
            return
        if phase not in MASTER_PHASES:
            require(checkpoint.get("locked_master") is None, f"{phase} checkpoint must not contain a locked master")
            return
        pending = checkpoint["pending_master"]
        locked = checkpoint["locked_master"]
        for field in pending:
            require(locked[field] == pending[field], f"locked_master.{field} differs from the user-displayed pending_master")

    for validator in (
        validate_intake_readiness,
        validate_coverage_revisions,
        validate_external_data,
        validate_directions,
        validate_direction_history,
        validate_derivations,
        validate_route_fields,
        validate_pending_gate,
        validate_confirmations,
        validate_master,
    ):
        check(validator)
    return errors


def validate_snapshot(checkpoint: dict[str, Any], *, verify_external_files: bool = True) -> list[str]:
    errors = prohibited_nested_evidence_paths(checkpoint)
    errors.extend(schema_errors(checkpoint))
    if not errors:
        errors.extend(validate_semantics(checkpoint, verify_external_files=verify_external_files))
    return errors


def validate_transition(
    previous: dict[str, Any],
    current: dict[str, Any],
    *,
    verify_external_files: bool = True,
) -> list[str]:
    errors: list[str] = []
    for field in ("schema_version", "brand_id", "route", "session_scope"):
        if previous.get(field) != current.get(field):
            errors.append(f"transition cannot change {field}")
    route = current.get("route")
    previous_phase = previous.get("phase")
    current_phase = current.get("phase")
    allowed = ALLOWED_TRANSITIONS.get(str(route), {}).get(str(previous_phase), set())
    if current_phase not in allowed:
        errors.append(f"illegal phase transition for {route}: {previous_phase} -> {current_phase}")
    previous_revisions = previous.get("coverage_revisions", [])
    current_revisions = current.get("coverage_revisions", [])
    revisions_append_only = current_revisions[: len(previous_revisions)] == previous_revisions
    new_revisions = current_revisions[len(previous_revisions) :] if revisions_append_only else []
    if not revisions_append_only:
        errors.append("coverage_revisions is append-only")
    if (
        previous_phase != "intake"
        and previous.get("intake_readiness") != current.get("intake_readiness")
        and not new_revisions
    ):
        errors.append("intake_readiness is immutable after leaving intake unless an explicit coverage revision is appended")
    if previous_phase == "intake" and current_phase != "intake":
        readiness = current.get("intake_readiness", {})
        if not readiness.get("ready") or float(readiness.get("ambiguity_score", 1)) >= 0.20:
            errors.append("cannot leave intake until readiness is true and ambiguity_score is below 0.20")

    def confidence(record: dict[str, Any]) -> float:
        value = record.get("confidence")
        return -1.0 if value is None else float(value)

    allowed_coverage_transitions = {
        "unknown": {"unknown", "inferred", "known", "not_applicable"},
        "inferred": {"inferred", "known"},
        "known": {"known", "not_applicable"},
        "not_applicable": {"not_applicable", "known"},
    }
    new_revisions_by_dimension: dict[str, list[dict[str, Any]]] = {}
    for revision in new_revisions:
        new_revisions_by_dimension.setdefault(str(revision.get("dimension")), []).append(revision)
    revised_dimensions: set[str] = set()
    for dimension, previous_record in previous.get("coverage_ledger", {}).items():
        current_record = current.get("coverage_ledger", {}).get(dimension, {})
        previous_status = previous_record.get("status")
        current_status = current_record.get("status")
        if current_status not in allowed_coverage_transitions.get(str(previous_status), set()):
            errors.append(f"coverage_ledger.{dimension} has a non-monotonic status transition")
            continue
        if previous_status in {"known", "not_applicable"}:
            if current_record != previous_record:
                matching_revisions = new_revisions_by_dimension.get(dimension, [])
                if len(matching_revisions) != 1:
                    errors.append(
                        f"coverage_ledger.{dimension} terminal rewrite requires exactly one append-only explicit revision"
                    )
                else:
                    revision = matching_revisions[0]
                    revised_dimensions.add(dimension)
                    if revision.get("previous") != previous_record:
                        errors.append(f"coverage_revisions for {dimension} must preserve the exact previous terminal record")
                    if revision.get("replacement") != current_record:
                        errors.append(f"coverage_revisions for {dimension} replacement must equal the current ledger record")
                    try:
                        if parse_timestamp(revision["revised_at"], f"coverage revision {dimension} revised_at") < parse_timestamp(
                            previous["intake_readiness"]["assessed_at"],
                            "previous intake_readiness.assessed_at",
                        ):
                            errors.append(f"coverage revision {dimension} predates the prior readiness assessment")
                    except (KeyError, TypeError, ValueError) as exc:
                        errors.append(str(exc))
            continue
        if current_status == previous_status:
            if current_record.get("value") != previous_record.get("value"):
                errors.append(f"coverage_ledger.{dimension}.value cannot change without a status transition")
            previous_confidence = confidence(previous_record)
            current_confidence = confidence(current_record)
            if current_confidence < previous_confidence:
                errors.append(f"coverage_ledger.{dimension}.confidence cannot decrease")
            previous_evidence = previous_record.get("evidence")
            current_evidence = current_record.get("evidence")
            if previous_evidence is not None and current_evidence is None:
                errors.append(f"coverage_ledger.{dimension}.evidence cannot be removed")
            changed = current_record != previous_record
            improved = (
                (previous_evidence is None and current_evidence is not None)
                or current_confidence > previous_confidence
            )
            if changed and not improved:
                errors.append(f"coverage_ledger.{dimension} same-status edit must improve evidence or confidence")
    spurious_revisions = set(new_revisions_by_dimension) - revised_dimensions
    if spurious_revisions:
        errors.append(
            "coverage_revisions contains records without a matching terminal ledger replacement: "
            + ", ".join(sorted(spurious_revisions))
        )
    if new_revisions:
        revised_at = max(
            parse_timestamp(item["revised_at"], "coverage revision revised_at")
            for item in new_revisions
            if isinstance(item, dict) and "revised_at" in item
        )
        try:
            if parse_timestamp(current["intake_readiness"]["assessed_at"], "current intake_readiness.assessed_at") < revised_at:
                errors.append("recomputed intake_readiness.assessed_at must not predate the latest coverage revision")
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(str(exc))

    previous_external = previous.get("external_data", {})
    current_external = current.get("external_data", {})
    previous_history = previous_external.get("authorization_history", [])
    current_history = current_external.get("authorization_history", [])
    if current_history[: len(previous_history)] != previous_history:
        errors.append("external_data.authorization_history is append-only")
    elif current_external != previous_external:
        if current_external.get("classification") == "local-only":
            if current_history != previous_history:
                errors.append("tightening external_data to local-only must preserve authorization_history unchanged")
        else:
            if len(current_history) != len(previous_history) + 1:
                errors.append("external_data relaxation requires exactly one new explicit authorization")
            elif current_external.get("authorization") != current_history[-1]:
                errors.append("external_data relaxation must use the new authorization_history record")
            elif current_history[-1] in previous_history:
                errors.append("external_data relaxation authorization must be new")
            elif previous_history:
                try:
                    require(
                        parse_timestamp(current_history[-1]["confirmed_at"], "external_data authorization confirmed_at")
                        >= parse_timestamp(previous_history[-1]["confirmed_at"], "external_data authorization confirmed_at"),
                        "external_data relaxation authorization predates the prior authorization",
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    errors.append(str(exc))

    previous_sets = previous.get("direction_sets", [])
    current_sets = current.get("direction_sets", [])
    if len(current_sets) < len(previous_sets):
        errors.append("direction_sets is append-only")
    else:
        allowed_status_changes = {
            "active": {"active", "selected", "rejected", "superseded"},
            "selected": {"selected"},
            "rejected": {"rejected"},
            "superseded": {"superseded"},
        }
        for index, prior in enumerate(previous_sets):
            now = current_sets[index]
            for field in (
                "batch_id",
                "created_at",
                "directions",
                "strategic_profiles",
                "differentiation_matrix",
                "semantic_review",
            ):
                if prior.get(field) != now.get(field):
                    errors.append(f"direction_sets[{index}].{field} is immutable")
            if now.get("status") not in allowed_status_changes.get(str(prior.get("status")), set()):
                errors.append(f"direction_sets[{index}].status has an illegal rewrite")
    for field in ("rejection_history", "derivation_history"):
        prior_items = previous.get(field, [])
        current_items = current.get(field, [])
        if current_items[: len(prior_items)] != prior_items:
            errors.append(f"{field} is append-only")
    prior_confirmations = previous.get("gates", {}).get("confirmations", [])
    current_confirmations = current.get("gates", {}).get("confirmations", [])
    if current_confirmations[: len(prior_confirmations)] != prior_confirmations:
        errors.append("gate confirmations are append-only")
    if previous_phase in MASTER_PHASES:
        for field in ("pending_master", "locked_master"):
            if previous.get(field) != current.get(field):
                errors.append(f"{field} is immutable after master_locked")
    if (
        previous_phase in POST_DIRECTION_PHASES
        and current_phase != "directions"
        and previous.get("selected_direction_id") != current.get("selected_direction_id")
    ):
        errors.append("selected_direction_id cannot change after direction selection; return to directions first")
    if previous_phase == "awaiting_direction_selection" and current_phase == "direction_selected":
        try:
            pending_gate = previous["gates"]["pending"]
            decision = current["direction_decision"]
            confirmation = confirmation_for(current, "direction-selection")
            require(pending_gate["type"] == "direction-selection", "previous checkpoint is missing the direction-selection gate")
            require(decision["batch_id"] == pending_gate["target_id"], "direction decision batch differs from the displayed pending gate")
            require(current["direction_sets"][-1] == previous["direction_sets"][-1] | {"status": "selected"}, "selected direction batch differs from the displayed batch")
            require(confirmation is not None, "direction selection transition requires confirmation")
            require(
                confirmation["displayed_asset_hashes"] == pending_gate["displayed_asset_hashes"],
                "direction confirmation hashes differ from the displayed pending gate",
            )
            require(confirmation["target_id"] == current["selected_direction_id"], "direction confirmation target differs from selected direction")
            require(
                parse_timestamp(confirmation["confirmed_at"], "direction confirmation confirmed_at")
                >= parse_timestamp(pending_gate["displayed_at"], "direction-selection gate displayed_at"),
                "direction confirmation predates concept-board display",
            )
            if verify_external_files:
                validate_real_direction_evidence(pending_gate, pending_gate["displayed_asset_hashes"]["concept_board"])
        except (KeyError, OSError, TypeError, ValueError) as exc:
            errors.append(str(exc))
    if previous_phase == "awaiting_direction_selection" and current_phase == "directions":
        try:
            pending_gate = previous["gates"]["pending"]
            decision = current["direction_decision"]
            require(pending_gate["type"] == "direction-selection", "previous checkpoint is missing the direction-selection gate")
            require(decision["action"] == "reject_all", "returning from direction selection requires reject_all")
            require(decision["batch_id"] == pending_gate["target_id"], "reject_all batch differs from the displayed pending gate")
            require(
                decision["evidence"]["displayed_asset_hashes"] == pending_gate["displayed_asset_hashes"],
                "reject_all evidence hashes differ from the displayed pending gate",
            )
            require(
                parse_timestamp(decision["evidence"]["confirmed_at"], "reject_all confirmed_at")
                >= parse_timestamp(pending_gate["displayed_at"], "direction-selection gate displayed_at"),
                "reject_all confirmation predates concept-board display",
            )
            require(current["gates"]["pending"] is None, "reject_all must clear the pending direction-selection gate")
            require(
                current["direction_sets"][-1] == previous["direction_sets"][-1] | {"status": "rejected"},
                "rejected direction batch differs from the displayed batch",
            )
            matching = [item for item in current["rejection_history"] if item["batch_id"] == decision["batch_id"]]
            require(len(matching) == 1, "reject_all requires exactly one matching rejection record")
            require(matching[0]["reason"] == decision["reason"], "reject_all reason differs from rejection record")
            require(matching[0]["source"] == decision["evidence"]["source"], "reject_all source differs from rejection record")
            require(
                matching[0]["rejected_at"] == decision["evidence"]["confirmed_at"],
                "reject_all time differs from rejection record",
            )
            require(
                matching[0]["concept_board_sha256"] == pending_gate["displayed_asset_hashes"]["concept_board"],
                "reject_all rejection record hash differs from displayed concept board",
            )
            if verify_external_files:
                validate_real_direction_evidence(pending_gate, pending_gate["displayed_asset_hashes"]["concept_board"])
        except (KeyError, OSError, TypeError, ValueError) as exc:
            errors.append(str(exc))
    if previous_phase in {"awaiting_master_lock", "awaiting_existing_master_confirmation"} and current_phase == "master_locked":
        try:
            master = previous["pending_master"]
            require(current["pending_master"] == master, "current pending_master differs from the user-displayed pending master")
            require(
                current["locked_master"] == {**master, "confirmed_by_user": True},
                "locked_master differs from the user-displayed pending master",
            )
            gate_type = "existing-master-confirmation" if route == "existing-approved-master" else "master-lock"
            confirmation = confirmation_for(current, gate_type)
            require(confirmation is not None, "master lock transition requires confirmation")
            require(confirmation["target_id"] == previous["gates"]["pending"]["target_id"], "master confirmation target differs from pending gate")
            confirmed_at = parse_timestamp(confirmation["confirmed_at"], "master confirmation confirmed_at")
            displayed_at = parse_timestamp(master["displayed_at"], "master displayed_at")
            require(confirmed_at >= displayed_at, "master confirmation predates approval-board display")
            if verify_external_files:
                validate_real_master_evidence(master)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            errors.append(str(exc))
    return errors


def verify(checkpoint_path: Path, previous_path: Path | None, snapshot_only: bool) -> tuple[dict[str, Any], int]:
    prohibited_inputs = [
        label
        for label, path in (("checkpoint", checkpoint_path), ("previous checkpoint", previous_path))
        if path is not None and is_prohibited_session_state_path(path)
    ]
    if prohibited_inputs:
        errors = [
            f"{label} path must not be stored in project .omx/state or .omx/ultragoal"
            for label in prohibited_inputs
        ]
        return (
            {
                "report_schema_version": 1,
                "status": "error",
                "checkpoint": str(checkpoint_path.expanduser().resolve(strict=False)),
                "transition": {"status": "rejected-storage", "from": None, "to": None},
                "errors": errors,
            },
            2,
        )
    checkpoint = load_json(checkpoint_path, "checkpoint")
    errors = validate_snapshot(checkpoint)
    transition: dict[str, Any]
    if previous_path is not None:
        previous = load_json(previous_path, "previous checkpoint")
        previous_errors = validate_snapshot(previous)
        errors.extend(f"previous checkpoint: {error}" for error in previous_errors)
        if not previous_errors:
            errors.extend(validate_transition(previous, checkpoint))
        transition = {"status": "checked", "from": previous.get("phase"), "to": checkpoint.get("phase")}
    elif checkpoint.get("phase") == "intake":
        transition = {"status": "initial", "from": None, "to": "intake"}
    elif snapshot_only:
        transition = {"status": "snapshot-only", "from": None, "to": checkpoint.get("phase")}
        if checkpoint.get("phase") in MASTER_PHASES:
            try:
                validate_real_master_evidence(checkpoint["locked_master"])
            except (KeyError, OSError, TypeError, ValueError) as exc:
                errors.append(str(exc))
    else:
        errors.append("non-intake checkpoint requires --previous; use --snapshot-only only for recovery validation")
        transition = {"status": "missing-previous", "from": None, "to": checkpoint.get("phase")}

    result = {
        "report_schema_version": 1,
        "status": "error" if errors else "ok",
        "checkpoint_schema_version": checkpoint.get("schema_version"),
        "checkpoint": str(checkpoint_path.expanduser().resolve(strict=False)),
        "brand_id": checkpoint.get("brand_id"),
        "route": checkpoint.get("route"),
        "phase": checkpoint.get("phase"),
        "transition": transition,
        "errors": errors,
    }
    return result, 2 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument(
        "--snapshot-only",
        action="store_true",
        help="Validate a recovered non-intake snapshot without asserting its preceding transition.",
    )
    args = parser.parse_args()
    if args.previous is not None and args.snapshot_only:
        result = {
            "report_schema_version": 1,
            "status": "error",
            "errors": ["--previous and --snapshot-only are mutually exclusive"],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    try:
        result, exit_code = verify(args.checkpoint, args.previous, args.snapshot_only)
    except Exception as exc:
        result = {"report_schema_version": 1, "status": "error", "errors": [str(exc)]}
        exit_code = 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
