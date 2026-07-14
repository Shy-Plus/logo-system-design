#!/usr/bin/env python3
"""Shared production SVG policy for locked logo masters and derivatives."""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET


POLICY_VERSION = "outline-only/masters-authoritative-v1"
TEXT_ELEMENTS = {"text", "tspan", "textPath"}
PAINT_ATTRIBUTES = {"fill", "stroke", "stop-color", "flood-color", "lighting-color", "color"}
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}\b")
URL_FUNCTION = re.compile(r"url\s*\(([^)]*)\)", flags=re.IGNORECASE)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def collect_svg_paints(root: ET.Element) -> list[str]:
    """Return the normalized literal RGB paints declared by an SVG."""
    colors: set[str] = set()
    for element in root.iter():
        for key, value in element.attrib.items():
            attribute = local_name(key)
            if attribute in PAINT_ATTRIBUTES or attribute == "style":
                colors.update(match.upper() for match in HEX_COLOR.findall(value))
    return sorted(colors)


def safe_svg_fragment_urls(attribute: str, value: str, source: Path) -> list[str]:
    """Return local fragment URL targets while rejecting ambiguous CSS syntax."""
    if attribute == "style":
        raise ValueError(f"{source} contains a forbidden SVG style attribute")
    if "\\" in value or "/*" in value or "*/" in value:
        raise ValueError(f"{source} contains ambiguous CSS escape or comment syntax")
    references: list[str] = []
    for target in URL_FUNCTION.findall(value):
        normalized = target.strip().strip("\"'")
        if not normalized.startswith("#") or len(normalized) <= 1:
            raise ValueError(f"{source} contains unsafe SVG URL: {target}")
        references.append(normalized[1:])
    return references


def enforce_production_svg_policy(
    root: ET.Element,
    source: Path,
    *,
    text_policy: str = "outline-only",
) -> None:
    """Fail closed when a production master contains unresolved live text."""
    if text_policy != "outline-only":
        raise ValueError(f"unsupported SVG text policy {text_policy!r}; production requires outline-only")
    live_text = sorted({local_name(element.tag) for element in root.iter()} & TEXT_ELEMENTS)
    if live_text:
        raise ValueError(
            f"{source} contains live SVG text elements {live_text}; convert the production wordmark to outlines"
        )


def verify_declared_primary_paints(
    declared_primary: list[str],
    symbol_paints: list[str],
    wordmark_paints: list[str],
) -> None:
    """Require every declared primary color to be grounded in a locked master."""
    available = {color.upper() for color in [*symbol_paints, *wordmark_paints]}
    missing = sorted({color.upper() for color in declared_primary} - available)
    if missing:
        raise ValueError(
            "palette.primary is not grounded in the locked SVG masters under "
            f"masters-authoritative policy: {missing}"
        )
