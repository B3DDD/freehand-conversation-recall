# Issue 草稿（中英对照）— 提交给 microsoft/FreeHand

> 用法：复制下面「English」段到新 issue 的标题/正文；「中文」段用于你核对。
> 提交前把两处 `https://github.com/B3DDD/freehand-conversation-recall` 换成真实地址；**截图建议直接拖进 GitHub issue 文本框上传**（草稿里的相对路径在 issue 里不会渲染）。
> 依据 CONTRIBUTING：先开 issue、不直接提 PR；强调这是 **human-facing（服务人）** 的功能，不改模型可见内容。
> 截图：`docs/recall-modal.png`（0.2.2 中文界面，搜索「索引」的结果浮窗）。

---

## English

**Title:** [Feature request] Conversation recall — full-history fuzzy search for long-time Freehand users

**Summary**

Freehand gets more valuable the longer you use it, but the longer you use it, the harder it is to remember which project or past conversation held a specific idea. I'd like to propose a human-facing **Recall** feature: fuzzy full-text search across the **entire history** of every session — the person's messages, the model's replies, its thinking, the commands it ran and their output — with a sidebar entry and a `Ctrl/⌘+Shift+K` floating window. Clicking a hit opens the session and locates the matched text, expanding folded work when needed.

**Why this matters (the origin)**

This is not a generic "search" ask. Freehand is a long-horizon tool: after weeks of daily use, a person routinely remembers a *phrase* ("那个做高质量视频的工作流") but not the title, project, or date of the conversation it came from. The current ⌘K switcher finds sessions by **title**, not by what was *said or done inside* them — so those memories are effectively lost. For anyone who uses Freehand for real, long-lived work, recall-by-content is the difference between "I can trust Freehand to be my memory" and "I have to keep my own notes".

And the thing you remember is often not in the final answer: it was a command you ran, an error you hit, or a line of reasoning. That is why **recall has to cover the whole history**, not just chat bubbles.

**Prior art & traction**

I already built this exact capability for DeepSeek Harness as `dsh-conversation-recall` (also covering user input, replies, and the process history in between). It reached **~5,000 downloads within a few days of being listed on the DSH plugin market**, which tells me the need is real and shared — long-time users hit the same wall everywhere, not just on one harness.

**What I'm proposing**

A human-facing feature with no change to what the model sees:

1. A **backend endpoint** (`GET /api/recall?q=…`) that ranks sessions by full-text relevance over the **complete session history** read from `log/journal.jsonl`:
   - **You** — user messages (the first message's `<context>…</context>` injection stripped),
   - **Model** — assistant replies,
   - **Thinking** — reasoning,
   - **Tool** — tool calls (name + command/arguments),
   - **Output** — tool output (from the command output files; capped per item).
   Rewinds are honored (retracted turns are not indexed), and `transcript.json` is a fallback when no journal exists.
2. A **sidebar "Recall" button** plus `Ctrl/⌘+Shift+K` (kept separate from the existing `⌘K` switcher).
3. A **floating results window** showing title, project, date, and up to 3 highlighted snippets **labeled by role** (You / Model / Thinking / Tool / Output); recent searches, an empty state and keyboard navigation (`↑↓`, `Enter`, `Esc`). **Clicking a hit opens the session and locates the matched text** using the existing in-conversation find, which expands folded work and highlights the match.

It is entirely local and offline (no network, no model calls), and read-only on session data (only a derived index cache is written). It deliberately does **not** touch the system prompt, the bash tool, or anything the model reads — no new model-facing tools, no prompt changes — so it sits squarely under the **"complete for the human, minimal for the model"** principle.

![Recall — full-history search](docs/recall-modal.png)

*The Recall window (Chinese UI): search box, match count and timing, recent-search chips, and result cards with role-colored, highlighted snippets.*

**Working prototype**

I have a working patch against Freehand **0.2.2** (backend + UI), browser-verified on Windows:

- Engine: `freehand/recall.py` — standard-library only, Python 3.9+. Full-history extraction (journal-first, rewind-aware, transcript fallback), deterministic fuzzy scoring (Han bigrams, Latin words + char trigrams, smoothed DF, coverage/order/title/phrase), role-labeled snippets, incremental cache under `$FREEHAND_HOME/storages/conversation-recall/`.
- Server: a small addition to `server.py` (`Hub.recall` + `GET /api/recall`).
- UI: `web/index.html`, `web/app.js`, `web/app.css`, `web/i18n.js` (dialog excluded from auto-translation, 11 new keys added to the source catalog and all locale packs); follows the existing theme variables (light/dark).
- Tests: 8 offline pytest tests (full-history extraction + rewind, thinking/tool/output matching, Chinese fuzzy ranking and weak-match rejection, English queries, cache refresh/corruption, title fallback, trash opt-in, and an authenticated `/api/recall` round trip) — all pass; `pyflakes` and the locale catalog check pass.
- On my machine (7 real sessions, 0.2.2): the index holds 7 user / 31 assistant / 46 thinking / 52 tool / 49 output messages; searching «索引» returns 2 conversations, one matched only in command output; clicking a hit opens the session, highlights 23 matches and expands 2 folded work blocks.

- Patch / README: `https://github.com/B3DDD/freehand-conversation-recall`
- Screenshot: attached (`recall-modal.png`)

*Note: the desktop preview's bundled CLI is a frozen PyInstaller app, so the Python half of a patch takes effect by patching the CLI package (or rebuilding the desktop runtime from source). The web UI files take effect directly.*

**Questions for maintainers**

1. Would this fit Freehand's direction as a core human-facing feature? If so, where should the search engine live (a new `src/freehand/recall.py`, or extend the existing `session_search.py`)?
2. Should the UI entry be a sidebar button + shortcut, or would you prefer it merged into the existing ⌘K switcher ("Go anywhere" already lists sessions)?
3. Is full-history search (thinking / tool calls / outputs) acceptable on by default, or would you prefer it behind a toggle?
4. If you'd rather not take it into core now, is there a place you'd welcome a reference/community feature (docs example, or an `experimental` flag)?

I'm happy to rebase onto `main`, add tests, and split this into small PRs per CONTRIBUTING. Thanks for considering!

---

## 中文（对照译文）

**标题：** [功能建议] 会话回忆（conversation-recall）——为长期使用 Freehand 的用户提供全历史模糊搜索

**摘要**

Freehand 用得越久越有价值，但用得越久，也越难记起某个想法到底在哪个项目、哪次对话里。我想建议加一个面向「人」的 **Recall** 功能：跨每个会话的**完整历史**做模糊全文搜索——使用者的输入、模型的回答、它的思考，以及它跑过的命令和输出——侧栏入口 + `Ctrl/⌘+Shift+K` 浮窗；点击命中即可打开该会话并定位到命中的文字，需要时自动展开折叠的过程块。

**为什么重要（初心）**

这不是一个泛泛的「搜索」需求。Freehand 是长程工具：每天用上几周之后，人往往只记得一句**话**（比如「那个做高质量视频的工作流」），却忘了它出自哪次对话、哪个项目、哪天。现有的 ⌘K 切换器按**标题**找会话，而不是按会话**里面说过/做过什么**找——于是这些记忆等于丢了。对真正用 Freehand 做长期工作的人来说，「按内容回忆」是「我能把 Freehand 当记忆」和「我还得自己另外记笔记」之间的分水岭。

而且你记得的东西常常不在最终回答里：它可能是一条跑过的命令、一次遇到的报错，或一段思考。所以**回忆必须覆盖整段历史**，而不只是聊天气泡。

**先例与反响**

我此前已经给 DeepSeek Harness 做过同样的能力（`dsh-conversation-recall`，同样覆盖用户输入、回答以及中间的过程历史），**上架 DSH 插件市场后几天就达到约 5000 次下载**。这让我确信需求是真实且普遍的：长期用户在不同工具上都会撞到同一堵墙，而不是只在某个 harness 上。

**我建议的方案**

一个只面向人的功能，不改模型看到的内容：

1. 后端接口 `GET /api/recall?q=…`：按全文相关度给会话排序，数据来自 `log/journal.jsonl` 的**完整会话历史**：
   - **你** —— 用户消息（剥离首条消息的 `<context>…</context>` 注入），
   - **模型** —— 助手回答，
   - **思考** —— reasoning，
   - **工具** —— 工具调用（工具名 + 命令/参数），
   - **输出** —— 工具输出（来自命令输出文件，单条有上限）。
   rewind 会生效（被撤回的轮次不索引）；没有 journal 时回退到 `transcript.json`。
2. 侧栏「Recall」按钮 + `Ctrl/⌘+Shift+K`（与现有 ⌘K 切换器分开）。
3. 浮窗展示标题、项目、日期，以及最多 3 条**按角色标注**（你 / 模型 / 思考 / 工具 / 输出）的高亮片段；支持最近搜索、空状态与键盘导航（`↑↓`、`Enter`、`Esc`）。**点击命中即打开会话并定位到命中的文字**——复用会话内查找，自动展开折叠的工作块并高亮命中。

全程本地、离线（不联网、不调用模型），对会话数据只读（只写一份派生索引缓存）。它刻意**不碰**系统提示词、bash 工具或任何模型可见内容——不新增面向模型的工具，不改提示词——正落在「**complete for the human, minimal for the model**」原则之下。

![Recall — 全历史搜索](docs/recall-modal.png)

*Recall 浮窗（中文界面）：搜索框、命中数与耗时、最近搜索词，以及按角色着色并高亮命中的结果卡。*

**可运行原型**

我已有针对 Freehand **0.2.2** 的可运行补丁（后端 + UI），并在 Windows 上做了浏览器验证：

- 引擎：`freehand/recall.py` —— 仅标准库，Python 3.9+。全历史提取（journal 优先、rewind 生效、transcript 兜底）、确定性模糊打分（中文二元组、英文词 + 字符三元组、平滑 DF、覆盖/顺序/标题/短语）、带角色的片段、增量缓存（`$FREEHAND_HOME/storages/conversation-recall/`）。
- 服务端：`server.py` 的一小段新增（`Hub.recall` + `GET /api/recall`）。
- 界面：`web/index.html`、`web/app.js`、`web/app.css`、`web/i18n.js`（浮窗排除出自动翻译，新增 11 个词条进源词表并补齐所有语言包）；沿用现有主题变量（浅色/深色）。
- 测试：8 项离线 pytest 全部通过（全历史提取 + rewind、思考/工具/输出命中、中文模糊与弱匹配拒绝、英文查询、缓存刷新/损坏回退、标题兜底、回收站可选，以及 `/api/recall` 的鉴权与端到端往返）；`pyflakes` 与语言词表检查通过。
- 本机实测（7 个真实会话，0.2.2）：索引含 7 条用户 / 31 条回答 / 46 条思考 / 52 条工具调用 / 49 条输出消息；搜「索引」命中 2 个会话，其中一条只在命令输出里命中；点击命中后打开会话，高亮 23 处并展开 2 个折叠工作块。

- 补丁 / 说明：`https://github.com/B3DDD/freehand-conversation-recall`
- 截图：已附（`recall-modal.png`）

*说明：桌面预览版自带的 CLI 是 PyInstaller 冻结程序，补丁的 Python 部分需要打到 CLI 包（或从源码重新构建桌面运行时）才生效；Web UI 文件可直接生效。*

**想请教维护者的问题**

1. 这个面向人的功能是否符合 Freehand 的方向？如果合适，检索引擎应该放在哪（新增 `src/freehand/recall.py`，还是扩展现有 `session_search.py`）？
2. 入口做成「侧栏按钮 + 快捷键」，还是更希望并入现有 ⌘K 切换器（Go anywhere 已经列出会话）？
3. 全历史搜索（思考 / 工具调用 / 输出）默认开启可以接受吗，还是更希望放在一个开关后面？
4. 如果暂时不想进核心，是否愿意在 docs 示例或 experimental 开关里接纳这样一个参考/社区功能？

我很乐意 rebase 到 `main`、补上测试，并按 CONTRIBUTING 拆成几个小 PR。谢谢考虑！
