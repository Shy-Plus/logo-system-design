#!/usr/bin/env python3
"""Independently replay deterministic asset recipes from packaged inputs."""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from approval_board_layout import BOARD_SIZE, compose_approval_board
from build_brand_package import (
    FONT_CANDIDATES,
    FontBook,
    PackageBuilder,
    SvgRenderer,
    load_svg,
    parse_viewbox,
)
from verify_session_checkpoint import validate_snapshot, validate_transition


REPLAY_ROLES = {
    "vector-variant",
    "symbol-png",
    "app-icon",
    "lockup-png",
    "tray-icon",
    "favicon",
    "social-avatar",
    "guideline-atlas",
    "atlas-overview",
    "integration-guide",
}
EXTERNALLY_VALIDATED_ROLES = {
    "source-master",
    "master-approval-board",
    "master-approval-report",
    "session-checkpoint-proof",
    "brand-guidelines-pdf",
    "build-report",
}
EXPECTED_ALGORITHMS = {
    "source-master": "copy-source-master-v1",
    "vector-variant": "compose-vector-variant-v1",
    "symbol-png": "render-symbol-png-v1",
    "app-icon": "compose-app-icon-v1",
    "lockup-png": "render-lockup-png-v1",
    "tray-icon": "render-tray-icon-v1",
    "favicon": "render-favicon-v1",
    "social-avatar": "compose-social-avatar-v1",
    "master-approval-board": "compose-master-approval-board-v1",
    "master-approval-report": "serialize-approval-report-v1",
    "session-checkpoint-proof": "redact-checkpoint-chain-v1",
    "guideline-atlas": "compose-guideline-atlas-v1",
    "atlas-overview": "compose-atlas-overview-v1",
    "brand-guidelines-pdf": "embed-atlas-pages-pdf-v1",
    "integration-guide": "render-integration-guide-v1",
    "build-report": "serialize-build-report-v1",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def compare_pixels(actual_path: Path, expected_path: Path, label: str) -> None:
    with Image.open(actual_path) as actual_image, Image.open(expected_path) as expected_image:
        actual = actual_image.convert("RGBA")
        expected = expected_image.convert("RGBA")
    require(actual.size == expected.size, f"{label} dimensions differ from deterministic replay")
    difference = ImageChops.difference(actual, expected)
    require(
        ImageChops.difference(actual.convert("RGB"), expected.convert("RGB")).getbbox() is None
        and difference.getchannel("A").getbbox() is None,
        f"{label} pixels differ from deterministic replay",
    )


def resolve_font(font_signature: dict[str, Any]) -> Path:
    candidates: list[Path] = []
    for candidate in FONT_CANDIDATES:
        if candidate not in candidates:
            candidates.append(candidate)
    expected_name = font_signature["file"]
    for root in (Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts", Path("/usr/share/fonts")):
        if root.is_dir():
            candidates.extend(root.rglob(expected_name))
    for candidate in candidates:
        if candidate.is_file() and candidate.name == expected_name and sha256(candidate) == font_signature["sha256"]:
            return candidate.resolve()
    raise AssertionError(f"cannot locate the exact render-contract font {expected_name} with its recorded SHA-256")


def validate_recipes(assets: list[dict[str, Any]]) -> None:
    for asset in assets:
        recipe = asset["derivation_recipe"]
        require(recipe["schema_version"] == 1, f"unsupported derivation recipe version: {asset['path']}")
        require(recipe["algorithm"] == EXPECTED_ALGORITHMS[asset["role"]], f"recipe algorithm mismatch: {asset['path']}")
        require(
            recipe["inputs"]
            == {
                "role": asset["role"],
                "variant": asset["variant"],
                "background": asset["background"],
                "layout": asset["layout"],
                "size": asset["size"],
            },
            f"recipe inputs differ from asset metadata: {asset['path']}",
        )
    require(
        REPLAY_ROLES | EXTERNALLY_VALIDATED_ROLES == set(EXPECTED_ALGORITHMS),
        "one or more derivation recipe roles lacks a real replay or structural validator",
    )


def replay_builder(package: Path, manifest: dict[str, Any], font_path: Path, renderer: SvgRenderer, output: Path) -> PackageBuilder:
    source = manifest["source_masters"]
    symbol_source = package / source["symbol"]["path"]
    wordmark_source = package / source["wordmark"]["path"]
    profile = manifest["profile"]["resolved"]
    locale = manifest["locale"]["resolved_contract"]
    palette = manifest["palette"]
    contract = manifest["render_contract"]
    replay = PackageBuilder.__new__(PackageBuilder)
    replay.output = output
    replay.display_name = manifest["brand"]["display_name"]
    replay.language = manifest["locale"]["resolved"]
    replay.locale = copy.deepcopy(locale)
    replay.names = {
        key: str(value).replace("{{brand_name}}", replay.display_name)
        for key, value in locale["file_names"].items()
    }
    replay.tagline = contract["tagline"]
    replay.positioning = contract["positioning"]
    replay.profile_id = manifest["profile"]["id"]
    replay.profile = copy.deepcopy(profile)
    replay.symbol_sizes = tuple(profile["symbol_sizes"])
    replay.app_icon_sizes = tuple(profile["app_icon_sizes"])
    replay.lockup_sizes = tuple(profile["lockup_sizes"])
    replay.app_icon_shapes = tuple(profile["app_icon_shapes"])
    replay.favicon_sizes = tuple(profile["favicon_sizes"])
    replay.atlas_sections = tuple(profile["atlas_sections"])
    replay.atlas_pages = int(profile["atlas_pages"])
    replay.atlas_size = (int(profile["atlas_width"]), int(profile["atlas_height"]))
    replay.symbol_source = symbol_source
    replay.wordmark_source = wordmark_source
    replay.symbol_root = load_svg(symbol_source)
    replay.wordmark_root = load_svg(wordmark_source)
    replay.symbol_hash = source["symbol"]["sha256"]
    replay.wordmark_hash = source["wordmark"]["sha256"]
    replay.master_hash = hashlib.sha256(f"{replay.symbol_hash}:{replay.wordmark_hash}".encode("ascii")).hexdigest()
    replay.primary_colors = list(palette["primary"])
    replay.dark = palette["dark"]
    replay.light = palette["light"]
    replay.ink = palette["ink"]
    replay.accent = palette["accent"]
    replay.font_family = manifest["typography"]["family"]
    replay.font_license = manifest["typography"]["license"]
    replay.font_book = FontBook(font_path)
    replay.renderer = renderer
    replay.zh = replay.language == "zh-CN"
    replay.visible_credit = bool(contract["visible_credit"])
    replay.records = {}
    replay.paths = {}
    return replay


def verify_checkpoint_proof(manifest: dict[str, Any], proof: dict[str, Any]) -> None:
    attestation = manifest["master_lock_attestation"]
    require(proof.get("schema_version") == 1, "checkpoint proof schema version is invalid")
    require(proof.get("assurance") == "session-evidence-structurally-validated", "checkpoint proof assurance is invalid")
    require(
        proof.get("identity_assurance") == "not-cryptographic-user-identity-authentication",
        "checkpoint proof overstates identity assurance",
    )
    require(attestation["approval_assurance"] == proof["assurance"], "manifest approval assurance differs from checkpoint proof")
    hashes = proof.get("source_checkpoint_sha256")
    require(isinstance(hashes, list) and len(hashes) >= 4, "checkpoint proof must preserve the full source hash chain")
    require(canonical_sha256(hashes) == attestation["checkpoint_chain_sha256"], "checkpoint proof hash chain differs from attestation")
    require(hashes[-1] == attestation["master_locked_checkpoint_sha256"], "checkpoint proof final source hash differs")
    require(proof.get("session_id_sha256") == attestation["checkpoint_session_id_sha256"], "checkpoint proof session differs")
    snapshots = proof.get("snapshots")
    require(isinstance(snapshots, list) and len(snapshots) == len(hashes), "checkpoint proof snapshots/hash count differs")
    for index, snapshot in enumerate(snapshots):
        require(
            snapshot.get("session_scope", {}).get("session_id") == proof["session_id_sha256"],
            f"checkpoint proof snapshot {index} is not bound to the redacted session hash",
        )
        errors = validate_snapshot(snapshot, verify_external_files=False)
        require(not errors, f"checkpoint proof snapshot {index} is structurally invalid: {errors}")
        if index:
            errors = validate_transition(snapshots[index - 1], snapshot, verify_external_files=False)
            require(not errors, f"checkpoint proof transition {index - 1}->{index} is invalid: {errors}")
    require(snapshots[0]["phase"] == "intake" and snapshots[-1]["phase"] == "master_locked", "checkpoint proof phase chain is incomplete")
    final = snapshots[-1]
    require(
        attestation["routing_audit"]["data_classification"] == final["external_data"]["classification"],
        "routing summary classification differs from checkpoint proof external_data",
    )
    locked = final["locked_master"]
    require(final["brand_id"] == manifest["brand"]["id"], "checkpoint proof brand differs from manifest")
    require(final["route"] == manifest["design_record"]["route"], "checkpoint proof route differs from manifest")
    require(locked["symbol_sha256"] == manifest["source_masters"]["symbol"]["sha256"], "checkpoint proof symbol differs")
    require(locked["wordmark_sha256"] == manifest["source_masters"]["wordmark"]["sha256"], "checkpoint proof wordmark differs")
    require(locked["approval_board_sha256"] == attestation["approval_board_sha256"], "checkpoint proof approval board differs")
    require(locked["approval_report_sha256"] == attestation["approval_report_sha256"], "checkpoint proof approval report differs")
    require(locked["primary_colors"] == manifest["palette"]["primary"], "checkpoint proof primary colors differ")
    expected_history_hash = canonical_sha256(
        {
            "direction_sets": final.get("direction_sets", []),
            "direction_decision": final.get("direction_decision"),
            "selected_direction_id": final.get("selected_direction_id"),
            "derivation_history": final.get("derivation_history", []),
            "rejection_history": final.get("rejection_history", []),
            "external_data": final["external_data"],
        }
    )
    require(expected_history_hash == attestation["checkpoint_history_sha256"], "checkpoint proof history differs from attestation")
    gate_type = "existing-master-confirmation" if final["route"] == "existing-approved-master" else "master-lock"
    confirmations = [item for item in final["gates"]["confirmations"] if item["type"] == gate_type]
    require(len(confirmations) == 1, "checkpoint proof final master confirmation is missing or ambiguous")
    require(
        {"source": confirmations[0]["source"], "confirmed_at": confirmations[0]["confirmed_at"]}
        == attestation["confirmation"],
        "checkpoint proof final confirmation differs from attestation",
    )
    if final["route"] in {"new-brand", "rebrand"}:
        design = manifest["design_record"]
        require(final["directions"] == design["directions"], "checkpoint proof directions differ from manifest")
        require(final["selected_direction_id"] == design["selected_direction_id"], "checkpoint proof selected direction differs")
        require(final["direction_decision"] == design["direction_decision"], "checkpoint proof decision differs")
        require(final["derivation_history"] == design["derivation_history"], "checkpoint proof derivation history differs")


def verify_derivations(package: Path, manifest: dict[str, Any], assets: list[dict[str, Any]]) -> dict[str, Any]:
    validate_recipes(assets)
    contract = manifest["render_contract"]
    require(contract["display_name"] == manifest["brand"]["display_name"], "render contract display name mismatch")
    require(contract["profile_id"] == manifest["profile"]["id"], "render contract profile mismatch")
    require(contract["locale_contract_sha256"] == manifest["locale"]["contract_sha256"], "render contract locale mismatch")
    require(contract["palette_sha256"] == canonical_sha256(manifest["palette"]), "render contract palette mismatch")
    require(contract["font"] == manifest["toolchain"]["font"], "render contract font differs from toolchain")
    require(contract["renderer"] == manifest["toolchain"]["renderer"], "render contract renderer differs from toolchain")
    font_path = resolve_font(contract["font"])
    renderer = SvgRenderer()
    require(renderer.signature() == contract["renderer"], "active renderer differs from the render contract")
    by_role = {role: [asset for asset in assets if asset["role"] == role] for role in EXPECTED_ALGORITHMS}
    proof_records = by_role["session-checkpoint-proof"]
    require(len(proof_records) == 1, "package requires exactly one session checkpoint proof")
    proof_path = package / proof_records[0]["path"]
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    verify_checkpoint_proof(manifest, proof)

    with tempfile.TemporaryDirectory(prefix="logo-system-design-derivation-replay-") as temporary:
        replay_root = Path(temporary)
        replay = replay_builder(package, manifest, font_path, renderer, replay_root)
        vectors = replay.write_vectors()
        replay.write_png_assets(vectors)
        pages = replay.write_atlas(vectors)
        replay.write_contact_sheet(pages)
        replay.write_integration_guide()
        replay_assets = replay.records
        replayed = 0
        for asset in assets:
            if asset["role"] not in REPLAY_ROLES:
                continue
            actual_path = package / asset["path"]
            expected_record = replay_assets.get(asset["path"])
            require(expected_record is not None, f"deterministic replay did not emit {asset['path']}")
            expected_path = replay_root / asset["path"]
            if asset["role"] in {"vector-variant", "integration-guide"}:
                require(actual_path.read_bytes() == expected_path.read_bytes(), f"asset bytes differ from deterministic replay: {asset['path']}")
            else:
                compare_pixels(actual_path, expected_path, asset["path"])
            replayed += 1

        approval_records = by_role["master-approval-board"]
        require(len(approval_records) == 1, "package requires exactly one master approval board")
        symbol_path = package / manifest["source_masters"]["symbol"]["path"]
        wordmark_path = package / manifest["source_masters"]["wordmark"]["path"]
        symbol_root = load_svg(symbol_path)
        wordmark_root = load_svg(wordmark_path)
        _, _, symbol_width_raw, symbol_height_raw = parse_viewbox(symbol_root)
        symbol_height = 560
        symbol_width = max(1, round(symbol_height * symbol_width_raw / symbol_height_raw))
        symbol = renderer.render(symbol_path, symbol_width, symbol_height)
        _, _, wordmark_width_raw, wordmark_height_raw = parse_viewbox(wordmark_root)
        wordmark_width = 760
        wordmark_height = max(1, round(wordmark_width * wordmark_height_raw / wordmark_width_raw))
        wordmark = renderer.render(wordmark_path, wordmark_width, wordmark_height)
        expected_board = compose_approval_board(
            display_name=contract["display_name"],
            primary=manifest["palette"]["primary"],
            symbol=symbol,
            wordmark=wordmark,
            font_book=FontBook(font_path),
            copy=manifest["locale"]["resolved_contract"]["approval_board"],
            symbol_sha256=manifest["source_masters"]["symbol"]["sha256"],
            wordmark_sha256=manifest["source_masters"]["wordmark"]["sha256"],
        )
        actual_board_path = package / approval_records[0]["path"]
        with Image.open(actual_board_path) as actual_image:
            actual_board = actual_image.convert("RGB")
        require(actual_board.size == BOARD_SIZE, "approval board dimensions differ from deterministic replay")
        require(ImageChops.difference(actual_board, expected_board).getbbox() is None, "approval board pixels differ from deterministic replay")

    return {"replayed_assets": replayed, "approval_board_replayed": True, "checkpoint_snapshots": len(proof["snapshots"])}
