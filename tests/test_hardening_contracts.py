from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
FIXTURES = SKILL_ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

from build_brand_package import SKILL_AUTHOR, SKILL_VERSION, SvgRenderer, load_svg  # noqa: E402


class HardeningContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="logo-hardening-")
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def config_path(self) -> Path:
        config = json.loads((FIXTURES / "approved-master-project.json").read_text(encoding="utf-8"))
        config["masters"]["symbol"] = str(FIXTURES / "locked-symbol.svg")
        config["masters"]["wordmark"] = str(FIXTURES / "locked-wordmark.svg")
        path = self.root / "brand-project.json"
        path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        return path

    def test_environment_report_cannot_create_the_intended_output(self) -> None:
        intended = self.root / "final-brand"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "inspect_brand_environment.py"),
                "--output",
                str(intended),
                "--json",
                str(intended / "environment.json"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--json must be outside", result.stdout)
        self.assertFalse(intended.exists())

    def test_approval_board_and_report_must_be_distinct_files(self) -> None:
        same_path = self.root / "master-approval.png"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "render_master_approval_board.py"),
                "--config",
                str(self.config_path()),
                "--output",
                str(same_path),
                "--report",
                str(same_path),
            ],
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("must be different", result.stdout)
        self.assertFalse(same_path.exists())

    def test_recursive_use_reference_is_rejected(self) -> None:
        svg = self.root / "recursive-use.svg"
        svg.write_text(
            """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<g id="a"><use href="#b"/></g><g id="b"><use href="#a"/></g><use href="#a"/>
</svg>""",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "recursive SVG <use>"):
            load_svg(svg)

    def test_svg_rejects_style_and_escaped_url_syntax(self) -> None:
        cases = (
            '<path style="fill:URL(file:///etc/passwd)" d="M0 0h10v10z"/>',
            '<path fill="u\\72l(file:///etc/passwd)" d="M0 0h10v10z"/>',
        )
        for index, body in enumerate(cases):
            with self.subTest(index=index):
                svg = self.root / f"unsafe-{index}.svg"
                svg.write_text(
                    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{body}</svg>',
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "forbidden SVG style|ambiguous CSS"):
                    load_svg(svg)

    def test_renderer_rejects_oversized_pixel_request_before_rendering(self) -> None:
        renderer = SvgRenderer()
        with self.assertRaisesRegex(ValueError, "safety limit"):
            renderer.render(FIXTURES / "locked-symbol.svg", 9_000, 9_000)

    def test_resolved_renderer_executable_is_absolute_and_hash_bound(self) -> None:
        executable = self.root / "renderer"
        executable.write_bytes(b"renderer-v1")
        renderer = SvgRenderer.__new__(SvgRenderer)
        renderer.name = "test-renderer"
        renderer.executable_path = executable.resolve()
        renderer.executable_sha256 = hashlib.sha256(executable.read_bytes()).hexdigest()

        self.assertEqual(renderer._verified_executable(), executable.resolve())
        executable.write_bytes(b"renderer-v2")
        with self.assertRaisesRegex(ValueError, "changed after resolution"):
            renderer._verified_executable()

    def test_cairosvg_render_runs_in_a_timeout_bounded_child_process(self) -> None:
        renderer = SvgRenderer.__new__(SvgRenderer)
        renderer.name = "cairosvg"
        renderer.executable_path = None
        renderer.executable_sha256 = None

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            output = Path(command[4])
            width = int(command[5])
            height = int(command[6])
            Image.new("RGBA", (width, height), (255, 255, 255, 255)).save(output)
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch("build_brand_package.subprocess.run", side_effect=fake_run) as run:
            image = renderer.render(FIXTURES / "locked-symbol.svg", 32, 24)

        self.assertEqual(image.size, (32, 24))
        self.assertEqual(run.call_args.kwargs["timeout"], 60)
        if os.name == "posix":
            self.assertIsNotNone(run.call_args.kwargs["preexec_fn"])
        else:
            self.assertIsNone(run.call_args.kwargs["preexec_fn"])

    def test_skill_version_and_author_contracts_cannot_drift(self) -> None:
        skill_text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        metadata_version = re.search(r'^  version: "([^"]+)"$', skill_text, flags=re.MULTILINE)
        metadata_author = re.search(r"^  author: (.+)$", skill_text, flags=re.MULTILINE)
        schema = json.loads((SKILL_ROOT / "assets" / "manifest-schema.json").read_text(encoding="utf-8"))
        provenance = schema["properties"]["provenance"]["properties"]
        self.assertIsNotNone(metadata_version)
        self.assertIsNotNone(metadata_author)
        self.assertEqual(metadata_version.group(1), SKILL_VERSION)
        self.assertEqual(metadata_author.group(1), SKILL_AUTHOR)
        self.assertEqual(provenance["version"]["const"], SKILL_VERSION)
        self.assertEqual(provenance["author"]["const"], SKILL_AUTHOR)

    def test_inspect_and_builder_share_the_same_renderer_resolver(self) -> None:
        builder = (SCRIPTS / "build_brand_package.py").read_text(encoding="utf-8")
        inspector = (SCRIPTS / "inspect_brand_environment.py").read_text(encoding="utf-8")
        self.assertIn("from renderer_resolver import resolve_renderer", builder)
        self.assertIn("from renderer_resolver import resolve_renderer", inspector)

if __name__ == "__main__":
    unittest.main()
