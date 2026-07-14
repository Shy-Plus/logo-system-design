#!/usr/bin/env python3
"""Render a master approval board directly from the exact locked SVG inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from approval_board_layout import compose_approval_board

from build_brand_package import (
    ASSETS_ROOT,
    FontBook,
    SvgRenderer,
    load_svg,
    locate_font,
    parse_viewbox,
    safe_display_name,
    validate_schema,
    validate_hex_color,
)
from svg_policy import collect_svg_paints, enforce_production_svg_policy, verify_declared_primary_paints


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_input(config_path: Path, value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} is required")
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = (config_path.parent / candidate).resolve()
    if not candidate.is_file():
        raise ValueError(f"{field} not found: {candidate}")
    return candidate


def render(config_path: Path, output: Path, report_path: Path) -> dict[str, Any]:
    config_path = config_path.expanduser().resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    brand = config.get("brand", {})
    display_name = safe_display_name(brand.get("display_name", ""))
    requested_language = str(brand.get("language", "zh-CN"))
    language = requested_language if requested_language in {"zh-CN", "en-US"} else "en-US"
    locale = json.loads((ASSETS_ROOT / "locales" / f"{language}.json").read_text(encoding="utf-8"))
    masters = config.get("masters", {})
    symbol_path = resolve_input(config_path, masters.get("symbol"), "masters.symbol")
    wordmark_path = resolve_input(config_path, masters.get("wordmark"), "masters.wordmark")
    symbol_root = load_svg(symbol_path)
    wordmark_root = load_svg(wordmark_path)
    enforce_production_svg_policy(symbol_root, symbol_path)
    enforce_production_svg_policy(wordmark_root, wordmark_path)
    palette = config.get("palette", {})
    primary = [validate_hex_color(value, "palette.primary") for value in palette.get("primary", [])]
    if not primary:
        raise ValueError("palette.primary must contain at least one color")
    verify_declared_primary_paints(primary, collect_svg_paints(symbol_root), collect_svg_paints(wordmark_root))

    output = output.expanduser().resolve(strict=False)
    report_path = report_path.expanduser().resolve(strict=False)
    if output == report_path:
        raise ValueError("approval board output and report paths must be different")
    if output.exists() or report_path.exists():
        raise ValueError("approval board output and report paths must not already exist")
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    renderer = SvgRenderer()

    _, _, sw, sh = parse_viewbox(symbol_root)
    symbol_height = 560
    symbol_width = max(1, round(symbol_height * sw / sh))
    symbol = renderer.render(symbol_path, symbol_width, symbol_height)
    _, _, ww, wh = parse_viewbox(wordmark_root)
    wordmark_width = 760
    wordmark_height = max(1, round(wordmark_width * wh / ww))
    wordmark = renderer.render(wordmark_path, wordmark_width, wordmark_height)

    typography = config.get("typography", {})
    body_font, _ = locate_font(typography.get("body_font"), language)
    font_book = FontBook(body_font)
    approval_copy = locale["approval_board"]
    board = compose_approval_board(
        display_name=display_name,
        primary=primary,
        symbol=symbol,
        wordmark=wordmark,
        font_book=font_book,
        copy=approval_copy,
        symbol_sha256=sha256(symbol_path),
        wordmark_sha256=sha256(wordmark_path),
    )
    output_temp_handle, output_temp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    report_temp_handle, report_temp_name = tempfile.mkstemp(prefix=f".{report_path.name}.", suffix=".tmp", dir=report_path.parent)
    os.close(output_temp_handle)
    os.close(report_temp_handle)
    output_temp = Path(output_temp_name)
    report_temp = Path(report_temp_name)
    published_output = False
    try:
        board.save(output_temp, format="PNG", optimize=True)
        palette_sha = hashlib.sha256(
            json.dumps(primary, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).hexdigest()
        report = {
            "schema_version": 1,
            "status": "awaiting-user-master-lock",
            "rendered_at": datetime.now(timezone.utc).isoformat(),
            "displayed_at": None,
            "display_path": str(output),
            "config_path": str(config_path),
            "render_input_sha256": hashlib.sha256(
                json.dumps(
                    {
                        "display_name": display_name,
                        "locale": {"requested": requested_language, "resolved": language},
                        "primary": primary,
                        "symbol_sha256": sha256(symbol_path),
                        "wordmark_sha256": sha256(wordmark_path),
                        "font_sha256": sha256(body_font),
                        "renderer": renderer.signature(),
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest(),
            "symbol_sha256": sha256(symbol_path),
            "wordmark_sha256": sha256(wordmark_path),
            "palette_sha256": palette_sha,
            "approval_board_sha256": sha256(output_temp),
            "renderer": renderer.signature(),
            "locale": {"requested": requested_language, "resolved": language},
            "source": "exact-local-svg-render",
        }
        validate_schema(report, ASSETS_ROOT / "approval-report-schema.json", "approval report")
        report_temp.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        output_temp.replace(output)
        published_output = True
        report_temp.replace(report_path)
    except Exception:
        if published_output:
            output.unlink(missing_ok=True)
        raise
    finally:
        output_temp.unlink(missing_ok=True)
        report_temp.unlink(missing_ok=True)
    return {**report, "report_path": str(report_path)}


def mark_displayed(report_path: Path, displayed_at: str | None) -> dict[str, Any]:
    report_path = report_path.expanduser().resolve()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    validate_schema(report, ASSETS_ROOT / "approval-report-schema.json", "approval report")
    if not isinstance(report, dict) or report.get("source") != "exact-local-svg-render":
        raise ValueError("approval report is not an exact local SVG render report")
    board_path = Path(str(report.get("display_path", ""))).expanduser().resolve()
    if not board_path.is_file() or sha256(board_path) != report.get("approval_board_sha256"):
        raise ValueError("approval board is missing or changed; render a new approval board")
    value = displayed_at or datetime.now(timezone.utc).isoformat()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("displayed_at must be an RFC 3339 date-time") from exc
    if parsed.tzinfo is None:
        raise ValueError("displayed_at must include a timezone")
    rendered_at = datetime.fromisoformat(str(report["rendered_at"]).replace("Z", "+00:00"))
    if parsed < rendered_at:
        raise ValueError("displayed_at must not predate rendered_at")
    report["displayed_at"] = value
    validate_schema(report, ASSETS_ROOT / "approval-report-schema.json", "approval report")
    handle, temporary_name = tempfile.mkstemp(prefix=f".{report_path.name}.", suffix=".tmp", dir=report_path.parent)
    os.close(handle)
    temporary = Path(temporary_name)
    try:
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(report_path)
    finally:
        temporary.unlink(missing_ok=True)
    return {**report, "report_path": str(report_path), "approval_report_sha256": sha256(report_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, help="New PNG approval-board path")
    parser.add_argument("--report", type=Path, help="New JSON report path; defaults next to the PNG")
    parser.add_argument("--mark-displayed-report", type=Path, help="After showing the PNG to the user, record displayed_at in this report")
    parser.add_argument("--displayed-at", help="RFC 3339 user-display time; defaults to the current UTC time")
    args = parser.parse_args()
    try:
        if args.mark_displayed_report is not None:
            if args.config is not None or args.output is not None or args.report is not None:
                raise ValueError("--mark-displayed-report cannot be combined with render arguments")
            result = mark_displayed(args.mark_displayed_report, args.displayed_at)
        else:
            if args.config is None or args.output is None:
                raise ValueError("--config and --output are required when rendering an approval board")
            report_path = args.report or args.output.with_suffix(".json")
            result = render(args.config, args.output, report_path)
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
