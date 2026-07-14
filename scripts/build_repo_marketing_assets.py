#!/usr/bin/env python3
"""Build premium GitHub marketing artwork from the locked brand assets.

The script never redraws the Forge Glyph. It composites the registered PNG
exports and guideline pages into repository-only promotional artwork.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, __version__ as PILLOW_VERSION


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "brand-package"
OUTPUT = ROOT / "docs" / "marketing"
SYMBOL = PACKAGE / "png-assets" / "symbol" / "color" / "logo-system-design-symbol-color-1024px.png"
MASTER = PACKAGE / "master-svg" / "logo-system-design-symbol-production-master.svg"
WORDMARK_MASTER = PACKAGE / "master-svg" / "logo-system-design-wordmark-production-master.svg"
LOCKUP = PACKAGE / "png-assets" / "horizontal-lockup" / "dark-background" / "logo-system-design-horizontal-lockup-dark-background-2048px.png"
ATLAS = PACKAGE / "guideline-atlas"
ATLAS_PAGES = (
    "02-logo-system-design-brand-identity-system.png",
    "04-logo-system-design-brand-identity-system.png",
    "06-logo-system-design-brand-identity-system.png",
    "09-logo-system-design-brand-identity-system.png",
)

INK = "#12091E"
INK_2 = "#0A0712"
PANEL = "#171326"
PANEL_2 = "#201934"
PURPLE = "#6E4CFF"
PURPLE_SOFT = "#A493EE"
ORANGE = "#FF6B35"
LIGHT = "#F8F4FF"
MUTED = "#BDB4CC"
HAIRLINE = "#3B3151"

FONT_CANDIDATES = (
    (Path("/System/Library/Fonts/Avenir Next.ttc"), {"heavy": 8, "bold": 0, "demi": 2, "medium": 5, "regular": 7}),
    (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), {"heavy": 0, "bold": 0, "demi": 0, "medium": 0, "regular": 0}),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), {"heavy": 0, "bold": 0, "demi": 0, "medium": 0, "regular": 0}),
)
MONO_CANDIDATES = (
    (Path("/System/Library/Fonts/Supplemental/Menlo.ttc"), 0),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"), 0),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def open_rgba(path: Path) -> Image.Image:
    with Image.open(path) as source:
        return source.convert("RGBA")


def image_dimensions(path: Path) -> list[int]:
    with Image.open(path) as source:
        return list(source.size)


def font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    for path, indices in FONT_CANDIDATES:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size, index=indices[weight])
    raise RuntimeError("No supported marketing font found")


def mono(size: int) -> ImageFont.FreeTypeFont:
    for path, index in MONO_CANDIDATES:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size, index=index)
    return font(size, "medium")


def font_contract() -> dict[str, object]:
    ui_path = next((path for path, _ in FONT_CANDIDATES if path.is_file()), None)
    mono_path = next((path for path, _ in MONO_CANDIDATES if path.is_file()), None)
    if ui_path is None:
        raise RuntimeError("No supported marketing font found")
    if mono_path is None:
        mono_path = ui_path
    return {
        "platform": platform.system(),
        "machine": platform.machine(),
        "pillow": PILLOW_VERSION,
        "ui_font": {"filename": ui_path.name, "sha256": sha256(ui_path)},
        "mono_font": {"filename": mono_path.name, "sha256": sha256(mono_path)},
    }


def rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]


def mix(left: tuple[int, int, int], right: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * amount) for a, b in zip(left, right))  # type: ignore[return-value]


def background(size: tuple[int, int], *, light: bool = False) -> Image.Image:
    width, height = size
    top = rgb("#FBF8FF" if light else INK_2)
    bottom = rgb("#EEE8FA" if light else INK)
    canvas = Image.new("RGB", size)
    draw = ImageDraw.Draw(canvas)
    for y in range(height):
        amount = y / max(height - 1, 1)
        draw.line((0, y, width, y), fill=mix(top, bottom, amount))

    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse((width * 0.54, -height * 0.6, width * 1.2, height * 0.56), fill=(*rgb(ORANGE), 130 if not light else 65))
    glow_draw.ellipse((-width * 0.24, height * 0.48, width * 0.56, height * 1.34), fill=(*rgb(PURPLE), 130 if not light else 52))
    glow = glow.filter(ImageFilter.GaussianBlur(max(width, height) // 9))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), glow)

    random.seed(1417)
    noise = Image.new("RGBA", size, (0, 0, 0, 0))
    noise_pixels = noise.load()
    for _ in range((width * height) // 90):
        x = random.randrange(width)
        y = random.randrange(height)
        value = random.randrange(180, 256)
        noise_pixels[x, y] = (value, value, value, 8 if not light else 5)
    return Image.alpha_composite(canvas, noise)


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return mask


def fit(image: Image.Image, box: tuple[int, int], contain: bool = True) -> Image.Image:
    source = image.convert("RGBA")
    ratio = min(box[0] / source.width, box[1] / source.height) if contain else max(box[0] / source.width, box[1] / source.height)
    target = (max(1, round(source.width * ratio)), max(1, round(source.height * ratio)))
    resized = source.resize(target, Image.Resampling.LANCZOS)
    if contain:
        return resized
    left = max(0, (resized.width - box[0]) // 2)
    top = max(0, (resized.height - box[1]) // 2)
    return resized.crop((left, top, left + box[0], top + box[1]))


def paste_center(canvas: Image.Image, image: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    fitted = fit(image, (x1 - x0, y1 - y0))
    x = x0 + (x1 - x0 - fitted.width) // 2
    y = y0 + (y1 - y0 - fitted.height) // 2
    canvas.alpha_composite(fitted, (x, y))


def draw_text(draw: ImageDraw.ImageDraw, position: tuple[int, int], text: str, *, face: ImageFont.FreeTypeFont, fill: str, spacing: int = 8) -> tuple[int, int, int, int]:
    draw.multiline_text(position, text, font=face, fill=fill, spacing=spacing)
    return draw.multiline_textbbox(position, text, font=face, spacing=spacing)


def wrap(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.FreeTypeFont, max_width: int) -> str:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=face)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines)


def pill(draw: ImageDraw.ImageDraw, x: int, y: int, label: str, *, accent: str = PURPLE, dark: bool = True) -> int:
    face = font(25, "demi")
    width = draw.textbbox((0, 0), label, font=face)[2] + 56
    draw.rounded_rectangle((x, y, x + width, y + 54), radius=27, fill="#241B38" if dark else "#FFFFFF", outline=accent, width=2)
    draw.ellipse((x + 19, y + 21, x + 29, y + 31), fill=accent)
    draw.text((x + 39, y + 12), label, font=face, fill=LIGHT if dark else INK)
    return width


def card(canvas: Image.Image, box: tuple[int, int, int, int], *, fill_color: str = PANEL, radius: int = 38, glow_color: str | None = None) -> ImageDraw.ImageDraw:
    x0, y0, x1, y1 = box
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((x0 + 10, y0 + 20, x1 + 10, y1 + 24), radius=radius, fill=(0, 0, 0, 108))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    canvas.alpha_composite(shadow)
    if glow_color:
        glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=(*rgb(glow_color), 90), width=8)
        canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(18)))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=fill_color, outline=HAIRLINE, width=2)
    draw.rounded_rectangle((x0 + 8, y0 + 8, x1 - 8, y1 - 8), radius=max(radius - 8, 8), outline="#2B2340", width=2)
    return draw


def brand_lockup(canvas: Image.Image, x: int, y: int, width: int) -> None:
    source = open_rgba(LOCKUP)
    resized = fit(source, (width, round(width / 6.5)))
    canvas.alpha_composite(resized, (x, y))


def save(image: Image.Image, name: str) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / name
    image.convert("RGB").save(path, optimize=True, compress_level=9)
    return path


def build_social_preview() -> Path:
    size = (1280, 640)
    canvas = background(size)
    draw = ImageDraw.Draw(canvas)
    brand_lockup(canvas, 72, 58, 480)
    draw_text(draw, (72, 184), "FROM AMBIGUOUS BRIEF", face=mono(18), fill=ORANGE)
    draw_text(draw, (72, 220), "to a verified\nbrand system.", face=font(68, "heavy"), fill=LIGHT, spacing=0)
    draw_text(
        draw,
        (76, 394),
        "Human-led strategy · exact master-set lock\nProduction assets · replay verification",
        face=font(22, "medium"),
        fill=MUTED,
        spacing=8,
    )
    draw.rounded_rectangle((72, 500, 554, 568), radius=34, fill="#211832", outline=PURPLE, width=2)
    draw_text(draw, (100, 516), "OPEN-SOURCE CODEX SKILL · BY SHY", face=mono(19), fill=LIGHT)

    card(canvas, (820, 78, 1172, 548), fill_color="#151022", radius=54, glow_color=ORANGE)
    symbol = open_rgba(SYMBOL)
    paste_center(canvas, symbol, (858, 118, 1134, 394))
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (874, 432), "BUILT BY ITSELF", face=mono(17), fill=ORANGE)
    draw_text(draw, (874, 465), "132 assets · 168 tests", face=font(25, "demi"), fill=LIGHT)
    return save(canvas, "github-social-preview.png")


def build_hero() -> Path:
    size = (2400, 1200)
    canvas = background(size)
    draw = ImageDraw.Draw(canvas)
    brand_lockup(canvas, 122, 82, 760)
    draw_text(draw, (126, 230), "OPEN-SOURCE CODEX SKILL · CREATED BY SHY", face=mono(25), fill=ORANGE)
    draw_text(draw, (118, 284), "A logo prompt gives\nyou a picture.", face=font(94, "heavy"), fill=LIGHT, spacing=-4)
    draw_text(draw, (118, 508), "This gives you a system.", face=font(94, "heavy"), fill=PURPLE_SOFT)
    subtitle = "Interview first. Explore three strategic directions. Lock exact symbol and wordmark SVG masters. Generate every production asset. Replay and verify the package before delivery."
    draw_text(draw, (126, 646), wrap(draw, subtitle, font(34, "medium"), 1050), face=font(34, "medium"), fill=MUTED, spacing=12)
    x = 126
    for label, accent in (("Interview-led", ORANGE), ("Human-approved", PURPLE_SOFT), ("Replay-verified", PURPLE)):
        x += pill(draw, x, 808, label, accent=accent) + 18

    card(canvas, (1480, 86, 2268, 910), fill_color="#151022", radius=64, glow_color=PURPLE)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (1550, 142), "FORGE GLYPH", face=mono(24), fill=ORANGE)
    draw_text(draw, (1550, 184), "Raw intent, forged\ninto a production system.", face=font(45, "demi"), fill=LIGHT, spacing=2)
    symbol = open_rgba(SYMBOL)
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((1650, 330, 2140, 820), fill=(*rgb(PURPLE), 64))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(70)))
    paste_center(canvas, symbol, (1655, 328, 2108, 790))
    draw = ImageDraw.Draw(canvas)
    for index, label in enumerate(("SVG", "PNG", "PDF", "ZIP")):
        x0 = 1546 + index * 172
        draw.rounded_rectangle((x0, 814, x0 + 144, 866), radius=26, fill="#211832", outline=HAIRLINE, width=2)
        draw_text(draw, (x0 + 42, 827), label, face=mono(18), fill=LIGHT)

    metrics = (
        ("03", "strategic directions"),
        ("132", "registered assets"),
        ("125", "derivations replayed"),
        ("168", "tests on macOS + Ubuntu"),
    )
    draw.rounded_rectangle((118, 982, 2282, 1110), radius=42, fill="#120E1D", outline=HAIRLINE, width=2)
    for index, (value, label) in enumerate(metrics):
        x0 = 170 + index * 535
        if index:
            draw.line((x0 - 48, 1015, x0 - 48, 1077), fill=HAIRLINE, width=2)
        draw_text(draw, (x0, 1008), value, face=font(47, "heavy"), fill=ORANGE if index == 0 else LIGHT)
        draw_text(draw, (x0 + 112, 1028), label, face=font(24, "medium"), fill=MUTED)
    return save(canvas, "readme-hero.png")


def build_workflow() -> Path:
    size = (2400, 980)
    canvas = background(size, light=True)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (120, 88), "THE WORKFLOW", face=mono(22), fill=ORANGE)
    draw_text(draw, (116, 132), "Creative judgment where it matters.\nAutomation where it compounds.", face=font(72, "heavy"), fill=INK, spacing=-3)
    draw_text(draw, (1506, 166), "The human owns irreversible choices.\nCodex owns repeatable production and proof.", face=font(30, "medium"), fill="#61576F", spacing=9)

    steps = (
        ("01", "Interview", "Reveal strategy, audience, non-goals and constraints."),
        ("02", "Differentiate", "Present exactly three strategically distinct routes."),
        ("03", "Choose", "The user selects. Codex never auto-decides identity."),
        ("04", "Lock", "Approve exact symbol and wordmark masters plus the primary palette."),
        ("05", "Expand", "Generate SVG, PNG, PDF, manifest, guide and ZIP."),
        ("06", "Verify", "Replay derivations and independently inspect the package."),
    )
    start_x = 116
    card_width = 344
    gap = 34
    top = 420
    for index, (number, title, body) in enumerate(steps):
        x0 = start_x + index * (card_width + gap)
        lift = 0 if index % 2 == 0 else 38
        y0 = top + lift
        y1 = y0 + 378
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((x0 + 8, y0 + 22, x0 + card_width + 8, y1 + 22), radius=38, fill=(66, 47, 95, 42))
        canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(20)))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((x0, y0, x0 + card_width, y1), radius=38, fill="#FFFFFF", outline="#D9D0E7", width=2)
        draw.rounded_rectangle((x0 + 9, y0 + 9, x0 + card_width - 9, y1 - 9), radius=30, outline="#EEE8F6", width=2)
        draw_text(draw, (x0 + 34, y0 + 32), number, face=mono(21), fill=ORANGE if index < 4 else PURPLE)
        draw_text(draw, (x0 + 34, y0 + 92), title, face=font(38, "demi"), fill=INK)
        draw_text(draw, (x0 + 34, y0 + 166), wrap(draw, body, font(25, "medium"), card_width - 68), face=font(25, "medium"), fill="#655B72", spacing=8)
        draw.ellipse((x0 + 34, y1 - 64, x0 + 50, y1 - 48), fill=ORANGE if index < 4 else PURPLE)
        if index < len(steps) - 1:
            line_y = top + 178
            draw.line((x0 + card_width, line_y, x0 + card_width + gap, line_y), fill="#B9AEC8", width=3)
    return save(canvas, "workflow.png")


def build_proof() -> Path:
    size = (2400, 1040)
    canvas = background(size)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (120, 84), "PROOF OVER PROMISE", face=mono(23), fill=ORANGE)
    draw_text(draw, (116, 132), "Every claim resolves\nto a file, hash or test.", face=font(76, "heavy"), fill=LIGHT, spacing=-3)
    draw_text(draw, (122, 332), "The repository is not a mockup. It is the Skill's own end-to-end case study.", face=font(30, "medium"), fill=MUTED)

    stats = (
        ("132", "assets registered", "14 SVG · 113 PNG · 9 atlas pages"),
        ("125", "assets replayed", "Rebuilt from the locked master set"),
        ("12", "approval checkpoints", "Validated as one session evidence chain"),
        ("133", "ZIP members", "Order, CRC, hashes and permissions checked"),
        ("97/100", "visual verdict", "Final brand-system QA result"),
        ("0", "product files touched", "Brand system only; integration stays explicit"),
    )
    columns = 3
    card_width = 688
    card_height = 240
    for index, (value, title, detail) in enumerate(stats):
        column = index % columns
        row = index // columns
        x0 = 120 + column * 760
        y0 = 470 + row * 278
        card(canvas, (x0, y0, x0 + card_width, y0 + card_height), fill_color="#171326", radius=40, glow_color=ORANGE if index == 0 else None)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (x0 + 38, y0 + 28), value, face=font(55, "heavy"), fill=ORANGE if index in {0, 4} else PURPLE_SOFT)
        draw_text(draw, (x0 + 38, y0 + 108), title, face=font(29, "demi"), fill=LIGHT)
        draw_text(draw, (x0 + 38, y0 + 154), wrap(draw, detail, font(22, "medium"), card_width - 76), face=font(22, "medium"), fill=MUTED, spacing=5)
    return save(canvas, "proof.png")


def build_showcase() -> Path:
    size = (2400, 1560)
    canvas = background(size)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (120, 82), "ONE MASTER SET · EVERY SURFACE", face=mono(23), fill=ORANGE)
    draw_text(draw, (116, 132), "A production system,\nnot a folder of exports.", face=font(78, "heavy"), fill=LIGHT, spacing=-3)
    draw_text(draw, (1370, 180), "Locked geometry, consistent color, small-size behavior,\napplication assets, usage rules and integration mapping.", face=font(28, "medium"), fill=MUTED, spacing=8)

    pages = (
        ("02-logo-system-design-brand-identity-system.png", "Locked masters"),
        ("04-logo-system-design-brand-identity-system.png", "Color system"),
        ("06-logo-system-design-brand-identity-system.png", "Applications"),
        ("09-logo-system-design-brand-identity-system.png", "Integration map"),
    )
    positions = ((120, 460, -2.0), (1220, 420, 2.2), (204, 900, 1.2), (1314, 866, -1.7))
    for (filename, label), (x, y, angle) in zip(pages, positions):
        source = open_rgba(ATLAS / filename)
        thumb = fit(source, (984, 544), contain=False)
        frame = Image.new("RGBA", (1036, 640), (0, 0, 0, 0))
        frame_draw = ImageDraw.Draw(frame)
        frame_draw.rounded_rectangle((0, 0, 1035, 639), radius=42, fill="#171326", outline=HAIRLINE, width=2)
        frame_draw.rounded_rectangle((18, 18, 1017, 570), radius=29, fill="#0F0B18")
        mask = rounded_mask((984, 526), 22)
        cropped = fit(thumb, (984, 526), contain=False)
        frame.paste(cropped, (26, 26), mask)
        frame_draw.text((34, 586), label, font=font(25, "demi"), fill=LIGHT)
        frame_draw.ellipse((975, 594, 989, 608), fill=ORANGE)
        rotated = frame.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
        shadow = Image.new("RGBA", rotated.size, (0, 0, 0, 0))
        shadow.alpha_composite(rotated)
        shadow = shadow.filter(ImageFilter.GaussianBlur(18))
        canvas.alpha_composite(shadow, (x + 8, y + 22))
        canvas.alpha_composite(rotated, (x, y))
    return save(canvas, "showcase.png")


def main() -> int:
    registered_inputs = [SYMBOL, LOCKUP, *(ATLAS / name for name in ATLAS_PAGES)]
    required = [MASTER, WORDMARK_MASTER, PACKAGE / "brand-asset-manifest.json", *registered_inputs]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit(f"missing locked marketing input(s): {', '.join(missing)}")

    outputs = [build_social_preview(), build_hero(), build_workflow(), build_proof(), build_showcase()]
    manifest_path = PACKAGE / "brand-asset-manifest.json"
    provenance = {
        "schema_version": 1,
        "purpose": "GitHub repository marketing artwork generated from the locked Forge Glyph brand system.",
        "source_masters": {
            "symbol": {"path": str(MASTER.relative_to(PACKAGE)), "sha256": sha256(MASTER)},
            "wordmark": {"path": str(WORDMARK_MASTER.relative_to(PACKAGE)), "sha256": sha256(WORDMARK_MASTER)},
        },
        "registered_inputs": [
            {"path": str(path.relative_to(PACKAGE)), "sha256": sha256(path)}
            for path in registered_inputs
        ],
        "brand_package_manifest_sha256": sha256(manifest_path),
        "render_contract": font_contract(),
        "outputs": [
            {
                "path": str(path.relative_to(ROOT)),
                "sha256": sha256(path),
                "bytes": path.stat().st_size,
                "dimensions": image_dimensions(path),
            }
            for path in outputs
        ],
        "claim": "Artwork composed by logo-system-design from its own locked, registered assets under the recorded render contract; no production master was redrawn.",
    }
    (OUTPUT / "asset-provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "outputs": len(outputs), "directory": str(OUTPUT)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
