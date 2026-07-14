---
name: logo-system-design
description: >-
  Create or systematize a complete production brand identity: interview,
  research, three strategically distinct logo directions, user-approved SVG
  master, and verified SVG/PNG/PDF/manifest/ZIP delivery. Use for a new brand,
  rebrand, brand-guideline package, multi-layout logo asset system, or packaging
  an explicitly approved existing SVG master. Do not trigger for a single
  concept image, background removal or image editing, a standalone
  icon/illustration, UI or marketing design, applying/replacing icons in product
  code, renaming a product, or trademark-only legal advice.
compatibility: Requires Python 3.11+, local SVG/PNG/PDF renderers, and POSIX openat/O_NOFOLLOW primitives for secure final package verification. Native Windows creation may be used for drafts, but standard-v1 final verification requires WSL or another POSIX runner. Optional Codex image generation, web research, structured input, and independent review capabilities improve the workflow. Supports standard-v1 as the compatibility profile; additional profiles and locale packs depend on the installed tool version.
metadata:
  author: Shy
  version: "1.1.0"
  language: zh-CN
---

# Logo System Design

把模糊的 Logo 需求收敛成有策略、有人工决策点、可生产、可验证的品牌标识系统。用户决定品牌身份；Codex 在母版锁定后确定性地扩展和打包。

## 归属与触发边界

- 永久作者归属：Shy。这是 Skill 的作者信息，不等于客户交付物必须显示署名。
- 客户可见页脚由 `credits.visible` 配置，默认不显示；Manifest/构建来源仍保留 Shy 归属。
- 本 Skill 拥有访谈、Gate、母版和交付合同。`brandkit` 只可提供概念板方法，不拥有 Gate 或 checkpoint。
- 只交付品牌系统和接入映射，不直接修改产品代码、现有图标、应用名称或 UI。
- 不保证商标可注册，不替代律师或目标市场的专业检索。
- 如用户只要一张 Logo 概念图、抠图、修图、单个图标、UI/营销视觉或产品换图标，不要隐式触发本 Skill。

## 核心原则

1. 先策略，后风格；先发散，后收敛。
2. 概念图只用于决策，不是生产真值。
3. imagegen 只用于 A/B/C 探索，不生成母版审批图或正式资产。
4. 正式资产只从用户看到并锁定的 SVG 母版派生。
5. 案例只提供原则，不提供可复制形状。
6. 主观质量用视觉复核；客观完整性用脚本验证。

## 会话隔离

Gate 和 `awaiting_*` checkpoint 只属于当前 Codex 任务/会话：

- 不写入项目 `.omx/state`、`.omx/ultragoal`、固定全局路径或锁文件。
- Schema 与 validator 可随 Skill 版本化；实例由当前会话原生状态承载。
- 没有可靠会话存储时，仅用当前上下文恢复并标记降级；不得改用项目锁。
- 每次变更 phase/Gate 后运行 `scripts/verify_session_checkpoint.py`；验证失败时不继续。

## 分阶段能力探测

读取 [references/codex-tool-routing.md](references/codex-tool-routing.md)。不要在访谈前一次性检测所有生产依赖：

| 阶段 | 只检测当前所需 |
|---|---|
| Intake | 结构化提问或单问题回退 |
| Research | 网页研究，并先通过外部数据 Gate |
| Directions | imagegen，并先通过外部数据 Gate |
| Master | SVG 可解析性与 SVG→PNG 渲染器 |
| Production | 运行 `inspect_brand_environment.py`，检测 PNG/PDF/字体/输出父目录 |
| Verification | PDF 逐页渲染与独立复核 |

Production 前同时读取 `assets/compatibility-matrix.json`，对照支持平台、最低依赖、推荐渲染器和安全快照能力。记录 `available | degraded | blocked`、实现、版本、原因和来源。本地脚本不猜测 Codex 原生工具。`standard-v1` 的最终验包必须通过私有 no-follow 稳定快照；原生 Windows 当前没有等价适配器，需在 WSL 或其他 POSIX runner 中完成最终验证，不得把草稿可生成误写为生产验包已通过。

## 外部数据 Gate

网页研究、imagegen 或任何外部服务可能暴露未发布品牌信息。在首次外发前，写入 checkpoint 必填的 `external_data.classification`：

- `public`：允许使用指定品牌名、文案和素材。
- `sanitized`：只使用去名称、去内部细节的摘要；不上传原始内部素材。
- `local-only`：禁止网络研究、imagegen 和任何外部上传，改用本地文字方向与 SVG 工作流。

`public` / `sanitized` 必须同时记录用户或组织政策授权的来源、RFC 3339 时间和范围；`sanitized` 还要记录去敏摘要。外发事件只能使用受控的 `public-*` / `sanitized-*` 数据类别；携带 `sanitized-*` 品牌数据时必须写入 `payload_classification=sanitized` 和 `sanitization_proof_sha256`。原始未发布母版、内部策略、checkpoint、attestation、审批证据、凭据和个人数据不得外发。无显式授权时 Schema 只允许 `local-only`。即使是 `public`，也不上传与概念生成无关的文件。

分类可以随访谈继续收紧到 `local-only`；任何放宽都必须产生新的显式授权并追加到 `authorization_history`，不能覆盖旧记录。每个路线在生产前都生成会话级路由事件记录；所有分类都必须保持 `project_state_used=false`，`local-only` 还必须是 deny-by-default 且外部调度为 0。记录必须包含最终 `master_locked` checkpoint SHA-256 和不可预测的 session nonce，再用 `verify_routing_audit.py --expected-checkpoint ... --expected-session-nonce ...` 绑定实际 checkpoint、会话 ID 和数据分类。该 audit 的路径/哈希/nonce 作为 `master-lock-attestation.json` 显式输入，Builder 重算后把去路径化摘要和局限写入 Manifest。该验证只能证明所提供的 orchestrator event log / self-report 符合合同，不能独立证明生产者遗漏的活动不存在；必须在报告中保留这一限制。

## 执行范围证据

起始时记录授权输出根和受保护根。结束时把 `execution-scope-report.json` 放在不可变品牌包之外。报告模式必须诚实区分：

- `baseline`：使用输出根沙盒和本任务自报/观测路径。可写 `self_report_validated` 或 `degraded`，不得写 `verified`。
- `strict`：使用机器生成的前后快照、受保护根和完整性哈希。快照只能由本地 validator 验证自洽性、根目录一致性与时序，通过时写 `snapshot_consistency_validated`；在没有受信捕获器或签名挑战时，不得把调用方提供的前后快照宣称为不可伪造的执行证明。它也只观察最终仍然存在的持久状态差异，看不到创建后又删除的临时写入。当前版本没有可信写入审计适配器，因此不得声称“全部写入已验证”。

两种模式都必须记录 `project_state_used=false` 和 `product_code_modified=false`。共享脏工作树中无法归因的变更一律降级，不得用自报文本伪装严格证明。

`strict` 在生产前后分别运行：

```bash
python3 scripts/capture_execution_snapshot.py \
  --phase before \
  --session-nonce "$SESSION_NONCE" \
  --root authorized:/absolute/logo-task-workspace \
  --root protected:/absolute/product-code \
  --root protected:/absolute/existing-icons \
  --output /absolute/evidence/before.json
python3 scripts/capture_execution_snapshot.py \
  --phase after \
  --session-nonce "$SESSION_NONCE" \
  --root authorized:/absolute/logo-task-workspace \
  --root protected:/absolute/product-code \
  --root protected:/absolute/existing-icons \
  --output /absolute/evidence/after.json
```

授权根应是该任务独占的父容器，覆盖最终包与同父临时 staging；不得只指向尚不存在的最终目录。前后快照必须逐项重复相同的 `authorized:` / `protected:` 根。证据文件放在被评估的生产写入范围之外；范围报告保留的兼容字段 `observed_written_paths` 在快照模式下实际表示机器观测到的持久状态差异，并记录两份快照 SHA-256。最后用全部受保护根验证：

```bash
python3 scripts/verify_execution_scope.py \
  --scope-report /absolute/evidence/execution-scope-report.json \
  --protected-root /absolute/product-code \
  --protected-root /absolute/existing-icons
```

## 渐进读取

| 阶段/路线 | 读取 |
|---|---|
| Intake | `interview-framework.md`、`brand-strategy-framework.md` |
| Research | `design-research-and-case-method.md`、`accessibility-ip-and-licensing.md` |
| Directions | `logo-concept-methods.md`、`concept-review-rubric.md` |
| Master/Production | `production-asset-standard.md`、`accessibility-ip-and-licensing.md` |
| 已有获批母版 | `production-asset-standard.md`、`accessibility-ip-and-licensing.md`、`codex-tool-routing.md` |

不要为了“完整”一次加载全部参考。

## 三种路线值

### A：`new-brand` 或 `rebrand`

`intake → research → directions → awaiting_direction_selection → direction_selected → master_refinement → awaiting_master_lock → master_locked → production → verification → packaged`

禁止越过 Brand Brief、用户方向选择、母版锁定或验证 Gate。

### B：`existing-approved-master`

仅当用户明确提供获批母版并说“不重新设计”时使用：

`intake → existing_master_audit → awaiting_existing_master_confirmation → master_locked → production → verification → packaged`

审计 SVG 结构、文字轮廓、颜色、授权、远程资源、可缩放性和最小尺寸。用户确认沿用后直接生产，不强制 A/B/C。

## 阶段 1：品牌访谈

建立 14 维覆盖账本，它是覆盖清单，不是 14 个必问题。

- 从用户素材和先前回答提取事实；每条覆盖记录必须写 `evidence_source`。只有 `user-message | structured-input` 可成为 `known | not_applicable`，模型判断只能写 `system-inference`。
- 每轮只问一个会改变策略、构形或交付的问题。
- 强制记录非目标、决策人、禁区、关键场景和外部数据分类。
- 第一轮说明：intake 后将提供 A/B/C 三个策略和构形均不同的方向。
- 每轮按 `coverage-confidence-v1` 从 14 维状态与置信度确定性重算 `intake_readiness`，不得手填歧义分数。它还记录决策人、非目标、交付合同、覆盖完成度、阻塞未知项和 `ready`。
- 只有计算歧义低于 0.20、决策机制/非目标/交付要求三项都有用户或结构化输入的 `known` 证据、覆盖账本无 `unknown`、`ready=true` 时才能离开 intake；纯模型推断不能冒充用户确认。
- 用户纠正终态事实时，先向 `coverage_revisions[]` 追加精确 previous/replacement、原因、来源与时间，再替换账本并重算 readiness；历史不可覆盖，也不能借修订降回 `unknown | inferred`。

输出 Brand Brief、覆盖账本、未知项、风险和路线。

## 阶段 2：研究

只在外部数据 Gate 允许时使用官方、一手或设计机构原始来源，研究行业惯例、同质化、3–5 个原则型案例与竞品近似。只提炼方法，不复制标志、口号、字体或受保护资产。无网络或 `local-only` 时继续内部策略，明确研究缺口。

## 阶段 3：三个差异化方向

默认提出 A/B/C 三个策略和构形均不同的方向，不能只换颜色。每个方向记录：

- 一句话品牌命题、核心隐喻和最多两种构形方法；
- 图形标、字标和主色逻辑；
- 适合场景、代价、近似风险与 1–5 分预评审。

每个方向先填写受控 `strategic_profiles`（品牌角色、价值重心、情绪领地、构形家族），再写自然语言策略。每批同时记录 `A-B | A-C | B-C` 差异矩阵；每对至少两个受控战略轴不同，矩阵还要精确反映 `strategy`、`proposition`、`metaphor`、`construction_methods` 的文本差异。

受控轴仍可能被随意填写，因此每批还必须有 `semantic_review`：由独立子代理或人工逐对评估 A-B/A-C/B-C 的语义重叠，三对均为 `low/pass` 才能展示或选择。独立 JSON artifact 必须绑定 batch ID、方向/战略轴/矩阵的 canonical input SHA-256 和自身 SHA-256；复核必须发生在 batch 创建后、概念板展示前。记录只声明 `review-recorded`，必须保留“非密码学 reviewer 身份认证”的限制。机器能证明复核记录与被审输入未被事后替换，不能证明恶意生产者没有伪造一份自洽的独立审查；若审查记录判为同义改写、轴/文本矛盾、缺失或高重叠，必须返回策略阶段。

imagegen 只可生成标记清楚的 A/B/C 概念板。调用前先校验外部数据 Gate，再写入方向完整语义、Prompt 摘要哈希、概念板绝对路径/SHA-256 和 pending Gate；pending `target_id` 必须是实际 `batch_id`，并记录 `displayed_at`。snapshot 与选择转换都必须重读该绝对路径并重算哈希。imagegen 是该回合最后动作。每轮写入新的 `direction_sets[].batch_id`。用户要求融合时，先追加 `derivation_history`：来源必须统一使用 `{batch_id, direction_id}`，允许不同批次的同字母方向，结果必须指向新的 batch/direction，展示融合预览后仍保持 `direction_decision=null`；用户随后明确选择时才写最终 `direction_decision.action=select | merge`，且 merge 必须精确绑定同一条 `derivation_history`。最终 `brand-project` 与 Manifest 必须原样保存这两个字段，Builder 必须将它们与 `master_locked` checkpoint 精确比对，不得把跨批次来源降级成无批次的字母列表。全部否决使用 `reject_all` 并追加 `rejection_history`。所有历史只追加不覆盖，Codex 不替用户自动选定。

## 阶段 4：母版精修与锁定

把选中概念重建为可生产 SVG，不从概念图抠图。检查几何、负空间、16/24 px、字标轮廓/授权、主色/单色、组合和近似风险。

母版 Gate 的真值流程：

1. 暂存待锁定 `symbol.svg`、`wordmark.svg` 和主色，记录各自 SHA-256。
2. 从这些精确 SVG 本地直接渲染 PNG 审批板；禁止用 imagegen 重绘母版预览。
3. 写入审批板与审批报告的绝对路径、SHA-256、母版哈希和 pending Gate。
4. 向用户展示该 PNG；展示后运行 `render_master_approval_board.py --mark-displayed-report ...`，让审批报告记录真实 `displayed_at`，再明确收集图形标、字标和主色锁定。
5. 锁定前重算 SVG、主色和审批板哈希；任一变化都回到 `awaiting_master_lock`。
6. 用 `--previous` 验证转锁；validator 会重新读取 SVG、审批板和审批报告并重算哈希，通过后才进入 `master_locked`。

## 阶段 5：确定性生产

读取 [references/production-asset-standard.md](references/production-asset-standard.md)。配置必须指向锁定 SVG，并显式声明：

- `profile`：版本化 Profile；`standard-v1` 是兼容默认，`compact`、`digital-product`、`extended` 是用户友好别名，分别解析到不可变 `*-v1` 合同并写入 Manifest。
- `brand.language`：已安装的 locale pack；默认 `zh-CN`，支持 `en-US`，不支持的语言显式回退英文。
- `credits.visible`：客户可见的 Shy 署名开关，默认 `false`。
- `production.svg_text_policy=outline-only`：正式母版拒绝活文字，字标必须转轮廓。
- `production.color_authority=masters-authoritative`：SVG 母版是颜色真值，配置/清单不得声明不同主色。

```bash
python3 scripts/build_brand_package.py \
  --config /absolute/path/brand-project.json \
  --master-lock-attestation /absolute/session-evidence/master-lock-attestation.json \
  --output /absolute/path/new-output-directory
```

`master-lock-attestation.json` 是当前任务/会话的显式输入，不是项目锁。它必须包含 session scope、route、brand ID，图形标/字标/审批板/审批报告的路径与 SHA-256、主色、`confirmed_by_user=true`、确认来源和时间，从 `intake` 到 `master_locked` 的完整 `checkpoint_chain`，以及与最终 checkpoint 绑定的 `routing_audit`路径/SHA-256/session nonce。Attestation、checkpoint、审批板、审批报告、概念板和路由 audit 任一证据路径只要位于项目 `.omx/state` 或 `.omx/ultragoal` 就必须失败，不允许用外部 attestation 包装项目级锁。Builder 会重读真实文件、验证每个 snapshot 和相邻 transition、绑定同一 session ID/路线/品牌，并要求审批报告来自 `exact-local-svg-render`。它还会使用当前渲染器重新生成审批板并逐像素对比，交叉校验展示路径、SVG/主色/审批板哈希，并证明 `rendered_at <= displayed_at <= confirmed_at`；缺失、跳步或不一致就失败，绝不自动伪造“已有母版已批准”。Manifest 与构建报告保存去路径化的审批报告、路由 audit 摘要、展示时间、证明链和原始 attestation SHA-256；品牌包内还保存去路径化的 `session-checkpoint-proof`，供验证器重新执行完整 snapshot/transition 结构校验。该证明只能声明 `session-evidence-structurally-validated`，明确不等于密码学用户身份认证。

只探测输出父目录，不提前创建最终输出目录。构建先写入同父目录的唯一临时目录；全部生成成功后原子更名为目标目录。失败时不留下伪完成目录，不覆盖用户文件。Manifest 记录 Profile、locale、解析后交付合同、工具链签名、母版哈希和母版锁定证明。

## 阶段 6：验证与视觉复核

```bash
python3 scripts/verify_brand_package.py \
  --package /absolute/path/brand-package \
  --report /absolute/path/verification-report.json
```

校验入口先把待验目录复制到权限为 `0700`、文件为 `0600` 的私有 no-follow 稳定快照，仅验证快照，复制完成后不再打开调用方可修改的源路径。随后从 Manifest 中的已解析 Profile/合同验证目录、SVG 安全性与母版来源、PNG 尺寸/背景、审批证据、checkpoint proof、PDF 逐页像素与对应图集页、ZIP 成员/顺序/时间戳/CRC/哈希及 Unix 普通文件 `0100644`/DEFLATED/非加密属性，并拒绝任何未登记文件，包括隐藏文件、目录项和软链接。

每个资产必须带版本化 `derivation_recipe`，Manifest 必须保存 `render_contract`。验证器不是只相信清单哈希：它会从包内锁定 SVG 母版、Profile、locale、配色、精确字体哈希和渲染器合同重新生成全部向量版本、PNG、App/托盘/favicon/社交图标、图集和母版审批板，并逐像素比较；同步伪造图集、PDF、审批板、Manifest、报告和 ZIP 仍应失败。

随后把 PDF 逐页渲染为 PNG，检查裁切、重叠、乱码、低对比度、比例漂移和对齐。任一评审维度低于 3 分失败，平均目标不低于 4 分。主观修订最多两轮；仍不通过则回到策略或方向。

## 交付合同

默认 `standard-v1` 包含：策略与方向记录；图形标、字标、横版、竖版 SVG；主彩/黑/白与明暗背景 PNG；App、托盘、favicon、头像与尺寸矩阵；9 张图集；9 页 PDF；Manifest；接入映射；构建/验证报告；范围证据；ZIP。

非 `standard-v1` Profile 不能默认继承 9 张/9 页；以 Manifest 中已解析的不可变 Profile 合同为准。语言、文件名、接入说明和 PDF/图集可见文本必须来自同一版本化 locale contract。

## 失败与降级

- 无 imagegen：交付策略与三个文字/结构方向，不宣称完成概念视觉。
- `local-only`：不调用网页研究或 imagegen，仍可以本地 SVG 完成工作流。
- 无 SVG 渲染器：阻塞母版审批和生产，不用位图冒充母版。
- 无 PDF 依赖/渲染器：保留页面源并阻塞最终打包。
- 无 POSIX no-follow 安全快照：阻塞最终验包；原生 Windows 转 WSL 或其他 POSIX runner，不降级为普通递归复制。
- 无独立复核：标记评审降级，不自称独立审查完成。
- 不支持的 locale：显式回退 `en-US`，不声称原语言本地化完成。
- 中断或压缩上下文：仅从当前会话 checkpoint 恢复，先运行状态 validator，不重新生成或替用户选择。

## 完成报告

```markdown
## 已交付
- 品牌包根目录：
- ZIP：
- PDF：
- Manifest / Profile / locale：
- 验证报告：
- 执行范围报告与证据等级：

## 已锁定的品牌决策
- 图形标：
- 字标：
- 主色：
- 母版审批板：

## 接入边界
- 场景映射：
- 明确未修改的产品文件：

## 风险与后续
- 研究/授权/商标缺口：
- 外部数据分类：
- 可选下游产品接入：
```

只有状态、结构、视觉、ZIP 与范围证据按声明等级全部通过，且没有未解决硬失败时，才能写“完成”。
