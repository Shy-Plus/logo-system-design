# 品牌访谈框架

## 使用方式

建立覆盖账本，再逐轮补齐真正会改变设计的缺口。每轮只问一个高杠杆问题；不要机械地问完清单。

每个维度状态为：`known`、`inferred`、`unknown`、`not_applicable`。每条记录还必须写 `evidence_source`：用户明确输入只能是 `user-message | structured-input`，模型推断写 `system-inference`。`unknown` 的值、证据、来源和置信度都必须为 `null`；`known | not_applicable` 不能来自模型推断。

## 14 维覆盖账本

1. 商业本质：提供什么价值，为什么现在需要新标识。
2. 受众：谁必须第一眼理解或信任它。
3. 差异化：同类通常长什么样，本品牌拒绝什么惯例。
4. 品牌人格：3–5 个可观察特质及相反面。
5. 核心承诺：用户使用后得到的感受或结果。
6. 命名与语言：中文、英文、缩写、读音、禁用写法。
7. 历史资产：必须保留、可演化、必须淘汰的部分。
8. 应用场景：App、网页、托盘、头像、打印、深浅背景、最小尺寸。
9. 文化边界：地域、宗教、政治、行业合规和符号禁区。
10. 色彩与字体：偏好、禁用、授权和可访问性。
11. 竞品与近似风险：需要避开的名称、符号和品牌。
12. 决策机制：谁选方向、谁锁定母版、允许几轮修改。
13. 交付要求：语言、格式、尺寸、目录和截止时间。
14. 非目标与数据边界：本轮不做的延展和产品接入，以及外部数据分类。

## 问题优先级

按“若答案改变，是否会改变策略、构形、颜色、母版或交付矩阵”排序。优先问决策人、受众、核心承诺、禁区、保留资产和关键使用场景。

## 歧义评分

不接受手填的主观歧义分。当前公式 `coverage-confidence-v1` 从 14 维账本等权、确定性计算：`unknown = 1`，`inferred = 1 - 0.5 × confidence`，`known = 1 - confidence`，`not_applicable = 0`。`ambiguity_score` 是 14 项算术平均，按 `ROUND_HALF_UP` 精确到 6 位小数。标准路线低于 0.20 才能结束访谈；已有母版路线还需明确“不可重新设计”和母版确认人。

把结果写入 checkpoint 的版本化 `intake_readiness` 对象（当前 `schema_version: 2`、`ambiguity_formula: coverage-confidence-v1`），不要只在对话文案中声称“已了解”：

- `ambiguity_score`：必须与上述 14 维公式的 6 位精确结果完全相等；
- `decision_maker_confirmed`：`decision_mechanism` 必须是 `known`，且证据明确来自 `user-message | structured-input`；
- `non_goals_confirmed`：`non_goals` 必须满足同样的用户确认合同；
- `delivery_contract_confirmed`：`delivery_requirements` 必须满足同样的用户确认合同；
- `blocking_unknowns`：必须精确列出覆盖账本中所有 `unknown` 维度；
- `coverage_complete`：仅在 `blocking_unknowns=[]` 时为 `true`；
- `ready`：仅在歧义 `< 0.20`、三个确认项、覆盖完成全部成立时为 `true`。

`intake` 本身可以保存 `ready=false` 的中间状态，但任何离开 `intake` 的转换都必须携带 `ready=true`。不允许用 14 项全部 `unknown` 的账本进入研究、已有母版审计或后续阶段。

## 显式修订终态事实

`known | not_applicable` 是防静默改写的终态，但不是永久不可纠正。用户明确修订时，先在 `coverage_revisions[]` 追加一条记录，保存 `dimension`、完整 `previous`、完整 `replacement`、`reason`、`source` 和 `revised_at`，再替换账本值并重新计算 readiness。修订记录只能追加，来源只能是 `user-message | structured-input`；不得改写旧记录，不得用修订把终态降回 `inferred | unknown`。

任何 checkpoint 文件本身，以及 checkpoint 中任意层级的绝对证据路径，都不得位于项目 `.omx/state` 或 `.omx/ultragoal`。这些目录不属于会话隔离证据面。

## 访谈完成条件

- 路线已选；
- 非目标已写；
- 方向选择与母版锁定责任人已知；
- 使用场景和硬禁区已知；
- 交付合同可测试；
- `public | sanitized | local-only` 外部数据分类已明确，并记录授权来源；
- 14 维覆盖账本已全部结算为 `known | inferred | not_applicable`，没有被文案掩盖的 `unknown`；
- `intake_readiness.ready=true`，且 validator 通过。
