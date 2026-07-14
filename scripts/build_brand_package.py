#!/usr/bin/env python3
"""Build a deterministic brand identity package from locked SVG masters."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET

from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image, ImageChops, ImageDraw, ImageFont

from approval_board_layout import BOARD_SIZE, compose_approval_board

from svg_policy import (
    POLICY_VERSION,
    collect_svg_paints,
    enforce_production_svg_policy,
    safe_svg_fragment_urls,
    verify_declared_primary_paints,
)
from package_snapshot import atomic_publish_directory_no_replace, snapshot_package
from renderer_resolver import resolve_renderer


SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
FIXED_TIMESTAMP = "1980-01-01T00:00:00Z"
SKILL_NAME = "logo-system-design"
SKILL_VERSION = "1.1.0"
SKILL_AUTHOR = "Shy"

GRAPHIC_TAGS = {
    "path",
    "rect",
    "circle",
    "ellipse",
    "polygon",
    "polyline",
    "line",
    "use",
}
FORBIDDEN_TAGS = {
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

FONT_CANDIDATES = (
    Path(
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/"
        "86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc"
    ),
    Path("/System/Library/Fonts/PingFang.ttc"),
    Path("/System/Library/Fonts/STHeiti Light.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)
CJK_SMOKE_TEXT = "品牌标识智启系统"
LATIN_SMOKE_TEXT = "BrandIdentitySystem"
ASSETS_ROOT = Path(__file__).resolve().parents[1] / "assets"
TRUSTED_LOCALE_REGISTRY = ASSETS_ROOT / "locales" / "trusted-locales.json"
MAX_SVG_ELEMENTS = 10_000
MIN_SVG_ASPECT_RATIO = 0.05
MAX_SVG_ASPECT_RATIO = 20.0
MAX_RENDER_DIMENSION = 8_192
MAX_RENDER_PIXELS = 32_000_000
RENDER_TIMEOUT_SECONDS = 60
RENDER_MEMORY_LIMIT_BYTES = 1536 * 1024 * 1024
RENDER_FILE_LIMIT_BYTES = 256 * 1024 * 1024


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def distribution_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def executable_signature(name: str) -> dict[str, str]:
    executable = shutil.which(name)
    require(bool(executable), f"required executable is unavailable: {name}")
    resolved = Path(str(executable)).resolve(strict=True)
    require(resolved.is_file(), f"required executable is not a regular file: {resolved}")
    result = subprocess.run([str(resolved), "-v"], text=True, capture_output=True, timeout=10, check=False)
    version = (result.stdout or result.stderr).strip().splitlines()
    return {
        "file": resolved.name,
        "sha256": sha256(resolved),
        "version": version[0] if version else "unknown",
        "trust_boundary": "hash-bound-executable",
    }


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), f"expected JSON object: {path}")
    return value


def validate_schema(value: dict[str, Any], schema_path: Path, label: str) -> None:
    schema = load_json(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "$"
        raise ValueError(f"{label} schema invalid at {location}: {first.message}")


def require_rfc3339(value: str, field: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field} must be an RFC 3339 date-time") from exc
    require(parsed.tzinfo is not None, f"{field} must include a timezone")


def safe_display_name(value: str) -> str:
    require(isinstance(value, str) and value.strip(), "brand.display_name is required")
    require(len(value) <= 60, "brand.display_name must be 60 characters or fewer")
    require(not any(ch in value for ch in ("/", "\\", "\x00")), "brand.display_name contains an unsafe path character")
    cleaned = re.sub(r"[\x00-\x1f:*?\"<>|]", "-", value).strip(" .-")
    require(cleaned not in {"", ".", ".."}, "brand.display_name cannot produce an empty filename")
    return cleaned


def safe_brand_id(value: str) -> str:
    require(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value or "")), "brand.id must be a lowercase ASCII slug")
    return value


def _contains_project_state_parts(path: Path) -> bool:
    return any(
        part == ".omx" and index + 1 < len(path.parts) and path.parts[index + 1] in {"state", "ultragoal"}
        for index, part in enumerate(path.parts)
    )


def contains_project_state_path(path: Path) -> bool:
    """Reject both lexical references and symlink aliases into project OMX state."""
    lexical = Path(os.path.abspath(os.fspath(path.expanduser())))
    physical = lexical.resolve(strict=False)
    return _contains_project_state_parts(lexical) or _contains_project_state_parts(physical)


def reject_project_state_evidence_paths(value: Any, field: str = "checkpoint") -> None:
    """Reject absolute evidence references that would turn a session Gate into project state."""
    if isinstance(value, dict):
        for key, child in value.items():
            reject_project_state_evidence_paths(child, f"{field}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            reject_project_state_evidence_paths(child, f"{field}[{index}]")
    elif isinstance(value, str):
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            require(not contains_project_state_path(candidate), f"{field} must not reference project .omx state")


def validate_hex_color(value: str, field: str) -> str:
    require(bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", value or "")), f"{field} must be a #RRGGBB color")
    return value.upper()


def rgb(value: str) -> tuple[int, int, int]:
    value = validate_hex_color(value, "color").lstrip("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))


def rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    return (*rgb(value), alpha)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def validate_svg_document_text(text: str, source: Path) -> str:
    document = text.lstrip("\ufeff \t\r\n")
    if re.match(r"<\?xml(?=[\t\r\n ])", document, flags=re.IGNORECASE):
        declaration_end = document.find("?>")
        require(declaration_end >= 0, f"{source} contains an unterminated XML declaration")
        document = document[declaration_end + 2 :]
    require("<?" not in document, f"{source} contains a forbidden XML processing instruction")
    upper = document.upper()
    require("<!DOCTYPE" not in upper, f"{source} contains a forbidden XML DOCTYPE")
    require("<!ENTITY" not in upper, f"{source} contains a forbidden XML entity declaration")
    return text


def parse_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    viewbox = root.get("viewBox")
    if viewbox:
        parts = re.split(r"[ ,]+", viewbox.strip())
        require(len(parts) == 4, "SVG viewBox must contain four numbers")
        values = tuple(float(part) for part in parts)
        require(values[2] > 0 and values[3] > 0, "SVG viewBox width and height must be positive")
        require(
            MIN_SVG_ASPECT_RATIO <= values[2] / values[3] <= MAX_SVG_ASPECT_RATIO,
            "SVG viewBox aspect ratio is outside the safe range",
        )
        return values  # type: ignore[return-value]
    width = root.get("width", "").replace("px", "")
    height = root.get("height", "").replace("px", "")
    require(bool(width and height), "SVG requires a viewBox or numeric width and height")
    numeric_width, numeric_height = float(width), float(height)
    require(numeric_width > 0 and numeric_height > 0, "SVG width and height must be positive")
    require(
        MIN_SVG_ASPECT_RATIO <= numeric_width / numeric_height <= MAX_SVG_ASPECT_RATIO,
        "SVG aspect ratio is outside the safe range",
    )
    return (0.0, 0.0, numeric_width, numeric_height)


def validate_svg_tree(root: ET.Element, source: Path) -> None:
    require(local_name(root.tag) == "svg", f"{source} root element must be svg")
    parse_viewbox(root)
    elements = list(root.iter())
    require(len(elements) <= MAX_SVG_ELEMENTS, f"{source} contains too many SVG elements")
    ids: set[str] = set()
    elements_by_id: dict[str, ET.Element] = {}
    fragment_references: set[str] = set()
    for element in elements:
        tag = local_name(element.tag)
        require(tag not in FORBIDDEN_TAGS, f"{source} contains forbidden SVG element: {tag}")
        element_id = element.get("id")
        if element_id:
            require(element_id not in ids, f"{source} contains duplicate SVG id: {element_id}")
            ids.add(element_id)
            elements_by_id[element_id] = element
        for key, value in element.attrib.items():
            attribute = local_name(key)
            require(key != f"{{{XML_NS}}}base", f"{source} contains forbidden xml:base")
            require(not attribute.lower().startswith("on"), f"{source} contains event handler attribute: {attribute}")
            if attribute in {"href", "src"}:
                normalized = value.strip()
                require(normalized.startswith("#") and len(normalized) > 1, f"{source} contains unsafe external reference: {value}")
                fragment_references.add(normalized[1:])
            fragment_references.update(safe_svg_fragment_urls(attribute, value, source))
    for reference in fragment_references:
        require(reference in ids, f"{source} contains broken SVG fragment reference: {reference}")

    use_graph: dict[str, set[str]] = {element_id: set() for element_id in elements_by_id}
    for element_id, element in elements_by_id.items():
        for descendant in element.iter():
            if local_name(descendant.tag) != "use":
                continue
            target = descendant.get("href") or descendant.get(f"{{{XLINK_NS}}}href")
            if target and target.startswith("#"):
                use_graph[element_id].add(target[1:])

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(element_id: str) -> None:
        require(element_id not in visiting, f"{source} contains a recursive SVG <use> reference involving #{element_id}")
        if element_id in visited:
            return
        visiting.add(element_id)
        for target in use_graph[element_id]:
            if target in use_graph:
                visit(target)
        visiting.remove(element_id)
        visited.add(element_id)

    for element_id in use_graph:
        visit(element_id)


def load_svg(path: Path) -> ET.Element:
    require(path.is_file(), f"SVG master not found: {path}")
    require(path.stat().st_size <= 5_000_000, f"SVG master is too large: {path}")
    try:
        text = validate_svg_document_text(path.read_text(encoding="utf-8"), path)
        root = ET.fromstring(text)
    except (ET.ParseError, UnicodeDecodeError) as exc:
        raise ValueError(f"Invalid UTF-8 SVG: {path}: {exc}") from exc
    validate_svg_tree(root, path)
    return root


def prefix_ids(root: ET.Element, prefix: str) -> None:
    mapping: dict[str, str] = {}
    for element in root.iter():
        old = element.get("id")
        if old:
            new = f"{prefix}-{old}"
            mapping[old] = new
            element.set("id", new)
    for element in root.iter():
        for key, value in list(element.attrib.items()):
            updated = value
            for old, new in mapping.items():
                updated = updated.replace(f"url(#{old})", f"url(#{new})")
                if updated == f"#{old}":
                    updated = f"#{new}"
            if updated != value:
                element.set(key, updated)


def clone_svg(root: ET.Element, prefix: str) -> ET.Element:
    cloned = copy.deepcopy(root)
    prefix_ids(cloned, prefix)
    return cloned


def apply_monochrome(root: ET.Element, color: str) -> None:
    for element in root.iter():
        if local_name(element.tag) not in GRAPHIC_TAGS:
            continue
        fill = element.get("fill")
        if fill != "none":
            element.set("fill", color)
        stroke = element.get("stroke")
        if stroke and stroke != "none":
            element.set("stroke", color)
        style = element.get("style")
        if style:
            declarations = []
            for declaration in style.split(";"):
                if not declaration.strip():
                    continue
                key, separator, _ = declaration.partition(":")
                if separator and key.strip() in {"fill", "stroke"}:
                    declarations.append(f"{key.strip()}:{color}")
                else:
                    declarations.append(declaration)
            element.set("style", ";".join(declarations))


def svg_root(width: float, height: float, title: str) -> ET.Element:
    root = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "viewBox": f"0 0 {width:.4f} {height:.4f}",
            "width": f"{width:.4f}",
            "height": f"{height:.4f}",
            "role": "img",
            "aria-label": title,
        },
    )
    title_element = ET.SubElement(root, f"{{{SVG_NS}}}title")
    title_element.text = title
    return root


def add_svg_fragment(
    parent: ET.Element,
    source: ET.Element,
    prefix: str,
    x: float,
    y: float,
    target_height: float,
) -> float:
    cloned = clone_svg(source, prefix)
    min_x, min_y, width, height = parse_viewbox(cloned)
    scale = target_height / height
    group = ET.SubElement(
        parent,
        f"{{{SVG_NS}}}g",
        {"transform": f"translate({x:.4f} {y:.4f}) scale({scale:.8f}) translate({-min_x:.4f} {-min_y:.4f})"},
    )
    for child in list(cloned):
        if local_name(child.tag) != "title":
            group.append(child)
    return width * scale


def compose_standalone(source: ET.Element, prefix: str, title: str) -> ET.Element:
    _, _, width, height = parse_viewbox(source)
    root = svg_root(width, height, title)
    add_svg_fragment(root, source, prefix, 0, 0, height)
    return root


def compose_horizontal(symbol: ET.Element, wordmark: ET.Element, title: str) -> ET.Element:
    symbol_height = 100.0
    wordmark_height = 55.0
    gap = 22.0
    _, _, symbol_width_raw, symbol_height_raw = parse_viewbox(symbol)
    _, _, word_width_raw, word_height_raw = parse_viewbox(wordmark)
    symbol_width = symbol_width_raw * symbol_height / symbol_height_raw
    wordmark_width = word_width_raw * wordmark_height / word_height_raw
    width = symbol_width + gap + wordmark_width
    root = svg_root(width, symbol_height, title)
    add_svg_fragment(root, symbol, "symbol", 0, 0, symbol_height)
    add_svg_fragment(root, wordmark, "wordmark", symbol_width + gap, (symbol_height - wordmark_height) / 2, wordmark_height)
    return root


def compose_vertical(symbol: ET.Element, wordmark: ET.Element, title: str) -> ET.Element:
    symbol_height = 120.0
    wordmark_height = 42.0
    gap = 20.0
    _, _, symbol_width_raw, symbol_height_raw = parse_viewbox(symbol)
    _, _, word_width_raw, word_height_raw = parse_viewbox(wordmark)
    symbol_width = symbol_width_raw * symbol_height / symbol_height_raw
    wordmark_width = word_width_raw * wordmark_height / word_height_raw
    width = max(symbol_width, wordmark_width)
    height = symbol_height + gap + wordmark_height
    root = svg_root(width, height, title)
    add_svg_fragment(root, symbol, "symbol", (width - symbol_width) / 2, 0, symbol_height)
    add_svg_fragment(root, wordmark, "wordmark", (width - wordmark_width) / 2, symbol_height + gap, wordmark_height)
    return root


def write_svg(root: ET.Element, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    path.write_bytes(payload)


def renderer_process_limits() -> None:
    """Apply best-effort POSIX limits inside an isolated renderer child."""
    try:
        import resource
    except ImportError:  # pragma: no cover - POSIX-only hardening
        return

    def lower_limit(kind: int, requested: int) -> None:
        _, hard = resource.getrlimit(kind)
        effective = requested if hard == resource.RLIM_INFINITY else min(requested, hard)
        resource.setrlimit(kind, (effective, effective))

    lower_limit(resource.RLIMIT_CPU, RENDER_TIMEOUT_SECONDS)
    lower_limit(resource.RLIMIT_FSIZE, RENDER_FILE_LIMIT_BYTES)
    if hasattr(resource, "RLIMIT_AS"):
        lower_limit(resource.RLIMIT_AS, RENDER_MEMORY_LIMIT_BYTES)


class SvgRenderer:
    def __init__(self) -> None:
        compatibility = load_json(ASSETS_ROOT / "compatibility-matrix.json")
        resolution = resolve_renderer(compatibility)
        require(resolution["status"] == "available", str(resolution["reason"]))
        self.name = str(resolution["name"])
        self.resolution = resolution
        self.executable_path: Path | None = None
        self.executable_sha256: str | None = None
        if self.name != "cairosvg":
            implementation = resolution.get("implementation")
            require(bool(implementation), f"renderer path is missing after resolution: {self.name}")
            self.executable_path = Path(str(implementation)).resolve(strict=True)
            self.executable_sha256 = sha256(self.executable_path)

    def _verified_executable(self) -> Path:
        require(self.executable_path is not None, f"renderer executable is unavailable: {self.name}")
        require(self.executable_sha256 is not None, f"renderer executable hash is unavailable: {self.name}")
        require(self.executable_path.is_file(), f"renderer executable disappeared: {self.executable_path}")
        require(
            sha256(self.executable_path) == self.executable_sha256,
            f"renderer executable changed after resolution: {self.executable_path}",
        )
        return self.executable_path

    def signature(self) -> dict[str, str | None]:
        if self.name == "cairosvg":
            import cairosvg  # type: ignore

            backend = "unknown"
            try:
                import cairocffi  # type: ignore

                backend = cairocffi.cairo_version_string()
            except (ImportError, AttributeError):
                pass
            module_root = Path(cairosvg.__file__).resolve().parent
            critical_modules = [module_root / name for name in ("__init__.py", "parser.py", "surface.py")]
            require(all(path.is_file() for path in critical_modules), "CairoSVG critical renderer modules are unavailable")
            component_hash = canonical_sha256({path.name: sha256(path) for path in critical_modules})
            return {
                "name": self.name,
                "implementation": "python:cairosvg",
                "version": f"CairoSVG {distribution_version('CairoSVG')}; cairo {backend}",
                "implementation_sha256": sha256(Path(cairosvg.__file__).resolve()),
                "components_sha256": component_hash,
                "trust_boundary": "hash-bound-python-modules-native-cairo-version-bound",
            }
        executable_path = self._verified_executable()
        version = "unknown"
        result = subprocess.run([str(executable_path), "--version"], text=True, capture_output=True, timeout=10)
        version = (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr).strip() else "unknown"
        executable_hash = self.executable_sha256
        require(executable_hash is not None, "renderer executable hash is unavailable")
        return {
            "name": self.name,
            "implementation": executable_path.name,
            "version": version,
            "implementation_sha256": executable_hash,
            "components_sha256": canonical_sha256({"executable": executable_hash}),
            "trust_boundary": "hash-bound-executable",
        }

    def render(self, svg_path: Path, width: int, height: int) -> Image.Image:
        require(width > 0 and height > 0, "render dimensions must be positive")
        require(
            width <= MAX_RENDER_DIMENSION and height <= MAX_RENDER_DIMENSION,
            f"render dimensions exceed {MAX_RENDER_DIMENSION}px safety limit: {width}x{height}",
        )
        require(width * height <= MAX_RENDER_PIXELS, f"render pixel count exceeds safety limit: {width}x{height}")
        with tempfile.TemporaryDirectory(prefix="logo-system-design-render-") as temporary:
            temporary_root = Path(temporary)
            output = temporary_root / "rendered.png"
            if self.name == "cairosvg":
                command = [
                    sys.executable,
                    "-c",
                    (
                        "import sys, cairosvg; "
                        "cairosvg.svg2png(url=sys.argv[1], write_to=sys.argv[2], "
                        "output_width=int(sys.argv[3]), output_height=int(sys.argv[4]))"
                    ),
                    str(svg_path),
                    str(output),
                    str(width),
                    str(height),
                ]
                subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    timeout=RENDER_TIMEOUT_SECONDS,
                    preexec_fn=renderer_process_limits if os.name == "posix" else None,
                )
            elif self.name == "rsvg-convert":
                executable = self._verified_executable()
                subprocess.run(
                    [str(executable), "-w", str(width), "-h", str(height), "-o", str(output), str(svg_path)],
                    check=True,
                    capture_output=True,
                    timeout=RENDER_TIMEOUT_SECONDS,
                )
            elif self.name == "magick":
                executable = self._verified_executable()
                command = [str(executable), "-background", "none", str(svg_path), "-resize", f"{width}x{height}!", str(output)]
                subprocess.run(command, check=True, capture_output=True, timeout=RENDER_TIMEOUT_SECONDS)
            else:
                executable = self._verified_executable()
                sized_svg = temporary_root / "sized.svg"
                root = ET.fromstring(svg_path.read_bytes())
                root.set("width", str(width))
                root.set("height", str(height))
                sized_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
                subprocess.run(
                    [str(executable), "-s", "format", "png", str(sized_svg), "--out", str(output)],
                    check=True,
                    capture_output=True,
                    timeout=RENDER_TIMEOUT_SECONDS,
                )
            with Image.open(output) as image:
                rendered = image.convert("RGBA")
                if rendered.size != (width, height):
                    rendered = rendered.resize((width, height), Image.Resampling.LANCZOS)
                return rendered.copy()


def glyph_smoke(font_path: Path, language: str = "zh-CN") -> str:
    """Return a stable glyph proof hash for the resolved output language."""
    smoke_text = CJK_SMOKE_TEXT if language == "zh-CN" else LATIN_SMOKE_TEXT
    try:
        font = ImageFont.truetype(str(font_path), size=48)
        masks = {character: bytes(font.getmask(character)) for character in smoke_text}
        replacement = bytes(font.getmask("\ufffd"))
    except OSError as exc:
        raise RuntimeError(f"font cannot be loaded for {language} glyph smoke: {font_path}: {exc}") from exc
    require(len(set(masks.values())) >= 5, f"font failed {language} glyph diversity smoke: {font_path}")
    require(set(masks.values()) != {replacement}, f"font maps the {language} smoke sample to missing glyphs: {font_path}")
    proof = {character: sha256_bytes(mask) for character, mask in sorted(masks.items())}
    return canonical_sha256(proof)


def locate_font(configured: str | None, language: str = "zh-CN") -> tuple[Path, str]:
    if configured:
        path = Path(configured).expanduser().resolve()
        require(path.is_file(), f"configured font not found: {path}")
        return path, glyph_smoke(path, language)
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            try:
                return candidate, glyph_smoke(candidate, language)
            except (ValueError, RuntimeError):
                continue
    fc_match = shutil.which("fc-match")
    if fc_match:
        result = subprocess.run(
        [fc_match, "-f", "%{file}", "Noto Sans CJK SC" if language == "zh-CN" else "Arial"],
            check=True,
            capture_output=True,
            text=True,
        )
        candidate = Path(result.stdout.strip())
        if candidate.exists():
            return candidate, glyph_smoke(candidate, language)
    raise RuntimeError(f"No {language}-capable font found; configure typography.body_font")


class FontBook:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        indices = (11, 7, 3, 0) if bold and self.path.suffix.lower() == ".ttc" else (3, 0)
        for index in indices:
            try:
                return ImageFont.truetype(str(self.path), size=size, index=index)
            except OSError:
                continue
        return ImageFont.truetype(str(self.path), size=size)


def fit_image(image: Image.Image, max_size: tuple[int, int]) -> Image.Image:
    copy_image = image.copy()
    copy_image.thumbnail(max_size, Image.Resampling.LANCZOS)
    return copy_image


def paste_center(canvas: Image.Image, image: Image.Image, box: tuple[int, int, int, int]) -> None:
    x, y, width, height = box
    fitted = fit_image(image, (width, height))
    canvas.alpha_composite(fitted, (x + (width - fitted.width) // 2, y + (height - fitted.height) // 2))


def wrap_text(draw: ImageDraw.ImageDraw, value: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    if not value:
        return []

    def fits(candidate: str) -> bool:
        return draw.textbbox((0, 0), candidate, font=font)[2] <= width

    def split_oversized_token(token: str) -> list[str]:
        fragments: list[str] = []
        current = ""
        for character in token:
            candidate = current + character
            if not current or fits(candidate):
                current = candidate
            else:
                fragments.append(current)
                current = character
        if current:
            fragments.append(current)
        return fragments

    lines: list[str] = []
    for paragraph in value.splitlines() or [""]:
        current = ""
        for token in re.findall(r"\S+", paragraph):
            candidate = token if not current else f"{current} {token}"
            if fits(candidate):
                current = candidate
                continue
            if current:
                lines.append(current)
                current = ""
            if fits(token):
                current = token
                continue
            fragments = split_oversized_token(token)
            lines.extend(fragments[:-1])
            current = fragments[-1]
        if current:
            lines.append(current)
        elif not paragraph:
            lines.append("")
    return lines


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    value: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    width: int,
    spacing: int = 10,
) -> int:
    x, y = position
    for line in wrap_text(draw, value, font, width):
        draw.text((x, y), line, font=font, fill=fill)
        y += font.size + spacing
    return y


def semantic_palette_entries(
    primary_colors: list[str],
    dark: str,
    light: str,
    ink: str,
    labels: dict[str, str],
) -> list[tuple[str, str]]:
    palette_entries = [
        *[
            (f"{labels['primary_color']} {index + 1}", color)
            for index, color in enumerate(primary_colors[:3])
        ],
        (labels["dark_color"], dark),
        (labels["light_color"], light),
        (labels["ink_color"], ink),
    ]
    roles_by_color: dict[str, list[str]] = {}
    for role, color in palette_entries:
        roles_by_color.setdefault(color, []).append(role)
    return [(" / ".join(roles), color) for color, roles in roles_by_color.items()]


def rounded_background(size: int, color: str, radius_ratio: float = 0.22) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1),
        radius=max(1, round(size * radius_ratio)),
        fill=rgba(color),
    )
    return image


def create_app_icon(symbol: Image.Image, size: int, shape: str, background: str) -> Image.Image:
    if shape == "rounded":
        canvas = rounded_background(size, background)
    elif shape == "circle":
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(canvas).ellipse((0, 0, size - 1, size - 1), fill=rgba(background))
    elif shape == "square":
        canvas = Image.new("RGBA", (size, size), rgba(background))
    else:
        raise ValueError(f"unknown app icon shape: {shape}")
    mark = fit_image(symbol, (round(size * 0.64), round(size * 0.64)))
    canvas.alpha_composite(mark, ((size - mark.width) // 2, (size - mark.height) // 2))
    return canvas


def add_background(image: Image.Image, background: str | None) -> Image.Image:
    if background is None:
        return image.copy()
    canvas = Image.new("RGBA", image.size, rgba(background))
    canvas.alpha_composite(image)
    return canvas


def image_meta(path: Path) -> dict[str, Any]:
    with Image.open(path) as image:
        converted = image.convert("RGBA")
        alpha = converted.getchannel("A")
        return {
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "transparent": alpha.getextrema()[0] < 255,
        }


def redact_checkpoint_snapshot(checkpoint: dict[str, Any], session_id_sha256: str) -> dict[str, Any]:
    """Return a path-free checkpoint suitable for structural package verification."""
    redacted = copy.deepcopy(checkpoint)
    redacted["session_scope"]["session_id"] = session_id_sha256
    role_paths = {
        "symbol_file_path": "redacted://source-master/symbol",
        "wordmark_file_path": "redacted://source-master/wordmark",
        "displayed_file_path": "redacted://approval/board",
        "approval_report_file_path": "redacted://approval/report",
    }
    for master_key in ("pending_master", "locked_master"):
        master = redacted.get(master_key)
        if isinstance(master, dict):
            for field, reference in role_paths.items():
                if field in master:
                    master[field] = reference
    pending = redacted.get("gates", {}).get("pending")
    if isinstance(pending, dict):
        displayed_paths = pending.get("displayed_asset_paths")
        if isinstance(displayed_paths, dict):
            for role in list(displayed_paths):
                displayed_paths[role] = (
                    "redacted://approval/board"
                    if role == "approval_board"
                    else f"redacted://displayed/{role}"
                )
    for batch in redacted.get("direction_sets", []):
        semantic_review = batch.get("semantic_review")
        if isinstance(semantic_review, dict) and "artifact_path" in semantic_review:
            semantic_review["artifact_path"] = f"redacted://semantic-review/{batch.get('batch_id', 'unknown')}"
    return redacted


class PackageBuilder:
    def __init__(self, config_path: Path, master_lock_attestation_path: Path, output: Path) -> None:
        self.config_path = config_path.resolve()
        self.config = load_json(self.config_path)
        validate_schema(self.config, ASSETS_ROOT / "brand-project-schema.json", "brand project")
        self.config_hash = sha256(self.config_path)
        require(self.config.get("schema_version") == 1, "config.schema_version must be 1")
        allowed_top_level = {
            "schema_version", "profile", "brand", "masters", "palette", "typography", "production", "credits", "design_record"
        }
        require(not (set(self.config) - allowed_top_level), f"unknown brand project fields: {sorted(set(self.config) - allowed_top_level)}")
        self.config_root = self.config_path.parent
        brand = self.config.get("brand", {})
        self.brand_id = safe_brand_id(brand.get("id", ""))
        self.display_name = safe_display_name(brand.get("display_name", ""))
        self.requested_language = str(brand.get("language", "zh-CN"))
        self.language = self.requested_language if self.requested_language in {"zh-CN", "en-US"} else "en-US"
        locale_path = ASSETS_ROOT / "locales" / f"{self.language}.json"
        self.locale = load_json(locale_path)
        self.locale_hash = sha256(locale_path)
        self.locale_contract_hash = canonical_sha256(self.locale)
        locale_registry = load_json(TRUSTED_LOCALE_REGISTRY)
        trusted_locale = locale_registry.get("trusted_contracts", {}).get(self.locale.get("contract_id"))
        require(isinstance(trusted_locale, dict), f"locale contract is not registered: {self.locale.get('contract_id')}")
        require(
            trusted_locale
            == {
                "locale": self.language,
                "pack_sha256": self.locale_hash,
                "contract_sha256": self.locale_contract_hash,
            },
            f"installed locale pack differs from its trusted immutable registry: {self.locale.get('contract_id')}",
        )
        self.tagline = str(brand.get("tagline", ""))[:100]
        self.positioning = str(brand.get("positioning", ""))[:240]
        self.output = output.resolve()
        require(self.output.name not in {"", ".", ".."}, "unsafe output directory")
        require(self.output.is_dir(), f"staging output directory was not prepared: {self.output}")

        profiles_path = ASSETS_ROOT / "delivery-profiles.json"
        profiles_document = load_json(profiles_path)
        self.requested_profile_id = str(self.config.get("profile", "standard-v1"))
        aliases = profiles_document.get("aliases", {})
        require(isinstance(aliases, dict), "delivery profile aliases must be an object")
        self.profile_id = str(aliases.get(self.requested_profile_id, self.requested_profile_id))
        profiles = profiles_document.get("profiles", {})
        require(self.profile_id in profiles, f"unknown delivery profile: {self.requested_profile_id}")
        self.profile = copy.deepcopy(profiles[self.profile_id])
        self.profile_hash = canonical_sha256(self.profile)
        self.symbol_sizes = tuple(self.profile["symbol_sizes"])
        self.app_icon_sizes = tuple(self.profile["app_icon_sizes"])
        self.lockup_sizes = tuple(self.profile["lockup_sizes"])
        self.app_icon_shapes = tuple(self.profile["app_icon_shapes"])
        self.favicon_sizes = tuple(self.profile["favicon_sizes"])
        self.atlas_sections = tuple(self.profile["atlas_sections"])
        self.atlas_pages = int(self.profile["atlas_pages"])
        self.atlas_size = (int(self.profile["atlas_width"]), int(self.profile["atlas_height"]))
        require(self.atlas_pages == len(self.atlas_sections), "profile atlas_pages must match atlas_sections")

        masters = self.config.get("masters", {})
        self.symbol_source = self._resolve_input(masters.get("symbol"), "masters.symbol")
        self.wordmark_source = self._resolve_input(masters.get("wordmark"), "masters.wordmark")
        self.symbol_root = load_svg(self.symbol_source)
        self.wordmark_root = load_svg(self.wordmark_source)
        production = self.config.get("production", {})
        self.svg_text_policy = str(production.get("svg_text_policy", "outline-only"))
        self.color_authority = str(production.get("color_authority", "masters-authoritative"))
        require(self.color_authority == "masters-authoritative", "unsupported production.color_authority")
        enforce_production_svg_policy(self.symbol_root, self.symbol_source, text_policy=self.svg_text_policy)
        enforce_production_svg_policy(self.wordmark_root, self.wordmark_source, text_policy=self.svg_text_policy)
        self.symbol_paints = collect_svg_paints(self.symbol_root)
        self.wordmark_paints = collect_svg_paints(self.wordmark_root)
        self.symbol_hash = sha256(self.symbol_source)
        self.wordmark_hash = sha256(self.wordmark_source)
        self.master_hash = sha256_bytes(f"{self.symbol_hash}:{self.wordmark_hash}".encode("ascii"))

        palette = self.config.get("palette", {})
        primary = palette.get("primary") or []
        require(isinstance(primary, list) and primary, "palette.primary must contain at least one color")
        self.primary_colors = [validate_hex_color(color, "palette.primary") for color in primary]
        self.dark = validate_hex_color(palette.get("dark", "#101827"), "palette.dark")
        self.light = validate_hex_color(palette.get("light", "#F7F3EA"), "palette.light")
        self.ink = validate_hex_color(palette.get("ink", "#101827"), "palette.ink")
        self.accent = validate_hex_color(palette.get("accent", self.primary_colors[0]), "palette.accent")
        verify_declared_primary_paints(self.primary_colors, self.symbol_paints, self.wordmark_paints)
        typography = self.config.get("typography", {})
        locale_defaults = self.locale["defaults"]
        self.font_family = str(typography.get("family", locale_defaults["font_family"]))[:100]
        self.font_license = str(typography.get("license", locale_defaults["font_license"]))[:240]
        body_font, self.glyph_smoke_sha256 = locate_font(typography.get("body_font"), self.language)
        self.font_book = FontBook(body_font)
        self.renderer = SvgRenderer()
        self.zh = self.language == "zh-CN"
        credits = self.config.get("credits", {})
        self.visible_credit = bool(credits.get("visible", False))
        self.design_record = self._design_record()
        self.master_lock_attestation = self._master_lock_attestation(master_lock_attestation_path)
        self.records: dict[str, dict[str, Any]] = {}
        self.paths: dict[str, Path] = {}
        self.names = self._names()

    def _design_record(self) -> dict[str, Any]:
        configured = copy.deepcopy(self.config.get("design_record"))
        require(isinstance(configured, dict), "design_record is required; production cannot fabricate an approval state")
        configured.setdefault("direction_decision", None)
        configured.setdefault("derivation_history", [])
        directions = configured["directions"]
        ids = [direction["id"] for direction in directions]
        require(len(ids) == len(set(ids)), "design_record direction ids must be unique")
        selected = configured["selected_direction_id"]
        route = configured["route"]
        if route in {"new-brand", "rebrand"}:
            require(ids == ["A", "B", "C"], f"{route} design_record requires ordered A/B/C directions")
            require(selected in ids, f"{route} selected_direction_id must reference A, B, or C")
            decision = configured["direction_decision"]
            require(isinstance(decision, dict), f"{route} design_record requires a final direction_decision")
            require(decision["result_direction_id"] == selected, "design_record direction decision result differs from selected_direction_id")
            result_direction = next(direction for direction in directions if direction["id"] == selected)
            if decision["action"] == "select":
                require(
                    decision["source_directions"]
                    == [{"batch_id": decision["batch_id"], "direction_id": selected}],
                    "design_record select decision source differs from the selected batch-qualified direction",
                )
            else:
                require(decision["action"] == "merge", "production design_record direction_decision must be select or merge")
                require(
                    result_direction.get("source_directions") == decision["source_directions"],
                    "design_record merged direction sources differ from the final direction decision",
                )
                require(
                    result_direction.get("derived_from") == decision["derived_from"],
                    "design_record merged direction rationale differs from the final direction decision",
                )
                result_ref = {"batch_id": decision["batch_id"], "direction_id": selected}
                matches = [
                    record
                    for record in configured["derivation_history"]
                    if record["result_direction"] == result_ref
                ]
                require(len(matches) == 1, "design_record merge requires exactly one matching derivation_history record")
                require(
                    matches[0]["source_directions"] == decision["source_directions"]
                    and matches[0]["derived_from"] == decision["derived_from"],
                    "design_record merge decision differs from its derivation_history record",
                )
        else:
            require(route == "existing-approved-master", f"unsupported design route: {route}")
            require(not directions and selected is None, "existing-approved-master must not fabricate strategy directions")
            require(
                configured["direction_decision"] is None and not configured["derivation_history"],
                "existing-approved-master must not fabricate direction decisions or derivations",
            )
        require_rfc3339(configured["approval"]["approved_at"], "design_record.approval.approved_at")
        palette_hash = canonical_sha256(
            {"primary": self.primary_colors, "dark": self.dark, "light": self.light, "ink": self.ink, "accent": self.accent}
        )
        configured["lock"] = {
            "symbol_sha256": self.symbol_hash,
            "wordmark_sha256": self.wordmark_hash,
            "palette_sha256": palette_hash,
            "combined_sha256": sha256_bytes(f"{self.symbol_hash}:{self.wordmark_hash}:{palette_hash}".encode("ascii")),
        }
        return configured

    def _master_lock_attestation(self, path: Path) -> dict[str, Any]:
        raw_attestation_path = path.expanduser()
        require(
            not contains_project_state_path(raw_attestation_path),
            "master lock attestation is session input and must not be stored in project .omx state",
        )
        attestation_path = raw_attestation_path.resolve()
        require(attestation_path.is_file(), f"master lock attestation not found: {attestation_path}")
        value = load_json(attestation_path)
        required_fields = {
            "schema_version",
            "session_scope",
            "brand_id",
            "route",
            "symbol",
            "wordmark",
            "approval_board",
            "approval_report",
            "checkpoint_chain",
            "routing_audit",
            "primary_colors",
            "confirmation",
            "confirmed_by_user",
        }
        require(set(value) == required_fields, f"master lock attestation fields must be exactly {sorted(required_fields)}")
        require(value["schema_version"] == 1, "master lock attestation schema_version must be 1")
        require(value["confirmed_by_user"] is True, "master lock attestation requires explicit user confirmation")
        session_scope = value["session_scope"]
        require(isinstance(session_scope, dict), "master lock attestation session_scope must be an object")
        require(
            set(session_scope) == {"storage", "shared_project_state_allowed", "session_id"},
            "master lock attestation session_scope fields are invalid",
        )
        require(
            session_scope["storage"] in {"codex-task", "codex-thread-goal", "conversation-context"},
            "master lock attestation storage is invalid",
        )
        require(session_scope["shared_project_state_allowed"] is False, "master lock attestation must remain session-scoped")
        session_id = session_scope["session_id"]
        require(isinstance(session_id, str) and session_id, "session_scope.session_id must be non-empty")
        require(value["brand_id"] == self.brand_id, "master lock attestation brand_id differs from the brand project")
        require(value["route"] == self.design_record["route"], "master lock attestation route differs from design_record")

        def checked_asset(field: str, expected_path: Path | None = None) -> tuple[Path, str]:
            record = value[field]
            require(isinstance(record, dict) and set(record) == {"path", "sha256"}, f"{field} attestation must contain path and sha256")
            source = Path(record["path"]).expanduser()
            if not source.is_absolute():
                source = attestation_path.parent / source
            require(not contains_project_state_path(source), f"attested {field} must not be stored in project .omx state")
            source = source.resolve()
            require(source.is_file(), f"attested {field} file not found: {source}")
            if expected_path is not None:
                require(source == expected_path, f"attested {field} path differs from brand project master")
            actual_hash = sha256(source)
            require(record["sha256"] == actual_hash, f"attested {field} hash differs from the current file")
            return source, actual_hash

        _, symbol_hash = checked_asset("symbol", self.symbol_source)
        _, wordmark_hash = checked_asset("wordmark", self.wordmark_source)
        approval_board, approval_board_hash = checked_asset("approval_board")
        approval_report_path, approval_report_hash = checked_asset("approval_report")
        require(approval_board.suffix.lower() == ".png", "master lock approval board must be a PNG rendered from the exact SVG masters")
        with Image.open(approval_board) as image:
            image.verify()
        require(symbol_hash == self.symbol_hash and wordmark_hash == self.wordmark_hash, "attested master hashes changed during build")
        colors = [validate_hex_color(color, "master_lock_attestation.primary_colors") for color in value["primary_colors"]]
        require(colors == self.primary_colors, "master lock attestation primary colors differ from the brand project")
        approval_report = load_json(approval_report_path)
        validate_schema(approval_report, ASSETS_ROOT / "approval-report-schema.json", "approval report")
        require(approval_report.get("source") == "exact-local-svg-render", "approval report source must be exact-local-svg-render")
        require(
            Path(approval_report["config_path"]).expanduser().resolve() == self.config_path,
            "approval report config path differs from the build config",
        )
        require(
            Path(str(approval_report.get("display_path", ""))).expanduser().resolve() == approval_board,
            "approval report display_path differs from the attested approval board",
        )
        require(approval_report.get("symbol_sha256") == symbol_hash, "approval report symbol hash differs from the attested master")
        require(approval_report.get("wordmark_sha256") == wordmark_hash, "approval report wordmark hash differs from the attested master")
        require(approval_report.get("approval_board_sha256") == approval_board_hash, "approval report board hash differs from the attested board")
        require(
            approval_report.get("palette_sha256") == canonical_sha256(colors),
            "approval report palette hash differs from the attested primary colors",
        )
        displayed_at = approval_report.get("displayed_at")
        require(isinstance(displayed_at, str) and displayed_at, "approval report must be marked displayed before confirmation")
        require_rfc3339(displayed_at, "approval_report.displayed_at")
        rendered_at = str(approval_report["rendered_at"])
        require_rfc3339(rendered_at, "approval_report.rendered_at")
        require(
            datetime.fromisoformat(rendered_at.replace("Z", "+00:00"))
            <= datetime.fromisoformat(displayed_at.replace("Z", "+00:00")),
            "approval board displayed_at predates rendered_at",
        )
        require(approval_report["renderer"] == self.renderer.signature(), "approval report renderer differs from the active renderer")
        expected_render_input_hash = canonical_sha256(
            {
                "display_name": self.display_name,
                "locale": {"requested": self.requested_language, "resolved": self.language},
                "primary": colors,
                "symbol_sha256": symbol_hash,
                "wordmark_sha256": wordmark_hash,
                "font_sha256": sha256(self.font_book.path),
                "renderer": self.renderer.signature(),
            }
        )
        require(
            approval_report["render_input_sha256"] == expected_render_input_hash,
            "approval report render inputs differ from the active build inputs",
        )
        _, _, symbol_width_raw, symbol_height_raw = parse_viewbox(self.symbol_root)
        symbol_height = 560
        symbol_width = max(1, round(symbol_height * symbol_width_raw / symbol_height_raw))
        rendered_symbol = self.renderer.render(self.symbol_source, symbol_width, symbol_height)
        _, _, wordmark_width_raw, wordmark_height_raw = parse_viewbox(self.wordmark_root)
        wordmark_width = 760
        wordmark_height = max(1, round(wordmark_width * wordmark_height_raw / wordmark_width_raw))
        rendered_wordmark = self.renderer.render(self.wordmark_source, wordmark_width, wordmark_height)
        expected_board = compose_approval_board(
            display_name=self.display_name,
            primary=colors,
            symbol=rendered_symbol,
            wordmark=rendered_wordmark,
            font_book=self.font_book,
            copy=self.locale["approval_board"],
            symbol_sha256=symbol_hash,
            wordmark_sha256=wordmark_hash,
        )
        with Image.open(approval_board) as supplied_board:
            actual_board = supplied_board.convert("RGB")
        require(actual_board.size == BOARD_SIZE, "approval board dimensions differ from the exact layout contract")
        require(
            ImageChops.difference(actual_board, expected_board).getbbox() is None,
            "approval board pixels differ from a fresh render of the exact SVG masters",
        )
        approval = self.design_record["approval"]
        confirmation = value["confirmation"]
        require(
            isinstance(confirmation, dict) and set(confirmation) == {"source", "confirmed_at"},
            "master lock attestation confirmation must contain source and confirmed_at",
        )
        require(confirmation["source"] in {"user-message", "structured-input"}, "master lock confirmation source is invalid")
        require_rfc3339(confirmation["confirmed_at"], "master_lock_attestation.confirmation.confirmed_at")
        confirmed_time = datetime.fromisoformat(confirmation["confirmed_at"].replace("Z", "+00:00"))
        displayed_time = datetime.fromisoformat(displayed_at.replace("Z", "+00:00"))
        require(confirmed_time >= displayed_time, "master lock confirmation predates approval-board display")
        require(approval["source"] == confirmation["source"], "master lock confirmation source differs from design_record approval")
        require(approval["approved_at"] == confirmation["confirmed_at"], "master lock confirmation time differs from design_record approval")
        require(
            approval["approval_board_sha256"] == approval_board_hash,
            "master lock approval board hash differs from design_record approval",
        )
        chain_records = value["checkpoint_chain"]
        require(isinstance(chain_records, list) and len(chain_records) >= 4, "checkpoint_chain must contain the full workflow history")
        checkpoints: list[dict[str, Any]] = []
        checkpoint_hashes: list[str] = []
        from verify_session_checkpoint import validate_snapshot, validate_transition

        for index, record in enumerate(chain_records):
            require(
                isinstance(record, dict) and set(record) == {"path", "sha256"},
                f"checkpoint_chain[{index}] must contain path and sha256",
            )
            checkpoint_path = Path(record["path"]).expanduser()
            if not checkpoint_path.is_absolute():
                checkpoint_path = attestation_path.parent / checkpoint_path
            require(
                not contains_project_state_path(checkpoint_path),
                f"checkpoint_chain[{index}] must not be stored in project .omx state",
            )
            checkpoint_path = checkpoint_path.resolve()
            require(checkpoint_path.is_file(), f"checkpoint_chain[{index}] file is missing: {checkpoint_path}")
            checkpoint_hash = sha256(checkpoint_path)
            require(record["sha256"] == checkpoint_hash, f"checkpoint_chain[{index}] hash differs from the current file")
            checkpoint = load_json(checkpoint_path)
            reject_project_state_evidence_paths(checkpoint, f"checkpoint_chain[{index}]")
            checkpoint_errors = validate_snapshot(checkpoint)
            require(not checkpoint_errors, f"checkpoint_chain[{index}] snapshot is invalid: {checkpoint_errors}")
            if checkpoints:
                transition_errors = validate_transition(checkpoints[-1], checkpoint)
                require(not transition_errors, f"checkpoint_chain[{index}] transition is invalid: {transition_errors}")
            checkpoints.append(checkpoint)
            checkpoint_hashes.append(checkpoint_hash)
        require(checkpoints[0]["phase"] == "intake", "checkpoint_chain must begin at intake")
        checkpoint = checkpoints[-1]
        require(checkpoint["phase"] == "master_locked", "production requires a master_locked checkpoint")
        require(checkpoint["brand_id"] == self.brand_id, "master_locked checkpoint brand differs from the project")
        require(checkpoint["route"] == self.design_record["route"], "master_locked checkpoint route differs from the project")
        checkpoint_session_id = checkpoint["session_scope"].get("session_id")
        require(
            isinstance(checkpoint_session_id, str) and checkpoint_session_id,
            "master_locked checkpoint requires a non-empty session_id",
        )
        require(checkpoint_session_id == session_id, "attestation session_id differs from checkpoint_chain")
        routing_record = value["routing_audit"]
        require(
            isinstance(routing_record, dict) and set(routing_record) == {"path", "sha256", "session_nonce"},
            "routing_audit attestation must contain path, sha256, and session_nonce",
        )
        routing_path = Path(routing_record["path"]).expanduser()
        if not routing_path.is_absolute():
            routing_path = attestation_path.parent / routing_path
        require(not contains_project_state_path(routing_path), "routing audit must not be stored in project .omx state")
        routing_path = routing_path.resolve()
        require(routing_path.is_file(), f"routing audit file is missing: {routing_path}")
        require(routing_record["sha256"] == sha256(routing_path), "routing audit hash differs from the current file")
        from verify_routing_audit import validate_audit

        routing_validation = validate_audit(
            load_json(routing_path),
            expected_checkpoint_sha256=checkpoint_hashes[-1],
            expected_session_id=checkpoint_session_id,
            expected_session_nonce=routing_record["session_nonce"],
            expected_data_classification=checkpoint["external_data"]["classification"],
        )
        require(routing_validation["status"] == "valid", f"routing audit is invalid: {routing_validation['errors']}")
        locked = checkpoint["locked_master"]
        require(locked["symbol_sha256"] == symbol_hash, "checkpoint symbol hash differs from the approved master")
        require(locked["wordmark_sha256"] == wordmark_hash, "checkpoint wordmark hash differs from the approved master")
        require(locked["approval_board_sha256"] == approval_board_hash, "checkpoint approval board hash differs")
        require(locked["approval_report_sha256"] == approval_report_hash, "checkpoint approval report hash differs")
        require(locked["primary_colors"] == colors, "checkpoint primary colors differ from the approved project")
        require(Path(locked["symbol_file_path"]).expanduser().resolve() == self.symbol_source, "checkpoint symbol path differs")
        require(Path(locked["wordmark_file_path"]).expanduser().resolve() == self.wordmark_source, "checkpoint wordmark path differs")
        require(Path(locked["displayed_file_path"]).expanduser().resolve() == approval_board, "checkpoint board path differs")
        require(Path(locked["approval_report_file_path"]).expanduser().resolve() == approval_report_path, "checkpoint report path differs")
        gate_type = "existing-master-confirmation" if self.design_record["route"] == "existing-approved-master" else "master-lock"
        checkpoint_confirmations = [item for item in checkpoint["gates"]["confirmations"] if item["type"] == gate_type]
        require(len(checkpoint_confirmations) == 1, "master_locked checkpoint requires exactly one master confirmation")
        checkpoint_confirmation = checkpoint_confirmations[0]
        require(checkpoint_confirmation["source"] == confirmation["source"], "checkpoint confirmation source differs")
        require(checkpoint_confirmation["confirmed_at"] == confirmation["confirmed_at"], "checkpoint confirmation time differs")
        if self.design_record["route"] in {"new-brand", "rebrand"}:
            require(checkpoint["directions"] == self.design_record["directions"], "checkpoint directions differ from design_record")
            require(
                checkpoint["selected_direction_id"] == self.design_record["selected_direction_id"],
                "checkpoint selected direction differs from design_record",
            )
            require(
                checkpoint["direction_decision"] == self.design_record["direction_decision"],
                "checkpoint final direction decision differs from design_record",
            )
            require(
                checkpoint["derivation_history"] == self.design_record["derivation_history"],
                "checkpoint derivation history differs from design_record",
            )
        self.approval_board_source = approval_board
        self.approval_report_source = approval_report_path
        self.checkpoints_for_proof = copy.deepcopy(checkpoints)
        self.checkpoint_source_hashes = checkpoint_hashes.copy()
        checkpoint_session_hash = sha256_bytes(checkpoint_session_id.encode("utf-8"))
        redacted_checkpoint = redact_checkpoint_snapshot(checkpoint, checkpoint_session_hash)
        return {
            "schema_version": 1,
            "attestation_sha256": sha256(attestation_path),
            "session_scope": {
                "storage": session_scope["storage"],
                "shared_project_state_allowed": False,
                "session_id_sha256": sha256_bytes(session_id.encode("utf-8")),
            },
            "brand_id": self.brand_id,
            "route": self.design_record["route"],
            "symbol_sha256": symbol_hash,
            "wordmark_sha256": wordmark_hash,
            "approval_board_sha256": approval_board_hash,
            "approval_report_sha256": approval_report_hash,
            "master_locked_checkpoint_sha256": checkpoint_hashes[-1],
            "checkpoint_chain_sha256": canonical_sha256(checkpoint_hashes),
            "checkpoint_session_id_sha256": checkpoint_session_hash,
            "checkpoint_history_sha256": canonical_sha256(
                {
                    "direction_sets": redacted_checkpoint.get("direction_sets", []),
                    "direction_decision": redacted_checkpoint.get("direction_decision"),
                    "selected_direction_id": redacted_checkpoint.get("selected_direction_id"),
                    "derivation_history": redacted_checkpoint.get("derivation_history", []),
                    "rejection_history": redacted_checkpoint.get("rejection_history", []),
                    "external_data": redacted_checkpoint["external_data"],
                }
            ),
            "routing_audit": {
                "status": routing_validation["status"],
                "assurance": routing_validation["assurance"],
                "verification_scope": "construction-time-only",
                "packaged_replay_proof": False,
                "source_kind": routing_validation["source_kind"],
                "data_classification": routing_validation["data_classification"],
                "audit_sha256": routing_record["sha256"],
                "checkpoint_sha256": checkpoint_hashes[-1],
                "session_nonce_sha256": sha256_bytes(routing_record["session_nonce"].encode("utf-8")),
                "limitations": copy.deepcopy(routing_validation["limitations"]),
            },
            "displayed_at": displayed_at,
            "approval_report": {
                "source": "exact-local-svg-render",
                "rendered_at": rendered_at,
                "symbol_sha256": symbol_hash,
                "wordmark_sha256": wordmark_hash,
                "palette_sha256": approval_report["palette_sha256"],
                "approval_board_sha256": approval_board_hash,
                "displayed_at": displayed_at,
                "render_input_sha256": approval_report["render_input_sha256"],
                "renderer": copy.deepcopy(approval_report["renderer"]),
                "locale": copy.deepcopy(approval_report["locale"]),
            },
            "primary_colors": colors,
            "confirmation": copy.deepcopy(confirmation),
            "confirmed_by_user": True,
            "approval_assurance": "session-evidence-structurally-validated",
        }

    def write_approval_evidence(self) -> None:
        evidence_root = self.output / self.names["approval_evidence"]
        board_path = evidence_root / self.names["approval_board"]
        report_path = evidence_root / self.names["approval_report"]
        attestation_path = self.master_lock_attestation
        board_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.approval_board_source, board_path)
        self.register(board_path, "master-approval-board", layout="approval", background="#F4F2EC")
        packaged_report = {
            "schema_version": 1,
            "source_report_sha256": attestation_path["approval_report_sha256"],
            **copy.deepcopy(attestation_path["approval_report"]),
        }
        report_path.write_text(json.dumps(packaged_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.register(report_path, "master-approval-report", layout="approval")

    def write_checkpoint_proof(self) -> None:
        session_hash = self.master_lock_attestation["checkpoint_session_id_sha256"]
        snapshots = [redact_checkpoint_snapshot(checkpoint, session_hash) for checkpoint in self.checkpoints_for_proof]
        proof = {
            "schema_version": 1,
            "assurance": "session-evidence-structurally-validated",
            "identity_assurance": "not-cryptographic-user-identity-authentication",
            "checkpoint_chain_sha256": self.master_lock_attestation["checkpoint_chain_sha256"],
            "source_checkpoint_sha256": self.checkpoint_source_hashes,
            "session_id_sha256": session_hash,
            "snapshots": snapshots,
        }
        filename = self.names.get("checkpoint_proof", "session-checkpoint-proof.json")
        path = self.output / self.names["approval_evidence"] / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(proof, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.register(path, "session-checkpoint-proof", layout="approval")

    def _resolve_input(self, value: str | None, field: str) -> Path:
        require(isinstance(value, str) and value, f"{field} is required")
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = self.config_root / candidate
        require(not contains_project_state_path(candidate), f"{field} must not reference project .omx state")
        candidate = candidate.resolve()
        require(candidate.is_file(), f"{field} not found: {candidate}")
        return candidate

    def _names(self) -> dict[str, str]:
        names = copy.deepcopy(self.locale["file_names"])
        return {key: str(value).replace("{{brand_name}}", self.display_name) for key, value in names.items()}

    def rel(self, path: Path) -> str:
        return path.relative_to(self.output).as_posix()

    def register(self, path: Path, role: str, **metadata: Any) -> None:
        relative = self.rel(path)
        require(relative not in self.records, f"duplicate asset record: {relative}")
        recipe_inputs = {
            "role": role,
            "variant": metadata.get("variant"),
            "background": metadata.get("background"),
            "layout": metadata.get("layout"),
            "size": metadata.get("size"),
        }
        algorithms = {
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
        require(role in algorithms, f"unknown derivation recipe role: {role}")
        record = {
            "path": relative,
            "role": role,
            "format": path.suffix.lstrip(".").lower(),
            "width": None,
            "height": None,
            "mode": None,
            "transparent": None,
            "variant": metadata.pop("variant", None),
            "background": metadata.pop("background", None),
            "layout": metadata.pop("layout", None),
            "size": metadata.pop("size", None),
            "sha256": sha256(path),
            "source_master_sha256": self.master_hash,
            "include_in_zip": metadata.pop("include_in_zip", True),
            "derivation_recipe": {
                "schema_version": 1,
                "algorithm": algorithms[role],
                "inputs": recipe_inputs,
            },
        }
        if path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            record.update(image_meta(path))
        require(not metadata, f"unknown asset metadata: {sorted(metadata)}")
        self.records[relative] = record

    def save_png(self, image: Image.Image, path: Path, role: str, **metadata: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, format="PNG", optimize=True)
        self.register(path, role, **metadata)

    def write_vectors(self) -> dict[tuple[str, str], Path]:
        master_root = self.output / self.names["master"]
        master_root.mkdir(parents=True, exist_ok=True)
        master_suffix = self.locale["asset_tokens"]["master_suffix"]
        symbol_master = master_root / f"{self.display_name}-{self.names['symbol']}-{master_suffix}.svg"
        wordmark_master = master_root / f"{self.display_name}-{self.names['wordmark']}-{master_suffix}.svg"
        shutil.copy2(self.symbol_source, symbol_master)
        shutil.copy2(self.wordmark_source, wordmark_master)
        self.register(symbol_master, "source-master", layout="symbol")
        self.register(wordmark_master, "source-master", layout="wordmark")
        self.paths["source_master.symbol"] = symbol_master
        self.paths["source_master.wordmark"] = wordmark_master

        titles = self.locale["svg_titles"]
        roles = {
            "symbol": compose_standalone(self.symbol_root, "symbol", f"{self.display_name} {titles['symbol']}"),
            "wordmark": compose_standalone(self.wordmark_root, "wordmark", f"{self.display_name} {titles['wordmark']}"),
            "horizontal": compose_horizontal(self.symbol_root, self.wordmark_root, f"{self.display_name} {titles['horizontal']}"),
            "vertical": compose_vertical(self.symbol_root, self.wordmark_root, f"{self.display_name} {titles['vertical']}"),
        }
        output: dict[tuple[str, str], Path] = {}
        role_names = {
            "symbol": self.names["symbol"],
            "wordmark": self.names["wordmark"],
            "horizontal": self.names["horizontal"],
            "vertical": self.names["vertical"],
        }
        for role, color_root in roles.items():
            for variant, color in (("color", None), ("black", "#000000"), ("white", "#FFFFFF")):
                root = copy.deepcopy(color_root)
                if color:
                    apply_monochrome(root, color)
                path = (
                    self.output
                    / self.names["vector"]
                    / role_names[role]
                    / self.names[variant]
                    / f"{self.display_name}-{role_names[role]}-{self.names[variant]}.svg"
                )
                write_svg(root, path)
                self.register(path, "vector-variant", variant=variant, layout=role)
                output[(role, variant)] = path
        self.paths.update({f"vector.{role}.{variant}": path for (role, variant), path in output.items()})
        return output

    @staticmethod
    def dimensions(path: Path, width: int | None = None, height: int | None = None) -> tuple[int, int]:
        root = ET.fromstring(path.read_bytes())
        _, _, view_width, view_height = parse_viewbox(root)
        ratio = view_width / view_height
        if width is not None:
            return width, max(1, round(width / ratio))
        require(height is not None, "width or height is required")
        return max(1, round(height * ratio)), height

    def render_variant(self, path: Path, width: int | None = None, height: int | None = None) -> Image.Image:
        target_width, target_height = self.dimensions(path, width=width, height=height)
        return self.renderer.render(path, target_width, target_height)

    def write_png_assets(self, vectors: dict[tuple[str, str], Path]) -> None:
        png_root = self.output / self.names["png"]
        for variant in ("color", "black", "white"):
            for size in self.symbol_sizes:
                image = self.render_variant(vectors[("symbol", variant)], width=size)
                path = (
                    png_root
                    / self.names["symbol"]
                    / self.names[variant]
                    / f"{self.display_name}-{self.names['symbol']}-{self.names[variant]}-{size}px.png"
                )
                self.save_png(image, path, "symbol-png", variant=variant, layout="symbol", size=size, background="transparent")

        for shape in self.app_icon_shapes:
            shape_name = self.locale["shape_names"][shape]
            for size in self.app_icon_sizes:
                symbol = self.render_variant(vectors[("symbol", "color")], width=max(64, size))
                icon = create_app_icon(symbol, size, shape, self.dark)
                path = png_root / self.names["app"] / shape_name / f"{self.display_name}-{shape_name}-{size}px.png"
                self.save_png(icon, path, "app-icon", variant="color", layout=shape, size=size, background=self.dark)
                if shape == "rounded" and size == 1024:
                    self.paths["app_icon_1024"] = path

        lockup_variants = (
            ("transparent-dark", "color", None, self.ink),
            ("transparent-light", "white", None, "#FFFFFF"),
            ("dark-background", "color", self.dark, "#FFFFFF"),
            ("light-background", "color", self.light, self.ink),
            ("black", "black", None, "#000000"),
            ("white", "white", None, "#FFFFFF"),
        )
        lockup_names = {
            **self.locale["variant_names"],
            "black": self.names["black"],
            "white": self.names["white"],
        }
        for role in ("horizontal", "vertical"):
            folder = self.names[role]
            for size in self.lockup_sizes:
                for variant_name, vector_variant, background, _ in lockup_variants:
                    vector = vectors[(role, vector_variant)]
                    if role == "horizontal":
                        image = self.render_variant(vector, width=size)
                    else:
                        raw = self.render_variant(vector, height=round(size * 0.78))
                        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                        image.alpha_composite(raw, ((size - raw.width) // 2, (size - raw.height) // 2))
                    image = add_background(image, background)
                    path = (
                        png_root
                        / folder
                        / lockup_names[variant_name]
                        / f"{self.display_name}-{folder}-{lockup_names[variant_name]}-{size}px.png"
                    )
                    self.save_png(
                        image,
                        path,
                        "lockup-png",
                        variant=variant_name,
                        layout=role,
                        size=size,
                        background=background or "transparent",
                    )
                    if role == "horizontal" and size == 1024 and variant_name == "transparent-dark":
                        self.paths["horizontal_lockup"] = path
                    if role == "vertical" and size == 1024 and variant_name == "transparent-dark":
                        self.paths["vertical_lockup"] = path

        tray = self.render_variant(vectors[("symbol", "black")], width=22)
        asset_tokens = self.locale["asset_tokens"]
        tray_path = png_root / self.names["system"] / f"{self.display_name}-{asset_tokens['tray_template']}-22px.png"
        self.save_png(tray, tray_path, "tray-icon", variant="black", layout="symbol", size=22, background="transparent")
        self.paths["tray_icon"] = tray_path
        for size in self.favicon_sizes:
            favicon = self.render_variant(vectors[("symbol", "color")], width=size)
            path = png_root / self.names["system"] / f"{self.display_name}-{asset_tokens['favicon']}-{size}px.png"
            self.save_png(favicon, path, "favicon", variant="color", layout="symbol", size=size, background="transparent")
            if size == 32:
                self.paths["favicon_32"] = path
        social_symbol = self.render_variant(vectors[("symbol", "color")], width=800)
        social = create_app_icon(social_symbol, 1024, "circle", self.dark)
        social_path = png_root / self.names["social"] / f"{self.display_name}-{asset_tokens['social_avatar']}-1024px.png"
        self.save_png(social, social_path, "social-avatar", variant="color", layout="circle", size=1024, background=self.dark)
        self.paths["social_avatar"] = social_path

    def new_atlas(self, number: int, title: str, subtitle: str) -> Image.Image:
        page = Image.new("RGBA", self.atlas_size, rgba(self.dark))
        draw = ImageDraw.Draw(page)
        draw.text((72, 46), f"{number:02d}", font=self.font_book.get(26, True), fill=rgba(self.accent))
        draw.text((130, 36), title, font=self.font_book.get(48, True), fill=rgba("#FFFFFF"))
        draw.text((132, 104), subtitle, font=self.font_book.get(23), fill=rgba("#93A4B8"))
        draw.line((72, 154, 1848, 154), fill=rgba("#334155"), width=2)
        footer = self.display_name
        if self.visible_credit:
            footer += f" · {self.locale['footer_credit']}"
        draw.text((72, 1142), footer, font=self.font_book.get(18), fill=rgba("#93A4B8"))
        draw.text((1740, 1142), f"{number:02d}/{self.atlas_pages:02d}", font=self.font_book.get(18, True), fill=rgba("#93A4B8"))
        return page

    @staticmethod
    def card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], fill: str = "#111C2C") -> None:
        x, y, width, height = box
        draw.rounded_rectangle((x, y, x + width, y + height), radius=28, fill=rgba(fill), outline=rgba("#334155"), width=2)

    def write_atlas(self, vectors: dict[tuple[str, str], Path]) -> list[Path]:
        atlas_root = self.output / self.names["atlas"]
        atlas_root.mkdir(parents=True, exist_ok=True)
        symbol = self.render_variant(vectors[("symbol", "color")], width=720)
        wordmark = self.render_variant(vectors[("wordmark", "white")], width=780)
        horizontal = self.render_variant(vectors[("horizontal", "white")], width=1100)
        horizontal_color = self.render_variant(vectors[("horizontal", "color")], width=1100)
        vertical = self.render_variant(vectors[("vertical", "color")], height=720)
        app = Image.open(self.paths["app_icon_1024"]).convert("RGBA")
        pages: list[tuple[str, Image.Image]] = []

        titles = self.locale["page_titles"]
        subtitles = self.locale["page_subtitles"]
        labels = self.locale["labels"]
        page = self.new_atlas(1, f"{self.display_name} {titles[0]}", self.tagline or subtitles[0])
        draw = ImageDraw.Draw(page)
        self.card(draw, (72, 194, 1776, 900), "#0D1726")
        paste_center(page, app, (150, 280, 690, 690))
        paste_center(page, wordmark, (900, 340, 800, 220))
        draw_wrapped(
            draw,
            (940, 650),
            self.positioning or self.locale["default_positioning"],
            self.font_book.get(30),
            rgba("#C7D2E0"),
            700,
            16,
        )
        pages.append(("cover", page))

        page = self.new_atlas(2, titles[1], subtitles[1])
        draw = ImageDraw.Draw(page)
        for x, label, image in ((72, labels["symbol"], symbol), (664, labels["wordmark"], wordmark), (1256, labels["horizontal"], horizontal)):
            self.card(draw, (x, 214, 520, 790))
            draw.text((x + 32, 246), label, font=self.font_book.get(26, True), fill=rgba(self.accent))
            paste_center(page, image, (x + 40, 320, 440, 560))
        pages.append(("logo-family", page))

        page = self.new_atlas(3, titles[2], subtitles[2])
        draw = ImageDraw.Draw(page)
        self.card(draw, (72, 214, 1040, 820))
        for index in range(11):
            x = 150 + index * 86
            y = 300 + index * 66
            draw.line((x, 300, x, 960), fill=rgba("#334155", 120), width=1)
            draw.line((150, y, 1010, y), fill=rgba("#334155", 120), width=1)
        paste_center(page, symbol, (250, 320, 660, 620))
        self.card(draw, (1144, 214, 704, 820))
        draw.text((1190, 260), labels["minimum_size"], font=self.font_book.get(28, True), fill=rgba(self.accent))
        y = 360
        for size in [size for size in (16, 20, 24, 32, 48, 64, 96, 128) if size in self.symbol_sizes][:5]:
            icon = self.render_variant(vectors[("symbol", "color")], width=size)
            page.alpha_composite(icon, (1220, y))
            draw.text((1420, y + max(0, size // 2 - 14)), f"{size}px", font=self.font_book.get(24), fill=rgba("#FFFFFF"))
            y += max(96, size + 28)
        pages.append(("construction", page))

        page = self.new_atlas(4, titles[3], subtitles[3])
        draw = ImageDraw.Draw(page)
        palette_entries = semantic_palette_entries(
            self.primary_colors, self.dark, self.light, self.ink, labels
        )
        for index, (role, color) in enumerate(palette_entries):
            x = 72 + (index % 3) * 592
            y = 214 + (index // 3) * 410
            self.card(draw, (x, y, 560, 360))
            draw.rounded_rectangle((x + 30, y + 32, x + 530, y + 210), radius=24, fill=rgba(color))
            draw.text((x + 30, y + 242), role, font=self.font_book.get(22, True), fill=rgba(self.accent))
            draw.text((x + 30, y + 292), color, font=self.font_book.get(30, True), fill=rgba("#FFFFFF"))
        pages.append(("color", page))

        page = self.new_atlas(5, titles[4], subtitles[4])
        draw = ImageDraw.Draw(page)
        arrangements = [
            (72, 214, 860, 360, horizontal_color, self.light),
            (964, 214, 884, 360, self.render_variant(vectors[("horizontal", "white")], width=1100), self.dark),
            (72, 606, 860, 430, vertical, self.light),
            (964, 606, 884, 430, self.render_variant(vectors[("vertical", "white")], height=720), self.dark),
        ]
        for x, y, width, height, image, background in arrangements:
            draw.rounded_rectangle((x, y, x + width, y + height), radius=28, fill=rgba(background), outline=rgba("#334155"), width=2)
            paste_center(page, image, (x + 40, y + 40, width - 80, height - 80))
        pages.append(("layout", page))

        page = self.new_atlas(6, titles[5], subtitles[5])
        draw = ImageDraw.Draw(page)
        self.card(draw, (72, 214, 780, 820))
        paste_center(page, app, (160, 300, 600, 600))
        self.card(draw, (884, 214, 964, 820))
        y = 300
        for size in [value for value in self.app_icon_sizes if value <= 128]:
            icon = Image.open(self.output / self.records[next(key for key, value in self.records.items() if value["role"] == "app-icon" and value["layout"] == "rounded" and value["size"] == size)]["path"]).convert("RGBA")
            page.alpha_composite(icon, (980, y))
            draw.text((1320, y + max(0, size // 2 - 14)), f"{size}px", font=self.font_book.get(24), fill=rgba("#FFFFFF"))
            y += max(86, min(size, 160) + 26)
            if y > 960:
                break
        pages.append(("app-icons", page))

        page = self.new_atlas(7, titles[6], subtitles[6])
        draw = ImageDraw.Draw(page)
        self.card(draw, (72, 214, 1776, 820))
        paste_center(page, wordmark, (180, 300, 1560, 260))
        draw.text(
            (180, 650),
            f"{labels['typography_source']}: {self.font_family}",
            font=self.font_book.get(30, True),
            fill=rgba(self.accent),
        )
        draw_wrapped(
            draw,
            (180, 720),
            f"{labels['license_record']}: {self.font_license}",
            self.font_book.get(26),
            rgba("#C7D2E0"),
            1500,
            16,
        )
        pages.append(("typography", page))

        page = self.new_atlas(8, titles[7], subtitles[7])
        draw = ImageDraw.Draw(page)
        rules = [(("✓" if kind == "check" else "×"), text) for kind, text in self.locale["usage_rules"]]
        for index, (mark, rule) in enumerate(rules):
            x = 72 + (index % 2) * 888
            y = 214 + (index // 2) * 270
            self.card(draw, (x, y, 856, 230))
            color = self.accent if mark == "✓" else "#FF5C5C"
            draw.text((x + 42, y + 62), mark, font=self.font_book.get(68, True), fill=rgba(color))
            draw_wrapped(draw, (x + 145, y + 70), rule, self.font_book.get(28), rgba("#FFFFFF"), 650, 12)
        pages.append(("usage", page))

        page = self.new_atlas(9, titles[8], subtitles[8])
        draw = ImageDraw.Draw(page)
        self.card(draw, (72, 214, 760, 820))
        tree = [
            self.names["master"],
            self.names["vector"],
            self.names["png"],
            self.names["atlas"],
            self.names["pdf"],
            self.names["manifest"],
            self.names["guide"],
            self.names["zip"],
        ]
        draw.text((120, 260), labels["package"], font=self.font_book.get(32, True), fill=rgba(self.accent))
        for index, name in enumerate(tree):
            draw.text((160, 340 + index * 72), f"├─ {name}", font=self.font_book.get(24), fill=rgba("#D7E0EA"))
        self.card(draw, (864, 214, 984, 820))
        integration = self.locale["integration_labels"]
        mappings = [
            f"{integration['app']} → {max(self.app_icon_sizes)}px {integration['rounded_icon']}",
            f"{integration['tray']} → 22px {integration['monochrome_template']}",
            f"{integration['favicon']} → {'/'.join(str(size) for size in self.favicon_sizes)}px",
            f"{integration['header']} → {integration['horizontal_lockup']}",
            f"{integration['brand_page']} → {integration['vertical_lockup']}",
            f"{integration['print']} → {integration['svg_master']}",
        ]
        draw.text((912, 260), labels["integration"], font=self.font_book.get(32, True), fill=rgba(self.accent))
        for index, item in enumerate(mappings):
            draw.text((920, 360 + index * 92), item, font=self.font_book.get(26), fill=rgba("#FFFFFF"))
        pages.append(("delivery", page))

        selected = [(section, page) for section, page in pages if section in self.atlas_sections]
        require([section for section, _ in selected] == list(self.atlas_sections), "profile atlas_sections must follow the canonical section order")
        paths: list[Path] = []
        for index, (_, page) in enumerate(selected, start=1):
            draw = ImageDraw.Draw(page)
            draw.rectangle((58, 28, 126, 105), fill=rgba(self.dark))
            draw.text((72, 46), f"{index:02d}", font=self.font_book.get(26, True), fill=rgba(self.accent))
            draw.rectangle((1690, 1125, 1855, 1180), fill=rgba(self.dark))
            draw.text((1740, 1142), f"{index:02d}/{self.atlas_pages:02d}", font=self.font_book.get(18, True), fill=rgba("#93A4B8"))
            path = atlas_root / f"{index:02d}-{self.display_name}-{self.names['system_title']}.png"
            self.save_png(page.convert("RGB"), path, "guideline-atlas", variant="color", layout=f"page-{index}", size=self.atlas_size[0], background=self.dark)
            paths.append(path)
        return paths

    def write_contact_sheet(self, pages: list[Path]) -> Path:
        sheet = Image.new("RGB", (1920, 1280), rgb(self.dark))
        for index, path in enumerate(pages):
            with Image.open(path) as image:
                thumb = image.convert("RGB").resize((580, 362), Image.Resampling.LANCZOS)
            x = 60 + (index % 3) * 620
            y = 70 + (index // 3) * 400
            sheet.paste(thumb, (x, y))
        path = self.output / self.names["contact"]
        self.save_png(sheet, path, "atlas-overview", variant="color", layout="contact-sheet", size=1920, background=self.dark)
        self.paths["contact"] = path
        return path

    def write_pdf(self, pages: list[Path]) -> Path:
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas as pdf_canvas

        path = self.output / self.names["pdf"]
        width, height = self.atlas_size
        canvas = pdf_canvas.Canvas(str(path), pagesize=(width, height), pageCompression=1, invariant=1)
        canvas.setTitle(f"{self.display_name} {self.locale['pdf']['title_suffix']}")
        canvas.setAuthor(SKILL_AUTHOR)
        canvas.setSubject(self.locale["pdf"]["subject"])
        canvas.setCreator(SKILL_NAME)
        for page in pages:
            canvas.drawImage(ImageReader(str(page)), 0, 0, width=width, height=height, preserveAspectRatio=False, mask="auto")
            canvas.showPage()
        canvas.save()
        self.register(path, "brand-guidelines-pdf", layout=f"{len(pages)}-pages")
        self.paths["pdf"] = path
        return path

    def write_integration_guide(self) -> Path:
        template = str(self.locale["integration_guide_template"])
        list_separator = "、" if self.zh else ", "
        notes_separator = "；" if self.zh else "; "
        palette_notes = list_separator.join(
            f"{role}: {color}"
            for role, color in semantic_palette_entries(
                self.primary_colors, self.dark, self.light, self.ink, self.locale["labels"]
            )
        )
        replacements = {
            "{{brand_name}}": self.display_name,
            "{{app_icon_1024}}": self.rel(self.paths["app_icon_1024"]),
            "{{tray_icon}}": self.rel(self.paths["tray_icon"]),
            "{{favicon_32}}": self.rel(self.paths["favicon_32"]),
            "{{horizontal_lockup}}": self.rel(self.paths["horizontal_lockup"]),
            "{{vertical_lockup}}": self.rel(self.paths["vertical_lockup"]),
            "{{social_avatar}}": self.rel(self.paths["social_avatar"]),
            "{{vector_master}}": self.rel(self.paths["source_master.symbol"]),
            "{{favicon_sizes}}": "/".join(str(size) for size in self.favicon_sizes),
            "{{palette_notes}}": palette_notes,
            "{{font_notes}}": f"{self.font_family}{notes_separator}{self.font_license}",
            "{{profile}}": self.profile_id,
            "{{locale}}": self.language,
            "{{visible_credits}}": f"---\n{self.locale['footer_credit']}" if self.visible_credit else "",
        }
        for key, value in replacements.items():
            template = template.replace(key, value)
        path = self.output / self.names["guide"]
        path.write_text(template, encoding="utf-8")
        self.register(path, "integration-guide")
        self.paths["guide"] = path
        return path

    def write_build_report(self) -> Path:
        path = self.output / self.names["report"]
        report = {
            "schema_version": 2,
            "status": "built-awaiting-independent-verification",
            "brand_id": self.brand_id,
            "display_name": self.display_name,
            "deterministic_timestamp": FIXED_TIMESTAMP,
            "renderer": self.renderer.name,
            "toolchain": self._toolchain(),
            "reproducibility": {
                "byte_determinism_scope": "same locked inputs and identical toolchain signature",
                "cross_toolchain_claim": "semantic and visual equivalence only; byte identity must be re-established",
            },
            "source_masters": {"symbol_sha256": self.symbol_hash, "wordmark_sha256": self.wordmark_hash},
            "combined_master_sha256": self.master_hash,
            "profile": {
                "requested": self.requested_profile_id,
                "id": self.profile_id,
                "contract_sha256": self.profile_hash,
                "resolved": self.profile,
            },
            "locale": {
                "requested": self.requested_language,
                "resolved": self.language,
                "fallback_used": self.requested_language != self.language,
                "pack_sha256": self.locale_hash,
                "contract_id": self.locale["contract_id"],
                "contract_sha256": self.locale_contract_hash,
                "resolved_contract": self.locale,
            },
            "production_policy": self._production_policy(),
            "design_record": self.design_record,
            "master_lock_attestation": self.master_lock_attestation,
            "provenance": {"skill": SKILL_NAME, "version": SKILL_VERSION, "author": SKILL_AUTHOR},
            "credits": {"visible": self.visible_credit},
            "asset_count_before_manifest": len(self.records) + 1,
            "script_scope": {
                "project_state_used": False,
                "session_checkpoint_read": True,
                "undeclared_writes": False,
            },
        }
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.register(path, "build-report")
        self.paths["report"] = path
        return path

    def _toolchain(self) -> dict[str, Any]:
        return {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine() or "unknown",
            "zlib": zlib.ZLIB_VERSION,
            "pillow": distribution_version("Pillow"),
            "reportlab": distribution_version("reportlab"),
            "pypdf": distribution_version("pypdf"),
            "jsonschema": distribution_version("jsonschema"),
            "renderer": self.renderer.signature(),
            "font": {
                "file": self.font_book.path.name,
                "sha256": sha256(self.font_book.path),
                "glyph_smoke_sha256": self.glyph_smoke_sha256,
            },
            "config_sha256": self.config_hash,
            "profile_sha256": self.profile_hash,
            "locale_sha256": self.locale_hash,
            "locale_contract_sha256": self.locale_contract_hash,
            "locale_registry_sha256": sha256(TRUSTED_LOCALE_REGISTRY),
            "compatibility_matrix_sha256": sha256(ASSETS_ROOT / "compatibility-matrix.json"),
            "builder_sha256": sha256(Path(__file__).resolve()),
            "svg_policy_sha256": sha256(Path(__file__).resolve().with_name("svg_policy.py")),
            "derivation_verifier_sha256": sha256(Path(__file__).resolve().with_name("verify_asset_derivations.py")),
            "package_verifier_sha256": sha256(Path(__file__).resolve().with_name("verify_brand_package.py")),
            "pdf_renderer": executable_signature("pdftoppm"),
        }

    def _production_policy(self) -> dict[str, Any]:
        return {
            "policy_version": POLICY_VERSION,
            "svg_text_policy": self.svg_text_policy,
            "color_authority": self.color_authority,
            "master_paints": {"symbol": self.symbol_paints, "wordmark": self.wordmark_paints},
            "declared_primary_verified": True,
            "primary_role_authority": "user-approved-master-lock-attestation",
        }

    def write_manifest(self) -> Path:
        path = self.output / self.names["manifest"]
        assets = [self.records[key] for key in sorted(self.records)]
        manifest = {
            "schema_version": 2,
            "brand": {"id": self.brand_id, "display_name": self.display_name, "language": self.language},
            "package_root": f"{self.display_name}-{self.locale['package_root_suffix']}",
            "source_masters": {
                "symbol": {"path": self.rel(self.paths["source_master.symbol"]), "sha256": self.symbol_hash},
                "wordmark": {"path": self.rel(self.paths["source_master.wordmark"]), "sha256": self.wordmark_hash},
            },
            "palette": {"primary": self.primary_colors, "dark": self.dark, "light": self.light, "ink": self.ink, "accent": self.accent},
            "typography": {"family": self.font_family, "license": self.font_license},
            "render_contract": {
                "schema_version": 1,
                "display_name": self.display_name,
                "tagline": self.tagline,
                "positioning": self.positioning,
                "profile_id": self.profile_id,
                "locale_contract_sha256": self.locale_contract_hash,
                "palette_sha256": canonical_sha256(
                    {"primary": self.primary_colors, "dark": self.dark, "light": self.light, "ink": self.ink, "accent": self.accent}
                ),
                "font": copy.deepcopy(self._toolchain()["font"]),
                "renderer": copy.deepcopy(self.renderer.signature()),
                "visible_credit": self.visible_credit,
            },
            "profile": {
                "requested": self.requested_profile_id,
                "id": self.profile_id,
                "contract_sha256": self.profile_hash,
                "resolved": self.profile,
            },
            "locale": {
                "requested": self.requested_language,
                "resolved": self.language,
                "fallback_used": self.requested_language != self.language,
                "pack_sha256": self.locale_hash,
                "contract_id": self.locale["contract_id"],
                "contract_sha256": self.locale_contract_hash,
                "resolved_contract": self.locale,
            },
            "production_policy": self._production_policy(),
            "design_record": self.design_record,
            "master_lock_attestation": self.master_lock_attestation,
            "provenance": {"skill": SKILL_NAME, "version": SKILL_VERSION, "author": SKILL_AUTHOR},
            "credits": {"visible": self.visible_credit},
            "toolchain": self._toolchain(),
            "assets": assets,
            "zip_contract": {
                "manifest_member": self.names["manifest"],
                "member_order": "posix-path-ascending",
                "timestamp": FIXED_TIMESTAMP,
                "self_hash_excluded": True,
                "zip_hash_excluded": True,
            },
        }
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.paths["manifest"] = path
        return path

    def write_zip(self, manifest_path: Path) -> Path:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        root = manifest["package_root"]
        members = [manifest_path, *[self.output / asset["path"] for asset in manifest["assets"] if asset["include_in_zip"]]]
        archive_path = self.output / self.names["zip"]
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(members, key=lambda item: self.rel(item)):
                member = PurePosixPath(root) / self.rel(path)
                info = zipfile.ZipInfo(member.as_posix(), date_time=ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                info.create_system = 3
                archive.writestr(info, path.read_bytes())
        self.paths["zip"] = archive_path
        return archive_path

    def build(self) -> dict[str, Any]:
        vectors = self.write_vectors()
        self.write_png_assets(vectors)
        self.write_approval_evidence()
        self.write_checkpoint_proof()
        pages = self.write_atlas(vectors)
        self.write_contact_sheet(pages)
        self.write_pdf(pages)
        self.write_integration_guide()
        self.write_build_report()
        manifest = self.write_manifest()
        archive = self.write_zip(manifest)
        return {
            "status": "built-awaiting-independent-verification",
            "brand": self.display_name,
            "output": str(self.output),
            "asset_count": len(self.records),
            "atlas_pages": len(pages),
            "pdf": str(self.paths["pdf"]),
            "manifest": str(manifest),
            "zip": str(archive),
            "renderer": self.renderer.name,
            "source_master_sha256": self.master_hash,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--master-lock-attestation",
        type=Path,
        required=True,
        help="Session-scoped JSON proof of the exact user-approved SVG masters, approval board, and primary colors.",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw_final_output = args.output.expanduser()
    final_output = raw_final_output.resolve(strict=False)
    staging: Path | None = None
    publication_root: Path | None = None
    publication_candidate: Path | None = None
    try:
        require(not contains_project_state_path(raw_final_output), "output must not reference project .omx state")
        require(final_output.name not in {"", ".", ".."}, "unsafe output directory")
        require(not final_output.exists(), f"output directory must not already exist: {final_output}")
        final_output.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{final_output.name}.staging-", dir=final_output.parent))
        report = PackageBuilder(args.config, args.master_lock_attestation, staging).build()
        # Verify in-process so the transaction does not depend on spawning a
        # second Python runtime with a potentially different dependency set.
        from verify_brand_package import _verify_snapshot as verify_staged_package

        publication_root = Path(tempfile.mkdtemp(prefix=f".{final_output.name}.publication-", dir=final_output.parent))
        publication_root.chmod(0o700)
        publication_candidate = publication_root / "verified-package"
        snapshot_package(staging, publication_candidate)
        checked = verify_staged_package(publication_candidate)
        require(checked.get("status") == "ok", f"staged package verification failed: {checked}")
        atomic_publish_directory_no_replace(publication_candidate, final_output)
        publication_candidate = None
        publication_root.rmdir()
        publication_root = None
        old_prefix = str(staging)
        report = {
            key: (value.replace(old_prefix, str(final_output), 1) if isinstance(value, str) and value.startswith(old_prefix) else value)
            for key, value in report.items()
        }
        report["internal_verification"] = "ok"
        shutil.rmtree(staging)
        staging = None
    except Exception as exc:
        if publication_candidate is not None and publication_candidate.exists():
            shutil.rmtree(publication_candidate, ignore_errors=True)
        if publication_root is not None and publication_root.exists():
            shutil.rmtree(publication_root, ignore_errors=True)
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        message = str(exc) or exc.__class__.__name__
        print(json.dumps({"status": "error", "error": message, "error_type": exc.__class__.__name__}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
