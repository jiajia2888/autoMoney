# 交接卡 — 本地 AI 工作台

- **目标**：独立左侧菜单接入现有 ComfyUI，供本机声音克隆、口播和短视频测试。
- **代码位置**：本仓库 HxTechPages/assets/local-ai.*、web/local_ai.go、service/localai；外部运行环境 D:/AI/ComfyUI，模型脚本 D:/digital-human/workbench（只读复用）。
- **状态**：入口已交付；食品IP两版样片生成并完成技术检查，主观音色/口型待用户观看。

## 当前范围
- 已接现有 ComfyUI 界面与配音/口播/Wan/换衣四个模板、真实在线/节点检测；未做素材库自动入库。
- 修改 index.html、app.js、web/router.go、Makefile；新增独立前端、检测服务、启动脚本和 docs/local-ai.md。
- 保留已有视频号及其他工具改动；不修改 D:/AI、D:/digital-human 源码/配置。
- 9011 工作区服务已更新重启，PID7556；8188 已启动。检测9010仍有PID28680监听，本轮未操作。

## 下一步
1. 本轮食品IP：用户已选“视频人声参考版”，并澄清食品占屏幕面积80%以上，授权从素材库任选。
2. 固定资产在 `.local/local-ai/ip-profiles/food-presenter-01`；669个候选视频，排除5个.downloading；全库尚未语义识别。
3. 样片在 `.local/local-ai/output/food-ip-demo`：100分造型面点四个角度，ComfyUI任务 f1580101-79ee-4559-8e53-19bd391834a1完成；CosyVoice配音和EchoMimic口播11.44秒。
4. `compose.py`只读复用D:/VedioProject/scripts/template_talker.py，已输出01-food-presenter.mp4和02-food-voiceover.mp4（720×1280，约11.47秒）。四时点抽帧检查通过，音视频差小于0.04秒，完整解码无错误。仅固定标题，未生成逐字字幕。
5. 之后确认质量，再设计字幕对齐、全库选镜和批量生产入口；现有ComfyUI工作流仅负责生成口播，不包含商品合成节点。

## 怎么测
- `go test ./service/localai`、`go vet ./service/localai ./web`、Go构建与两个JS语法检查通过。
- 前端63/63通过；`.venv/Scripts/python.exe scripts/check_local_ai_browser.py`通过真实菜单/在线/模板/iframe canvas及离线UI模拟，未写业务数据。
- `go test ./web`有既有Windows权限用例失败：TestConnectionPersistenceAndRedaction要求Unix0600；未修改该无关测试。
- 9011 左侧本地 AI 工作台 → 检测 → 加载 ComfyUI；下载模板并导入，实际生成另行验收。
- 8188首页HTTP200，ComfyUI0.45.0、Torch2.14.0+cu130；LocalCosyVoice/LocalEchoMimic/Wan22节点均已加载。
- 输出/输入/临时/用户/日志位于 `.local/local-ai/`；启动命令见 docs/local-ai.md。浏览器截图 `.local/checks/local-ai-menu.png`。

## 决策
- 2026-12-03 用户确定独立菜单；复用现成工作流，暂与超级编导生产流程分开。
- 2026-12-04 食品主画面全屏，人物小窗32%短边，含边框包围盒约6.1%屏幕面积；禁止人物全屏开场。声音/人物沿用D:/康英.mp4参考。产品文案不虚构成分、价格和功效。
