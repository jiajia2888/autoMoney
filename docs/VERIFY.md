# 怎么跑 & 怎么测

> 换电脑或换 Agent 拉下仓库后，照本文件把环境跑起来并做回归。详细历史见 `docs/handoff.md`。

## 本地启动

- 首次：`make migrate`（迁移必须显式执行，启动不做 AutoMigrate）；可选 `make seed` 导入历史样本；采集适配器环境 `make collector-setup`
- 元宝扫码浏览器：优先 `make yuanbao-browser-setup`（安装 Playwright Chromium）；Windows 开发机若下载失败，可改用本机已装的 Google Chrome（`yuanbao_login.py` 会自动回退 `channel=chrome`，仍用独立会话，不读日常 profile）
- 启动：`make run`，默认 http://127.0.0.1:9010
- 已知环境坑：本机可能继承 `HTTP_PROXY/HTTPS_PROXY`（Shadowrocket 127.0.0.1:1082），采集/外网接口失败先排查代理；config.json、.env 为本机配置不入库

## 核心回归命令

- 检查（gofmt / vet / 测试）：`make check`
- 本地 AI：`powershell -ExecutionPolicy Bypass -File scripts/windows_comfyui.ps1` 启动8188；`go test ./service/localai`；`.venv/Scripts/python.exe scripts/check_local_ai_browser.py` 检查9011菜单、真实在线/节点、模板及内嵌界面（不提交推理）。详见 [说明](local-ai.md)。
- 构建：`make build`
- 端到端主链路：启动后打开页面走一遍对应功能，接口返回 `{code,message,data}` 且 code=0；采集类必须用真实接口结果验证，不得以历史样本或导入成功代替

## 固定IP文案动画

稳定人物版：`.venv/Scripts/python.exe -m unittest discover -s scripts -p test_local_ip_presenter.py`及`-p test_ip_reanchor_worker.py`；`scripts/check_ip_production_integration_browser.py`检查真实生产线入口/携带文案/已保存参数，不提交推理。`scripts/check_ip_stable_render.py`复用本机已生成的30秒模型产物，真实执行生产渲染器的校色/Remotion/合成/完整解码，不等同于重新推理。运行依赖现有WSL cosyvoice/echomimic_v3环境及Windows OpenCV、FFmpeg、Remotion。

固定 IP 动画：首次在 `motion/` 执行 `npm install`。`go test ./service/localai ./web -run 'TestLocal|TestVideo|TestIP|TestAnimation'`；`node --check HxTechPages/assets/ip-video-batch.js`；`.venv/Scripts/python.exe -m unittest discover -s scripts -p test_local_ip_animation.py`。真实页面只读检查用 `scripts/check_ip_animation_browser.py`，仅明确需要新生成时加 `--submit`；`scripts/check_ip_animation_result.py` 检查本轮成片的完整解码/时长/抽帧/HTTP视频及页面播放。详见 [工作流](固定IP语义动画工作流.md)。

## 视频号关键词搜索（本机桥接）

- 桥接：工作区脚本 `scripts/windows_wechat_bridge.ps1`（Prepare/Start/Status）；API 默认 `127.0.0.1:2026`；令牌在数据库同目录 `wx-bridge/token`
- 本工作区服务常跑在 `http://127.0.0.1:9011`（以本机 `config.json` / `AUTOMONEY_ADDR` 为准；默认示例为 9010）
- 就绪检查：`GET /api/v1/wechat/search/status` 应 `search_ready`/`detail_ready` 为 true，且 `clients≥1`（`handleFinder=false` 后页面才易注册）
- 下载边界探测：`python scripts/wechat_bridge_download_compat.py` → 结论应为 `independent_bridge_import`（勿把桥接 id 当元宝 exportId）
- 页面回归：关键词搜索 → 下一页 → 核验详情 → 选作者入监控；逐条“＋ 选品”/勾选批量“加入购物车” → 刷新保留“✓ 已选品” → 查看购物车待下载 → 移除后返回搜索同步；下载成功后在视频号购物车“已下载”查看。
- 统一购物车回归：`go test ./service/wechatsearch ./service/download ./service/cart`；`go test ./web -run 'Test(WechatSearch|DownloadFilter|Cart|LocalMedia)'`；`node --test scripts/test_frontend.cjs`；`.venv/Scripts/python.exe scripts/check_wechat_search_browser.py`（隔离写入，含批量失败保留勾选、刷新恢复、购物车数量、移除和三档视口；不等同真实微信下载验收）。
- 单测：`go test ./service/wechatsearch ./web -run 'Test(PagesDedup|NoClient|Cancellation|BadPagination|MissingCounts|CorruptStorage|ClientLocal|WechatSearch)'`；`node --check HxTechPages/assets/wechat-search.js`
