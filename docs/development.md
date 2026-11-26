# 开发说明

本文面向需要修改代码或排查问题的开发者。使用方法见项目根目录的 README。

## 代码结构

项目分为数据模型、应用服务、具体实现和 Web 界面四部分，由 `bootstrap.py` 组装。

| 位置 | 职责 |
|---|---|
| `domain.py` | 定义会话、生成参数、模型结果和依赖接口 |
| `config.py` | 读取环境变量与本项目的 `.env` |
| `bootstrap.py` | 选择并组装模型、文件库、存储和应用服务 |
| `application/chat.py` | 协调一轮问答，保存回答、推理和执行记录 |
| `application/context.py` | 组装近期问答和材料内容，控制请求长度 |
| `application/models.py` | 根据用户选择获取模型 |
| `application/materials.py` | 读取全文、生成分段笔记、汇总和复用缓存 |
| `application/generation.py` | 重试、模型切换、逐次请求记录及用量合计 |
| `application/sessions.py` | 管理会话和携带附件的导入导出 |
| `infrastructure/models.py` | 解析 DeepSeek 返回的回答与推理内容 |
| `infrastructure/documents.py` | 解析文件、访问全文、检索原文证据 |
| `infrastructure/notes.py` | 保存和读取材料阅读笔记 |
| `infrastructure/sessions.py` | 使用 SQLite 保存会话 |
| `infrastructure/runs.py` | 保存调用日志，查询近期记录 |
| `infrastructure/retrieval/` | 文件分块、编码、向量与全文检索 |
| `web/server.py`、`routes.py` | HTTP 服务和接口入口 |
| `web/events.py`、`markdown.py` | 流式事件、Markdown 清理与显示 |
| `web/static/` | 聊天页面、诊断页面、样式和三种语言的界面文案 |
| `web/static/js/` | 页面组装、请求传输、对话显示、菜单、设置、搜索和诊断 |

应用服务依赖 `domain.py` 中的接口，具体实现由 `bootstrap.py` 注入。后续面试练习流程和评分功能从应用层扩展。

## 配置

环境变量优先于 `.env`。密钥不写入请求日志。

| 配置项 | 用途 |
|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 |
| `DEEPSEEK_MODEL` | 默认模型，初始值为 `deepseek-flash` |
| `DEEPSEEK_URL` | 模型接口地址 |
| `INTERVIEW_DATA_DIR` | 数据目录，相对路径以项目根目录解析 |
| `INTERVIEW_PORT` | 本地服务端口，默认 8788 |
| `INTERVIEW_SYSTEM_PROMPT` | 通用助手的基本交流要求 |

## 文件与上下文

短材料直接作为完整原文加入请求；长材料逐段生成阅读笔记，再汇总到可容纳的长度。笔记按文件标识、内容校验值、模型和提示版本区分。界面区分原文与阅读笔记，并提供原文查看入口。

默认上下文上限为 32000 字符。系统保留能容纳的完整近期问答对，完整聊天历史仍保存在数据库中。模型返回的推理内容单独保存，历史请求使用用户消息与最终回答。

## 模型调用与错误恢复

模型思考默认开启，读取 `reasoning_content` 字段。回答正文与推理内容分别传输和显示。

连接中断、限流及可重试的服务错误，每个模型最多请求两次；Pro 临时失败时可继续使用 Flash。达到输出长度上限时，扩展预算后重新生成一次。重试会清空界面上未完成的内容，每次尝试仍保留在调用记录中。

有附件时，模型请求最终失败会转为原文证据展示。材料读取未完成时，覆盖记录不会标记为完整。默认输出预算为 8192 tokens，最大 32768；具体参数行为参见 [DeepSeek 官方文档](https://api-docs.deepseek.com/guides/thinking_mode/)。

## 数据位置与诊断

```text
<INTERVIEW_DATA_DIR>/
  sessions.sqlite3             会话、模型选择、回答与推理
  documents/index.sqlite3      文件来源与检索索引
  documents/doc_*.original     原始附件
  documents/doc_*.txt          提取后的全文
  notes/*.json                 阅读笔记
  runs/*.json                  请求、推理、回答、用量、耗时和恢复记录
  server.log                   HTTP 执行错误
```

同一会话在服务内按顺序执行，使用 SQLite 事务保存。每次文件检索使用独立连接。当前默认运行单个本地服务进程。

诊断页提供近期 100 条记录，可按会话筛选，并查看每次模型请求。正常分段阅读不计入重试统计。导入会话保留原调用编号 `imported_run_id`，原始日志仍位于原数据目录。

## 测试

在项目根目录执行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/test_i18n.mjs
```

前端测试需要 Node.js。自动化测试使用临时目录和模型替身，不调用外部付费接口。

目前有 64 项 Python 测试和 8 项 Node 测试，覆盖模型选择、全文覆盖、笔记缓存、推理保存、重试、降级、诊断、多语言及会话管理。真实 Pro 调用和长材料验证结果见 `verification.json`。

## 可选检索依赖

默认的本地检索使用哈希词语／字符特征与 SQLite FTS5。可选 FastEmbed 编码器通过以下命令安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[neural-retrieval]"
```

在 `create_application(..., embedder=...)` 中注入编码器，并使用独立索引目录。

## 专项技能

项目根目录 `skills/` 下按 Agent Skills 方式组织技能包。`infrastructure/skills.py` 扫描入口中的名称与简介，校验技能 ID，并加载入口及相关参考文件。`application/skill_routing.py` 使用模型根据技能简介、参考资源标题、近期四轮对话和附件文件名／格式选择技能及参考文件，不向选择器提供附件全文。原关键词匹配已移除。

`GET /api/skills` 返回技能目录；`PATCH /api/sessions/{id}` 携带 `{"skill_id":"interview-coach"}` 保存选择，空字符串固定通用聊天；`{"skill_mode":"auto"}` 恢复自动选择。新会话默认为 `auto`，手动选择设为 `manual`。旧会话有技能 ID 时保持手动固定，否则使用自动模式。切换从下一轮生效，历史回答保留，导入导出保留选择。

聊天流程将当前技能注入系统上下文，材料与历史仍由原有流程处理。每轮记录的 `skill` 包含技能 ID、内容版本和已加载文件校验值，诊断页可查看。技能参考资料纳入上下文字符预算。当前加载机制使用项目源码目录中的 `skills/`。

加号菜单直接打开文件选择器，技能选择后显示可关闭的标签；粘贴文字附件面板已移除。附件可在任何轮次添加。上传接口暂存到 `pending_document_ids`，消息请求携带本轮文件 ID；成功保存问答时转入已发送的 `document_ids`，失败时保留草稿。每轮单独保存本轮文件 ID，前端在消息上方显示对应卡片。草稿支持移除、刷新恢复和导入导出，移除不影响已发送文件。

## 多模态现状（2026-11-22 核对）

本项目当前接入文字问答及 PDF、Markdown、TXT 的文本提取。扫描 PDF 需要 OCR；图片、音频和视频尚未进入模型输入链路。文件卡片展示和文件理解分别由前端与后端处理。

DeepSeek 官方模型表列出 `deepseek-flash` 支持视觉输入，`deepseek-v4-pro` 不支持。Flash 图文输入使用消息 `content` 数组，其中包含 `text` 和 `image_url` 内容块；支持 JPEG、PNG、GIF、WebP。因此现有提供商可以用于后续图片理解，无须先更换提供商。

图片接入需要增加图片校验与存储、缩略图显示、图文消息组装与历史恢复、图像预算，以及按模型能力检查请求。当前上下文模块按字符串计算预算，不能直接把图文数组替换进去。含图片时应明确选择支持视觉的模型，不向 Pro 发送图片。

官方还提供独立 ASR（语音转文字）与 TTS（文字转语音）接口，本项目尚未调用。语音功能需另接录音／音频上传、转写与播放；视频需另设计抽帧和音轨处理。

核对依据：[模型能力表](https://api-docs.deepseek.com/quick_start/pricing/)、[视觉输入指南](https://api-docs.deepseek.com/guides/vision/)、[应用 API 发布说明](https://api-docs.deepseek.com/updates/?release=releasing-the-full-suite-of-application-apis)。此次为官方文档与本地代码核对，没有执行真实图像或音频模型调用。

### 自动路由实现与验证

参考 [Agent Skills 官方接入指南](https://agentskills.io/client-implementation/adding-skills-support)与 [Anthropic 的渐进加载实践](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)：先让模型看到能力目录，由模型选择，再加载选中的完整说明。当前聊天服务采用结构化选择请求适配该过程，而非新增通用文件执行工具循环。

选择请求优先使用目录中可用的 Flash，关闭思考并开启 JSON Output，输出限制为 512 tokens。JSON 结果包含技能 ID、参考文件列表及一句意图概括。仅接受已发现的技能和该技能目录内已枚举的参考文件；未知 ID、越界路径、重复资源、无效或截断的 JSON 均回退到通用模式。手动固定时跳过选择请求，并加载该技能的小规模参考资料。

`GenerationOptions.json_output` 控制模型请求中的 `response_format`，具体格式依据 [DeepSeek JSON Output 文档](https://api-docs.deepseek.com/guides/json_mode/)。选择请求与最终回答分别记录，均计入总用量；结构化选择请求不会因达到长度上限而扩展到大输出预算。路由不可用时保留诊断错误、展示回退提示并继续回答。离线预览不会声称已经完成语义选择。

每轮 `skill_routing` 记录模式、所选技能、参考文件、意图概括、状态及实际选择模型。`skill` 继续记录实际加载文件和版本，默认自动判断不显示模式选项或输入框标签；仅手动固定时显示可关闭的技能标签。实际使用技能仍显示在回答元信息与诊断中。自动模式每轮重新判断，使用最近四轮与上轮实际技能理解延续任务；旧技能说明不继续注入。

八项自动化路由测试验证上下文传递、切换退出、手动覆盖、参考文件校验、失败回退、旧数据兼容和离线行为；测试替身验证的是调用与数据流。另对真实 Flash 执行七个合成语义选择场景，结果见 [skill-routing-validation.json](skill-routing-validation.json)，不将其视为泛化准确率保证。

## 本地账号与个人记忆

`infrastructure/accounts.py` 管理 PBKDF2 密码校验、进程内登录令牌、按用户隔离的应用实例，以及 SQLite 档案／记忆存储。HTTP-only、SameSite=Strict cookie 标识登录会话；服务重启后需要重新登录，账号数据保留。`accounts.sqlite3` 保存账号，`users/<id>/` 保存各自会话、文档、笔记、诊断和 `memory.sqlite3`。

访客通过每次页面加载生成的新随机标识访问临时目录，离开页面发送清理请求；未正常关闭的临时目录会在后续请求时按一小时期限清理。访客没有 MemoryStore，不进行个人记忆提取或注入。进行中的请求保留临时目录租约，避免离开时删除正在使用的文件。

登录后的每轮回答读取档案及已确认、适用当前技能的记忆，控制在 12000 字符内；生成后仅从本轮用户陈述提取候选。候选标记为未确认，来源记录会话与轮次；个人设置保存后确认并生效，逐条修改和删除在下轮读取时生效。`GET/PUT /api/profile` 为账号专属接口，访客返回 403。

当前账号与记忆测试覆盖账号隔离、登录校验、访客无记忆、候选确认和删除；浏览器已验证访客刷新清空、档案刷新恢复、注销及再次登录找回聊天。

## 阅读笔记压缩的预算与停止条件

只有最终回答（purpose=answer）可在达到输出上限后扩大预算。材料笔记、整合笔记、路由和记忆提取不扩展输出预算。整合笔记使用 JSON summary，按照总字符预算扣除分隔符后给各输入段分配配额；每段必须返回非空、未截断、短于输入且不超过配额的摘要。

不满足约束时，从原始笔记重新纠正一次，模型调用预算保持不变；仍不合格即触发现有原文证据回退。不存在递归整合变长的循环。缓存版本更新为 notes-v2，读取缓存时再次验证字符长度。真实受影响请求的 8 段笔记复核结果见 compaction-validation.json（仅保存长度与调用指标，不复制论文内容）。


## 聊天布局与回答操作（2026-11-25）

`web/static/chat-layout.css` 负责聊天页与空白首页的布局；二者使用同一条 800px 最大宽度的阅读栏。空白首页展示居中的问候、输入框和三个建议入口，发送后进入底部输入框布局。聊天滚动容器占满主区域，消息列居中；滚动跟随仍遵循用户是否主动向上翻阅。

顶部的诊断和导出收进更多菜单，模型在输入框选择器展示。回答工具栏提供复制、最后一轮重新生成以及更多信息菜单。无内容的执行步骤隐藏，时间、模型和诊断放入更多信息。访客不显示诊断入口。

重新生成请求为 `POST /api/sessions/{id}/regenerate`，携带当前最后一轮的 `run_id` 和生成选项。后端在会话锁内校验版本，使用最后一轮问题、附件和之前的历史重新生成，成功后替换最后一轮并在 `previous_answers` 保留旧版本；失败保留数据库中的原回答和待发送附件。重新生成不会再次提取记忆。

本次验证：75 项 Python 测试、12 项 Node 测试通过。浏览器与电脑操作工具均因运行环境的 kernel assets 路径不可用而未能启动，本次未完成桌面和窄屏的视觉复核。


## 设置与内置技能目录

侧栏底部只保留账号入口，登录用户菜单提供个人设置、设置和退出登录；访客菜单提供登录与设置。设置保留一般、外观、回答，并增加只读的技能页。技能目录来自现有 `/api/skills`，展示内置技能及用途；实际选择仍在输入框加号菜单中进行。

`web/static/settings-layout.css` 统一侧栏、账号菜单和设置类窗口的标题、留白、按钮与 SVG 关闭图标；窄屏设置页使用顶部横向页签。关闭设置时焦点返回账号按钮，避免定位到已隐藏的菜单入口。

本次未加入自定义技能新增、编辑或启停功能。前端12项测试、脚本语法和页面结构检查通过；浏览器预览工具仍因 kernel assets 路径错误无法启动，视觉复核未完成。


## 可展开侧栏与页面外框

桌面端收起侧栏后保留72px图标栏，提供展开、新对话、搜索与账号入口。展开按钮复用原 `sidebar-hide`，根据状态切换名称；搜索会先展开侧栏再打开搜索框。展开状态沿用本地偏好保存方式，账号弹层在窄栏右侧打开。窄屏沿用可隐藏的抽屉，不占用聊天宽度。

`web/static/shell.css` 负责页面外框：主聊天面板、展开侧栏、菜单和设置弹层使用统一的圆角与表面颜色。主面板保留原有内部滚动，不改变阅读列或流式回答跟随策略。前端12项回归测试及脚本语法检查通过。


## 本地字体

`web/static/typography.css` 加载本地 Inter 可变字体与 MiSans 的 Regular、Medium、Semibold 三个字重。英文与数字优先用 Inter，中文回退到 MiSans；普通正文16px，菜单14px，标题500–600字重。小字/大字偏好继续生效，代码块与 KaTeX 使用各自原有字体。

字体文件位于 `web/static/fonts`，来源地址及 SHA-256 记录在 `sources.json`，附 Inter 与 MiSans 授权文件。MiSans WOFF2 从小米官方字体包直接提取，未修改字体；项目打包包含这些资源。字体通过本机服务提供，不依赖页面访问外部字体服务。


## 按对话保存模型选择

前端模型列表只展示具体模型，不再展示“默认模型”。新建会话在 Flash 可用时使用 `deepseek-flash`；离线预览使用可用的预览模型。历史 `auto` 选项在界面中解析为 Flash，已明确选择的模型保持原样。

切换模型立即通过 `PATCH /api/sessions/{id}` 的 `{model:模型ID}` 保存，无需先发送消息；再次打开会话时从持久化选项恢复。新会话的 Flash 选择独立于其他会话。保存失败时界面恢复原选择并显示错误，避免显示选择与持久化状态不一致。本次78项Python、15项Node测试通过。


## 圆角下拉菜单

`web/static/js/select-menu.js` 为页面内的模型与偏好下拉框提供统一的圆角列表。原生 select 保留为选项、值与 change 事件的数据源并隐藏，选项浮层挂载到 body，避免主面板圆角裁切；可使用方向键、Home/End、Enter、Escape 和 Tab。弹层随视口可用空间向上或向下打开，滚动外部容器、切换设置页或关闭设置时收起。禁用状态、多语言标签、历史模型恢复和保存失败回滚仍与原逻辑同步。

删除对话使用 `confirm-dialog.js` 的站内极简圆角弹窗，只显示问题、取消和删除。取消、Escape 或点击遮罩不会删除，只有明确点击删除才提交删除请求。


## 账号级自定义技能（2026-11-26）

统一管理入口位于左侧窄栏；设置和加号不再展示技能目录。内置技能来自项目目录，个人技能来自账号数据目录；访客无个人写入权限。`PersonalSkills` 在调用开始时产生快照，正文和参考资料按选择加载，保存采用临时文件与原子替换；内置 Skill YAML 使用 PyYAML 安全解析。

API：GET/POST `/api/skills`，GET/PUT/DELETE `/api/skills/{id}`，GET `/api/skills/{id}/export`，POST `/api/skills/import`。GET 列表包含内置和个人技能及 enabled 状态，自动路由只接收已启用项；导入导出兼容 SKILL.md 与文本 references 的标准目录。自定义技能ID与显示名称分离，重命名不会更换ID。

个人包保留名称、用途、说明、参考文本和启用状态。导入不解压到文件系统，不接受路径穿越、重复文件、脚本或超量包。只读内置技能通过“复制为个人技能”编辑。每轮保留加载文件哈希；失效固定在读取或发送时清除。

验证：84项Python、15项Node测试通过；浏览器隔离账号实际创建、停用、启用、手动固定成功，并确认加号中不再有技能列表。截图 `skill-library.jpg`。


## 任务控制（2026-11-26）

`application/tasks.py` 管理每个账号、每个会话的后台任务，`application/cancellation.py` 提供取消令牌。聊天请求在独立工作线程执行，浏览器连接断开后仍可查询状态；每个会话同时只允许一个任务。`tasks/{session_id}.json` 原子保存最新任务的原始请求、部分回答、状态、阶段参数和耗时，不在会话历史里插入失败的半条回答。

状态依次为 running、stopping、stopped / failed / completed。停止通过令牌关闭当前 HTTP 连接、停止后续材料处理和重试；只有工作线程实际结束后才显示“已停止”。连接建立阶段最多等待10秒；已经完成的记忆写入与材料缓存保留。诊断记录区分 stopped 和 error。

API：GET `/api/sessions/{id}/task`；POST `/api/sessions/{id}/stop` 携带 task_id；POST `/api/sessions/{id}/recover` 携带 task_id 和 mode（continue / retry）。messages、regenerate、recover 均接受 request_id，流中增加 task 和 heartbeat 事件，最终 done 包含任务状态。失败详情在 task.error / error_params 中。任务API沿用账号隔离；公开状态不返回内部 request。

“继续回答”把已经输出的内容作为前文交给模型，从断点接着生成，最终合并为一个回答；这不是供应商推理状态的恢复。模型获得前文末尾12000字符，完整前文仍保留。“重新尝试”使用原问题、附件和参数重新开始。材料阶段失败时会复用已成功缓存的笔记。服务重启后未完成任务标记为 taskInterrupted，可恢复；登录用户刷新页面可以查看后台进度，访客重新进入仍按临时聊天规则清除。

`web/static/js/task-controls.js` 负责状态查询、停止、恢复、每秒耗时更新。已有流式渲染继续负责正文。会话读取使用SQLite已提交快照，不再等生成锁，以便刷新后立即恢复控制。成功恢复后只提交一次会话轮次；重新生成失败保留原回答。

验证：90项Python与15项Node测试通过，包含真实本地SSE连接中断、停止后无重试、失败重试、继续合并、任务冲突、服务重启检查点、生成期间读取会话。浏览器隔离账号验证了停止、刷新恢复、刷新后停止以及继续完成。未增加场景评测。


## 用户消息复制与编辑（2026-11-26）

`views.js` 在用户气泡下方渲染复用的SVG复制按钮和铅笔编辑按钮。复制保留原始换行；编辑在原位置展开圆角文本框，支持取消、Escape及发送。桌面鼠标悬停或键盘焦点时显示操作栏，触屏常显。生成期间禁用编辑，复制仍可使用。

POST `/api/sessions/{id}/edit` 携带 turn_number、run_id、original_question、message 和 options，走现有后台任务管理和流式输出。会话锁内核对目标轮次与原始版本；仅使用目标之前的文本历史重新生成，沿用原附件，不消耗输入框中的待发送文件。成功后替换目标轮次及后续文本历史；原目标与后续轮次保存在新轮次的 previous_answers / following_turns 中，随导出保留。失败或取消不提交改动，恢复任务仍指向原编辑轮次。导入对话没有run_id时通过轮次与原问题校验，同样可以编辑。

新增5项后端回归覆盖历史上下文重建、失败保留与继续、附件和待发送文件隔离、过期编辑校验以及导入消息编辑。浏览器隔离环境验证复制原文、取消还原、历史消息编辑、后续替换与SVG对齐，无控制台错误。
