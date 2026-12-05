# 关键词搜索统一购物车

## 当前状态
- 代码：本仓库 HxTechPages/assets/wechat-search.js、service/wechatsearch、service/download。
- 用户要求：关键词搜索与视频发现统一使用选品、加入购物车和集中下载，避免复制框操作。
- 已确认：旧搜索入口直接下载再导入，本地来源账号未出现在视频号待下载购物车。
- 已实现：先保存搜索作品并加入待下载车；下载时按来源调用桥接，监控来源仍走原元宝链路。
- 页面支持逐条选品/取消、批量入车（分批200）、已下载跳过、刷新恢复、失败保留勾选、购物车导航与数量同步。
- 运行状态：9011仍运行旧后端。自动审批拒绝停止旧服务并替换程序，返回 blocked by policy；未重试被拒操作。9010未触及。
- 已构建 `HzTechGoBackService/bin/autoMoney-search-cart.exe`，手动更新脚本 `scripts/windows_update_search_cart.ps1` 带9011路径/任务检查、备份及启动失败回退。

## 下一步
1. 用户手动运行 `powershell -ExecutionPolicy Bypass -File D:\autoMoney\scripts\windows_update_search_cart.ps1`，然后刷新9011页面。
2. 更新后读取 `/api/v1/wechat/search/tasks/:task/cart` 核验真实服务版本；实际桥接视频下载仍需真人选择片源验收。

## 怎么测
- `go test ./service/wechatsearch ./service/download ./service/cart ./web`
- `node --check HxTechPages/assets/wechat-search.js`
- `node --test scripts/test_frontend.cjs`
- `.venv/Scripts/python.exe scripts/check_wechat_search_browser.py`：隔离结果测试入车、状态恢复、移除及导航；不得冒充真实微信下载成功。

## 验证证据（2026-12-04）
- `go test ./service/wechatsearch ./service/download ./service/cart` 全部通过。
- `go test ./web -run 'Test(WechatSearch|DownloadFilter|Cart|LocalMedia)'` 通过；覆盖搜索片源已下载归视频号且排除普通本地素材。
- `node --check`通过，`node --test scripts/test_frontend.cjs` 42/42通过。
- 隔离Chrome验收通过：单条/批量入车、刷新恢复、失败保留两条勾选、购物车数量/移除同步；1440/1100/390无溢出与页面错误。截图 `.local/checks/wechat-search-fixture.png`。
- 新增后端测试覆盖入车不触发桥接、未知作品拒绝、重复去重、无效IP、移除/已下载状态、作品作者身份检查、下载分流与失败重试。
- `go build -o bin/autoMoney-search-cart.exe .` 成功；手动更新脚本AST语法检查通过，未执行。
- web全包另有原有 `TestConnectionPersistenceAndRedaction` 因Windows POSIX权限语义失败，未改无关测试。

## 已拍板决策
- 2026-12-04：用户要求统一视频发现的购物车体验；搜索来源保持桥接独立下载，不映射投手exportId。
