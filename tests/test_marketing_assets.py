from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
MARKETING = ROOT / "docs" / "marketing"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class MarketingAssetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provenance = json.loads((MARKETING / "asset-provenance.json").read_text(encoding="utf-8"))

    def test_marketing_artwork_is_bound_to_the_locked_master(self) -> None:
        package = ROOT / "brand-package"
        masters = self.provenance["source_masters"]
        self.assertEqual(
            masters["symbol"]["sha256"],
            sha256(package / "master-svg" / "logo-system-design-symbol-production-master.svg"),
        )
        self.assertEqual(
            masters["wordmark"]["sha256"],
            sha256(package / "master-svg" / "logo-system-design-wordmark-production-master.svg"),
        )
        self.assertIn("no production master was redrawn", self.provenance["claim"])

    def test_every_marketing_input_is_registered_in_the_brand_manifest(self) -> None:
        package = ROOT / "brand-package"
        manifest = json.loads((package / "brand-asset-manifest.json").read_text(encoding="utf-8"))
        registered = {record["path"]: record["sha256"] for record in manifest["assets"]}
        inputs = self.provenance["registered_inputs"]
        self.assertEqual(len(inputs), 6)
        for record in inputs:
            self.assertEqual(record["sha256"], registered[record["path"]])
            self.assertEqual(record["sha256"], sha256(package / record["path"]))

        render = self.provenance["render_contract"]
        self.assertIn(render["platform"], {"Darwin", "Linux", "Windows"})
        self.assertRegex(render["ui_font"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(render["mono_font"]["sha256"], r"^[0-9a-f]{64}$")

    def test_registered_marketing_outputs_match_provenance(self) -> None:
        expected = {
            "docs/marketing/github-social-preview.png": (1280, 640),
            "docs/marketing/readme-hero.png": (2400, 1200),
            "docs/marketing/workflow.png": (2400, 980),
            "docs/marketing/proof.png": (2400, 1040),
            "docs/marketing/showcase.png": (2400, 1560),
        }
        records = {record["path"]: record for record in self.provenance["outputs"]}
        self.assertEqual(set(records), set(expected))
        for relative, dimensions in expected.items():
            path = ROOT / relative
            self.assertTrue(path.is_file(), relative)
            with Image.open(path) as artwork:
                self.assertEqual(artwork.size, dimensions)
            self.assertEqual(records[relative]["dimensions"], list(dimensions))
            self.assertEqual(records[relative]["sha256"], sha256(path))

    def test_social_preview_meets_github_upload_limit(self) -> None:
        preview = MARKETING / "github-social-preview.png"
        self.assertLess(preview.stat().st_size, 1_000_000)


if __name__ == "__main__":
    unittest.main()
