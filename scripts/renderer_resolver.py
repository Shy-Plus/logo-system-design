#!/usr/bin/env python3
"""Resolve one SVG renderer from the immutable compatibility contract."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


SMOKE_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>'


def numeric_version(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for segment in value.split("."):
        digits = "".join(character for character in segment if character.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def meets_minimum(actual: str, minimum: str) -> bool:
    actual_parts = numeric_version(actual)
    minimum_parts = numeric_version(minimum)
    if not actual_parts or not minimum_parts:
        return False
    width = max(len(actual_parts), len(minimum_parts))
    return actual_parts + (0,) * (width - len(actual_parts)) >= minimum_parts + (0,) * (width - len(minimum_parts))


def resolve_renderer(compatibility: dict[str, Any]) -> dict[str, str | None]:
    contract = compatibility["external_tools"]["svg_renderer"]
    minimum = str(compatibility["python_packages"]["cairosvg"]["minimum"])
    failures: list[str] = []
    for candidate in contract["selection_precedence"]:
        if candidate == "cairosvg":
            if importlib.util.find_spec("cairosvg") is None:
                failures.append("cairosvg:not-installed")
                continue
            try:
                version = importlib.metadata.version("CairoSVG")
            except importlib.metadata.PackageNotFoundError:
                failures.append("cairosvg:version-unknown")
                continue
            if not meets_minimum(version, minimum):
                failures.append(f"cairosvg:{version}-below-{minimum}")
                continue
            try:
                import cairosvg  # type: ignore

                output = cairosvg.svg2png(bytestring=SMOKE_SVG, output_width=1, output_height=1)
                if not output.startswith(b"\x89PNG"):
                    raise RuntimeError("smoke render did not return PNG data")
            except Exception as exc:  # pragma: no cover - runtime backend errors vary by platform
                failures.append(f"cairosvg:smoke-failed:{exc.__class__.__name__}")
                continue
            return {
                "status": "available",
                "name": "cairosvg",
                "implementation": "python:cairosvg",
                "version": version,
                "reason": "",
            }
        executable = shutil.which(candidate)
        if executable is None:
            failures.append(f"{candidate}:not-installed")
            continue
        try:
            result = subprocess.run(
                [executable, "--version"],
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            version = (result.stdout or result.stderr).strip().splitlines()[0]
            if result.returncode != 0 or not version:
                raise RuntimeError("version smoke failed")
            with tempfile.TemporaryDirectory(prefix="logo-renderer-smoke-") as temporary:
                root = Path(temporary)
                source = root / "smoke.svg"
                output = root / "smoke.png"
                source.write_bytes(SMOKE_SVG)
                if candidate == "rsvg-convert":
                    command = [executable, str(source), "-o", str(output)]
                elif candidate == "magick":
                    command = [executable, str(source), str(output)]
                elif candidate == "sips":
                    command = [executable, "-s", "format", "png", str(source), "--out", str(output)]
                else:  # protected by compatibility-matrix accepted values
                    raise RuntimeError(f"unsupported renderer smoke adapter: {candidate}")
                render = subprocess.run(command, text=True, capture_output=True, timeout=15, check=False)
                if render.returncode != 0 or not output.is_file() or not output.read_bytes().startswith(b"\x89PNG"):
                    raise RuntimeError("render smoke failed")
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            failures.append(f"{candidate}:smoke-failed:{exc.__class__.__name__}")
            continue
        return {
            "status": "available",
            "name": candidate,
            "implementation": executable,
            "version": version,
            "reason": "",
        }
    return {
        "status": "blocked",
        "name": None,
        "implementation": None,
        "version": None,
        "reason": "No accepted SVG renderer passed version and runtime smoke checks: " + "; ".join(failures),
    }
