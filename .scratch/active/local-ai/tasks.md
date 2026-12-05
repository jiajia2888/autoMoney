# 任务清单 — 本地 AI 工作台

Shipped: no
Audit: none

- [x] 01 独立菜单、真实服务检测、原生 ComfyUI 与工作流模板入口。
  - 验证：9011真实在线接口online=true；浏览器模板下载与iframe canvas通过。
- [x] 02 仓库内启动脚本、启动 ComfyUI 并核验模型节点。
  - 验证：8188首页200；system_stats及object_info确认CosyVoice/EchoMimic/Wan节点，运行目录指定仓库内。
- [x] 03 前后端回归、浏览器验证及交接说明。
  - 验证：新增服务单测/vet/构建通过、前端63/63、check_local_ai_browser.py通过；web全量已有Windows0600权限失败见HANDOFF。
- [ ] 04 短文本配音、声音克隆、口播及 Wan 生成真实质量验收。
- [x] 05 食品IP样片：固定视频人声参考版音色头像，ComfyUI生成11.44秒配音/口播，复用VedioProject合成720×1280小窗/旁白两版。FFmpeg完整解码通过，四时点抽帧检查，小窗包围盒占6.04%屏幕；主观音色/口型效果待用户观看。产物`.local/local-ai/output/food-ip-demo`。
