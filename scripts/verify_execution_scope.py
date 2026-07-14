#!/usr/bin/env python3
"""Validate baseline scope reports or prove strict scope with complete snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def resolved_absolute(value: str, field: str) -> Path:
    path = Path(value).expanduser()
    require(path.is_absolute(), f"{field} must be absolute: {value}")
    lexical = Path(os.path.abspath(os.fspath(path)))
    physical = lexical.resolve(strict=False)
    require(
        not contains_project_state(lexical) and not contains_project_state(physical),
        f"{field} must not lexically or physically reference project .omx state: {value}",
    )
    return physical


def contains_project_state(path: Path) -> bool:
    parts = path.parts
    return any(
        part == ".omx" and index + 1 < len(parts) and parts[index + 1] in {"state", "ultragoal"}
        for index, part in enumerate(parts)
    )


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contains(path: Path, candidate: Path) -> bool:
    return candidate == path or candidate.is_relative_to(path)


def load_and_validate(path: Path, schema_name: str) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    schema_path = Path(__file__).resolve().parents[1] / "assets" / schema_name
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(payload), key=lambda error: list(error.path))
    require(not errors, f"{path.name} schema invalid: {errors[0].message if errors else ''}")
    return payload


def snapshot_map(snapshot: dict[str, Any]) -> dict[tuple[str, str], dict[str, tuple[Any, ...]]]:
    result: dict[tuple[str, str], dict[str, tuple[Any, ...]]] = {}
    for root in snapshot["roots"]:
        identity = (root["kind"], str(resolved_absolute(root["path"], "snapshot root")))
        require(identity not in result, f"snapshot contains duplicate root: {identity}")
        entries: dict[str, tuple[Any, ...]] = {}
        for item in root["entries"]:
            relative = item["path"]
            require(relative not in entries, f"snapshot contains duplicate entry: {identity} {relative}")
            entries[relative] = (
                item["type"],
                item["mode"],
                item.get("size"),
                item.get("sha256"),
                item.get("link_target"),
            )
        result[identity] = entries
    return result


def strict_snapshot_diff(
    report: dict[str, Any],
    artifacts: dict[str, Path],
    roots: list[Path],
    protected: list[Path],
) -> list[Path]:
    before = load_and_validate(artifacts["before-snapshot"], "execution-snapshot-schema.json")
    after = load_and_validate(artifacts["after-snapshot"], "execution-snapshot-schema.json")
    require(before["capture_phase"] == "before", "before snapshot has the wrong capture_phase")
    require(after["capture_phase"] == "after", "after snapshot has the wrong capture_phase")
    before_time = datetime.fromisoformat(before["captured_at"].replace("Z", "+00:00"))
    after_time = datetime.fromisoformat(after["captured_at"].replace("Z", "+00:00"))
    require(before_time.tzinfo is not None and after_time.tzinfo is not None, "snapshot captured_at must include a timezone")
    require(after_time >= before_time, "after snapshot captured_at predates the before snapshot")
    require(before["session_nonce"] == report["session_nonce"] == after["session_nonce"], "snapshot session nonce mismatch")
    before_map = snapshot_map(before)
    after_map = snapshot_map(after)
    require(set(before_map) == set(after_map), "before and after snapshot roots differ")
    expected = {("authorized", str(path)) for path in roots} | {("protected", str(path)) for path in protected}
    require(set(before_map) == expected, "snapshot roots differ from trusted scope roots")
    changed: list[Path] = []
    for identity, before_entries in before_map.items():
        _, root_text = identity
        after_entries = after_map[identity]
        root_path = Path(root_text)
        for relative in sorted(set(before_entries) | set(after_entries)):
            if before_entries.get(relative) != after_entries.get(relative):
                changed.append(root_path if relative == "." else (root_path / relative).resolve(strict=False))
    return sorted(set(changed), key=str)


def validate(report_path: Path, trusted_protected_roots: list[Path]) -> dict[str, Any]:
    report_path = resolved_absolute(os.path.abspath(os.fspath(report_path.expanduser())), "scope report")
    report = load_and_validate(report_path, "execution-scope-report-schema.json")

    roots = [resolved_absolute(value, "authorized_write_roots") for value in report["authorized_write_roots"]]
    require(len(roots) == len(set(roots)), "authorized_write_roots collapse to duplicate resolved paths")
    forbidden_broad_roots = {Path(path.anchor) for path in roots}
    forbidden_broad_roots.add(Path.home().resolve())
    require(not any(root in forbidden_broad_roots for root in roots), "authorized write root is too broad")
    require(not any(contains_project_state(root) for root in roots), "project-level .omx state cannot be an authorized write root")

    protected = [resolved_absolute(value, "protected_roots") for value in report["protected_roots"]]
    require(len(protected) == len(set(protected)), "protected_roots collapse to duplicate resolved paths")
    trusted_protected = [
        resolved_absolute(os.path.abspath(os.fspath(path.expanduser())), "trusted --protected-root")
        for path in trusted_protected_roots
    ]
    require(trusted_protected, "at least one trusted --protected-root is required")
    require(len(trusted_protected) == len(set(trusted_protected)), "trusted --protected-root values collapse to duplicates")
    require(set(protected) == set(trusted_protected), "report protected_roots differ from trusted --protected-root values")
    require(not any(contains(root, item) for root in roots for item in protected), "authorized write roots cover protected roots")
    require(not any(contains(item, root) for root in roots for item in protected), "protected roots cover authorized write roots")
    assessed_roots = [*roots, *protected]
    require(
        not any(contains(root, report_path) for root in assessed_roots),
        "scope report must be outside every authorized and protected root",
    )

    artifacts: dict[str, Path] = {}
    for artifact in report["evidence_artifacts"]:
        artifact_path = resolved_absolute(artifact["path"], "evidence_artifacts.path")
        require(
            not any(contains(root, artifact_path) for root in assessed_roots),
            f"evidence artifact must be outside every authorized and protected root: {artifact_path}",
        )
        require(artifact_path.is_file(), f"evidence artifact is missing: {artifact_path}")
        require(sha256(artifact_path) == artifact["sha256"], f"evidence artifact hash mismatch: {artifact_path}")
        require(artifact["kind"] not in artifacts, f"duplicate evidence kind: {artifact['kind']}")
        artifacts[artifact["kind"]] = artifact_path

    observed = [resolved_absolute(value, "observed_written_paths") for value in report["observed_written_paths"]]
    require(len(observed) == len(set(observed)), "observed_written_paths collapse to duplicate resolved paths")
    if report["status"] == "snapshot_consistency_validated":
        require(
            "before-snapshot" in artifacts and "after-snapshot" in artifacts,
            "snapshot-consistency validation requires before and after snapshots",
        )
        computed = strict_snapshot_diff(report, artifacts, roots, protected)
        require(set(observed) == set(computed), "observed_written_paths differ from the machine-computed persistent-state diff")

    outside = [str(path) for path in observed if not any(contains(root, path) for root in roots)]
    require(not outside, f"observed writes outside authorized roots: {outside}")
    protected_writes = [str(path) for path in observed if any(contains(root, path) for root in protected)]
    require(not protected_writes, f"observed writes include protected roots: {protected_writes}")
    require(not any(contains_project_state(path) for path in observed), "observed writes include project-level .omx state")

    return {
        "schema_version": 2,
        "status": "ok",
        "scope_report": str(report_path),
        "authorized_write_roots": len(roots),
        "observed_persistent_changes": len(observed),
        "protected_roots": len(protected),
        "evidence_artifacts": len(report["evidence_artifacts"]),
        "scope_status": report["status"],
        "scope_claim": (
            "snapshot-consistency-only"
            if report["status"] == "snapshot_consistency_validated"
            else "declared-paths-only"
        ),
        "assurance": report["assurance"],
        "project_state_used": False,
        "product_code_modified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope-report", type=Path, required=True)
    parser.add_argument("--protected-root", type=Path, action="append", required=True)
    args = parser.parse_args()
    try:
        result = validate(args.scope_report, args.protected_root)
        exit_code = 0
    except Exception as exc:
        result = {"schema_version": 2, "status": "error", "error": str(exc)}
        exit_code = 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
