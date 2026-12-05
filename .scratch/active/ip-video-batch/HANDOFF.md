# 固定IP文案动画与批量视频

## 代码位置
- 仓库 D:/autoMoney；入口 HxTechPages/assets/ip-video-batch.js（本地AI工作台）。
- Go service/localai/{queue,runner,profile}.go、web/local_ip_video.go；scripts/local_ip_{render,animation,speech}.py。
- 动画在本仓库 motion/（Remotion4.0.531）；外部模型D:/digital-human、ComfyUI D:/AI/ComfyUI只读复用。
- 原商品合成只读调用D:/VedioProject/scripts/template_talker.py，本轮纯动画不依赖商品镜头。

## 用户最新要求
- 2026-12-05：声音支持自传克隆、按不同参数选择，并把新声音传入 ComfyUI。
- 最新反馈：第二条声音认可；要求接入AutoMoney生产线自行测试。已接9011本地队列及生产线携带文案入口，等待用户长片实测。
- 康英.mp4固定形象和声音，可保存一次并微调；输入文本，语义动画为主，右下角正方形说话头像。
- 先生成用户“投放会影响自然流吗”全文一条，后续才接大量文案、实拍混合及定时生产。
- 用户授权先用现有参考音色测试；这不表示声音已最终确认。

## 本轮已完成
- 自传参考人声：支持 WAV/MP3/M4A 等并 ffmpeg 转 24kHz 单声道；上传后同步 `.local/local-ai/input/ip-clone-reference.wav`；配音工作流默认 LoadAudio 指向该文件。页面增加克隆参数快捷选择。9011 已重启验证上传 `code=0`。
- 9011当前保存instruct2/speed1.12/seed20261204及reanchor8/5步/seed43。生产线“本地IP文案动画（康英）”带入当前/所选最多10篇文案，核对本地IP后提交；生成记录仍在本地AI队列。
- 正式脚本local_ip_speech.py复用已认可的简短指令；local_ip_presenter.py复用原图重锚/校色。外部模型环境只读执行，稳定模式不经过ComfyUI提交；旧模式保留。新任务参数冻结，历史任务不改。
- 第二条.local/local-ai/output/ip-revision-30s/final-30s.mp4：同7段原39.8秒/新28秒，补2秒结尾；动画已重对时。成片和presenter-review.mp4均30秒、完整解码通过，声音已获用户认可。
- 30秒重锚试片完成：0/8/16/24秒回原图，19段；同模型5步，沿用原AAC声音，未修改正式ComfyUI策略。成片及三栏对照在.local/local-ai/output/ip-reanchor-30s/，解码/时长通过，质量待用户确认。
- 9011页面/后端已生效：人物图/人声上传、IP设置、语速/种子/人物微调、短文本试听队列。
- 纯动画无需素材；本地规则自动分镜或Agent传animation_plan，另可选WorkBuddy模型。
- WorkBuddy实测429企业总额度用尽，未冒充可用；本条由Agent编排14段分镜。
- CosyVoice逐段配音，实际音频样本决定场景边界；段内字幕估时，非逐字强制对齐。
- 既有ComfyUI LocalEchoMimic生成完整口播，再Remotion＋FFmpeg合成右下角184×184人物窗。
- 实测任务7ac7d1d80e58f4f8015af3ebf76252c9：93.92秒、720×1280、14段动画，state=success。
- 结果.local/local-ai/video-queue/<任务ID>/final.mp4；同目录含实际storyboard、props、result、acceptance及contact-sheet。
- Agent在渲染前复核修订了storyboard.json；实际画面以最终storyboard/animation-props为准。
- 首条从真实页面提交，配置/身份快照隔离；服务重启后成功任务保留并可访问。
- 9011已更新运行；保留.local/autoMoney-before-ip-animation*.exe备份，未操作9010。

## 怎么测
- 新增3项Python稳定渲染编排/复用/时长拒绝/语气检查通过；每8秒分段覆盖测试通过；生产校色6时点解码帧与试片完全一致。check_ip_production_integration_browser.py实测入口/文案带入/当前配置通过，无GPU提交。
- check_ip_stable_render.py已通过：复用已认可的模型产物，真实执行正式渲染器校色/Remotion/合成/完整解码，输出.local/checks/ip-stable-production-render/final.mp4（30秒）。未额外提交新模型推理任务，用户下一条自行测完整新任务。
- go test ./service/localai ./web -run 'TestLocal|TestVideo|TestIP|TestAnimation'；go vet ./service/localai ./web均通过。
- node --check HxTechPages/assets/ip-video-batch.js；node --test scripts/test_frontend.cjs（42项）通过。
- .venv/Scripts/python.exe -m unittest discover -s scripts -p test_local_ip_animation.py（2项）通过；Python语法检查通过。
- scripts/check_ip_animation_browser.py只读检查真实页面；加--submit会新提交真实GPU任务，不要重复执行。
- scripts/check_ip_animation_result.py：完整解码/时长/五时点抽帧/HTTP Range/真实页面播放均通过，page_errors=[]。
- 操作/API及边界见docs/固定IP语义动画工作流.md；原商品历史见docs/固定IP商品视频工作流与开发交接.md。

## 仍待后续
- 质量诊断：docs/固定IP画音质量诊断.md；原片59段递归尾9帧。30秒重锚抽帧显示每次可回到较接近原图状态，段内仍有变化；动态接缝及身份质量待用户看试片。
- 原94秒旧片为cross_lingual/14段/0.16秒停顿；当前新配置instruct2/0.08秒，用户声音认可。B/C/D/E仅历史试听，不作为新默认。
- 短句试听接口已接同一配音队列；本轮不额外提交用户未要求的多条试听。
- 未实际跑满10条；失败/中断重试、遗留WSL/Comfy任务和取消边界仍需专项验收。
- 每日定时读取文案、完整混合实拍模式未接；下一步先看用户对本条画面/声音的反馈。
- 未提交、推送、数据库迁移、发布安装包或自动发布视频。
