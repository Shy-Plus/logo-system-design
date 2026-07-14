# logo-system-design

[![CI](https://github.com/Shy-Plus/logo-system-design/actions/workflows/ci.yml/badge.svg)](https://github.com/Shy-Plus/logo-system-design/actions/workflows/ci.yml)

![logo-system-design 品牌标识设计系统](brand-package/logo-system-design-brand-atlas-overview.png)

一个面向 Codex 的品牌标识设计 Skill：先访谈，再提出三个战略差异化方向，由用户确认最终图形标、字标和主色，最后自动生成并独立验证完整品牌包。

> **这套包装由它自己完成。** 本仓库的 Forge Glyph 标识、全部 SVG/PNG 变体、九页设计规范 PDF、清单、接入说明和 ZIP，均由 `logo-system-design` 依照自身工作流完成。本仓库就是它的端到端能力证明。

[English](README.md) · [品牌规范 PDF](brand-package/logo-system-design-brand-guidelines.pdf) · [资产清单](brand-package/brand-asset-manifest.json) · [验证摘要](docs/verification-summary.json) · [接入说明](brand-package/logo-system-design-brand-integration-guide.md) · [完整 ZIP](brand-package/logo-system-design-brand-identity-package.zip)

## 它解决什么问题

普通生图提示词往往只交付一张图片。`logo-system-design` 把品牌标识当成一套有决策门、生产契约和验证证据的系统：

1. 通过访谈降低战略歧义；
2. 研究行业语义、视觉惯例和相似性风险；
3. 提供三个真正不同的战略方向；
4. 由用户选择方向，并锁定精确母版；
5. 自动扩展 SVG、PNG、PDF、清单、接入说明和 ZIP；
6. 用独立验证器重放派生链并验包。

不可逆的创意决策由用户掌握；重复、易错的生产扩展和验证工作由 Codex 完成。

## 这次自我品牌案例

目标受众是 Codex 开发者与 AI 工程师，品牌语气是高级创意机构感，使用午夜紫与暖橙。访谈和研究后形成了三个方向：

| 方向 | 战略表达 | 结果 |
|---|---|---|
| A — Proof Loop | 把可审计性本身变成品牌 | 工程感最强 |
| B — Forge Glyph | 用 LS 锻造字形表达从意图到成型系统 | **用户选择并锁定** |
| C — Human Aperture | 表达人类判断塑造机器规模输出 | 更温暖、协作感更强 |

最终 Forge Glyph 图形标和字标被锁定为一套 SVG 真源，并扩展为 132 项登记资产。独立验包重放了 125 项派生资产、核验 12 个审批检查点、渲染 9 页 PDF，并检查了包含 133 个成员的 ZIP。包内构建报告刻意停在 `built-awaiting-independent-verification`；最终证据单独记录在[验证摘要](docs/verification-summary.json)和[视觉判定](docs/final-visual-verdict.json)中，避免构建器自证。

完整过程见[自我品牌案例](docs/self-brand-case-study.md)。

## 交付内容

- 图形标与字标生产级 SVG 母版；
- 彩色、黑色、白色矢量版本；
- 横版、竖版组合；
- 16 px 至 2048 px 的 PNG；
- 圆角、圆形、方形应用图标；
- favicon、托盘模板、社交头像；
- 九页品牌系统图集和 PDF；
- 带哈希与派生关系的机器可读清单；
- 产品接入说明与可复现 ZIP；
- 会话级审批、路由和执行范围证据。

完整成品位于 [`brand-package/`](brand-package/)。

## 安装到 Codex

```bash
git clone https://github.com/Shy-Plus/logo-system-design.git ~/.codex/skills/logo-system-design
python3 -m venv ~/.codex/skills/logo-system-design/.venv
~/.codex/skills/logo-system-design/.venv/bin/pip install -r ~/.codex/skills/logo-system-design/requirements.txt
```

然后显式调用：

```text
$logo-system-design 为我的开发者工具创建一整套品牌标识设计系统。
$logo-system-design 把这份已经获批的 SVG 母版扩展成完整系统，不要重新设计。
```

它会先访谈，不会在战略和审批仍然模糊时直接进入最终生产。

## 核心边界

- 用户审批只保存在当前会话证据中，不在项目 `.omx` 中加锁；
- 外部研究和生图必须经过数据分类与授权门；
- 生产构建器只接受已经由用户锁定并完成证明的母版；
- 概念图不是生产母版；
- 只交付品牌系统与接入说明，不直接修改产品代码或现有图标；
- 商标筛查不等于法律意义上的商标清查。

## 验证

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python -m compileall -q scripts tests
```

构建和验包被刻意拆成两步：验包报告必须写在品牌包之外，避免自证循环。

## 作者与许可

由 **Shy** 创作。Codex 在 Shy 的指导下实现确定性生产与验证工具。代码、文档与视觉资产版权采用 [Apache-2.0](LICENSE)，品牌包使用边界见 [ASSET-LICENSE.md](ASSET-LICENSE.md)；名称与 Forge Glyph 的商标边界见 [TRADEMARKS.md](TRADEMARKS.md)。
