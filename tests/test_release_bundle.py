from __future__ import annotations

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import scripts.build_release_bundle as release_builder
from scripts.build_release_bundle import FIXED_TIMESTAMP, ROOT, build, validate_release_input


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReleaseBundleTests(unittest.TestCase):
    def test_install_zip_is_deterministic_and_runtime_scoped(self) -> None:
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            first = build("1.1.0", Path(first_dir))[0]
            second = build("v1.1.0", Path(second_dir))[0]
            self.assertEqual(sha256(first), sha256(second))

            with zipfile.ZipFile(first) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertIn("logo-system-design/SKILL.md", names)
                self.assertIn("logo-system-design/agents/openai.yaml", names)
                self.assertIn("logo-system-design/scripts/build_brand_package.py", names)
                self.assertNotIn("logo-system-design/scripts/build_repo_marketing_assets.py", names)
                self.assertNotIn("logo-system-design/scripts/build_release_bundle.py", names)
                self.assertFalse(any(name.startswith("logo-system-design/brand-package/") for name in names))
                self.assertTrue(all(info.date_time == FIXED_TIMESTAMP for info in archive.infolist()))
                english_install = archive.read("logo-system-design/README.md").decode("utf-8")
                chinese_install = archive.read("logo-system-design/README.zh-CN.md").decode("utf-8")
                self.assertIn("https://github.com/Shy-Plus/logo-system-design", english_install)
                self.assertIn("https://github.com/Shy-Plus/logo-system-design", chinese_install)
                self.assertNotIn("](docs/", english_install)
                self.assertNotIn("](brand-package/", english_install)

    def test_example_assets_and_checksum_manifest_match_sources(self) -> None:
        with tempfile.TemporaryDirectory() as output_dir:
            artifacts = build("1.1.0", Path(output_dir))
            install_zip, example_zip, guidelines, checksums = artifacts
            self.assertTrue(install_zip.is_file())
            self.assertEqual(
                sha256(example_zip),
                sha256(ROOT / "brand-package" / "logo-system-design-brand-identity-package.zip"),
            )
            self.assertEqual(
                sha256(guidelines),
                sha256(ROOT / "brand-package" / "logo-system-design-brand-guidelines.pdf"),
            )
            expected = "".join(f"{sha256(path)}  {path.name}\n" for path in artifacts[:3])
            self.assertEqual(checksums.read_text(encoding="utf-8"), expected)

    def test_release_inputs_reject_symlinks_and_paths_outside_the_repo(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            target = temporary / "target.txt"
            target.write_text("private", encoding="utf-8")
            link = temporary / "link.txt"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "must not be a symlink"):
                validate_release_input(link)
            with self.assertRaisesRegex(ValueError, "escapes repository root"):
                validate_release_input(target)

    def test_build_rejects_symlinked_example_package(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            link = temporary / "example.zip"
            link.symlink_to(ROOT / "brand-package" / "logo-system-design-brand-identity-package.zip")
            with mock.patch.object(release_builder, "EXAMPLE_PACKAGE", link):
                with self.assertRaisesRegex(ValueError, "must not be a symlink"):
                    release_builder.build("1.1.0", temporary / "output")


if __name__ == "__main__":
    unittest.main()
