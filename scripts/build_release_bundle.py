#!/usr/bin/env python3
"""Build deterministic public release artifacts for logo-system-design."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PACKAGE = ROOT / "brand-package" / "logo-system-design-brand-identity-package.zip"
GUIDELINES_PDF = ROOT / "brand-package" / "logo-system-design-brand-guidelines.pdf"
FIXED_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
ROOT_FILES = (
    "SKILL.md",
    "LICENSE",
    "NOTICE",
    "AUTHORS.md",
    "ASSET-LICENSE.md",
    "THIRD_PARTY_NOTICES.md",
    "TRADEMARKS.md",
    "SECURITY.md",
    "requirements.txt",
)
INSTALL_DOCUMENTS = (
    ("release/INSTALL.md", "README.md"),
    ("release/INSTALL.zh-CN.md", "README.zh-CN.md"),
)
RUNTIME_DIRECTORIES = ("agents", "assets", "references")
RUNTIME_SCRIPTS = (
    "approval_board_layout.py",
    "build_brand_package.py",
    "capture_execution_snapshot.py",
    "inspect_brand_environment.py",
    "package_snapshot.py",
    "render_master_approval_board.py",
    "renderer_resolver.py",
    "svg_policy.py",
    "verify_asset_derivations.py",
    "verify_brand_package.py",
    "verify_execution_scope.py",
    "verify_routing_audit.py",
    "verify_session_checkpoint.py",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_release_input(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"release input must not be a symlink: {path}")
    resolved = path.resolve(strict=True)
    try:
        resolved.relative_to(ROOT.resolve())
    except ValueError as error:
        raise ValueError(f"release input escapes repository root: {path}") from error


def runtime_files() -> list[Path]:
    files = [ROOT / name for name in ROOT_FILES]
    for directory in RUNTIME_DIRECTORIES:
        for path in (ROOT / directory).rglob("*"):
            if path.is_symlink():
                raise ValueError(f"release input must not be a symlink: {path}")
            if path.is_file():
                files.append(path)
    files.extend(ROOT / "scripts" / name for name in RUNTIME_SCRIPTS)
    missing = [str(path.relative_to(ROOT)) for path in files if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"release inputs missing: {', '.join(sorted(missing))}")
    for path in files:
        validate_release_input(path)
    return sorted(set(files), key=lambda path: path.relative_to(ROOT).as_posix())


def write_install_zip(path: Path) -> None:
    entries = [
        (f"logo-system-design/{source.relative_to(ROOT).as_posix()}", source)
        for source in runtime_files()
    ]
    for source_name, archive_name in INSTALL_DOCUMENTS:
        source = ROOT / source_name
        validate_release_input(source)
        entries.append((f"logo-system-design/{archive_name}", source))

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for archive_path, source in sorted(entries):
            info = zipfile.ZipInfo(archive_path, FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build(version: str, output: Path) -> list[Path]:
    normalized = version.removeprefix("v")
    output.mkdir(parents=True, exist_ok=True)

    install_zip = output / f"logo-system-design-v{normalized}.zip"
    example_zip = output / f"forge-glyph-example-brand-package-v{normalized}.zip"
    guidelines = output / f"forge-glyph-brand-guidelines-v{normalized}.pdf"
    checksums = output / "SHA256SUMS.txt"

    write_install_zip(install_zip)
    validate_release_input(EXAMPLE_PACKAGE)
    validate_release_input(GUIDELINES_PDF)
    shutil.copyfile(EXAMPLE_PACKAGE, example_zip)
    shutil.copyfile(GUIDELINES_PDF, guidelines)

    artifacts = [install_zip, example_zip, guidelines]
    checksums.write_text(
        "".join(f"{sha256(path)}  {path.name}\n" for path in artifacts),
        encoding="utf-8",
        newline="\n",
    )
    return [*artifacts, checksums]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="1.1.0", help="release version, with or without a v prefix")
    parser.add_argument("--output", type=Path, default=ROOT / "dist", help="artifact output directory")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    for artifact in build(args.version, args.output.resolve()):
        print(f"{artifact.name}\t{artifact.stat().st_size}\t{sha256(artifact)}")


if __name__ == "__main__":
    main()
