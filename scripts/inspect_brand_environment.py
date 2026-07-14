#!/usr/bin/env python3
"""Inspect local dependencies for the Shy brand identity production tools.

This script intentionally does not inspect Codex-native capabilities such as
image generation, network access, structured questions, or subagents.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import ImageFont

from renderer_resolver import resolve_renderer


PYTHON_PACKAGES = {
    "pillow": "PIL",
    "reportlab": "reportlab",
    "pypdf": "pypdf",
    "jsonschema": "jsonschema",
    "cairosvg": "cairosvg",
}

FONT_CANDIDATES = {
    "zh-CN": (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
    ),
    "en-US": (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ),
}

SMOKE_TEXT = {
    "zh-CN": "品牌标识智启系统",
    "en-US": "BrandIdentitySystem",
}
SUPPORTED_LANGUAGES = frozenset(SMOKE_TEXT)
ASSETS_ROOT = Path(__file__).resolve().parents[1] / "assets"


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


def package_capability(distribution: str, module: str, required: bool, minimum: str) -> dict[str, object]:
    available = importlib.util.find_spec(module) is not None
    version = None
    if available:
        try:
            version = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            version = "unknown"
    if available and version == "unknown":
        status = "blocked" if required else "degraded"
        reason = f"Python package {distribution} is importable but its version cannot be verified against minimum {minimum}"
    elif available and not meets_minimum(str(version), minimum):
        status = "blocked" if required else "degraded"
        reason = f"Python package {distribution} {version} is below required minimum {minimum}"
    elif available:
        status = "available"
        reason = ""
    else:
        status = "blocked" if required else "degraded"
        reason = f"Python package {distribution} is not installed"
    return {
        "status": status,
        "implementation": distribution if available else None,
        "version": version,
        "reason": reason,
        "source": "local-script",
    }


def executable_capability(names: tuple[str, ...], required: bool) -> dict[str, object]:
    for name in names:
        path = shutil.which(name)
        if path:
            return {
                "status": "available",
                "implementation": name,
                "version": path,
                "reason": "",
                "source": "local-script",
            }
    return {
        "status": "blocked" if required else "degraded",
        "implementation": None,
        "version": None,
        "reason": f"None of these executables are available: {', '.join(names)}",
        "source": "local-script",
    }


def secure_snapshot_capability(compatibility: dict[str, object]) -> dict[str, object]:
    """Require the exact POSIX primitives used by the final verifier boundary."""
    contract = compatibility["external_tools"]["secure_package_snapshot"]
    system = platform.system()
    supported_system = system in {"Darwin", "Linux"}
    required_functions = {os.open, os.mkdir, os.stat, os.unlink}
    dir_fd_ready = required_functions.issubset(os.supports_dir_fd)
    missing = [name for name in ("O_DIRECTORY", "O_NOFOLLOW") if not hasattr(os, name)]
    ready = supported_system and dir_fd_ready and not missing
    if ready:
        reason = ""
        implementation = "posix-openat-no-follow"
    elif not supported_system:
        reason = (
            f"Native {system or 'unknown'} final verification is unsupported; "
            "use WSL or a POSIX verification runner"
        )
        implementation = None
    else:
        details = missing + ([] if dir_fd_ready else ["dir_fd operations"])
        reason = f"Secure package snapshot primitives are unavailable: {', '.join(details)}"
        implementation = None
    return {
        "status": "available" if ready else ("blocked" if contract["required"] else "degraded"),
        "implementation": implementation,
        "version": None,
        "reason": reason,
        "source": "local-script",
        "contract": contract,
    }


def glyph_smoke(path: Path, language: str) -> tuple[bool, str]:
    """Reject fonts whose locale sample collapses to missing-glyph boxes."""
    sample = SMOKE_TEXT[language]
    try:
        font = ImageFont.truetype(str(path), size=48)
        signatures = {bytes(font.getmask(character)) for character in sample}
        replacement = bytes(font.getmask("\ufffd"))
    except OSError as exc:
        return False, str(exc)
    minimum_unique = 5 if language == "zh-CN" else 8
    if len(signatures) < minimum_unique or signatures == {replacement}:
        return False, f"{language} glyph smoke collapsed to missing-glyph placeholders"
    return True, ""


def font_capability(language: str) -> dict[str, object]:
    for candidate in FONT_CANDIDATES[language]:
        path = Path(candidate)
        ok, reason = glyph_smoke(path, language) if path.exists() else (False, "font not found")
        if ok:
            return {
                "status": "available",
                "implementation": candidate,
                "version": None,
                "reason": f"{language} glyph smoke passed",
                "source": "local-script",
            }
    fc_match = shutil.which("fc-match")
    if fc_match:
        return {
            "status": "degraded",
            "implementation": fc_match,
            "version": None,
            "reason": f"No preferred font passed the {language} glyph smoke; fontconfig alone is insufficient proof",
            "source": "local-script",
        }
    return {
        "status": "blocked",
        "implementation": None,
        "version": None,
        "reason": f"No preferred font for {language} was found",
        "source": "local-script",
    }


def resolve_language(config: Path | None, requested_language: str | None) -> dict[str, object]:
    if config is not None:
        document = json.loads(config.read_text(encoding="utf-8"))
        brand = document.get("brand", {})
        if not isinstance(brand, dict):
            raise ValueError("config.brand must be an object")
        requested = str(brand.get("language", "zh-CN"))
        source = f"config:{config.resolve()}"
    else:
        requested = requested_language or "zh-CN"
        source = "cli:--language" if requested_language else "default"
    resolved = requested if requested in SUPPORTED_LANGUAGES else "en-US"
    return {
        "requested": requested,
        "resolved": resolved,
        "fallback_applied": resolved != requested,
        "source": source,
    }


def platform_runtime_capability(compatibility: dict[str, object]) -> dict[str, object]:
    system = platform.system()
    platforms = compatibility["platforms"]
    if not isinstance(platforms, dict):
        raise ValueError("compatibility platforms contract must be an object")
    contract_key = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(system)
    if contract_key is None or contract_key not in platforms:
        return {
            "status": "blocked",
            "implementation": system or None,
            "version": None,
            "reason": f"Unsupported or unrecognized platform: {system or 'unknown'}",
            "source": "local-script",
            "architecture": platform.machine(),
        }
    contract = platforms[contract_key]
    if not isinstance(contract, dict):
        raise ValueError(f"invalid {contract_key} compatibility contract")

    if system == "Darwin":
        actual = platform.mac_ver()[0]
        minimum = str(contract["minimum_os_version"])
        ok = bool(actual) and meets_minimum(actual, minimum)
        reason = "" if ok else f"macOS {actual or 'unknown'} does not satisfy minimum {minimum}"
        implementation = "macOS"
        runtime = {"os_version": actual or "unknown"}
    elif system == "Windows":
        actual = platform.release()
        minimum = str(contract["minimum_os_version"])
        ok = bool(actual) and meets_minimum(actual, minimum)
        reason = "" if ok else f"Windows {actual or 'unknown'} does not satisfy minimum {minimum}"
        implementation = "Windows"
        runtime = {"os_version": actual or "unknown", "build": platform.version() or "unknown"}
    else:
        libc_name, libc_version = platform.libc_ver()
        required_libc = str(contract["required_libc"])
        minimum = str(contract["minimum_libc_version"])
        normalized_libc = libc_name.lower().replace("gnu libc", "glibc")
        ok = normalized_libc == required_libc.lower() and bool(libc_version) and meets_minimum(libc_version, minimum)
        reason = "" if ok else (
            f"Linux runtime {libc_name or 'unknown'} {libc_version or 'unknown'} does not satisfy "
            f"{required_libc} {minimum}"
        )
        actual = f"{libc_name or 'unknown'} {libc_version or 'unknown'}"
        implementation = "Linux"
        runtime = {"libc": libc_name or "unknown", "libc_version": libc_version or "unknown"}

    return {
        "status": "available" if ok else "blocked",
        "implementation": implementation,
        "version": actual,
        "reason": reason,
        "source": "local-script",
        "architecture": platform.machine(),
        "contract": contract,
        "runtime": runtime,
    }


def nearest_existing_parent(path: Path) -> Path:
    candidate = path.expanduser().resolve(strict=False)
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


def write_capability(output: Path | None) -> dict[str, object]:
    """Probe a parent without ever creating the intended final output path."""
    intended_output = output.expanduser().resolve(strict=False) if output else None
    directory = nearest_existing_parent(intended_output.parent) if intended_output else Path(tempfile.gettempdir())
    try:
        handle, temp_path = tempfile.mkstemp(prefix="logo-system-design-write-probe-", dir=directory)
        os.close(handle)
        Path(temp_path).unlink()
        return {
            "status": "available",
            "implementation": str(directory.resolve()),
            "version": None,
            "reason": f"probed nearest existing parent; final output was not created: {intended_output}" if intended_output else "",
            "source": "local-script",
        }
    except OSError as exc:
        return {
            "status": "blocked",
            "implementation": str(directory),
            "version": None,
            "reason": str(exc),
            "source": "local-script",
        }


def inspect(
    output: Path | None,
    *,
    config: Path | None = None,
    requested_language: str | None = None,
) -> dict[str, object]:
    compatibility_path = ASSETS_ROOT / "compatibility-matrix.json"
    compatibility = json.loads(compatibility_path.read_text(encoding="utf-8"))
    locale = resolve_language(config, requested_language)
    language = str(locale["resolved"])
    package_contract = compatibility["python_packages"]
    packages = {
        key: package_capability(
            distribution,
            module,
            required=bool(package_contract[distribution]["required"]),
            minimum=str(package_contract[distribution]["minimum"]),
        )
        for key, (distribution, module) in {
            name: (("Pillow" if name == "pillow" else name), module_name) for name, module_name in PYTHON_PACKAGES.items()
        }.items()
    }
    external_tools = compatibility["external_tools"]
    resolution = resolve_renderer(compatibility)
    renderer: dict[str, object] = {
        "status": resolution["status"],
        "implementation": resolution["name"],
        "version": resolution["version"],
        "reason": resolution["reason"],
        "source": "local-script",
    }

    python_version = platform.python_version()
    python_minimum = str(compatibility["python"]["minimum"])
    python_ok = meets_minimum(python_version, python_minimum)
    capabilities = {
        "platform_runtime": platform_runtime_capability(compatibility),
        "python": {
            "status": "available" if python_ok else "blocked",
            "implementation": sys.executable,
            "version": python_version,
            "reason": "" if python_ok else f"Python {python_version} is below required minimum {python_minimum}",
            "source": "local-script",
        },
        "packages": packages,
        "vector_render": renderer,
        "pdf_info": executable_capability(
            tuple(external_tools["pdf_inspector"]["accepted"]),
            required=bool(external_tools["pdf_inspector"]["required"]),
        ),
        "pdf_render": executable_capability(
            tuple(external_tools["pdf_renderer"]["accepted"]),
            required=bool(external_tools["pdf_renderer"]["required"]),
        ),
        "secure_package_snapshot": secure_snapshot_capability(compatibility),
        "font": font_capability(language),
        "output_write": write_capability(output),
    }
    blocking = []
    for name in (
        "platform_runtime",
        "python",
        "vector_render",
        "pdf_info",
        "pdf_render",
        "secure_package_snapshot",
        "font",
        "output_write",
    ):
        if capabilities[name]["status"] == "blocked":
            blocking.append(name)
    for name in ("pillow", "reportlab", "pypdf", "jsonschema"):
        if packages[name]["status"] == "blocked":
            blocking.append(f"packages.{name}")
    return {
        "schema_version": 1,
        "platform": platform.platform(),
        "locale": locale,
        "capabilities": capabilities,
        "overall_status": "blocked" if blocking else "available",
        "blocking": blocking,
        "compatibility_contract": {
            "path": str(compatibility_path),
            "sha256": hashlib.sha256(compatibility_path.read_bytes()).hexdigest(),
        },
        "renderer_resolution": {
            "selection_precedence": list(external_tools["svg_renderer"]["selection_precedence"]),
            "selected": renderer["implementation"],
            "builder_alignment": "Shared resolver used by inspect and build paths.",
            "resolver": external_tools["svg_renderer"]["resolver"],
        },
        "orchestrator_capabilities_not_inspected": [
            "image_generation",
            "web_research",
            "structured_input",
            "independent_review",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional output directory to probe for write access")
    parser.add_argument("--json", type=Path, help="Optional path for the JSON report")
    language_source = parser.add_mutually_exclusive_group()
    language_source.add_argument("--config", type=Path, help="Brand project JSON whose brand.language should be inspected")
    language_source.add_argument("--language", help="Requested brand language (unsupported values follow builder fallback to en-US)")
    args = parser.parse_args()

    if args.output and args.json:
        intended_output = args.output.expanduser().resolve(strict=False)
        report_path = args.json.expanduser().resolve(strict=False)
        if report_path == intended_output or report_path.is_relative_to(intended_output):
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "status": "error",
                        "error": "--json must be outside the intended final output directory",
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
            )
            return 2

    try:
        report = inspect(args.output, config=args.config, requested_language=args.language)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"schema_version": 1, "status": "error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 2 if report["overall_status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
