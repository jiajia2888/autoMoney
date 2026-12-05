# 本地 AI 工作台

## 食品固定IP样片（2026-12-04）

用户选定视频人声参考版（D:/康英.mp4），固定声音/头像及配置保存在`.local/local-ai/ip-profiles/food-presenter-01`。食品占比指屏幕面积80%以上：全屏实拍食品，人物圆窗包围盒约6.04%，不采用人物全屏开场。

已通过本机ComfyUI API生成11.44秒CosyVoice配音及EchoMimic口播，并只读调用`D:/VedioProject/scripts/template_talker.py`，用西贝素材库四条100分造型面点镜头合成两版720×1280样片。输出`.local/local-ai/output/food-ip-demo/01-food-presenter.mp4`和`02-food-voiceover.mp4`；同目录有文案、API图、使用说明和合成脚本。已检查四时点画面及完整解码，主观音色/口型由用户观看确认。

ComfyUI已保存`食品IP-固定声音与人物.json`工作流；它只生成口播，商品合成目前通过本地脚本完成。全库语义选镜、逐字字幕、批量队列和工作台一键入口尚未接入。

2026-12-03：左侧独立「本地 AI 工作台」。本阶段集成现有 ComfyUI 操作界面、在线/节点检测及固定工作流下载；任务提交、进度、取消和结果试听/播放由 ComfyUI 原生界面负责。未接 autoMoney 素材自动入库或超级编导任务模型。

## 本机位置与启动

- ComfyUI 源码/模型：`D:/AI/ComfyUI`，WSL2 `Ubuntu-22.04` / 用户 `edy`，环境 `/home/edy/miniconda3/envs/comfyui`。
- 地址：<http://127.0.0.1:8188>；autoMoney 工作区：<http://127.0.0.1:9011>。
- 在仓库根执行 `powershell -ExecutionPolicy Bypass -File scripts/windows_comfyui.ps1`；检测用 `-Action Status`。
- 启动器日志、input/output/temp/user/previews/cache 全部在 `.local/local-ai/`。模型仍从原目录读取，无需复制或重装；启动禁用 HF 在线下载。
- 本机模型环境不会打进 autoMoney EXE；换电脑需要重新安装模型环境。工作区页面更新不等于已发布新 EXE。

## 如何测试

1. 打开 9011 左侧菜单，检测连接，加载内嵌界面或新窗口。
2. 下载配音、口播、Wan 2.2 或换衣工作流，在 ComfyUI「工作流 → 打开」导入。
3. 人物图、参考音频必须重新上传到当前实例。原模板中的示例文件名不代表当前输入目录已存在素材。
4. 配音节点的新文案决定说什么；参考音频决定音色，`reference_text` 是参考录音原文，可留空。原模板默认未连接参考声音；克隆时自行连接 LoadAudio 的 AUDIO 到 LocalCosyVoice 的 reference_audio。
5. 优先用一句话生成配音，再测试短口播、Wan 视频。默认参考声音节点可不连接，使用内置声音。
6. 任务进度/取消在 ComfyUI 队列；结果在原生预览节点及 `.local/local-ai/output/`（试听临时文件可能在 temp）。

同一块 12GB 显卡不要与旧 7860 工作台同时生成。图像换装后生成口播属于重新生成，不能保证保留原视频动作；长口播的人脸稳定性和口型需实际观看验收。

## 接口与边界

`GET /api/v1/local-ai/status`：返回 `{code,message,data}`，data.online 是 `/system_stats` 的真实探测结果，data.nodes 表示 `/object_info` 中的节点存在性；不提交模型任务。固定访问本机 8188，禁用环境代理、重定向，限制响应大小和超时。online=true 不代表模型权重、声音质量或视频生成已验收。

UI 工作流来源：本机 `D:/AI/workflows/数字人-文案配音-口型同步.json`、`社区方案-前三秒图生视频-Wan22-5B.json`、`人物换衣-图片测试.json`（2026-12-03 读取）。配音模板从口播模板裁出音频子图；未复制外部登录态、密钥或生产配置。原生自定义节点只读复用 `D:/AI/ComfyUI/custom_nodes/local_digital_human` 和 `D:/digital-human/workbench/run_job.sh`，无源码改动。

本地接入未调用超级编导、Seedance、Seedream 或 WorkBuddy；模型推理不产生上述平台的按次费用。
