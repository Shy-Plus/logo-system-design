from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from build_brand_package import semantic_palette_entries, wrap_text  # noqa: E402


class TextWrappingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.draw = ImageDraw.Draw(Image.new("RGB", (800, 200), "white"))
        self.font = ImageFont.load_default(size=24)

    def test_wraps_at_word_boundaries_when_words_fit(self) -> None:
        value = "Do not bypass font, licensing, or trademark risk records"
        lines = wrap_text(self.draw, value, self.font, 260)

        self.assertEqual(" ".join(lines), value)
        self.assertIn("records", lines[-1])
        self.assertTrue(all(self.draw.textbbox((0, 0), line, font=self.font)[2] <= 260 for line in lines))

    def test_hard_wraps_only_an_oversized_token(self) -> None:
        value = "prefix supercalifragilisticexpialidocious suffix"
        lines = wrap_text(self.draw, value, self.font, 120)

        self.assertEqual("".join(lines).replace(" ", ""), value.replace(" ", ""))
        self.assertTrue(all(self.draw.textbbox((0, 0), line, font=self.font)[2] <= 120 for line in lines))

    def test_palette_entries_keep_roles_and_deduplicate_shared_colors(self) -> None:
        labels = {
            "primary_color": "Primary",
            "dark_color": "Dark",
            "light_color": "Light",
            "ink_color": "Ink",
        }
        entries = semantic_palette_entries(
            ["#6E4CFF", "#FF6B35"], "#12091E", "#F8F4FF", "#12091E", labels
        )

        self.assertEqual(
            entries,
            [
                ("Primary 1", "#6E4CFF"),
                ("Primary 2", "#FF6B35"),
                ("Dark / Ink", "#12091E"),
                ("Light", "#F8F4FF"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
