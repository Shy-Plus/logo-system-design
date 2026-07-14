from __future__ import annotations

import hashlib
import json
import sys
import struct
import tempfile
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from unittest import mock

from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas as pdf_canvas


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_ROOT = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_ROOT))

import verify_brand_package as verifier  # noqa: E402


def contract_hash(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class ProfileContractTests(unittest.TestCase):
    def test_profile_is_bound_to_append_only_trusted_historical_hash(self) -> None:
        registry = json.loads((SKILL_ROOT / "assets" / "delivery-profiles.json").read_text(encoding="utf-8"))
        resolved = registry["profiles"]["compact-v1"]
        contract = {
            "requested": "compact",
            "id": "compact-v1",
            "contract_sha256": contract_hash(resolved),
            "resolved": resolved,
        }

        self.assertEqual(verifier.validate_profile_contract(contract), resolved)
        self.assertEqual(registry["trusted_contract_hashes"]["compact-v1"], contract["contract_sha256"])
        self.assertTrue(set(registry["profiles"]).issubset(registry["trusted_contract_hashes"]))

    def test_profile_rejects_self_consistent_forged_resolved_contract(self) -> None:
        registry = json.loads((SKILL_ROOT / "assets" / "delivery-profiles.json").read_text(encoding="utf-8"))
        forged = deepcopy(registry["profiles"]["compact-v1"])
        forged["atlas_pages"] = 1
        forged["atlas_sections"] = ["cover"]
        with self.assertRaisesRegex(verifier.VerificationError, "not trusted"):
            verifier.validate_profile_contract(
                {
                    "requested": "compact",
                    "id": "compact-v1",
                    "contract_sha256": contract_hash(forged),
                    "resolved": forged,
                }
            )

    def test_profile_rejects_noncanonical_id_or_unbound_alias(self) -> None:
        resolved = {"atlas_pages": 1}
        base = {"contract_sha256": contract_hash(resolved), "resolved": resolved}
        with self.assertRaisesRegex(verifier.VerificationError, "immutable canonical"):
            verifier.validate_profile_contract({**base, "requested": "compact", "id": "compact"})
        with self.assertRaisesRegex(verifier.VerificationError, "requested profile"):
            verifier.validate_profile_contract({**base, "requested": "small", "id": "compact-v1"})

    def test_profile_rejects_embedded_contract_hash_drift(self) -> None:
        with self.assertRaisesRegex(verifier.VerificationError, "hash mismatch"):
            verifier.validate_profile_contract(
                {
                    "requested": "compact",
                    "id": "compact-v1",
                    "contract_sha256": "0" * 64,
                    "resolved": {"atlas_pages": 1},
                }
            )

    def test_locale_rejects_self_consistent_forged_resolved_contract(self) -> None:
        locale_path = SKILL_ROOT / "assets" / "locales" / "en-US.json"
        locale = json.loads(locale_path.read_text(encoding="utf-8"))
        forged = deepcopy(locale)
        forged["pdf"]["title_suffix"] = "Attacker Controlled"
        with self.assertRaisesRegex(verifier.VerificationError, "not trusted"):
            verifier.validate_locale_contract(
                {
                    "requested": "en-US",
                    "resolved": "en-US",
                    "fallback_used": False,
                    "pack_sha256": hashlib.sha256(
                        json.dumps(forged, ensure_ascii=False).encode("utf-8")
                    ).hexdigest(),
                    "contract_id": "en-US-v1",
                    "contract_sha256": contract_hash(forged),
                    "resolved_contract": forged,
                }
            )


class SvgLimitTests(unittest.TestCase):
    def write_svg(self, directory: Path, body: str, view_box: str = "0 0 100 100") -> Path:
        path = directory / "test.svg"
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}">{body}</svg>',
            encoding="utf-8",
        )
        return path

    def test_svg_rejects_oversized_document(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "large.svg"
            with path.open("wb") as output:
                output.seek(verifier.MAX_SVG_BYTES)
                output.write(b"\0")
            with self.assertRaisesRegex(verifier.VerificationError, "exceeds"):
                verifier.validate_svg(path)

    def test_svg_rejects_more_than_ten_thousand_elements(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            body = "<path d='M0 0h1v1z'/>" * verifier.MAX_SVG_ELEMENTS
            path = self.write_svg(Path(temporary), body)
            with self.assertRaisesRegex(verifier.VerificationError, "elements"):
                verifier.validate_svg(path)

    def test_svg_rejects_extreme_aspect_ratio(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = self.write_svg(Path(temporary), "<path d='M0 0h1v1z'/>", "0 0 1000 1")
            with self.assertRaisesRegex(verifier.VerificationError, "aspect ratio"):
                verifier.validate_svg(path)

    def test_svg_rejects_recursive_use_graph(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = self.write_svg(
                Path(temporary),
                "<defs><g id='a'><use href='#b'/></g><g id='b'><use href='#a'/></g></defs><use href='#a'/>",
            )
            with self.assertRaisesRegex(verifier.VerificationError, "recursive SVG use"):
                verifier.validate_svg(path)

    def test_svg_rejects_case_and_escape_obfuscated_external_urls(self) -> None:
        cases = (
            '<path style="fill:URL(file:///etc/passwd)" d="M0 0h10v10z"/>',
            '<path fill="u\\72l(file:///etc/passwd)" d="M0 0h10v10z"/>',
        )
        for body in cases:
            with self.subTest(body=body), tempfile.TemporaryDirectory() as temporary:
                path = self.write_svg(Path(temporary), body)
                with self.assertRaisesRegex(verifier.VerificationError, "forbidden SVG style|ambiguous CSS"):
                    verifier.validate_svg(path)


class ArchiveAndPdfLimitTests(unittest.TestCase):
    @staticmethod
    def info(name: str, size: int) -> zipfile.ZipInfo:
        info = zipfile.ZipInfo(name)
        info.file_size = size
        return info

    def test_zip_rejects_too_many_members_before_reading(self) -> None:
        infos = [self.info(f"{index}.bin", 0) for index in range(verifier.MAX_ZIP_MEMBERS + 1)]
        with self.assertRaisesRegex(verifier.VerificationError, "members"):
            verifier.validate_zip_limits(infos)

    def test_zip_rejects_oversized_member(self) -> None:
        infos = [self.info("large.bin", verifier.MAX_ZIP_MEMBER_BYTES + 1)]
        with self.assertRaisesRegex(verifier.VerificationError, "ZIP member"):
            verifier.validate_zip_limits(infos)

    def test_zip_rejects_oversized_total(self) -> None:
        infos = [self.info(f"{index}.bin", verifier.MAX_ZIP_MEMBER_BYTES) for index in range(11)]
        with self.assertRaisesRegex(verifier.VerificationError, "total uncompressed"):
            verifier.validate_zip_limits(infos)

    def test_pdf_size_is_bounded_before_parser_use(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "large.pdf"
            with path.open("wb") as output:
                output.seek(verifier.MAX_PDF_BYTES)
                output.write(b"\0")
            with self.assertRaisesRegex(verifier.VerificationError, "guidelines PDF exceeds"):
                verifier.require_file_size(path, verifier.MAX_PDF_BYTES, "guidelines PDF")

    def test_pdftoppm_has_sixty_second_timeout(self) -> None:
        with mock.patch.object(verifier.subprocess, "run") as run:
            verifier.run_pdftoppm("pdftoppm", Path("guide.pdf"), Path("page"))
        self.assertEqual(run.call_args.kwargs["timeout"], 60)

    def test_zip_member_contract_rejects_non_regular_or_nondeterministic_metadata(self) -> None:
        valid = self.info("asset.bin", 10)
        valid.create_system = 3
        valid.compress_type = zipfile.ZIP_DEFLATED
        valid.external_attr = 0o100644 << 16
        verifier.validate_zip_member_contract(valid)

        mutations = {
            "Unix attributes": lambda info: setattr(info, "create_system", 0),
            "regular file": lambda info: setattr(info, "external_attr", 0o120777 << 16),
            "DEFLATED": lambda info: setattr(info, "compress_type", zipfile.ZIP_STORED),
            "encrypted": lambda info: setattr(info, "flag_bits", 0x1),
            "0100644": lambda info: setattr(info, "external_attr", 0o100600 << 16),
        }
        for message, mutate in mutations.items():
            with self.subTest(message=message):
                info = deepcopy(valid)
                mutate(info)
                with self.assertRaisesRegex(verifier.VerificationError, message):
                    verifier.validate_zip_member_contract(info)

    def test_pdf_page_comparison_rejects_blank_page(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            atlas = root / "atlas.png"
            matching = root / "matching.png"
            blank = root / "blank.png"
            Image.new("RGB", (64, 64), "#102033").save(atlas)
            Image.new("RGB", (64, 64), "#102033").save(matching)
            Image.new("RGB", (64, 64), "white").save(blank)
            self.assertEqual(verifier.compare_pdf_page_to_atlas(matching, atlas), 0.0)
            with self.assertRaisesRegex(verifier.VerificationError, "does not match guideline atlas"):
                verifier.compare_pdf_page_to_atlas(blank, atlas)

    def test_pdf_rejects_javascript_uri_and_embedded_files(self) -> None:
        mutations = {
            "JavaScript": lambda writer: writer.add_js("app.alert('x')"),
            "URI": lambda writer: writer.add_uri(0, "https://attacker.invalid/", (0, 0, 20, 20)),
            "embedded file": lambda writer: writer.add_attachment("payload.txt", b"payload"),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "active.pdf"
                writer = PdfWriter()
                writer.add_blank_page(width=100, height=100)
                mutate(writer)
                with path.open("wb") as output:
                    writer.write(output)
                with self.assertRaisesRegex(verifier.VerificationError, "forbidden"):
                    verifier.validate_pdf_passive(PdfReader(str(path)))

    def test_pdf_accepts_passive_image_only_document(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "passive.pdf"
            canvas = pdf_canvas.Canvas(str(path), pagesize=(100, 100), invariant=1)
            canvas.drawString(10, 50, "passive")
            canvas.showPage()
            canvas.save()
            verifier.validate_pdf_passive(PdfReader(str(path)))

    def test_pdf_rejects_oversized_media_box_before_render(self) -> None:
        writer = PdfWriter()
        writer.add_blank_page(width=verifier.MAX_PDF_PAGE_DIMENSION_POINTS + 1, height=100)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "oversized-mediabox.pdf"
            with path.open("wb") as output:
                writer.write(output)
            with self.assertRaisesRegex(verifier.VerificationError, "MediaBox exceeds"):
                verifier.validate_pdf_render_budget(PdfReader(str(path)))

    def test_pdf_rejects_total_render_pixel_budget_before_render(self) -> None:
        writer = PdfWriter()
        page_side = int(verifier.MAX_PDF_PAGE_PIXELS**0.5)
        page_pixels = page_side * page_side
        page_count = verifier.MAX_PDF_TOTAL_RENDER_PIXELS // page_pixels + 1
        for _ in range(page_count):
            writer.add_blank_page(width=page_side, height=page_side)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "oversized-total.pdf"
            with path.open("wb") as output:
                writer.write(output)
            with self.assertRaisesRegex(verifier.VerificationError, "total render pixel budget"):
                verifier.validate_pdf_render_budget(PdfReader(str(path)))

    def test_pdf_render_outputs_have_byte_budgets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "oversized-render.png"
            with path.open("wb") as output:
                output.seek(verifier.MAX_PDF_RENDER_FILE_BYTES)
                output.write(b"\0")
            with self.assertRaisesRegex(verifier.VerificationError, "per-file byte budget"):
                verifier.validate_pdf_render_outputs([path])


class PngPredecodeLimitTests(unittest.TestCase):
    def test_png_rejects_oversized_ihdr_before_decode(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "oversized.png"
            ihdr = struct.pack(">I4sIIBBBBBI", 13, b"IHDR", verifier.MAX_IMAGE_DIMENSION + 1, 1, 8, 6, 0, 0, 0, 0)
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr)
            with self.assertRaisesRegex(verifier.VerificationError, "dimensions exceed"):
                verifier.validate_png_container(path)

    def test_png_rejects_oversized_icc_profile_before_decode(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "profile.png"
            ihdr = struct.pack(">I4sIIBBBBBI", 13, b"IHDR", 1, 1, 8, 6, 0, 0, 0, 0)
            iccp_header = struct.pack(">I4s", verifier.MAX_PNG_PROFILE_BYTES + 1, b"iCCP")
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr + iccp_header)
            with self.assertRaisesRegex(verifier.VerificationError, "ICC profile exceeds"):
                verifier.validate_png_container(path)


if __name__ == "__main__":
    unittest.main()
