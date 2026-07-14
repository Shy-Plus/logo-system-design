# 安装 logo-system-design

这个压缩包是精简的 Codex Skill 运行包，包含工作流、Agent 元数据、Schema、设计方法以及生产和验证脚本。完整 Forge Glyph 示例品牌包会作为另一个 GitHub Release 附件单独提供。

## 安装

把压缩包中的 `logo-system-design` 目录解压到 `~/.codex/skills/`，然后建立本地 Python 环境：

```bash
python3 -m venv ~/.codex/skills/logo-system-design/.venv
~/.codex/skills/logo-system-design/.venv/bin/pip install \
  -r ~/.codex/skills/logo-system-design/requirements.txt
```

在 Codex 中显式调用：

```text
$logo-system-design 为我的开发者工具创建一整套品牌标识设计系统。
$logo-system-design 把这份已经获批的 SVG 母版扩展成完整系统，不要重新设计。
```

当战略或审批仍然模糊时，Skill 会先访谈。它只交付品牌系统与接入说明，不会静默修改产品代码或替换现有图标。

## 校验下载文件

使用同一个 Release 页面里的 `SHA256SUMS.txt`，在解压前校验安装包。

## 完整文档与案例

- 项目首页：https://github.com/Shy-Plus/logo-system-design
- 中文说明：https://github.com/Shy-Plus/logo-system-design/blob/main/README.zh-CN.md
- 自我品牌案例：https://github.com/Shy-Plus/logo-system-design/blob/main/docs/self-brand-case-study.md
- 最新版本：https://github.com/Shy-Plus/logo-system-design/releases/latest
- 支持说明：https://github.com/Shy-Plus/logo-system-design/blob/main/SUPPORT.md
