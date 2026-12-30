# Freehand conversation-recall —— 界面功能补丁（基于 0.2.1）

把 DSH 里的「全对话历史模糊搜索」做成 Freehand **内置界面功能**：侧栏「Recall」按钮 + `Ctrl/⌘+Shift+K`
浮窗，跨项目按正文模糊搜索历史会话，结果带高亮片段，点击即打开会话并定位、高亮命中的那条消息。

纯本地：搜索只读会话数据、不联网、不调用模型；检索引擎为纯标准库 Python 3.9+。

## 效果

- 侧栏「Recall」入口，或 `Ctrl/⌘+Shift+K`（独立的 `Ctrl/⌘+K` 仍是原来的 Quick switcher）。
- 输入一个词或一句话，跨 `$FREEHAND_HOME/sessions`（含 No project、含归档）模糊检索，中文按二元组、英文按词+三元组，
  DF 平滑加权 + 覆盖/顺序/标题/短语加分，阈值过滤。
- 每条结果：标题、项目、更新时间、最多 3 条命中片段（标注 you / model，命中词高亮）。
- 回车或点击 → `openSession` 打开该会话，按消息序号滚动到命中的那条并短暂描边高亮；消息未加载时先 `loadThrough` 全量，
  再回退到会话内 Find 按查询词定位。
- 后端接口：`GET /api/recall?q=…&limit=40`，返回 `{query, totalMatches, results:[{id,title,project,cwd,updated,score,snippets:[{role,seq,text,highlights}]}]}`。
- 派生缓存：`$FREEHAND_HOME/storages/conversation-recall/index.v1.json`，按文件 size+mtime 增量刷新，可随时删除。

## 改动文件

| 文件 | 说明 |
|---|---|
| `freehand/recall.py` | 新增：检索引擎（journal 提取含 rewind、transcript 回退、模糊打分、片段、增量缓存） |
| `freehand/server.py` | 新增 `from freehand import … recall`、`Hub.recall_lock`、`Hub.recall()`，以及 `GET /api/recall` 路由 |
| `freehand/web/index.html` | 主侧栏新增 `#recall` 按钮 |
| `freehand/web/app.js` | `conversationRecall()` 浮窗、`openRecallItem()`、`revealRecallMessage()`，按钮/快捷键接线 |
| `freehand/web/app.css` | `.recall-*` 与 `.recall-flash` 样式 |

## 应用

```powershell
# CLI（uv 安装）：
.\apply.ps1 -Target "$env:APPDATA\uv\tools\freehand-ai\Lib\site-packages\freehand"

# 桌面版（手动解包安装）：
.\apply.ps1 -Target "$env:LOCALAPPDATA\Programs\freehand-desktop\resources\freehand\_internal\freehand"
```

然后重启 `freehand web`（或退出并重开桌面应用）。

## 验证

```bash
python -m py_compile freehand/recall.py freehand/server.py   # Python 语法
node --check freehand/web/app.js                              # JS 语法
freehand web --no-open --port 8313                            # 起服务
# 用打印的 token 访问：GET /api/recall?q=hello ，浏览器打开页面后 Ctrl/⌘+Shift+K 搜索、点击定位
```

浏览器验收记录见 `docs/recall-modal.png`（浮窗截图）。

## 已知边界

- 定位按「你看到的 user/assistant 消息序号」映射到 `.you,.say` 节点；无界面的 headless 会话没有 `.you` 气泡，
  会退回到会话内 Find。滚动定位尽力而为，不保证每种历史形态都能精确到行。
- 词法搜索，不是语义搜索：完全不共享字词的近义说法不会命中。
- 基于 0.2.1 修改；若要提 PR，需 rebase 到 `main`（当前 0.2.2+）再按 CONTRIBUTING 提交。
