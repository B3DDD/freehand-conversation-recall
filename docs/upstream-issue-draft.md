# Issue 草稿（中英对照）— 提交给 microsoft/FreeHand

> 复制下面「English」段到新 issue 的标题/正文；「中文」段用于你核对与维护者用中文沟通时参考。
> 依据 CONTRIBUTING：先开 issue、不直接提 PR；强调这是 **human-facing（服务人）** 的功能，不改模型可见内容。

---

## English（英文正文）

**Title:** [Feature request] Conversation recall — cross-project full-text search for long-time Freehand users

**Summary**

Freehand gets more valuable the longer you use it, but the longer you use it, the harder it is to remember which project or past conversation held a specific idea. I'd like to propose a human-facing "Recall" feature: fuzzy full-text search across every session's messages, with a sidebar entry and a `Ctrl/⌘+Shift+K` floating window, and clicking a hit opens the session and locates the matched message.

**Why this matters (the origin)**

This is not a generic "search" ask. Freehand is a long-horizon tool: after weeks of daily use, a person routinely remembers a *phrase* ("那个做高质量视频的工作流") but not the title, project, or date of the conversation it came from. The current ⌘K switcher finds sessions by **title**, not by what was *said inside* them — so those memories are effectively lost. For anyone who uses Freehand for real, long-lived work, recall-by-content is the difference between "I can trust Freehand to be my memory" and "I have to keep my own notes".

**Prior art & traction**

I already built this exact capability for DeepSeek Harness as `dsh-conversation-recall`. It reached **~5,000 downloads within a few days of being listed on the DSH plugin market**, which tells me the need is real and shared — long-time users hit the same wall everywhere, not just on one harness.

**What I'm proposing**

A minimal, human-facing feature with no change to what the model sees:

1. A **backend endpoint** (`GET /api/recall?q=…`) that ranks sessions by full-text relevance over their visible user/assistant messages (journal-first, rewind-aware, transcript fallback).
2. A **sidebar "Recall" button** plus `Ctrl/⌘+Shift+K` (kept separate from the existing `⌘K` switcher).
3. A **floating results window** showing title, project, date, and highlighted snippets; **clicking a hit opens the session and scrolls/flashes the matching message**.

It is entirely local and offline, and it indexes only human-visible text (no reasoning, tool calls, or outputs). It deliberately does **not** touch the system prompt, the bash tool, or anything the model reads — so it sits squarely under the "complete for the human, minimal for the model" principle.

**Working prototype**

I have a working patch against Freehand 0.2.1 (backend endpoint + UI), with screenshots and a browser-verified flow (search → click → open & locate). Files: `freehand/recall.py` (stdlib-only engine), a small `server.py` addition for `/api/recall`, and `web/{index.html,app.js,app.css}` UI additions.

- Screenshot: `docs/recall-modal.png`
- Patch/readme: <link to your repo>

**Questions for maintainers**

1. Would this fit Freehand's direction as a core human-facing feature? If so, where should the search engine live (a new `src/freehand/recall.py`, or extend the existing `session_search.py`)?
2. Should the UI entry be a sidebar button + shortcut, or would you prefer it merged into the existing ⌘K switcher ("Go anywhere" already lists sessions)?
3. If you'd rather not take it into core now, is there a place you'd welcome a reference/community feature (docs example, or an `experimental` flag)?

I'm happy to rebase onto `main`, add tests, and split this into small PRs per CONTRIBUTING. Thanks for considering!

---

## 中文（对照译文）

**标题：** [功能建议] 会话回忆（conversation-recall）——为长期使用 Freehand 的用户提供跨项目全文搜索

**摘要**

Freehand 用得越久越有价值，但用得越久，也越难记起某个想法到底在哪个项目、哪次对话里。我想建议加一个面向「人」的 Recall 功能：跨全部会话消息做模糊全文搜索，侧栏入口 + `Ctrl/⌘+Shift+K` 浮窗，点击命中即可打开该会话并定位到命中的那条消息。

**为什么重要（初心）**

这不是一个泛泛的「搜索」需求。Freehand 是长程工具：每天用上几周之后，人往往只记得一句**话**（比如「那个做高质量视频的工作流」），却忘了它出自哪次对话、哪个项目、哪天。现有的 ⌘K 切换器按**标题**找会话，而不是按会话**里面说过的话**找——于是这些记忆等于丢了。对真正用 Freehand 做长期工作的人来说，「按内容回忆」是「我能把 Freehand 当记忆」和「我还得自己另外记笔记」之间的分水岭。

**先例与反响**

我此前已经给 DeepSeek Harness 做过同样的能力（`dsh-conversation-recall`），**上架 DSH 插件市场后几天就达到约 5000 次下载**。这让我确信需求是真实且普遍的：长期用户在不同工具上都会撞到同一堵墙，而不是只在某个 harness 上。

**我建议的方案**

一个极简的、只面向人的功能，不改模型看到的内容：

1. 后端接口 `GET /api/recall?q=…`：按全文相关度给会话排序，只索引可见的 user/assistant 消息（journal 优先、rewind 生效、transcript 兜底）。
2. 侧栏「Recall」按钮 + `Ctrl/⌘+Shift+K`（与现有 ⌘K 切换器分开）。
3. 浮窗展示标题、项目、日期、高亮片段；**点击命中即打开会话并滚动/描边定位到命中的消息**。

全程本地、离线，只索引「人真正看到」的正文（不含 reasoning、工具调用、工具输出）。它刻意**不碰**系统提示词、bash 工具或任何模型可见内容，正落在「complete for the human, minimal for the model」原则之下。

**可运行原型**

我已有针对 Freehand 0.2.1 的可运行补丁（后端接口 + UI），含截图，并已在浏览器里验证完整链路（搜索 → 点击 → 打开并定位）。文件：`freehand/recall.py`（纯标准库引擎）、`server.py` 里新增 `/api/recall` 的一小段，以及 `web/{index.html,app.js,app.css}` 的 UI 增量。

- 截图：`docs/recall-modal.png`
- 补丁/说明：<你的仓库链接>

**想请教维护者的问题**

1. 这个面向人的功能是否符合 Freehand 的方向？如果合适，检索引擎应该放在哪（新增 `src/freehand/recall.py`，还是扩展现有 `session_search.py`）？
2. 入口做成「侧栏按钮 + 快捷键」，还是更希望并入现有 ⌘K 切换器（Go anywhere 已经列出会话）？
3. 如果暂时不想进核心，是否愿意在 docs 示例或 experimental 开关里接纳这样一个参考/社区功能？

我很乐意 rebase 到 `main`、补上测试，并按 CONTRIBUTING 拆成几个小 PR。谢谢考虑！
