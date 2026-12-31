# Freehand conversation-recall —— 界面功能补丁（基于 Freehand 0.2.2）

> Upstream feature request: [microsoft/FreeHand#1393](https://github.com/microsoft/FreeHand/issues/1393)（已提交，label: enhancement）

把 DSH 里的「全对话历史模糊搜索」做成 Freehand **内置界面功能**：侧栏「Recall」按钮 + `Ctrl/⌘+Shift+K`
浮窗，跨项目搜索**整个会话历史**，结果带高亮片段，点击即打开会话并定位、高亮命中的那段文字。

纯本地：只读会话数据、不联网、不调用模型；检索引擎为纯标准库 Python 3.9+。

## 功能

- **搜索范围 = 完整会话历史**（`log/journal.jsonl`，rewind 生效）：
  - `You` 使用者的输入（剥离首条 `<context>…</context>` 注入）
  - `Model` 模型的回答
  - `Thinking` 模型的思考（reasoning）
  - `Tool` 工具调用（工具名 + 命令/参数）
  - `Output` 工具输出（命令输出文件，单条最多 24 KB）
  - 没有 journal 时回退从 `transcript.json` 提取同类内容
- **模糊匹配**：NFKC/小写/去零宽；中文二元组、英文词 + 字符三元组，文档频率平滑加权，叠加字符覆盖、
  顺序、标题、精确短语；阈值过滤。中英文都能召回，不依赖分词器。
- **界面**（沿用 Freehand 原生视觉变量，深浅色自适应，中英双语）：
  - 侧栏 `Recall` 入口；`Ctrl/⌘+Shift+K`（原有 `Ctrl/⌘+K` 不受影响）
  - 头部标题 + 一句说明；大搜索框（带图标、Esc 提示）；结果统计（会话数 · 耗时）
  - 空状态引导；**最近搜索**（localStorage，可点回填）
  - 结果卡：标题 + 命中数徽章 + 项目/时间；最多 3 条片段，按角色着色（你/模型/思考/工具/输出）+ 命中词高亮
  - 键盘：`↑↓` 选择，`Enter` 打开并定位，`Esc` 关闭；底部有快捷键提示
- **打开并定位**：点击结果 → `openSession` 打开该会话 → 取片段里第一段高亮词，用 Freehand 自带的
  `findTextRanges(term, "all")` + `showMatch()` 定位：自动展开折叠的过程块、滚动到命中并高亮（CSS Highlights）。
- **后端接口**：`GET /api/recall?q=…&limit=40` →
  `{query, normalizedQuery, truncated, limit, totalMatches, tookMs, results:[{id,title,project,cwd,created,updated,trash,score,matchCount,kinds,snippets:[{role,seq,time,text,highlights}]}]}`
- **缓存**：`$FREEHAND_HOME/storages/conversation-recall/index.v1.json`，按文件 size+mtime 增量刷新；
  损坏/不可写自动回退实时构建。schema/提取版本升级时自动失效重建。

## 改动文件

| 文件 | 说明 |
|---|---|
| `freehand/recall.py` | 新增：检索引擎（全历史提取、rewind、transcript 回退、模糊打分、片段、增量缓存） |
| `freehand/server.py` | 新增 `recall` 导入、`Hub.recall_lock`、`Hub.recall()`、`GET /api/recall` 路由 |
| `freehand/web/index.html` | 侧栏新增 `#recall` 按钮 |
| `freehand/web/app.js` | `conversationRecall()` 浮窗、`openRecallItem()`、`revealRecallText()`、按钮/快捷键接线、中英本地化 |
| `freehand/web/app.css` | `.recall-*` 设计样式（标题区、搜索框、结果卡、角色、空态、底部提示） |
| `freehand/web/i18n.js` | 把 `.recall` 加入自动翻译排除表，避免角色标签被误翻 |

## 应用

### CLI（uv 安装）

```powershell
.\apply.ps1 -Target "$env:APPDATA\uv\tools\freehand-ai\Lib\site-packages\freehand"
```

然后重启 `freehand web`。

### 桌面版（重要）

桌面版自带的 `resources\freehand\freehand.exe` 是 **PyInstaller 打包的冻结程序**，Python 代码（`server.py`、
`recall.py`）在 `_internal\*.py` 里改了**不会生效**（只有 `web/` 静态文件会生效）。因此有两种方式：

1. **（本机已采用）替换桌面版的 CLI 为 uv 安装的启动器**：
   - 先按上面给 uv 安装打补丁（CLI 与桌面同为 0.2.2）；
   - 备份并替换 `%LOCALAPPDATA%\Programs\freehand-desktop\resources\freehand\freehand.exe`
     （备份为 `freehand.orig.exe`），用 `~\.local\bin\freehand.exe`（uv 的 console launcher）覆盖；
   - 重启桌面版：它调用 `freehand.exe web --daemon`，实际运行的是 uv 里边打补丁的 Freehand，`/api/recall` 生效。
2. **从源码重新构建桌面版**（`uv sync` + `desktop/` 的 `npm ci && npm run dist`），适合正式分发/提 PR。

## 验收（本机 2026-12-31，Freehand 0.2.2，zh-CN）

- `python -m unittest discover -s tests` → **7 项全过**（全历史提取与 rewind、思考/工具/输出命中、
  中文模糊与弱匹配拒绝、英文、无结果、缓存增量与损坏回退、标题兜底、回收站）。
- 真实语料：7 个会话，索引角色计数 `user 7 / assistant 31 / thinking 46 / tool 52 / output 49`。
- `GET /api/recall?q=索引` → 200，2 条命中（其中一条仅命中 `output`，即过程历史）。
- 浏览器（桌面服务）验收：`conversation-recall` → 5 个会话 · 约 100 ms；角色标签 `你/模型/思考/工具/输出` 正确；
  片段高亮 54 处；点击结果后打开会话、`CSS.highlights` 命中 23 处、自动展开 2 个折叠过程块。
- 截图：`docs/recall-modal.png`（搜索「索引」的结果浮窗，中文界面）。

## 已知边界

- 词法搜索，不是语义搜索。
- 定位取片段中第一段高亮词在会话中的首次出现；同一词多次出现时定位到第一处，定位失败不阻断打开会话。
- 工具输出单条索引上限 24 KB（避免超长输出撑爆缓存）。
- 基于 0.2.2 修改；若要提 PR，按 CONTRIBUTING 先开 issue、rebase 到 `main` 再拆小 PR。
