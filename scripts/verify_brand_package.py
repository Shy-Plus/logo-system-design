#!/usr/bin/env python3
"""Verify a Shy brand identity package and emit a structured report."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import warnings
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET

from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image, ImageChops, ImageStat
from pypdf import PdfReader

from package_snapshot import snapshot_package
from svg_policy import collect_svg_paints, enforce_production_svg_policy, safe_svg_fragment_urls, verify_declared_primary_paints
from verify_asset_derivations import verify_derivations


FIXED_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
MAX_SVG_BYTES = 5_000_000
MAX_SVG_ELEMENTS = 10_000
MIN_SVG_ASPECT_RATIO = 0.05
MAX_SVG_ASPECT_RATIO = 20.0
MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PDF_PAGE_DIMENSION_POINTS = 8_192
MAX_PDF_PAGE_PIXELS = 32_000_000
MAX_PDF_TOTAL_RENDER_PIXELS = 128_000_000
MAX_PDF_RENDER_FILE_BYTES = 100 * 1024 * 1024
MAX_PDF_RENDER_TOTAL_BYTES = 512 * 1024 * 1024
MAX_ZIP_MEMBERS = 5_000
MAX_ZIP_MEMBER_BYTES = 100 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 1024 * 1024 * 1024
PDF_RENDER_TIMEOUT_SECONDS = 60
MAX_PDF_PAGE_RMS_ERROR = 12.0
TRUSTED_PROFILE_REGISTRY = Path(__file__).resolve().parents[1] / "assets" / "delivery-profiles.json"
TRUSTED_LOCALE_REGISTRY = Path(__file__).resolve().parents[1] / "assets" / "locales" / "trusted-locales.json"
MAX_IMAGE_DIMENSION = 8_192
MAX_IMAGE_PIXELS = 32_000_000
MAX_PNG_PROFILE_BYTES = 4 * 1024 * 1024
XML_NS = "http://www.w3.org/XML/1998/namespace"
FORBIDDEN_SVG_TAGS = {
    "script",
    "style",
    "link",
    "foreignObject",
    "iframe",
    "object",
    "embed",
    "animate",
    "animateMotion",
    "animateTransform",
    "discard",
    "mpath",
    "set",
}
EXPECTED_ROLE_FORMATS = {
    "source-master": "svg",
    "vector-variant": "svg",
    "symbol-png": "png",
    "app-icon": "png",
    "lockup-png": "png",
    "tray-icon": "png",
    "favicon": "png",
    "social-avatar": "png",
    "master-approval-board": "png",
    "master-approval-report": "json",
    "session-checkpoint-proof": "json",
    "guideline-atlas": "png",
    "atlas-overview": "png",
    "brand-guidelines-pdf": "pdf",
    "integration-guide": "md",
    "build-report": "json",
}
class VerificationError(AssertionError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def validate_svg_document_text(text: str, path: Path) -> str:
    document = text.lstrip("\ufeff \t\r\n")
    if re.match(r"<\?xml(?=[\t\r\n ])", document, flags=re.IGNORECASE):
        declaration_end = document.find("?>")
        require(declaration_end >= 0, f"unterminated XML declaration: {path}")
        document = document[declaration_end + 2 :]
    require("<?" not in document, f"forbidden XML processing instruction: {path}")
    upper = document.upper()
    require("<!DOCTYPE" not in upper, f"forbidden XML DOCTYPE: {path}")
    require("<!ENTITY" not in upper, f"forbidden XML entity declaration: {path}")
    return text


def safe_relative(value: str) -> PurePosixPath:
    require("\\" not in value and "\x00" not in value, f"unsafe path separator or NUL: {value!r}")
    require(not re.match(r"^[A-Za-z]:", value), f"unsafe drive-qualified path: {value}")
    path = PurePosixPath(value)
    require(value and not path.is_absolute(), f"unsafe absolute path: {value}")
    require(".." not in path.parts, f"unsafe parent traversal: {value}")
    require(not any(part in {"", "."} for part in path.parts), f"unsafe empty path component: {value}")
    require(path.as_posix() == value, f"path is not canonical POSIX form: {value}")
    return path


def validate_svg(path: Path) -> ET.Element:
    require(path.stat().st_size <= MAX_SVG_BYTES, f"SVG exceeds {MAX_SVG_BYTES} bytes: {path}")
    try:
        text = validate_svg_document_text(path.read_text(encoding="utf-8"), path)
        root = ET.fromstring(text)
    except (ET.ParseError, UnicodeDecodeError) as exc:
        raise VerificationError(f"invalid SVG {path}: {exc}") from exc
    require(local_name(root.tag) == "svg", f"SVG root must be svg: {path}")
    view_box = root.get("viewBox")
    require(view_box is not None, f"SVG is missing viewBox: {path}")
    try:
        values = [float(value) for value in re.split(r"[\s,]+", view_box.strip()) if value]
    except ValueError as exc:
        raise VerificationError(f"SVG viewBox is invalid: {path}") from exc
    require(len(values) == 4 and all(math.isfinite(value) for value in values), f"SVG viewBox is invalid: {path}")
    width, height = values[2], values[3]
    require(width > 0 and height > 0, f"SVG viewBox dimensions must be positive: {path}")
    aspect_ratio = width / height
    require(
        MIN_SVG_ASPECT_RATIO <= aspect_ratio <= MAX_SVG_ASPECT_RATIO,
        f"SVG aspect ratio {aspect_ratio:.6g} is outside {MIN_SVG_ASPECT_RATIO}-{MAX_SVG_ASPECT_RATIO}: {path}",
    )
    elements = list(root.iter())
    require(len(elements) <= MAX_SVG_ELEMENTS, f"SVG exceeds {MAX_SVG_ELEMENTS} elements: {path}")
    ids: set[str] = set()
    fragment_references: set[str] = set()
    id_elements: dict[str, ET.Element] = {}
    for element in elements:
        tag = local_name(element.tag)
        require(tag not in FORBIDDEN_SVG_TAGS, f"forbidden SVG element {tag}: {path}")
        element_id = element.get("id")
        if element_id:
            require(element_id not in ids, f"duplicate SVG id {element_id}: {path}")
            ids.add(element_id)
            id_elements[element_id] = element
        for key, value in element.attrib.items():
            attribute = local_name(key)
            require(key != f"{{{XML_NS}}}base", f"forbidden SVG xml:base: {path}")
            require(not attribute.lower().startswith("on"), f"SVG event handler {attribute}: {path}")
            if attribute in {"href", "src"}:
                normalized = value.strip()
                require(normalized.startswith("#") and len(normalized) > 1, f"unsafe SVG reference {value}: {path}")
                fragment_references.add(normalized[1:])
            try:
                fragment_references.update(safe_svg_fragment_urls(attribute, value, path))
            except ValueError as exc:
                raise VerificationError(str(exc)) from exc
    for reference in fragment_references:
        require(reference in ids, f"broken SVG fragment reference {reference}: {path}")

    use_graph: dict[str, set[str]] = {element_id: set() for element_id in ids}
    for element_id, element in id_elements.items():
        for descendant in element.iter():
            if local_name(descendant.tag) != "use":
                continue
            reference = next(
                (
                    value.strip()[1:]
                    for key, value in descendant.attrib.items()
                    if local_name(key) == "href" and value.strip().startswith("#")
                ),
                None,
            )
            if reference:
                use_graph[element_id].add(reference)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(element_id: str) -> None:
        require(element_id not in visiting, f"recursive SVG use reference at #{element_id}: {path}")
        if element_id in visited:
            return
        visiting.add(element_id)
        for target in use_graph[element_id]:
            visit(target)
        visiting.remove(element_id)
        visited.add(element_id)

    for element_id in use_graph:
        visit(element_id)
    try:
        enforce_production_svg_policy(root, path, text_policy="outline-only")
    except ValueError as exc:
        raise VerificationError(str(exc)) from exc
    return root


def validate_profile_contract(profile_contract: dict[str, Any]) -> dict[str, Any]:
    profile = profile_contract["resolved"]
    profile_id = profile_contract["id"]
    match = re.fullmatch(r"([a-z0-9]+(?:-[a-z0-9]+)*)-v([1-9][0-9]*)", profile_id)
    require(match is not None, "profile id must be an immutable canonical <name>-v<number> id")
    requested = profile_contract["requested"]
    require(
        requested in {profile_id, match.group(1)},
        "requested profile must be the canonical id or its unversioned embedded-contract name",
    )
    require(profile_contract["contract_sha256"] == canonical_sha256(profile), "profile contract hash mismatch")
    registry = json.loads(TRUSTED_PROFILE_REGISTRY.read_text(encoding="utf-8"))
    trusted_hashes = registry.get("trusted_contract_hashes")
    require(isinstance(trusted_hashes, dict), "trusted historical profile hash registry is missing")
    require(profile_id in trusted_hashes, f"profile id is not present in the trusted historical registry: {profile_id}")
    require(
        profile_contract["contract_sha256"] == trusted_hashes[profile_id],
        f"profile contract hash is not trusted for immutable id {profile_id}",
    )
    return profile


def validate_locale_contract(locale: dict[str, Any]) -> dict[str, Any]:
    require(locale["resolved"] in {"zh-CN", "en-US"}, "unsupported resolved locale")
    require(locale["fallback_used"] is (locale["requested"] != locale["resolved"]), "locale fallback flag mismatch")
    require(locale["contract_id"] == f"{locale['resolved']}-v1", "locale contract id differs from resolved locale")
    contract = locale["resolved_contract"]
    require(contract.get("locale") == locale["resolved"], "locale contract language mismatch")
    require(contract.get("contract_id") == locale["contract_id"], "embedded locale contract id mismatch")
    require(locale["contract_sha256"] == canonical_sha256(contract), "embedded locale contract hash mismatch")
    registry = json.loads(TRUSTED_LOCALE_REGISTRY.read_text(encoding="utf-8"))
    trusted = registry.get("trusted_contracts", {}).get(locale["contract_id"])
    require(isinstance(trusted, dict), f"locale contract is not present in the trusted registry: {locale['contract_id']}")
    require(
        trusted
        == {
            "locale": locale["resolved"],
            "pack_sha256": locale["pack_sha256"],
            "contract_sha256": locale["contract_sha256"],
        },
        f"locale contract is not trusted for immutable id {locale['contract_id']}",
    )
    return contract


def require_file_size(path: Path, maximum: int, description: str) -> None:
    require(path.stat().st_size <= maximum, f"{description} exceeds {maximum} bytes: {path}")


def validate_zip_limits(infos: list[zipfile.ZipInfo]) -> None:
    require(len(infos) <= MAX_ZIP_MEMBERS, f"ZIP exceeds {MAX_ZIP_MEMBERS} members")
    total_size = 0
    for info in infos:
        require(info.file_size <= MAX_ZIP_MEMBER_BYTES, f"ZIP member exceeds {MAX_ZIP_MEMBER_BYTES} bytes: {info.filename}")
        total_size += info.file_size
        require(total_size <= MAX_ZIP_TOTAL_BYTES, f"ZIP exceeds {MAX_ZIP_TOTAL_BYTES} total uncompressed bytes")


def validate_zip_member_contract(info: zipfile.ZipInfo) -> None:
    require(info.create_system == 3, f"ZIP member must use Unix attributes: {info.filename}")
    require(not info.is_dir(), f"ZIP directories are not permitted: {info.filename}")
    require(info.compress_type == zipfile.ZIP_DEFLATED, f"ZIP member must use DEFLATED compression: {info.filename}")
    require(not (info.flag_bits & 0x1), f"encrypted ZIP member is not permitted: {info.filename}")
    mode = info.external_attr >> 16
    require(stat.S_IFMT(mode) == stat.S_IFREG, f"ZIP member must be a regular file: {info.filename}")
    require(mode == 0o100644, f"ZIP member mode must be 0100644: {info.filename}")


def run_pdftoppm(pdftoppm: str, pdf_path: Path, prefix: Path) -> None:
    subprocess.run(
        [pdftoppm, "-png", "-r", "72", str(pdf_path), str(prefix)],
        check=True,
        capture_output=True,
        timeout=PDF_RENDER_TIMEOUT_SECONDS,
    )


def validate_pdf_render_budget(reader: PdfReader) -> dict[str, int]:
    """Bound the 72-DPI pdftoppm workload before invoking the renderer."""
    total_pixels = 0
    for index, page in enumerate(reader.pages, start=1):
        media_box = page.mediabox
        try:
            width_points = abs(float(media_box.right) - float(media_box.left))
            height_points = abs(float(media_box.top) - float(media_box.bottom))
        except (TypeError, ValueError, OverflowError) as exc:
            raise VerificationError(f"PDF page {index} MediaBox is invalid") from exc
        require(
            math.isfinite(width_points) and math.isfinite(height_points),
            f"PDF page {index} MediaBox is not finite",
        )
        require(width_points > 0 and height_points > 0, f"PDF page {index} MediaBox must be positive")
        require(
            width_points <= MAX_PDF_PAGE_DIMENSION_POINTS
            and height_points <= MAX_PDF_PAGE_DIMENSION_POINTS,
            f"PDF page {index} MediaBox exceeds the render dimension budget",
        )
        # pdftoppm runs at 72 DPI below, so one PDF point maps to one output
        # pixel.  Round outward to avoid under-counting fractional boxes.
        page_pixels = math.ceil(width_points) * math.ceil(height_points)
        require(page_pixels <= MAX_PDF_PAGE_PIXELS, f"PDF page {index} exceeds the render pixel budget")
        total_pixels += page_pixels
        require(total_pixels <= MAX_PDF_TOTAL_RENDER_PIXELS, "PDF exceeds the total render pixel budget")
    return {"pages": len(reader.pages), "total_pixels": total_pixels}


def validate_pdf_render_outputs(paths: list[Path]) -> None:
    """Bound renderer output files before Pillow parses them."""
    total_bytes = 0
    for path in paths:
        size = path.stat().st_size
        require(size <= MAX_PDF_RENDER_FILE_BYTES, f"PDF render output exceeds the per-file byte budget: {path}")
        total_bytes += size
        require(total_bytes <= MAX_PDF_RENDER_TOTAL_BYTES, "PDF render outputs exceed the total byte budget")


def compare_pdf_page_to_atlas(rendered_path: Path, atlas_path: Path) -> float:
    with Image.open(rendered_path) as rendered_image, Image.open(atlas_path) as atlas_image:
        rendered = rendered_image.convert("RGB")
        atlas = atlas_image.convert("RGB")
    require(rendered.size == atlas.size, f"PDF page dimensions differ from guideline atlas: {rendered_path}")
    difference = ImageChops.difference(rendered, atlas)
    rms = max(ImageStat.Stat(difference).rms)
    require(
        rms <= MAX_PDF_PAGE_RMS_ERROR,
        f"PDF page does not match guideline atlas {atlas_path.name}: RMS error {rms:.4f}",
    )
    return rms


def expected_role_counts(profile: dict[str, Any]) -> dict[str, int]:
    return {
        "source-master": 2,
        "vector-variant": 12,
        "symbol-png": 3 * len(profile["symbol_sizes"]),
        "app-icon": len(profile["app_icon_shapes"]) * len(profile["app_icon_sizes"]),
        "lockup-png": 2 * 6 * len(profile["lockup_sizes"]),
        "tray-icon": 1,
        "favicon": len(profile["favicon_sizes"]),
        "social-avatar": 1,
        "master-approval-board": 1,
        "master-approval-report": 1,
        "session-checkpoint-proof": 1,
        "guideline-atlas": int(profile["atlas_pages"]),
        "atlas-overview": 1,
        "brand-guidelines-pdf": 1,
        "integration-guide": 1,
        "build-report": 1,
    }


def validate_png_container(path: Path) -> tuple[int, int]:
    """Bound PNG dimensions and profile chunks before Pillow decompresses pixels."""
    with path.open("rb") as source:
        require(source.read(8) == b"\x89PNG\r\n\x1a\n", f"invalid PNG signature: {path}")
        header = source.read(25)
        require(len(header) == 25, f"truncated PNG IHDR: {path}")
        length, chunk_type, width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(
            ">I4sIIBBBBB", header[:21]
        )
        require(length == 13 and chunk_type == b"IHDR", f"PNG first chunk must be IHDR: {path}")
        require(width > 0 and height > 0, f"PNG dimensions must be positive: {path}")
        require(width <= MAX_IMAGE_DIMENSION and height <= MAX_IMAGE_DIMENSION, f"PNG dimensions exceed safety limit: {path}")
        require(width * height <= MAX_IMAGE_PIXELS, f"PNG pixel count exceeds safety limit: {path}")
        require(bit_depth in {1, 2, 4, 8, 16} and color_type in {0, 2, 3, 4, 6}, f"PNG color profile is invalid: {path}")
        require(compression == 0 and filtering == 0 and interlace in {0, 1}, f"PNG IHDR methods are invalid: {path}")
        # CRC for IHDR was included in the fixed 25-byte read.  Walk bounded
        # pre-IDAT chunks to reject oversized compressed ICC profiles without
        # inflating them.
        while True:
            chunk_header = source.read(8)
            require(len(chunk_header) == 8, f"truncated PNG chunk header: {path}")
            chunk_length, kind = struct.unpack(">I4s", chunk_header)
            require(chunk_length <= MAX_ZIP_MEMBER_BYTES, f"PNG chunk exceeds safety limit: {path}")
            if kind == b"iCCP":
                require(chunk_length <= MAX_PNG_PROFILE_BYTES, f"PNG ICC profile exceeds safety limit: {path}")
            source.seek(chunk_length + 4, os.SEEK_CUR)
            if kind in {b"IDAT", b"IEND"}:
                break
    return width, height


def image_metadata(path: Path) -> dict[str, Any]:
    expected_size = validate_png_container(path)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                require(image.format == "PNG", f"image is not decoded as PNG: {path}")
                require(image.size == expected_size, f"decoded PNG dimensions differ from IHDR: {path}")
                image.verify()
            with Image.open(path) as image:
                require(image.size == expected_size, f"decoded PNG dimensions changed: {path}")
                icc_profile = image.info.get("icc_profile", b"")
                require(len(icc_profile) <= MAX_PNG_PROFILE_BYTES, f"decoded PNG ICC profile exceeds safety limit: {path}")
                converted = image.convert("RGBA")
                alpha = converted.getchannel("A")
                return {
                    "width": image.width,
                    "height": image.height,
                    "mode": image.mode,
                    "transparent": alpha.getextrema()[0] < 255,
                }
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise VerificationError(f"PNG decompression bomb rejected: {path}") from exc


FORBIDDEN_PDF_KEYS = {
    "/OpenAction", "/AA", "/JS", "/JavaScript", "/EmbeddedFiles", "/EF", "/AF",
    "/URI", "/RichMediaContent", "/RichMediaSettings", "/Sound", "/Movie",
}
FORBIDDEN_PDF_ACTIONS = {
    "/JavaScript", "/Launch", "/URI", "/GoToR", "/GoToE", "/SubmitForm", "/ImportData",
    "/Rendition", "/RichMediaExecute",
}
FORBIDDEN_PDF_SUBTYPES = {"/FileAttachment", "/RichMedia", "/Movie", "/Sound", "/Screen"}
FORBIDDEN_PDF_TYPES = {"/EmbeddedFile", "/Filespec"}


def validate_pdf_passive(reader: PdfReader) -> None:
    """Reject active actions, external links, attachments, and executable annotations."""
    visited: set[tuple[int, int] | int] = set()

    def walk(value: Any, location: str) -> None:
        if hasattr(value, "idnum") and hasattr(value, "generation"):
            identity = (int(value.idnum), int(value.generation))
            if identity in visited:
                return
            visited.add(identity)
            value = value.get_object()
        elif isinstance(value, (dict, list)):
            identity = id(value)
            if identity in visited:
                return
            visited.add(identity)
        if isinstance(value, dict):
            for key, child in value.items():
                key_text = str(key)
                require(key_text not in FORBIDDEN_PDF_KEYS, f"PDF contains forbidden active content {key_text} at {location}")
                child_text = str(child)
                if key_text == "/S":
                    require(child_text not in FORBIDDEN_PDF_ACTIONS, f"PDF contains forbidden action {child_text} at {location}")
                if key_text == "/Subtype":
                    require(child_text not in FORBIDDEN_PDF_SUBTYPES, f"PDF contains forbidden annotation {child_text} at {location}")
                if key_text == "/Type":
                    require(child_text not in FORBIDDEN_PDF_TYPES, f"PDF contains forbidden embedded file object {child_text} at {location}")
                walk(child, f"{location}/{key_text.lstrip('/')}")
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                walk(child, f"{location}[{index}]")

    walk(reader.trailer, "trailer")


def rgba(value: str) -> tuple[int, int, int, int]:
    require(bool(re.fullmatch(r"#[0-9A-F]{6}", value)), f"invalid manifest color: {value}")
    return tuple(int(value[index : index + 2], 16) for index in (1, 3, 5)) + (255,)


def require_corner_color(path: Path, color: str) -> None:
    expected = rgba(color)
    with Image.open(path) as image:
        converted = image.convert("RGBA")
        corners = (
            converted.getpixel((0, 0)),
            converted.getpixel((converted.width - 1, 0)),
            converted.getpixel((0, converted.height - 1)),
            converted.getpixel((converted.width - 1, converted.height - 1)),
        )
    require(all(pixel == expected for pixel in corners), f"PNG background pixels do not match {color}: {path}")


def find_one(package: Path, pattern: str, description: str) -> Path:
    matches = sorted(package.glob(pattern))
    require(len(matches) == 1, f"expected one {description}, found {len(matches)}")
    return matches[0]


def find_manifest(package: Path) -> Path:
    matches = sorted({*package.glob("*清单.json"), *package.glob("*manifest.json")})
    require(len(matches) == 1, f"expected one manifest, found {len(matches)}")
    return matches[0]


def validate_manifest(manifest: dict[str, Any]) -> None:
    schema_path = Path(__file__).resolve().parents[1] / "assets" / "manifest-schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(manifest),
        key=lambda error: list(error.path),
    )
    require(not errors, f"manifest schema invalid: {errors[0].message if errors else ''}")
    require(manifest.get("schema_version") == 2, "manifest schema_version must be 2")
    require(isinstance(manifest.get("brand"), dict), "manifest brand is missing")
    require(isinstance(manifest.get("source_masters"), dict), "manifest source_masters is missing")
    require(isinstance(manifest.get("assets"), list), "manifest assets must be a list")
    require(isinstance(manifest.get("zip_contract"), dict), "manifest zip_contract is missing")
    zip_contract = manifest["zip_contract"]
    require(zip_contract.get("member_order") == "posix-path-ascending", "unexpected ZIP order contract")
    require(zip_contract.get("timestamp") == "1980-01-01T00:00:00Z", "unexpected ZIP timestamp contract")
    require(zip_contract.get("self_hash_excluded") is True, "manifest must exclude its own hash")
    require(zip_contract.get("zip_hash_excluded") is True, "manifest must exclude ZIP hash")


def _verify_snapshot(package: Path) -> dict[str, Any]:
    package = package.resolve()
    require(package.is_dir(), f"package directory not found: {package}")
    require(not any(path.is_symlink() for path in package.rglob("*")), "package must not contain symlinks")

    manifest_path = find_manifest(package)
    archive_path = find_one(package, "*.zip", "ZIP archive")
    pdf_path = find_one(package, "*.pdf", "guidelines PDF")
    require_file_size(pdf_path, MAX_PDF_BYTES, "guidelines PDF")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_manifest(manifest)
    profile_contract = manifest["profile"]
    profile = validate_profile_contract(profile_contract)
    canonical_sections = ["cover", "logo-family", "construction", "color", "layout", "app-icons", "typography", "usage", "delivery"]
    require(profile["atlas_pages"] == len(profile["atlas_sections"]), "profile atlas_pages differs from atlas_sections")
    require(
        profile["atlas_sections"] == [section for section in canonical_sections if section in profile["atlas_sections"]],
        "profile atlas_sections must be unique and follow canonical order",
    )
    locale = manifest["locale"]
    validate_locale_contract(locale)
    require(manifest["brand"]["language"] == locale["resolved"], "brand language does not match resolved locale")
    require(manifest["toolchain"]["profile_sha256"] == profile_contract["contract_sha256"], "toolchain profile hash mismatch")
    require(manifest["toolchain"]["locale_sha256"] == locale["pack_sha256"], "toolchain locale pack hash mismatch")
    require(
        manifest["toolchain"]["locale_contract_sha256"] == locale["contract_sha256"],
        "toolchain locale contract hash mismatch",
    )
    require(
        manifest["toolchain"]["locale_registry_sha256"] == sha256(TRUSTED_LOCALE_REGISTRY),
        "toolchain locale registry hash differs from the installed trusted registry",
    )
    require(
        manifest["zip_contract"]["manifest_member"] == manifest_path.relative_to(package).as_posix(),
        "ZIP manifest_member contract does not match the actual manifest path",
    )
    assets = manifest["assets"]
    paths = [asset.get("path") for asset in assets]
    require(all(isinstance(path, str) for path in paths), "every manifest asset requires a string path")
    require(len(paths) == len(set(paths)), "manifest contains duplicate asset paths")
    require(manifest_path.name not in paths, "manifest must not hash itself")
    require(archive_path.name not in paths, "manifest must not hash the ZIP")

    guide_records = [asset for asset in assets if asset.get("role") == "integration-guide"]
    require(len(guide_records) == 1, "manifest must contain exactly one integration guide")
    guide_path = package / safe_relative(guide_records[0]["path"])
    guide_text = guide_path.read_text(encoding="utf-8")
    credit_text = "Logo System Design by Shy"
    if manifest["credits"]["visible"]:
        require(credit_text in guide_text, "visible credits are enabled but missing from the integration guide")
    else:
        require(credit_text not in guide_text, "customer-visible credits are disabled but still appear in the integration guide")

    expected_files = {manifest_path.relative_to(package).as_posix(), archive_path.relative_to(package).as_posix(), *paths}
    actual_files = {
        path.relative_to(package).as_posix()
        for path in package.rglob("*")
        if path.is_file()
    }
    require(actual_files == expected_files, f"package file set differs from manifest contract: missing={sorted(expected_files - actual_files)}, extra={sorted(actual_files - expected_files)}")

    source_masters = manifest["source_masters"]
    master_roots: dict[str, ET.Element] = {}
    for role, master in source_masters.items():
        relative = safe_relative(master["path"])
        path = package.joinpath(*relative.parts)
        require(path.is_file(), f"source master missing: {relative}")
        require(sha256(path) == master["sha256"], f"source master hash mismatch: {relative}")
        master_roots[role] = validate_svg(path)
    expected_master_hash = sha256_bytes(
        f"{source_masters['symbol']['sha256']}:{source_masters['wordmark']['sha256']}".encode("ascii")
    )
    production_policy = manifest["production_policy"]
    require(production_policy["svg_text_policy"] == "outline-only", "production SVG text policy must be outline-only")
    require(production_policy["color_authority"] == "masters-authoritative", "unsupported color authority")
    actual_paints = {role: collect_svg_paints(root) for role, root in master_roots.items()}
    require(production_policy["master_paints"] == actual_paints, "recorded master paint inventory differs from SVG truth")
    try:
        verify_declared_primary_paints(manifest["palette"]["primary"], actual_paints["symbol"], actual_paints["wordmark"])
    except ValueError as exc:
        raise VerificationError(str(exc)) from exc
    require(production_policy["declared_primary_verified"] is True, "primary paint verification flag is missing")
    require(
        production_policy["primary_role_authority"] == "user-approved-master-lock-attestation",
        "primary color semantic role is not grounded in the user-approved attestation",
    )

    design = manifest["design_record"]
    direction_ids = [direction["id"] for direction in design["directions"]]
    require(len(direction_ids) == len(set(direction_ids)), "design direction ids are not unique")
    if design["route"] in {"new-brand", "rebrand"}:
        require(
            direction_ids == ["A", "B", "C"],
            f"{design['route']} manifest must preserve ordered A/B/C strategy directions",
        )
        require(design["selected_direction_id"] in direction_ids, "selected design direction is not recorded")
        decision = design["direction_decision"]
        require(isinstance(decision, dict), "final design direction decision is not recorded")
        require(
            decision["result_direction_id"] == design["selected_direction_id"],
            "design direction decision result differs from selected_direction_id",
        )
        selected_direction = next(
            direction for direction in design["directions"] if direction["id"] == design["selected_direction_id"]
        )
        if decision["action"] == "select":
            require(
                decision["source_directions"]
                == [{"batch_id": decision["batch_id"], "direction_id": design["selected_direction_id"]}],
                "selected direction source is not batch-qualified to the final decision",
            )
        else:
            require(decision["action"] == "merge", "production design decision must be select or merge")
            require(
                selected_direction.get("source_directions") == decision["source_directions"],
                "merged direction sources differ from the final decision",
            )
            require(
                selected_direction.get("derived_from") == decision["derived_from"],
                "merged direction rationale differs from the final decision",
            )
            result_ref = {
                "batch_id": decision["batch_id"],
                "direction_id": design["selected_direction_id"],
            }
            matching_derivations = [
                record
                for record in design["derivation_history"]
                if record["result_direction"] == result_ref
            ]
            require(len(matching_derivations) == 1, "merge requires exactly one matching derivation record")
            require(
                matching_derivations[0]["source_directions"] == decision["source_directions"]
                and matching_derivations[0]["derived_from"] == decision["derived_from"],
                "merge decision differs from its derivation record",
            )
    else:
        require(design["route"] == "existing-approved-master", "unsupported design route")
        require(not direction_ids and design["selected_direction_id"] is None, "existing-approved-master must not contain directions")
        require(
            design["direction_decision"] is None and not design["derivation_history"],
            "existing-approved-master must not contain direction decisions or derivations",
        )
    require(bool(design["approval"].get("approval_board_sha256")), "design approval board hash is missing")
    palette_hash = canonical_sha256(manifest["palette"])
    expected_lock = {
        "symbol_sha256": source_masters["symbol"]["sha256"],
        "wordmark_sha256": source_masters["wordmark"]["sha256"],
        "palette_sha256": palette_hash,
        "combined_sha256": sha256_bytes(
            f"{source_masters['symbol']['sha256']}:{source_masters['wordmark']['sha256']}:{palette_hash}".encode("ascii")
        ),
    }
    require(design["lock"] == expected_lock, "design lock hashes differ from source masters or palette")

    attestation = manifest["master_lock_attestation"]
    require(attestation["brand_id"] == manifest["brand"]["id"], "master lock attestation brand differs from manifest")
    require(attestation["route"] == design["route"], "master lock attestation route differs from design record")
    require(attestation["confirmed_by_user"] is True, "master lock attestation is not user-confirmed")
    routing_audit = attestation["routing_audit"]
    require(routing_audit["status"] == "valid", "routing audit status is not valid")
    require(
        routing_audit["checkpoint_sha256"] == attestation["master_locked_checkpoint_sha256"],
        "routing audit is not bound to the master_locked checkpoint",
    )
    require(
        routing_audit["assurance"]
        == (
            "orchestrator-event-log-contract-validated"
            if routing_audit["source_kind"] == "orchestrator-event-log"
            else "self-report-contract-validated"
        ),
        "routing audit assurance differs from its source kind",
    )
    require(bool(routing_audit["limitations"]), "routing audit limitations are missing")
    require(
        routing_audit["verification_scope"] == "construction-time-only"
        and routing_audit["packaged_replay_proof"] is False,
        "routing audit overstates packaged replay assurance",
    )
    require(
        attestation["symbol_sha256"] == source_masters["symbol"]["sha256"],
        "master lock attestation symbol hash differs from packaged master",
    )
    require(
        attestation["wordmark_sha256"] == source_masters["wordmark"]["sha256"],
        "master lock attestation wordmark hash differs from packaged master",
    )
    require(attestation["primary_colors"] == manifest["palette"]["primary"], "master lock attestation colors differ from palette")
    require(
        attestation["approval_board_sha256"] == design["approval"]["approval_board_sha256"],
        "master lock attestation approval board differs from design record",
    )
    approval_report = attestation["approval_report"]
    require(approval_report["source"] == "exact-local-svg-render", "embedded approval report source is invalid")
    require(approval_report["symbol_sha256"] == attestation["symbol_sha256"], "embedded approval report symbol hash mismatch")
    require(approval_report["wordmark_sha256"] == attestation["wordmark_sha256"], "embedded approval report wordmark hash mismatch")
    require(
        approval_report["approval_board_sha256"] == attestation["approval_board_sha256"],
        "embedded approval report board hash mismatch",
    )
    require(
        approval_report["palette_sha256"] == canonical_sha256(attestation["primary_colors"]),
        "embedded approval report palette hash mismatch",
    )
    require(attestation["displayed_at"] == approval_report["displayed_at"], "approval report display time mismatch")
    require(
        attestation["confirmation"]
        == {"source": design["approval"]["source"], "confirmed_at": design["approval"]["approved_at"]},
        "master lock attestation confirmation differs from design record approval",
    )
    rendered_at = datetime.fromisoformat(approval_report["rendered_at"].replace("Z", "+00:00"))
    displayed_at = datetime.fromisoformat(attestation["displayed_at"].replace("Z", "+00:00"))
    confirmed_at = datetime.fromisoformat(attestation["confirmation"]["confirmed_at"].replace("Z", "+00:00"))
    require(displayed_at >= rendered_at, "approval-board display predates its render")
    require(confirmed_at >= displayed_at, "master lock confirmation predates approval-board display")

    image_count = 0
    svg_count = 0
    atlas_count = 0
    combined_master_hashes: set[str] = set()
    role_counts: Counter[str] = Counter()
    atlas_layouts: set[str] = set()
    approval_board_path: Path | None = None
    approval_report_path: Path | None = None
    for asset in assets:
        for required_field in ("path", "role", "format", "sha256", "source_master_sha256", "include_in_zip"):
            require(required_field in asset, f"manifest asset missing {required_field}: {asset}")
        relative = safe_relative(asset["path"])
        path = package.joinpath(*relative.parts)
        require(path.is_file(), f"manifest asset missing: {relative}")
        require(sha256(path) == asset["sha256"], f"asset hash mismatch: {relative}")
        require(bool(re.fullmatch(r"[a-f0-9]{64}", asset["source_master_sha256"])), f"invalid source master hash: {relative}")
        combined_master_hashes.add(asset["source_master_sha256"])
        suffix = path.suffix.lower()
        role = asset["role"]
        require(role in EXPECTED_ROLE_FORMATS, f"unknown asset role {role}: {relative}")
        require(asset["format"] == suffix.lstrip("."), f"asset format differs from path suffix: {relative}")
        require(asset["format"] == EXPECTED_ROLE_FORMATS[role], f"asset role/format mismatch: {relative}")
        role_counts[role] += 1
        if suffix == ".svg":
            validate_svg(path)
            svg_count += 1
        elif suffix == ".png":
            metadata = image_metadata(path)
            for field in ("width", "height", "mode", "transparent"):
                require(metadata[field] == asset[field], f"PNG {field} mismatch: {relative}")
            image_count += 1
            if asset["size"] is not None:
                require(max(metadata["width"], metadata["height"]) == asset["size"], f"PNG size contract mismatch: {relative}")
            if asset["background"] == "transparent":
                require(metadata["transparent"], f"transparent-background PNG has no transparent pixels: {relative}")
            if role == "lockup-png" and asset["background"] in {manifest["palette"]["dark"], manifest["palette"]["light"]}:
                require(not metadata["transparent"], f"solid-background lockup remains transparent: {relative}")
                require_corner_color(path, asset["background"])
            if role in {"guideline-atlas", "atlas-overview"}:
                require(asset["background"] == manifest["palette"]["dark"], f"guideline background metadata mismatch: {relative}")
                require_corner_color(path, manifest["palette"]["dark"])
            if role == "guideline-atlas":
                require(
                    (metadata["width"], metadata["height"]) == (profile["atlas_width"], profile["atlas_height"]),
                    f"atlas size mismatch: {relative}",
                )
                atlas_layouts.add(asset["layout"])
                atlas_count += 1
            if role == "master-approval-board":
                require(
                    (metadata["width"], metadata["height"]) == (1920, 1080),
                    f"master approval board must be 1920x1080: {relative}",
                )
                require(
                    asset["sha256"] == attestation["approval_board_sha256"],
                    "packaged master approval board differs from the attestation",
                )
                approval_board_path = path
        elif role == "master-approval-report":
            approval_report_path = path
    expected_counts = expected_role_counts(profile)
    require(role_counts == Counter(expected_counts), f"asset role matrix mismatch: {dict(role_counts)}")
    require(approval_board_path is not None, "packaged master approval board is missing")
    require(approval_report_path is not None, "packaged master approval report is missing")
    packaged_approval_report = json.loads(approval_report_path.read_text(encoding="utf-8"))
    expected_approval_report = {
        "schema_version": 1,
        "source_report_sha256": attestation["approval_report_sha256"],
        **approval_report,
    }
    require(
        packaged_approval_report == expected_approval_report,
        "packaged master approval report differs from the attested approval report",
    )
    derivation_verification = verify_derivations(package, manifest, assets)
    require(atlas_layouts == {f"page-{index}" for index in range(1, profile["atlas_pages"] + 1)}, f"atlas layout matrix mismatch: {sorted(atlas_layouts)}")
    build_report_asset = next(asset for asset in assets if asset["role"] == "build-report")
    build_report_path = package.joinpath(*safe_relative(build_report_asset["path"]).parts)
    build_report = json.loads(build_report_path.read_text(encoding="utf-8"))
    require(build_report.get("status") == "built-awaiting-independent-verification", "build report status is invalid")
    require(
        build_report.get("reproducibility", {}).get("byte_determinism_scope")
        == "same locked inputs and identical toolchain signature",
        "build report reproducibility scope is missing",
    )
    toolchain = build_report.get("toolchain", {})
    require(
        all(
            toolchain.get(field)
            for field in (
                "python", "pillow", "reportlab", "renderer", "font", "config_sha256", "profile_sha256",
                "locale_sha256", "builder_sha256", "svg_policy_sha256",
                "locale_registry_sha256", "derivation_verifier_sha256", "package_verifier_sha256", "pdf_renderer",
            )
        ),
        "build report toolchain signature is incomplete",
    )
    require(bool(re.fullmatch(r"[a-f0-9]{64}", toolchain["font"].get("sha256", ""))), "build report font hash is invalid")
    require(bool(re.fullmatch(r"[a-f0-9]{64}", toolchain["font"].get("glyph_smoke_sha256", ""))), "build report CJK glyph smoke hash is invalid")
    require(bool(re.fullmatch(r"[a-f0-9]{64}", toolchain["config_sha256"])), "build report config hash is invalid")
    require(toolchain == manifest["toolchain"], "manifest and build report toolchain signatures differ")
    require(toolchain["profile_sha256"] == profile_contract["contract_sha256"], "toolchain profile hash mismatch")
    require(toolchain["locale_sha256"] == locale["pack_sha256"], "toolchain locale hash mismatch")
    script_root = Path(__file__).resolve().parent
    require(toolchain["package_verifier_sha256"] == sha256(Path(__file__).resolve()), "active package verifier hash differs")
    require(toolchain["derivation_verifier_sha256"] == sha256(script_root / "verify_asset_derivations.py"), "active derivation verifier hash differs")
    require(toolchain["builder_sha256"] == sha256(script_root / "build_brand_package.py"), "active builder hash differs")
    require(toolchain["svg_policy_sha256"] == sha256(script_root / "svg_policy.py"), "active SVG policy hash differs")
    active_pdftoppm = shutil.which("pdftoppm")
    require(bool(active_pdftoppm), "pdftoppm is required for PDF verification")
    require(toolchain["pdf_renderer"]["sha256"] == sha256(Path(str(active_pdftoppm)).resolve()), "active PDF renderer hash differs")
    require(build_report.get("profile") == profile_contract, "build report profile contract mismatch")
    require(build_report.get("locale") == locale, "build report locale contract mismatch")
    require(build_report.get("production_policy") == production_policy, "build report production policy mismatch")
    require(build_report.get("design_record") == design, "build report design record mismatch")
    require(
        build_report.get("master_lock_attestation") == attestation,
        "build report master lock attestation differs from manifest",
    )
    require(build_report.get("provenance") == manifest["provenance"], "build report provenance differs from manifest")
    require(build_report.get("credits") == manifest["credits"], "build report credits differ from manifest")
    require(len(combined_master_hashes) == 1, "assets do not share one combined locked-master hash")
    require(combined_master_hashes == {expected_master_hash}, "asset source hash does not match the locked SVG masters")
    require(atlas_count == profile["atlas_pages"], f"expected {profile['atlas_pages']} guideline atlas pages, found {atlas_count}")

    reader = PdfReader(str(pdf_path))
    validate_pdf_passive(reader)
    require(len(reader.pages) == profile["atlas_pages"], f"expected {profile['atlas_pages']} PDF pages, found {len(reader.pages)}")
    validate_pdf_render_budget(reader)
    require(reader.metadata is not None, "PDF metadata is missing")
    require(reader.metadata.author == "Shy", f"PDF author must be Shy, got {reader.metadata.author!r}")
    expected_pdf_title = f"{manifest['brand']['display_name']} {locale['resolved_contract']['pdf']['title_suffix']}"
    require(reader.metadata.title == expected_pdf_title, "PDF title metadata differs from the resolved locale contract")

    rendered_pages = 0
    pdf_page_max_rms_error = 0.0
    pdftoppm = shutil.which("pdftoppm")
    require(bool(pdftoppm), "pdftoppm is required for PDF render verification")
    with tempfile.TemporaryDirectory(prefix="logo-system-design-pdf-check-") as temporary:
        prefix = Path(temporary) / "page"
        run_pdftoppm(pdftoppm, pdf_path, prefix)
        rendered = sorted(Path(temporary).glob("page-*.png"))
        require(len(rendered) == profile["atlas_pages"], f"PDF renderer produced {len(rendered)} pages instead of {profile['atlas_pages']}")
        validate_pdf_render_outputs(rendered)
        atlas_records = sorted(
            (asset for asset in assets if asset["role"] == "guideline-atlas"),
            key=lambda asset: int(str(asset["layout"]).removeprefix("page-")),
        )
        require(len(atlas_records) == len(rendered), "PDF page count differs from guideline atlas records")
        for page, atlas_record in zip(rendered, atlas_records):
            metadata = image_metadata(page)
            require(metadata["width"] > 0 and metadata["height"] > 0, f"empty PDF render: {page}")
            atlas_path = package.joinpath(*safe_relative(atlas_record["path"]).parts)
            pdf_page_max_rms_error = max(pdf_page_max_rms_error, compare_pdf_page_to_atlas(page, atlas_path))
        rendered_pages = len(rendered)

    package_root = manifest["package_root"]
    require(isinstance(package_root, str) and package_root, "manifest package_root is missing")
    package_root_path = safe_relative(package_root)
    require(len(package_root_path.parts) == 1, "manifest package_root must be one safe path component")
    expected_asset_members = [
        (PurePosixPath(package_root) / asset["path"]).as_posix()
        for asset in assets
        if asset["include_in_zip"]
    ]
    expected_manifest_member = (PurePosixPath(package_root) / manifest_path.relative_to(package).as_posix()).as_posix()
    expected_members = sorted([expected_manifest_member, *expected_asset_members])
    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        validate_zip_limits(infos)
        names = [info.filename for info in infos]
        for name in names:
            safe_relative(name)
        require(names == expected_members, "ZIP member order or set differs from manifest contract")
        require(len(names) == len(set(names)), "ZIP contains duplicate members")
        for info in infos:
            validate_zip_member_contract(info)
            require(info.date_time == FIXED_ZIP_TIMESTAMP, f"ZIP timestamp is not deterministic: {info.filename}")
            pure = safe_relative(info.filename)
            relative = PurePosixPath(*pure.parts[1:])
            external = package.joinpath(*relative.parts)
            require(external.is_file(), f"ZIP member has no external file: {info.filename}")
            require(sha256_bytes(archive.read(info.filename)) == sha256(external), f"ZIP content drift: {info.filename}")
        require(archive.testzip() is None, "ZIP CRC verification failed")

    return {
        "schema_version": 1,
        "status": "ok",
        "package": str(package),
        "assets": len(assets),
        "png_assets": image_count,
        "svg_assets": svg_count,
        "atlas_pages": atlas_count,
        "pdf_pages": len(reader.pages),
        "pdf_rendered_pages": rendered_pages,
        "pdf_page_max_rms_error": pdf_page_max_rms_error,
        "derivation_verification": derivation_verification,
        "zip_members": len(expected_members),
        "manifest_sha256": sha256(manifest_path),
        "zip_sha256": sha256(archive_path),
        "script_scope": {
            "project_state_used": False,
            "session_checkpoint_read": True,
            "undeclared_writes": False,
        },
    }


def verify(package: Path) -> dict[str, Any]:
    """Snapshot an untrusted package once, then verify and hash only that private copy."""
    original = Path(os.path.abspath(os.fspath(package.expanduser())))
    with tempfile.TemporaryDirectory(prefix="logo-system-design-private-snapshot-") as temporary:
        snapshot = snapshot_package(original, Path(temporary) / "package")
        report = _verify_snapshot(snapshot)
        report["package"] = str(original)
        report["verification_snapshot"] = {
            "assurance": "private-nofollow-stable-copy",
            "source_reopened_after_snapshot": False,
            "private_directory_mode": "0700",
            "private_file_mode": "0600",
        }
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report:
        try:
            args.report.resolve().relative_to(args.package.resolve())
        except ValueError:
            pass
        else:
            print(json.dumps({"status": "error", "error": "verification report must be outside the immutable package directory"}, ensure_ascii=False))
            return 2
    try:
        report = verify(args.package)
        exit_code = 0
    except Exception as exc:
        report = {"schema_version": 1, "status": "error", "package": str(args.package.resolve()), "error": str(exc)}
        exit_code = 2
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
