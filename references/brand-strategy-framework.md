# 品牌策略框架

## 一页 Brand Brief

用一页完成：

- 品牌名称与标准写法；
- 品类与产品动作；
- 核心受众；
- 用户当前处境；
- 品牌承诺；
- 三到五个人格词与反面；
- 差异化命题；
- 核心隐喻候选；
- 必须保留和必须避免；
- 关键应用场景；
- 决策人与 Gate；
- 非目标与风险。

## 从策略到形状

依次回答：

1. 品牌要让人相信什么？
2. 哪个产品动作最能证明它？
3. 哪种隐喻既表达动作又避开行业陈词滥调？
4. 这个隐喻能否被减少为一个在 16 像素仍可辨的结构？
5. 字标、颜色和版式如何支持同一命题？

不要从“喜欢蓝色/科技感”直接跳到 Logo。视觉风格必须能回溯到品牌承诺和场景。

## 方向差异标准

每个方向先填写受控 `strategic_profiles`，再写自然语言策略。受控字段为：

- `brand_role`：`guide | challenger | operator | platform | protector | creator`；
- `value_emphasis`：`speed | clarity | control | trust | transformation | collaboration`；
- `emotional_tone`：`calm | bold | precise | warm | playful | authoritative`；
- `construction_family`：`monogram | abstract-symbol | pictorial-symbol | wordmark-led | emblem | modular-system | negative-space | geometric-letterform`。

A-B、A-C、B-C 每一对都必须至少有两个受控字段不同。这个结构化判定是主 Gate；下列自然语言差异只作次级一致性证据：

- 核心隐喻；
- 构形方法；
- 品牌人格重心；
- 字标关系；
- 色彩角色；
- 应用世界。

只换颜色、圆角或背景不算新方向。

## A/B/C 差异证据矩阵

每个 `direction_sets[]` 都要记录按 `A-B`、`A-C`、`B-C` 固定顺序的 `differentiation_matrix`。`structured_distinct_dimensions` 必须由同批次 `strategic_profiles` 精确重算，每对至少两项；`distinct_dimensions` 再记录下列自然语言字段的归一化差异：

- `strategy`：竞争与品牌战略路径；
- `proposition`：一句话品牌命题；
- `metaphor`：核心隐喻；
- `construction_methods`：最多两种构形方法。

两类矩阵字段都必须与实际记录精确一致，并附一句 `rationale`。validator 会对自然语言做 Unicode/大小写/标点归一化，但不会把措辞差异当成主要战略证据。同义改写、换词、只改颜色/圆角/背景，若受控轴不足两项不同，仍按 clone 拒绝并返回策略层重做，不进入概念板选择 Gate。

## 语义重叠复审 Gate

受控轴只能阻止“相同轴伪装新方向”，不能单独证明自然语言命题真正不同。因此每个 batch 还必须写 `semantic_review`：

- `reviewer_kind` 只允许 `independent-subagent | human`；
- `artifact_path` 必须是会话证据目录中的绝对路径，不得位于项目 `.omx` 状态；`artifact_sha256` 绑定真实 JSON 文件；
- `review_input_sha256` 绑定同 batch 的 directions、strategic profiles 与差异矩阵，防止审查后改文案或轴；
- `reviewed_at`、`limitations` 必填，且 `batch.created_at <= reviewed_at <= concept-board displayed_at <= decision confirmed_at`；
- `assurance` 固定为 `review-recorded`；
- `identity_assurance` 固定为 `declared-reviewer-not-cryptographically-verified`，不得把会话中的角色声明写成密码学身份证明；
- `pair_checks` 必须按 A-B、A-C、B-C 记录 `overlap`、`verdict`、`rationale`。

三对都只有在 `overlap=low` 且 `verdict=pass` 时才能展示或选择。任意一对为 medium/high、fail、缺失或伪造 pair，validator 都必须拒绝。该复审是可审计且防事后替换的语义判断记录，不是密码学独立性证明；在没有受信 orchestrator 签名/挑战的环境里，同一恶意生产者仍可生成一份自洽伪审查，不能把 validator 的通过写成 reviewer 真实性证明。
