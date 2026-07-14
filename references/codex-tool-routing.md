# Codex 工具路由

## 两层能力报告

### 本地脚本层

`inspect_brand_environment.py` 只在 Master/Production 阶段按需探测：

- Python 与包版本；
- SVG 渲染器（CairoSVG、rsvg-convert、ImageMagick、sips）；
- Pillow、ReportLab、pypdf；
- `pdfinfo`、`pdftoppm`；
- POSIX `dir_fd`、`O_DIRECTORY`、`O_NOFOLLOW` 安全快照原语；
- 字体候选；
- 最终输出目录的最近已存在父目录写入能力。探测不得创建最终输出目录。

### Codex 编排层

主代理从当前工具表判断：

- `image_generation`；
- `web_research`；
- `structured_input`；
- `independent_review`。

每项使用：

```json
{
  "status": "available",
  "implementation": "image_gen",
  "version": "runtime",
  "reason": "",
  "source": "codex-orchestrator"
}
```

## 惰性路由

- Intake 只检测结构化提问；不可用时每轮一个简短问题。
- Research 才检测网络；先写 checkpoint 的 `external_data`。`public` / `sanitized` 必须有来源、时间、范围明确的授权并追加到 `authorization_history`；外发事件只能声明受控的 `public-*` / `sanitized-*` 类别，后者必须带去敏证明 SHA-256，任何 raw/internal/checkpoint/attestation/审批/凭据/个人数据都不得外发。无授权只允许 `local-only`。所有路线在生产前都用 `verify_routing_audit.py` 把路由记录绑定到最终 checkpoint/session nonce/数据分类，且所有分类都要求 `project_state_used=false`；`local-only` 额外要求 deny-by-default 和零外部调度。报告必须保留“无法独立观察生产者遗漏事件”的限制。
- Directions 才检测 imagegen；它只生成 A/B/C 概念板，生成前验证外部数据 Gate 并写 checkpoint，调用是本回合最后动作。
- 母版：结构化 SVG/几何代码；概念图不是真值。
- 母版审批：从待锁定 SVG 本地直接渲染 PNG；绝不使用 imagegen 重绘。展示后把真实 `displayed_at` 写回审批报告，转锁时重读 SVG、审批板和审批报告。
- 生产：本 Skill 的无状态脚本，到该阶段才运行完整环境探测；最终验包只能在安全快照能力可用时进行，原生 Windows 需切到 WSL/POSIX runner。
- PDF：生成后使用 Poppler 逐页渲染并视觉检查。
- 复核：独立子代理可用时做第二视角；不可用时标记 degraded。

## 状态位置

Checkpoint 只放当前 Codex 任务/会话 Goal 或会话原生状态。不得写项目锁、共享 `.omx/state`、`.omx/ultragoal` 或固定全局运行时文件。

每次状态转换使用 `verify_session_checkpoint.py --previous ... --checkpoint ...`。中断恢复可用 `--snapshot-only`，但仍必须通过快照内部约束。
