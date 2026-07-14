# 生产资产标准

## 输入

- 已锁定 `symbol.svg`；
- 已锁定 `wordmark.svg`；
- 品牌名、标准颜色、策略摘要；
- 字体授权说明；
- 输出语言与文件命名；
- 会话内显式配置；生产器只读取 attestation 显式列出的 checkpoint 证据链，不扫描项目或全局状态。
- 当前任务/会话生成的显式 `master-lock-attestation.json`；它不是项目锁，且它引用的 checkpoint、概念板、审批板/报告和 routing audit 也都不得放入 `.omx/state` 或 `.omx/ultragoal`。
- `profile`、`brand.language`、`production.svg_text_policy`、`production.color_authority` 与 `credits.visible`。

配置通过 `assets/brand-project-schema.json`。`production.svg_text_policy` 默认 `outline-only`；`production.color_authority` 默认 `masters-authoritative`，SVG 母版颜色与项目声明不一致时阻塞构建。

运行环境必须对照 `assets/compatibility-matrix.json`。探测报告记录实际 Python、Pillow、ReportLab、pypdf、jsonschema、字体、SVG/PDF 工具版本，以及最终验包所需的 POSIX `dir_fd`、`O_DIRECTORY`、`O_NOFOLLOW` 能力；不满足最低版本或安全快照前提时阻塞，而不是静默降级成未经声明的工具链。原生 Windows 当前只支持草稿生产路径，最终 `standard-v1` 验包必须转入 WSL 或其他 POSIX runner。

## Profile 和 locale

- `standard-v1`：兼容完整品牌包，保留下述 9 张图集/9 页 PDF 和完整尺寸矩阵。
- `compact`：用户友好别名，解析为不可变合同 `compact-v1`。
- `digital-product`：用户友好别名，解析为不可变合同 `digital-product-v1`。
- `extended`：用户友好别名，解析为不可变合同 `extended-v1`。

`zh-CN` 和 `en-US` 使用各自 `*-v1` locale contract，覆盖文件名、图集、PDF 和接入说明。不支持的语言显式回退 `en-US`，不伪称原语言本地化。Manifest 内嵌已解析合同及其哈希，因此旧包不依赖未来安装版本的可变 locale 文件才能复验。

## `standard-v1` 默认矩阵

- SVG：symbol、wordmark、horizontal、vertical × color/black/white。
- Symbol PNG：16/20/24/32/48/64/96/128/256/512/1024。
- App icon PNG：rounded/square/circle × 16/24/32/48/64/128/256/512/1024。
- Horizontal PNG：512/1024/2048 × transparent-dark/transparent-light/dark-bg/light-bg/black/white。
- Vertical PNG：512/1024/2048 × 同上。
- System：22px tray、16/32/48/64 favicon、1024 social avatar。
- 规范图集：9 张 1920×1200。
- PDF：9 页。

## 确定性

- 所有正式资产记录来源母版 SHA-256。
- 字节级可重现性仅对“锁定母版 + 配置 + 不可变 Profile/locale contract + 平台/架构 + 渲染器及底层 Cairo + 字体文件哈希 + Python/Pillow/ReportLab/pypdf/jsonschema/zlib 版本”完全一致的工具链成立。
- 构建报告必须记录工具链签名；跨渲染器、字体或依赖版本只能声称语义/视觉等价，需重新建立字节哈希基线。
- PDF 使用固定标题、作者、主题、日期和页序。
- ZIP 按 POSIX 路径排序，时间戳固定为 1980-01-01 00:00:00。
- Manifest 不哈希自身或 ZIP。
- ZIP 成员集合为：manifest + 所有 `include_in_zip=true` 的清单项。
- 环境探测只检查最终输出的最近已存在父目录，不创建最终路径。
- 输出目录必须不存在；先在同父目录唯一 staging 目录完整构建，成功后原子更名。失败时不留下伪完成目标。
- Manifest 记录 Profile ID/版本、locale/回退、已解析合同、SVG 文字/颜色政策与 `credits.visible`。
- 校验器从 Manifest 的已解析合同验证，不使用与构建器重复的硬编码数量。

## Manifest 字段

- `path`、`role`、`format`；
- `width`、`height`、`mode`、`transparent`（图像）；
- `variant`、`background`、`layout`、`size`；
- `sha256`、`source_master_sha256`；
- `include_in_zip`。

## 接入映射

说明托盘、favicon、App 图标、设置页、登录页、网页 header、社交头像和打印场景应使用哪个文件。只给路径与注意事项，不写产品代码。

## 母版审批链

生产配置的 `design_record.approval` 必须指向从待锁定 SVG 直接渲染的审批板，并记录用户确认来源和时间。`new-brand` / `rebrand` 还要记录完整 A/B/C、`selected_direction_id`、最终 `direction_decision` 和只追加的 `derivation_history`；所有融合来源统一为 `source_directions:[{batch_id,direction_id}]`，不得降级为无批次的字母数组。`existing-approved-master` 可跳过方向，但不能跳过母版审计、审批板与用户确认。

Builder 必须强制接收 `--master-lock-attestation`，重读其中的 symbol、wordmark、approval-board、approval-report、routing-audit 与从 `intake` 到 `master_locked` 的全部 checkpoint 文件。每个 checkpoint 都必须按声明 SHA-256 重算，通过 snapshot 校验和相邻 transition 校验，并与同一 session ID、路线、品牌 ID、当前母版和方向决策绑定。Routing audit 必须与最终 checkpoint 哈希、session ID/nonce 和数据分类绑定；所有分类都要求 `project_state_used=false`，`public` / `sanitized` 只允许受控外发类别且 sanitized 品牌数据必须绑定去敏证明，`local-only` 还必须是 deny-by-default 和零外部调度。Builder 还要核对主色、展示时间、确认来源和时间，要求报告来源为 `exact-local-svg-render` 且 `rendered_at <= displayed_at <= confirmed_at`，并用当前渲染器重渲染审批板做逐像素对比。不得在 `design_record` 缺失、证据链跳步、routing audit 未绑定或审批板只有自报哈希时生成默认“已批准母版”。Manifest 与构建报告保存去路径化的审批报告摘要、routing audit 摘要与局限、checkpoint 历史哈希、attestation 证明链及原始文件哈希。包内另存去路径化 `session-checkpoint-proof`；验证器必须重验全部 snapshot 和相邻 transition，并确认最终母版、方向决策、融合历史、用户确认和外部数据合同与 Manifest 一致。该证明只提供结构验证，不得声称密码学用户身份认证。

包内的审批板和去路径化审批报告是正式清单资产，验证器必须将其与 attestation 语义、哈希、尺寸和时间链绑定。每个 Manifest 资产都必须声明版本化 `derivation_recipe`，并由 `render_contract` 锁定 Profile、locale、配色、精确字体哈希和渲染器。验证器必须从包内 SVG 母版独立重放全部向量、PNG、图标、图集和审批板并逐像素比较；PDF 每页还必须渲染后与对应图集 PNG 做像素差异校验，不只检查页数。ZIP 中每个条目必须是 Unix 普通文件 `0100644`、DEFLATED、非加密、非目录且非软链接。

验证器读取不受信目录时先使用 `openat`/`dir_fd`、`O_NOFOLLOW` 和稳定身份检查复制到私有 `0700` 快照，快照文件固定为 `0600`；之后只验证该快照且不重开源路径。符号链接、FIFO、socket、device、复制中变更、路径替换和资源超限都必须安全失败。
