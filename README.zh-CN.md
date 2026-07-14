<div align="center">

# logo-system-design

**从模糊需求，到用户锁定、可重放验证的完整品牌系统。**

[![Release](https://img.shields.io/github/v/release/Shy-Plus/logo-system-design?style=flat-square&color=6E4CFF)](https://github.com/Shy-Plus/logo-system-design/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/Shy-Plus/logo-system-design/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/Shy-Plus/logo-system-design/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-FF6B35?style=flat-square)](LICENSE)
[![Codex Skill](https://img.shields.io/badge/Codex-Skill-12091E?style=flat-square)](SKILL.md)

[English](README.md) · [快速安装](#60-秒安装) · [查看完整案例](docs/self-brand-case-study.md) · [下载最新版](https://github.com/Shy-Plus/logo-system-design/releases/latest)

</div>

![logo-system-design：从模糊需求到可验证品牌系统](docs/marketing/readme-hero.png)

`logo-system-design` 是为 Codex 打造的访谈驱动型 Skill。它交付的不是一张“看起来像 Logo”的图片，而是把品牌策略、人的确认和一套精确母版，扩展成可复用的 SVG、PNG、PDF、清单、接入说明与 ZIP，并交给独立于构建器的重放验证器检查。

> **这套品牌由它自己完成。** 仓库里的 Forge Glyph 标识和完整示例品牌包，均由该 Skill 按自身工作流生产。GitHub 宣传视觉则由仓库工具基于已经锁定、登记的资产可复现地组合生成。

### 这个仓库实际证明了什么

它不是只有提示词和几张效果图的概念项目。仓库同时包含运行指令、访谈与研究框架、审批状态契约、确定性生产工具、独立验证器、回归测试，以及一次真实自我品牌项目的完整成品。你可以从战略选择开始，沿着锁定母版追踪每一项派生资产，打开设计规范，检查压缩包，再安装完成这次案例的同一个 Skill。

它针对的是产品团队非常熟悉的一段“中间地带”：第一张图看起来不错，但没人能回答哪一个文件才是唯一母版、哪些创意决定已经获批、16 px 下是否仍然清晰、应用图标该留多少边距、哪些组合允许使用、工程师应该拿哪个文件，以及重新构建后如何证明没有发生漂移。`logo-system-design` 把这段混乱转化为一套可执行的生产流程。

## 它适合谁

- **Codex 开发者**：希望建立可复用的创意工作流，而不是堆叠一次性提示词。
- **AI 工程师**：希望视觉生产也具备明确状态、机器可读证据与可复现结果。
- **独立开发者和产品团队**：需要统一的发布品牌，但不想手工管理几十种导出文件。
- **使用 AI 的品牌设计师**：希望不可逆的战略决定始终由人控制。
- **已有获批标识的维护者**：只想建立生产系统，不想重新设计原有 Logo。

你不需要先写出一份完整品牌 Brief。访谈会把“高级但有技术感”“友好但不能幼稚”“必须能放进菜单栏”“不能像行业头部竞品”这类零散意图，转换成设计和生产阶段真正能够使用的约束。

## 一张图，不等于一套品牌系统

| 普通 Logo 生图 | `logo-system-design` |
|---|---|
| 一段提示词、一张图片 | 访谈、研究、三个战略差异化方向 |
| 审批状态模糊 | 用户锁定精确图形标、字标和主色 |
| 手工导出，版本散乱 | 可重复生产 SVG、PNG、PDF、清单和 ZIP |
| 只凭肉眼判断 | 哈希、派生关系、策略检查与重放验证 |
| 不知道应用到哪里 | 场景映射与产品接入说明 |

![Forge Glyph 品牌包的证据看板](docs/marketing/proof.png)

这次自我品牌案例登记了 **132 项资产**，重放 **125 项派生结果**，核验 **12 个审批检查点**，渲染 **9 页规范**，检查一个包含 **133 个成员的 ZIP**，并记录 **97/100 的结构化视觉 QA**。这些是可在仓库中核对的内部证据，不是奖项或第三方背书。

## 两条使用路径

| 你已有的输入 | Skill 会完成 | 人需要确认什么 |
|---|---|---|
| 新品牌或品牌升级需求 | 访谈 → 研究 → 三个战略方向 → 精修 | 选择方向，并锁定最终母版与主色 |
| 已获批的 SVG 母版或不完整母版组 | 检查 → 证明 → 不改变已获批几何地补齐母版组 | 确认已有几何，并明确审批缺失的图形标或字标母版 |

无论哪条路径，Codex 都只扩展获批真源，不会静默修改产品代码，也不会直接替换现有应用图标。

单独一份已经获批的图形标 SVG 可以进入“已有母版”路径，但在图形标、字标和主色全部组成完整母版组并明确获批前，生产阶段不会开始。

## 它在哪些场景里最有价值

| 场景 | 常见问题 | Skill 带来的改变 |
|---|---|---|
| 开发者工具发布 | 图标很好看，但官网、应用和社交账号互不相关 | 一套母版、明确组合、应用资产和统一色彩系统 |
| AI 产品品牌升级 | 还没说清楚“为什么要变”，就直接进入视觉精修 | 先形成访谈证据与三个战略方向，再精修 |
| 开源项目包装 | README 有 Logo，但贡献者找不到安全格式和使用规则 | 公开品牌包、清单、规范、许可与接入映射 |
| 旧 Logo 系统化 | 为了“统一”而重画，反而造成品牌漂移 | 已获批母版路径：不重设计，只做证明和扩展 |
| 桌面应用 | 把 1024 px 图标直接缩放到托盘、favicon 和安装器 | 专门的小尺寸资产与清晰的应用场景映射 |
| 多 Agent 协作 | 不同任务各自记忆不同审批状态 | 会话级检查点与哈希绑定的精确母版锁定 |

它特别适合设计品质和工程可靠性必须同时成立的项目。它不是用自动化替代审美，而是给审美建立一个可以可靠进入自动化的交接点。

## 把人的判断放在关键处

![从访谈到可验证交付的六阶段工作流](docs/marketing/workflow.png)

1. **访谈**：明确受众、行业、性格、限制与风险。
2. **研究**：分析行业惯例、优秀案例和相似性风险。
3. **差异化**：提供恰好三个战略上真正不同的方向。
4. **锁定**：用户确认一套精确图形标、字标与主色。
5. **系统化**：生产完整矢量、位图、规范与交付包。
6. **验证**：独立于构建器的验证器重放派生链并验包。

所有审批锁只存在于当前会话证据，不会写入项目级 `.omx`，因此不会锁住其他 Codex 对话。

### 为什么必须是三个战略方向

只给一个方向，用户很容易被第一个“还不错”的方案锚定；给十个方向，又会变成没有战略论证的图片墙。三个是一项刻意的约束：每个方向都必须使用不同的定位、隐喻与视觉机制，而不是只换颜色、字体或装饰。用户比较的是有意义的取舍，并在昂贵的生产扩展开始前选择一个领域、放弃另外两个。

这次自我品牌案例的三个方向分别是：

- **Proof Loop**：把可审计、可重放本身变成核心视觉语言；
- **Forge Glyph**：把 LS 塑造成一条从原始意图走向成型系统的锻造路径；
- **Human Aperture**：表达人类判断如何聚焦机器规模的可能性。

最终选择 Forge Glyph，是因为它的“转化”故事最强，能压缩到应用图标场景，同时在午夜紫与暖橙的世界中形成更具识别度的视觉张力。只有在方向被选定后，它的精确生产母版才会被锁定。

### 每一个阶段都有输入、输出与通过条件

| 阶段 | 输入 | 输出 | 进入下一阶段前必须满足 |
|---|---|---|---|
| 需求接收 | 零散需求、参考、限制 | 结构化项目记录与歧义地图 | 已经掌握足够上下文，可以负责任地提问 |
| 设计研究 | 获批的研究范围 | 行业模式、案例证据、相似性与许可记录 | 数据已分类，来源可追溯 |
| 战略方向 | 访谈与研究结论 | 三个差异化方向及其理由和取舍 | 用户明确选择一个方向 |
| 母版精修 | 被选方向与反馈 | 精确图形标、字标和主色候选 | 用户明确锁定生产真源 |
| 系统生产 | 已证明的母版与交付配置 | SVG、PNG、图集、PDF、清单、说明和 ZIP | 构建器完成生产，但不自称验证成功 |
| 独立验证 | 把完整品牌包当作外部输入 | 重放结果、策略检查、验包结果与视觉判定 | 全部通过，或退回修正后重建 |

这套顺序避免了 AI 设计中的常见错觉：用大量导出文件掩盖尚未解决的战略问题。一百张图片不会让底层选择变得更正确。必须先做决定，再忠实地放大它。

## 一套母版，覆盖全部场景

![Forge Glyph 品牌应用与接入映射](docs/marketing/showcase.png)

示例包包含生产母版、黑白版本、横竖组合、16 px 至 2048 px PNG、圆角/圆形/方形应用图标、favicon、托盘图、社交头像、九页规范图集、PDF、资产清单、接入说明与 ZIP。

[浏览完整品牌包](brand-package/) · [打开 PDF](brand-package/logo-system-design-brand-guidelines.pdf) · [阅读接入说明](brand-package/logo-system-design-brand-integration-guide.md) · [检查资产清单](brand-package/brand-asset-manifest.json)

## 60 秒安装

把最新稳定标签安装到 Codex Skills 目录：

```bash
mkdir -p ~/.codex/skills
git clone --branch v1.1.0 --depth 1 \
  https://github.com/Shy-Plus/logo-system-design.git \
  ~/.codex/skills/logo-system-design
python3 -m venv ~/.codex/skills/logo-system-design/.venv
~/.codex/skills/logo-system-design/.venv/bin/pip install \
  -r ~/.codex/skills/logo-system-design/requirements.txt
```

也可以从 [GitHub 最新 Release](https://github.com/Shy-Plus/logo-system-design/releases/latest) 下载安装 ZIP。

显式调用：

```text
$logo-system-design 为我的开发者工具创建一整套品牌标识设计系统。
$logo-system-design 把这份已经获批的 SVG 母版扩展成完整系统，不要重新设计。
```

只要战略、范围或审批仍然模糊，它就会先访谈。

## 最终交付

- 图形标与字标的精确 SVG 母版；
- 彩色、黑色、白色矢量版本；
- 横版与竖版组合；
- 覆盖多种场景的 PNG 与应用图标；
- 品牌图集和对应 PDF 规范；
- 带哈希与派生关系的机器可读清单；
- 接入说明与可复现 ZIP；
- 审批、路由和执行范围证据；
- 写在构建包之外的独立重放验证报告。

“可复现”以相同输入、工具链和渲染器契约为前提。当前 standard-v1 生产契约以 POSIX 环境为主；Windows 最终验证建议在 WSL 或其他 POSIX 环境执行。

### 交付包的结构

整个包同时面向人和机器：设计师可以阅读图集与 PDF，工程师可以使用稳定路径和明确格式，自动化工具则可以检查 JSON 清单、哈希与派生关系。

| 层级 | 包含内容 | 它解决的问题 |
|---|---|---|
| 生产真源 | 图形标与字标 SVG 母版 | 定义所有派生资产必须继承的几何基础 |
| 矢量系统 | 彩色、黑色、白色及获批组合 | 覆盖 UI、打印与文档中的可缩放使用 |
| 位图系统 | 分尺寸 PNG 与应用形状 | 避免交接时随意缩放和边距不一致 |
| 小型场景 | favicon、托盘模板和紧凑标识 | 解决完整组合在小尺寸中无法存活的问题 |
| 设计规范 | 九页图集与对应 PDF | 说明层级、颜色、间距、最小尺寸和禁用方式 |
| 工程交接 | 接入说明与场景映射 | 告诉产品团队每种界面应使用哪项资产 |
| 机器证据 | 清单、派生链、哈希和构建报告 | 让品牌包可以被检查、重放和回归测试 |
| 分发层 | 可复现 ZIP 与外部验证摘要 | 形成一个可携带交付物，同时避免构建器自证 |

### Release 里分别提供什么

每个公开版本都面向两种不同需求拆分包装：

1. **Skill 安装 ZIP**：精简的 Codex 运行文件、方法、Schema 与生产工具；
2. **Forge Glyph 示例品牌包 ZIP**：用于完整检查的自我品牌成品；
3. **品牌规范 PDF**：最快浏览整套系统的演示级文件；
4. **SHA256SUMS.txt**：用于校验下载文件是否一致。

把可安装 Skill 与案例品牌包分开，既降低接入成本，又保留了一套真正可验证的能力样本。

## 它如何证明自己

构建与验证被刻意拆开。构建器停在 `built-awaiting-independent-verification`；随后 `scripts/verify_brand_package.py` 以外部读者身份读取输出，重放声明的派生关系、检查 PDF 与压缩包，并把报告写到品牌包之外。这里的“独立”指独立于构建器，不代表第三方认证。

[验证摘要](docs/verification-summary.json) · [最终视觉判定](docs/final-visual-verdict.json) · [完整案例](docs/self-brand-case-study.md)

### 验证器到底检查什么

- 所有声明的文件成员都必须位于允许的压缩包边界内；
- 拒绝高风险 SVG 结构、未声明资源与路径逃逸；
- 清单中的哈希、尺寸和磁盘文件必须一致；
- 位图派生结果会根据锁定真源契约重新生成和比对；
- 审批、路由与执行范围证据必须在内部保持一致；
- PDF 会被实际渲染和检查，而不是只确认文件存在；
- 最终 ZIP 不得包含隐藏添加、越界路径或未声明成员；
- 验证报告必须写在被检查的品牌包之外。

这一区分非常重要：“构建已经结束”和“成品已经通过独立重放检查”是两个不同结论，也必须拥有两份不同证据。

## 设计与安全原则

### 不可逆的决定由人控制

战略方向、精确母版和主色审批属于用户。Codex 可以推荐、比较和精修，但不能静默地把概念图升级为生产真源。

### 重复劳动交给自动化

真源一旦锁定，命名、缩放、组合扩展、打包、清单、PDF 组装和验证都由 Codex 负责。这些是自动化能够产生复利、又不会侵蚀作者性的环节。

### 来源和许可优先于表面精美

参考图、研究来源、字体与生成概念必须有可用的来源和许可说明。视觉效果足够好，不代表可以绕过这些问题。

### 不意外修改产品

标准交付止于品牌系统与接入说明。真正把资产写入产品，是另一个需要单独审核和授权的工程任务。

### 风险筛查不等于法律清查

相似性检查和商标方向研究可以暴露风险，但不能替代专业法律检索与特定司法辖区的意见。

## 常见问题

<details>
<summary><strong>这个 Skill 每次都会重新设计 Logo 吗？</strong></summary>

不会。它同时支持新品牌路径和已有母版路径。如果你已经拥有获批 SVG，它可以在不重新设计的前提下完成证明、系统化与交付扩展。
</details>

<details>
<summary><strong>为什么不能直接开始生图？</strong></summary>

Logo 会编码受众、定位、性格、行业预期和使用限制。缺少这些输入时，视觉新奇很容易替代真正战略。访谈会在歧义已经足够低时停止，不会为了流程无限提问。
</details>

<details>
<summary><strong>它能调用外部研究或生图能力吗？</strong></summary>

可以，但必须符合所选路线和数据分类门。外部调用不是隐藏的实现细节；敏感 Brief 和私有参考需要明确的数据处理决定。
</details>

<details>
<summary><strong>它会直接改我的应用代码或替换图标吗？</strong></summary>

标准工作流不会。它只交付品牌系统和应用映射。产品接入被刻意拆开，防止一个视觉交付包静默改变代码库。
</details>

<details>
<summary><strong>“锁定母版”具体是什么意思？</strong></summary>

用户已经确认一份精确图形标 SVG、一份精确字标 SVG 和主色，它们共同成为生产真源。之后的派生资产必须追溯到这套真源，而不是来自截图或概念板。
</details>

<details>
<summary><strong>最终方案是否已经完成法律商标清查？</strong></summary>

没有任何自动化流程应该承诺这一点。Skill 可以辅助相似性风险研究并记录来源，但正式清查仍属于法律工作。
</details>

<details>
<summary><strong>换一台电脑，输出是否一定逐字节相同？</strong></summary>

可复现范围以相同输入、依赖、渲染器和生产契约为前提。不同 SVG/PDF 渲染器或字体环境，即使设计意图一致，也可能产生不同字节。
</details>

<details>
<summary><strong>为什么验证必须和构建拆开？</strong></summary>

如果同一个进程既宣布成功又给自己的输出颁发证明，一些构建器缺陷可能被隐藏。独立验证器把成品当成输入，并在包外产生证据。
</details>

<details>
<summary><strong>团队可以定制尺寸和交付配置吗？</strong></summary>

可以。交付配置是显式输入，而不是散落的一次性导出要求。自定义配置仍应保留命名、派生、真源锁定和验证契约。
</details>

<details>
<summary><strong>最好的评估顺序是什么？</strong></summary>

先看首页主视觉与证据看板，再打开规范 PDF、检查资产清单、阅读自我品牌案例，最后下载 Release 并运行测试。这个项目从故事到文件字节都可以被检查。
</details>

## 仓库地图

| 路径 | 用途 |
|---|---|
| [`SKILL.md`](SKILL.md) | Codex 工作流、审批门与交付契约 |
| [`references/`](references/) | 访谈、研究、战略、概念与生产方法 |
| [`scripts/`](scripts/) | 构建器、渲染器与独立验证工具 |
| [`assets/`](assets/) | Schema、配置、语言与兼容契约 |
| [`tests/`](tests/) | 安全、状态机、打包与验证回归测试 |
| [`brand-package/`](brand-package/) | 由该 Skill 自己完成的完整品牌系统 |
| [`docs/marketing/`](docs/marketing/) | GitHub 宣传视觉、完整输入来源与渲染环境契约 |

## 本地验证

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python -m compileall -q scripts tests
```

macOS 在可用时使用 `sips`，Linux 可使用 CairoSVG 与 Poppler。参与贡献请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 作者与许可

由 **Shy** 创作。Codex 在 Shy 的指导下实现生产与验证工具。代码与文档采用 [Apache-2.0](LICENSE)；品牌资产和名称的使用边界分别见 [ASSET-LICENSE.md](ASSET-LICENSE.md) 与 [TRADEMARKS.md](TRADEMARKS.md)。

<div align="center">

**创意决定一次，品牌系统覆盖每个场景。**

[获取最新版](https://github.com/Shy-Plus/logo-system-design/releases/latest) · [查看自我品牌案例](docs/self-brand-case-study.md) · [提交功能建议](https://github.com/Shy-Plus/logo-system-design/issues/new/choose)

</div>
