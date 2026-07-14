#!/usr/bin/env python3
"""Validate a session routing audit without overstating what its producer proves."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


ASSETS_ROOT = Path(__file__).resolve().parents[1] / "assets"
SCHEMA_PATH = ASSETS_ROOT / "routing-audit-schema.json"
LIMITATION = (
    "This validator checks the supplied orchestrator event log or self-report and its internal counters. "
    "It does not independently observe the network and cannot prove the absence of activity omitted by the producer."
)
PUBLIC_DATA_CATEGORIES = {
    "public-reference",
    "public-brand-asset",
    "public-competitor-reference",
}
SANITIZED_DATA_CATEGORIES = {
    "sanitized-brand-brief",
    "sanitized-design-requirement",
    "sanitized-concept-prompt",
    "sanitized-direction-summary",
}
BRAND_DATA_CATEGORIES = {"public-brand-asset", *SANITIZED_DATA_CATEGORIES}


def load_json(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("routing audit must be a JSON object")
    return document


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_audit(
    document: dict[str, Any],
    *,
    expected_checkpoint_sha256: str,
    expected_session_id: str,
    expected_session_nonce: str,
    expected_data_classification: str,
) -> dict[str, Any]:
    schema = load_json(SCHEMA_PATH)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = [
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in sorted(validator.iter_errors(document), key=lambda item: list(item.absolute_path))
    ]
    if errors:
        return {
            "schema_version": 1,
            "status": "invalid",
            "assurance": "schema-and-semantics-not-satisfied",
            "errors": errors,
            "limitations": [LIMITATION],
        }

    source = document["source"]
    session = document["session"]
    policy = document["routing_policy"]
    counters = document["counters"]
    events = document["events"]
    assertions = document["assertions"]

    if document["checkpoint_sha256"] != expected_checkpoint_sha256:
        errors.append("checkpoint_sha256 differs from the expected checkpoint file")
    if session["id"] != expected_session_id:
        errors.append("session.id differs from the expected checkpoint session")
    if document["session_nonce"] != expected_session_nonce:
        errors.append("session_nonce differs from the expected session nonce")
    if document["data_classification"] != expected_data_classification:
        errors.append("data_classification differs from the expected checkpoint classification")

    if parse_time(session["ended_at"]) < parse_time(session["started_at"]):
        errors.append("session.ended_at must not precede session.started_at")
    if not source["sequence_complete"]:
        errors.append("source.sequence_complete must be true before the supplied sequence can satisfy this contract")

    dispatched_external = [
        event for event in events if event["boundary"] == "external" and event["dispatch_status"] == "dispatched"
    ]
    external_dispatches = [event for event in dispatched_external if event["action"] == "dispatch"]
    denied_external = [
        event for event in events if event["boundary"] == "external" and event["decision"] == "denied"
    ]
    if counters["external_events"] != len(dispatched_external):
        errors.append("counters.external_events does not match dispatched external events in events[]")
    if counters["external_dispatches"] != len(external_dispatches):
        errors.append("counters.external_dispatches does not match external action=dispatch events")
    if counters["denied_external_attempts"] != len(denied_external):
        errors.append("counters.denied_external_attempts does not match denied external events")
    if any(event["decision"] == "denied" and event["dispatch_status"] != "not-dispatched" for event in events):
        errors.append("a denied event must have dispatch_status=not-dispatched")
    if any(event["boundary"] == "external" and event["decision"] == "allowed" for event in events):
        allowed_routes = set(policy["allowed_external_routes"])
        if any(
            event["route"] not in allowed_routes
            for event in events
            if event["boundary"] == "external" and event["decision"] == "allowed"
        ):
            errors.append("an allowed external event names a route outside routing_policy.allowed_external_routes")

    if assertions["project_state_used"]:
        errors.append("all routing classifications require assertions.project_state_used=false")

    classification = document["data_classification"]
    for index, event in enumerate(dispatched_external):
        categories = set(event.get("data_categories", []))
        payload_classification = event.get("payload_classification")
        if classification == "public":
            if payload_classification != "public" or not categories.issubset(PUBLIC_DATA_CATEGORIES):
                errors.append(
                    f"dispatched external event {index} for public data must contain only public payload/categories"
                )
        elif classification == "sanitized":
            allowed_categories = PUBLIC_DATA_CATEGORIES | SANITIZED_DATA_CATEGORIES
            if payload_classification not in {"public", "sanitized"} or not categories.issubset(allowed_categories):
                errors.append(
                    f"dispatched external event {index} for sanitized data contains a raw or unapproved payload/category"
                )
            if categories & SANITIZED_DATA_CATEGORIES:
                proof = event.get("sanitization_proof_sha256")
                if payload_classification != "sanitized" or not isinstance(proof, str) or len(proof) != 64:
                    errors.append(
                        f"dispatched external event {index} with sanitized brand data requires payload_classification=sanitized and sanitization_proof_sha256"
                    )
        if not categories:
            errors.append(f"dispatched external event {index} must declare at least one approved data category")

    observed_brand_data_sent = any(
        set(event.get("data_categories", [])) & BRAND_DATA_CATEGORIES for event in dispatched_external
    )
    if assertions["brand_data_sent_external"] != observed_brand_data_sent:
        errors.append("assertions.brand_data_sent_external does not match dispatched external data categories")

    if classification == "local-only":
        if policy["mode"] != "deny-by-default":
            errors.append("local-only data requires routing_policy.mode=deny-by-default")
        if policy["allowed_external_routes"]:
            errors.append("local-only data requires allowed_external_routes=[]")
        if counters["external_events"] != 0 or counters["external_dispatches"] != 0:
            errors.append("local-only data requires external_events=0 and external_dispatches=0")
        if assertions["brand_data_sent_external"]:
            errors.append("local-only data requires assertions.brand_data_sent_external=false")

    assurance = (
        "orchestrator-event-log-contract-validated"
        if source["kind"] == "orchestrator-event-log"
        else "self-report-contract-validated"
    )
    return {
        "schema_version": 1,
        "status": "valid" if not errors else "invalid",
        "assurance": assurance if not errors else "schema-valid-but-semantics-not-satisfied",
        "source_kind": source["kind"],
        "data_classification": document["data_classification"],
        "errors": errors,
        "limitations": [LIMITATION],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path, help="Routing audit JSON to validate")
    parser.add_argument(
        "--expected-checkpoint",
        type=Path,
        required=True,
        help="Exact session checkpoint file whose SHA-256, session id, and classification must match the audit",
    )
    parser.add_argument(
        "--expected-session-nonce",
        required=True,
        help="Unpredictable session nonce recorded when the routing audit starts",
    )
    parser.add_argument("--report", type=Path, help="Optional path for the validation result")
    args = parser.parse_args()
    try:
        checkpoint_path = args.expected_checkpoint.expanduser().resolve()
        checkpoint = load_json(checkpoint_path)
        session_id = checkpoint["session_scope"]["session_id"]
        data_classification = checkpoint["external_data"]["classification"]
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("expected checkpoint must contain a non-empty session_scope.session_id")
        if not isinstance(data_classification, str) or not data_classification:
            raise ValueError("expected checkpoint must contain external_data.classification")
        report = validate_audit(
            load_json(args.audit),
            expected_checkpoint_sha256=sha256(checkpoint_path),
            expected_session_id=session_id,
            expected_session_nonce=args.expected_session_nonce,
            expected_data_classification=data_classification,
        )
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        report = {
            "schema_version": 1,
            "status": "invalid",
            "assurance": "input-not-readable",
            "errors": [str(exc)],
            "limitations": [LIMITATION],
        }
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0 if report["status"] == "valid" else 2


if __name__ == "__main__":
    raise SystemExit(main())
