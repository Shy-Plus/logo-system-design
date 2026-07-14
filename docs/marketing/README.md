# Repository marketing assets

These images package the public GitHub story without altering the approved Forge Glyph master.

## Outputs

- `github-social-preview.png` — 1280 × 640 social card;
- `readme-hero.png` — README opening campaign visual;
- `workflow.png` — six-stage operating model;
- `proof.png` — evidence and verification dashboard;
- `showcase.png` — brand-system application gallery;
- `asset-provenance.json` — dimensions and SHA-256 hashes for every output.

## Rebuild

From the repository root:

```bash
python scripts/build_repo_marketing_assets.py
python -m unittest tests.test_marketing_assets
```

The builder composes assets already registered in `brand-package/`; it does not redraw the master symbol or wordmark. `asset-provenance.json` binds every source image to the package manifest, records both locked master hashes, and records the exact UI/monospace font files plus platform used for the render.

Rebuild reproducibility is scoped to the same inputs, Pillow version, platform and font contract. A different platform may select a different fallback font and produce different output bytes; the resulting provenance makes that difference explicit.

The campaign set passed a structured visual review at 96/100 after correcting the social-card text boundary, gallery-label crop and master-set wording. That score is internal QA evidence, not an external design award.
