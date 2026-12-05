# 固定 IP · 文案动画视频

2026-12-04。本机工作区入口：http://127.0.0.1:9011 → 本地 AI 工作台 → 固定 IP · 文案动画视频。

## 操作

1. 保存 IP 名称、人物图和参考人声。初始素材沿用 `D:/康英.mp4` 提取的头像及 12 秒人声；支持上传 PNG/JPG 人物图，以及 WAV/MP3/M4A/AAC/OGG 或含人声短视频（自动转单声道 24kHz WAV，最长约20秒）。上传后同步到 ComfyUI 输入 `ip-clone-reference.wav`，配音模板 LoadAudio 默认指向该文件。
2. 当前康英默认使用用户已试听认可的“自然利落 · 语气增强”，语速1.12、声音种子20261204。页面提供克隆方式快捷按钮（自然利落 / 视频人声参考 / 原文精确克隆），可再微调语速、种子、语气。人物默认“每8秒回原图＋校色＋短过渡”、5步、种子43；选“原尾帧连续模式”时口播走 ComfyUI。原文克隆仍要求准确参考台词。
3. 用短文本生成试听，试听和视频共用串行队列。新上传参考音只影响新任务；历史试听仅对比。
4. 选择“语义动画＋右下角方形IP”，填写标题、文案并提交；最多 10 篇，每篇最多 3000 字，实际配音最多 10 分钟。
5. 页面可关闭，服务需保持运行；完成后在任务卡预览、下载。失败看日志并重试本条；等待中的任务可取消。

当前一次配置一个本地 IP。更新形象或声音后只影响新批次，已提交批次复制身份文件并冻结参数。

生产线的图片/视频数字人制作卡增加“本地 IP 文案动画（康英）”入口：将当前正文或所选文案（最多10篇）带入本地AI工作台，核对固定IP后点击“保存配置并加入生成队列”。该入口使用本地保存的康英形象/声音，不自动把其他生产IP映射成康英。成片在本地AI队列预览下载。

## 生产链路

`autoMoney 队列 → 语义分镜 → CosyVoice instruct2 分段配音 → EchoMimic 每8秒回原图 → 原图色调/有限肤色校正及4帧接缝过渡 → Remotion 语义动画和字幕 → FFmpeg 右下角方形IP及声音合成 → 解码/时长检查 → 预览下载`。

稳定模式通过本仓库worker只读调用既有EchoMimic模型环境，不向ComfyUI提交任务，也未改外部节点。旧尾帧连续模式仍走原ComfyUI队列。两者共用autoMoney串行队列；生成时避免另开GPU任务。已提交的历史任务继续使用原参数，新任务采用保存的新配置。

竖屏 720×1280、30fps；人物窗 184×184，右边距 42、下边距 66。全程人物小窗，主画面不依赖商品镜头。原有商品素材模式保留。

动画组件位于 `motion/src/index.tsx`，支持 `statement` 重点概念、`compare` 对比、`flow` 步骤/因果、`amplify` 放大、`channels` 渠道、`checklist` 清单。

## 语义计划与 Agent 调用

默认使用明确标注的本地语义规则，无模型额度依赖；它是基础模板匹配，不代表可理解任意复杂内容。页面可切换 WorkBuddy 语义规划；本轮试调用返回 429 企业总额度用尽，未作为已验证可用的外部服务交付。该模式失败会明确报错，不悄悄替换成本地规则。

Agent 可以调用 `POST /api/v1/local-ai/video/batches`。请求字段：`profile_id=food-presenter-01`、`style=animation`、`use_saved_profile=true`、`copies=[{title,text,planner?,animation_plan?}]`，无需商品素材。`planner` 为 `local`（默认）或 `workbuddy`；传入完整分镜时直接使用 Agent 的分镜。与页面共用队列。

可选 `animation_plan` 格式：`{"scenes":[{"index":0,"animation_id":"compare","heading":"画面标题","labels":["概念一","概念二"]}]}`。

段落编号必须覆盖 `scripts/local_ip_animation.py` 的 `split_text(text)` 输出并保持顺序；每个场景 2～4 个标签、每项不超过 16 字，标题不超过 24 字。台词从原文按编号填入，模型不得重写或遗漏口播。

每段分别合成配音，场景边界取实际音频样本数；自然利落版段尾停顿0.08秒。段内字幕按文字长度估算，不宣称逐字强制对齐。稳定人物模式内部仍以最多49帧推理、段内尾9帧继承，每到8秒从原照重新起步。首次加载及长口播耗时较长。

结果及中间产物：`.local/local-ai/video-queue/<任务ID>/`，含 `job.json`、`storyboard.json`、`speech-config.json`、`speech-segments.json`、`animation-props.json`、`result.json`、`final.mp4`。稳定模式另有`presenter-settings.json`及`presenter-work/{input,media,progress}.json`；旧模式含`comfy-job.json`。Agent可在渲染前修订分镜；最终画面以该文件及实际props为准。

形象设置：`GET/PUT /api/v1/local-ai/video/profile`；文件上传：`POST /video/profile/assets/portrait|reference`（multipart 字段 `file`，最大20MB）；试听：`POST /video/voice-preview`，正文 `{"text":"120字以内试听台词"}`。

每日定时读取文案及完整混合实拍模式尚未接入。本轮完成手动提交和 Agent API 调用基础链路，不自动发布视频。

## 验证

本轮实测任务 `7ac7d1d80e58f4f8015af3ebf76252c9`，使用用户提供的投流全文及康英参考素材。生成 93.92 秒、720×1280 成片，14段动画，人物窗184×184。分镜由Agent编排；本轮未依赖额度耗尽的WorkBuddy自动分镜。完整解码、音视频时长、5时点抽帧、HTTP Range和真实页面播放均通过，页面错误为空。验收记录及联系表：任务目录的 `acceptance.json`、`contact-sheet.jpg`。9011工作区服务已更新；9010安装版未操作，未打安装包或推送。

- `go test ./service/localai ./web -run 'TestLocal|TestVideo|TestIP|TestAnimation'`；`go vet ./service/localai ./web`。
- `.venv/Scripts/python.exe -m unittest discover -s scripts -p test_local_ip_animation.py`。
- `node --check HxTechPages/assets/ip-video-batch.js`；`node --test scripts/test_frontend.cjs`。
- `.venv/Scripts/python.exe -X utf8 scripts/check_ip_animation_browser.py` 只验证真实页面，不提交任务；加 `--submit` 会真实提交一条，不要反复执行。
- 真实生成完成后检查视频完整解码、音视频时长、若干时间点画面、右下角方形人物窗，以及运行服务返回 success 和视频文件可访问。
