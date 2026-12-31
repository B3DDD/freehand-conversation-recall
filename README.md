# Freehand conversation-recall —— 界面功能补丁（上游 main，0.2.2+）

> Upstream feature request: [microsoft/FreeHand#1393](https://github.com/microsoft/FreeHand/issues/1393)（已提交，label: enhancement）

把 DSH 里的「全对话历史模糊搜索」做成 Freehand **内置界面功能**：侧栏「Recall」按钮 + `Ctrl/⌘+Shift+K`
浮窗，跨项目搜索**整个会话历史**，结果带高亮片段，点击即打开会话并定位、高亮命中的那段文字。

纯本地：只读会话数据、不联网、不调用模型；检索引擎为纯标准库 Python 3.9+。

**分支说明**：本仓库 `main` 已 rebase 到上游 `main`（commit `c40513b`，2026-12-31，0.2.2 之后）。
如果你装的是 **0.2.2 正式版**，请用 tag [`v0.2.2`](https://github.com/B3DDD/freehand-conversation-recall/tree/v0.2.2)（针对 0.2.2 发行版打的补丁，不含 main 上的新提交）。
上游 PR 用的特性分支也在本地上游克隆的 `feature/conversation-recall` 分支（基于 `c40513b`）。

## 功能

- **搜索范围 = 完整会话历史**（`log/journal.jsonl`，rewind 生效）：
  - `You` 使用者的输入（剥离首条 `<context>…</context>` 注入）
  - `Model` 模型的回答
  - `Reasoning` 模型的思考（reasoning）
  - `Tools` 工具调用（工具名 + 命令/参数）
  - `Output` 工具输出（命令输出文件，单条最多 24 KB）
  - 没有 journal 时回退从 `transcript.json` 提取同类内容
- **模糊匹配**：NFKC/小写/去零宽；中文二元组、英文词 + 字符三元组，文档频率平滑加权，叠加字符覆盖、
  顺序、标题、精确短语；阈值过滤。中英文都能召回，不依赖分词器。
- **界面**（沿用 Freehand 原生视觉变量，深浅色自适应，16 种语言走上游 i18n 词表）：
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
| `freehand/web/app.js` | `conversationRecall()` 浮窗、`openRecallItem()`、`revealRecallText()`、按钮/快捷键接线（文案走 `freehandI18n.tr`） |
| `freehand/web/app.css` | `.recall-*` 设计样式（标题区、搜索框、结果卡、角色、空态、底部提示） |
| `freehand/web/i18n.js` | 把 `.recall` 加入自动翻译排除表；新增 11 个中文词条 |
| `freehand/web/locale-*.js` | 14 个语言包补齐新增词条（非中文先用英文原文作回退） |
| `tests/test_recall.py` | 上游 pytest 风格：7 个引擎用例 + 1 个 `/api/recall` 鉴权/端到端用例 |

## 应用

### 上游 main 检出（PR / 开发）

```powershell
git clone https://github.com/microsoft/FreeHand.git
# 或者直接获取本仓库的补丁文件：
.\apply.ps1 -Target "C:\path\to\FreeHand\src\freehand"
cd C:\path\to\FreeHand
uv sync --extra dev
uv run freehand web
```

`apply.ps1` 把补丁文件覆盖进目标 `src/freehand`（recall.py、server.py、web 的 app.js/app.css/index.html/i18n.js/locale-*.js）。

### 0.2.2 正式版安装

```powershell
git checkout v0.2.2      # 取 0.2.2 发行版对应的旧补丁
.\apply.ps1 -Target "$env:APPDATA\uv\tools\freehand-ai\Lib\site-packages\freehand"
```

注意：桌面版自带的 `resources\freehand\freehand.exe` 是 PyInstaller 冻结程序，改 `_internal\*.py` 不会生效（只有 `web/` 静态文件生效）。本机做法是让桌面版改用 uv 安装的 CLI 启动器（`resources\freehand\freehand.exe` 替换为 `~\.local\bin\freehand.exe`，原文件备份为 `freehand.orig.exe`），或从源码重新构建桌面运行时。

## 验收

- 上游克隆内运行（`freehand-upstream`，分支 `feature/conversation-recall`，基于 `c40513b`）：
  - `uv run --no-sync pytest -q --suite=core tests/test_recall.py` → **8 passed**
  - `uv run --no-sync pyflakes src tests .github/scripts` → 无输出
  - `python scripts/web_locales.py check` → 通过
  - 相关定向用例（`test_session_search.py` / `test_web_locales.py` / `test_web_ui.py` / `test_web_languages.py` / `test_web_server_extras.py` / `test_no_project.py` 等）共 152 passed；仅剩 3 个与本补丁无关的**既有 Windows 环境失败**（干净上游同样失败：`test_web_ui.py::test_preview_is_readonly…`、`test_server.py::test_a_session_is_created…`、`test_server.py::test_the_overview_asks_git_once…`）。
- 本机 0.2.2 桌面版实测（7 个真实会话）：索引含 7 user / 31 assistant / 46 thinking / 52 tool / 49 output；搜「索引」→ 2 个会话（其中一条仅命中 `output`）；点击命中打开会话、高亮 23 处、展开 2 个折叠块。
- 截图：`docs/recall-modal.png`。

## 已知边界

- 词法搜索，不是语义搜索。
- 定位取片段中第一段高亮词在会话中的首次出现；同一词多次出现时定位到第一处，定位失败不阻断打开会话。
- 工具输出单条索引上限 24 KB（避免超长输出撑爆缓存）。
- 上游 PR 需按 CONTRIBUTING 先等 issue 回复、rebase 到最新 `main`、拆小 PR；本仓库保留单提交的完整补丁便于参考。
