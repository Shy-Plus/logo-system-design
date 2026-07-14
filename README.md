# logo-system-design

[![CI](https://github.com/Shy-Plus/logo-system-design/actions/workflows/ci.yml/badge.svg)](https://github.com/Shy-Plus/logo-system-design/actions/workflows/ci.yml)

![logo-system-design brand identity system](brand-package/logo-system-design-brand-atlas-overview.png)

An interview-led Codex Skill that turns an ambiguous logo request into a user-approved, production-ready and independently verified brand identity package.

> **Built by itself.** The Forge Glyph identity, every SVG and PNG variant, the nine-page brand guideline PDF, manifest, integration guide and ZIP in this repository were created through `logo-system-design` itself. The repository is its own end-to-end case study.

[中文说明](README.zh-CN.md) · [Brand guidelines PDF](brand-package/logo-system-design-brand-guidelines.pdf) · [Asset manifest](brand-package/brand-asset-manifest.json) · [Verification summary](docs/verification-summary.json) · [Integration guide](brand-package/logo-system-design-brand-integration-guide.md) · [Complete ZIP](brand-package/logo-system-design-brand-identity-package.zip)

## Why this exists

Most logo prompts stop at a picture. `logo-system-design` treats identity design as a gated production system:

1. interview until strategic ambiguity is low enough to design responsibly;
2. research the category, visual conventions and similarity risks;
3. present exactly three strategically distinct directions;
4. let the user select a direction and lock the exact symbol, wordmark and primary colors;
5. expand the locked master deterministically into SVG, PNG, PDF, manifest, integration guide and ZIP;
6. independently replay and verify the package before delivery.

The human owns the irreversible creative decisions. Codex owns the repetitive production expansion and verification.

## The self-brand case

The identity in this repository began with a broad brief: package the Skill for Codex developers and AI engineers, with a premium creative-studio tone in midnight purple and warm orange.

Three strategic routes were developed:

| Direction | Strategic idea | Outcome |
|---|---|---|
| A — Proof Loop | Make auditability the visual identity | Strong engineering story |
| B — Forge Glyph | Forge raw intent into a resolved LS toolpath | **Selected and locked** |
| C — Human Aperture | Show human judgment shaping machine-scale output | Warmer collaboration story |

The selected Forge Glyph was refined into one exact SVG master set, approved by the user, and expanded into 132 registered assets. Independent verification replayed 125 derived assets, checked all 12 approval checkpoints, rendered all 9 PDF pages, and verified the 133-member ZIP. The package build report intentionally stops at `built-awaiting-independent-verification`; final evidence is recorded separately in the [verification summary](docs/verification-summary.json) and [visual verdict](docs/final-visual-verdict.json) to avoid a self-certifying build.

See [the full self-brand case study](docs/self-brand-case-study.md).

## What it delivers

- exact production SVG masters for symbol and wordmark;
- color, black and white vector variants;
- horizontal and vertical lockups;
- PNG exports from 16 px through 2048 px;
- rounded, circular and square application icons;
- favicons, tray template and social avatar;
- nine-page brand-system atlas and matching PDF;
- machine-readable asset manifest with hashes and lineage;
- product integration guide;
- reproducible ZIP package;
- approval, routing and scope evidence without persisting user gates in project state.

The complete generated example lives in [`brand-package/`](brand-package/).

## Install for Codex

Clone the repository into your Codex Skills directory:

```bash
git clone https://github.com/Shy-Plus/logo-system-design.git ~/.codex/skills/logo-system-design
python3 -m venv ~/.codex/skills/logo-system-design/.venv
~/.codex/skills/logo-system-design/.venv/bin/pip install -r ~/.codex/skills/logo-system-design/requirements.txt
```

Then invoke it explicitly:

```text
$logo-system-design Create a complete identity system for my developer tool.
$logo-system-design Systematize this approved SVG master without redesigning it.
```

The Skill will interview first. It will not jump directly to final production when strategy or approval is still ambiguous.

## Workflow contract

```text
intake → research → three directions → direction selection
       → master refinement → exact master lock
       → deterministic production → independent verification → package
```

Important boundaries:

- session approvals stay in conversation-scoped evidence, never project `.omx` locks;
- external research or image generation requires an explicit data-classification gate;
- the production builder accepts only an attested, user-locked master;
- concept boards are not production masters;
- the package generator does not modify product code or existing application icons;
- trademark screening is a risk check, not legal clearance.

## Repository map

| Path | Purpose |
|---|---|
| [`SKILL.md`](SKILL.md) | Codex workflow and hard gates |
| [`references/`](references/) | interview, strategy, concept, research, licensing and production standards |
| [`scripts/`](scripts/) | deterministic renderers and independent validators |
| [`assets/`](assets/) | schemas, profiles, locales and compatibility contracts |
| [`tests/`](tests/) | security, state-machine, package and verifier regression suite |
| [`brand-package/`](brand-package/) | complete identity system generated by the Skill itself |

## Verify locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python -m compileall -q scripts tests
```

Package verification is intentionally separate from package construction. Use `scripts/verify_brand_package.py` against a generated package and write the report outside that package.

## Platform notes

- macOS uses the system `sips` SVG renderer when available.
- Linux can use CairoSVG; the CI workflow installs the required Cairo runtime.
- Windows production verification should run in WSL or another POSIX environment so no-follow snapshot and permission contracts remain enforceable.
- PDF inspection uses Poppler tools when available.
- production output is deterministic for the same inputs, toolchain and renderer contract.

## Authorship and licensing

Created by **Shy**. Codex implemented the deterministic production and verification harness under Shy's direction. See [AUTHORS.md](AUTHORS.md) and [NOTICE](NOTICE).

Code, documentation and visual asset copyright are licensed under [Apache-2.0](LICENSE). See [ASSET-LICENSE.md](ASSET-LICENSE.md) for the brand-package boundary. The `logo-system-design` name and Forge Glyph are addressed separately in [TRADEMARKS.md](TRADEMARKS.md); the Apache license does not grant trademark rights.

## Security

The tools operate on local files, invoke only resolved local renderers and verification utilities, and reject untrusted SVG constructs, path escapes, undeclared package members and inconsistent evidence. Please report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
