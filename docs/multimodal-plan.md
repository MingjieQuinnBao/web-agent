# 多模态接入方案

调研日期：2026-11-26。第一期图片问答已完成；本文其余内容保留为后续设计。

## 业界实现

多模态聊天把一条消息拆成文字、图片、文件等内容块。附件先上传并取得引用，历史保存引用与元数据，调用模型时由适配器转换为供应商格式。Vercel AI SDK提供上传文件、ProviderReference和流式调用的实现示例；本项目可以借鉴数据组织，不必更换Python后端。

DeepSeek当前官方Vision文档明确deepseek-flash接受图文混合输入，支持base64、公开URL和Files API引用。因此第一期可以沿用Flash，主要补全本项目的附件和上下文链路。图片理解与图片生成应独立设计。

Claude的PDF接口支持文字及页面图表；Gemini文档展示图片、音频和视频输入。模型能力不同，应逐项登记输入能力，而非把所有文件转文字后称为完整多模态。

来源：[Vercel文件上传](https://vercel.com/kb/guide/ai-sdk-file-uploads)、[DeepSeek视觉](https://api-docs.deepseek.com/guides/vision/)、[Claude PDF](https://platform.claude.com/docs/en/build-with-claude/pdf-support)、[Gemini图片](https://ai.google.dev/gemini-api/docs/image-understanding)、[Gemini音频](https://ai.google.dev/gemini-api/docs/audio)、[Gemini视频](https://ai.google.dev/gemini-api/docs/video-understanding)。

## 当前缺口

DocumentLibrary接受PDF、Markdown和TXT；PDF通过pypdf提取文字，扫描件提示需要OCR。上下文主要使用字符串，前端没有图片缩略图、录音和媒体播放链路。模型具备视觉能力，不代表网页已经具备多模态能力。

## 推荐架构

1. 附件层：新增MediaStore，保存原文件、缩略图、实际MIME、尺寸、大小、账号归属和哈希。浏览器与历史只保存附件ID，需要调用时再上传供应商或编码，避免base64反复写进会话和诊断。
2. 消息层：内容使用parts，区分text、image、document、audio，兼容读取现有纯文字历史。图片不进入现有文本分段器。
3. 模型层：ModelCatalog登记各模型输入、输出能力。适配器转换内容块；重试和故障切换也要校验模态，避免静默丢图。
4. 上下文层：近期图片按需带原图，较早图片可使用摘要，但保留原图引用，追问细节时重新加载。PDF按页设置预算，沿用笔记缓存。
5. 前端：加号上传之外增加粘贴、拖拽、缩略图、进度、失败重传、发送前移除；发送后附件挂在对应消息上，编辑、重试、继续沿用相同引用。
6. 任务层：复用已有停止和恢复机制，覆盖预处理、上传、生成阶段；账号媒体隔离，访客媒体保持临时性。

## 实施顺序

第一期做图片问答：PNG/JPEG/WebP、Flash视觉内容块、缩略图、历史引用，验证多图、停止、编辑和恢复。

第二期做图文PDF：保留文字提取，扫描页及图表页使用视觉或OCR，引用显示页码，长文按页预算读取。

第三期做语音：先录音转文字、允许编辑后发送，再增加回答朗读；实时语音作为后续工作。转写与原生音频理解分开。

第四期再做视频理解、图片生成：独立增加视频时间轴、抽帧或原生视频接口，以及图片生成工具。

建议先完成“上传截图并连续追问”的完整体验。多模态属于所有技能共享的底座，面试、陪伴、科研技能继续负责各自的任务方法。
