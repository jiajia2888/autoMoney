# 交接卡 — `wechat-search`

- **一句话目标**：打通本机视频号关键词搜索真实链路，并完成分页/详情/选作者入监控与选作品入车
- **代码位置**：本仓库 `HzTechGoBackService/service/wechatsearch/` 等；桥接 `.local/wx-bridge/`
- **当前状态**：`待收口`（任务全 `[x]`，等人口令 `收口：视频号搜索`）

## 现在停在哪（3~5 行）

- 搜索/翻页/详情、作者入监控、独立导入购物车均已实测通过
- 下载边界：搜索结果走桥接 `/api/video/play`；监控账号仍走元宝（不合并）
- 落盘：`.local/downloads/local/{object_id}.mp4`；账号 `local/wx_search_import`

## 下一步

1. 等人喊 `收口：视频号搜索`（沉淀 FEATURES + 归档）
2. v2 可选：账号/直播/商品分栏

## 怎么测

- `python scripts/wechat_bridge_download_compat.py` → `independent_bridge_import`
- 页面：关键词搜索 → 勾选 ≤3 作品 →「独立导入购物车」→ 本机/已下载可见

## 已拍板决策（≤ 10 条）

- 2026-12-03：A——先下载兼容，再选作品入车；分栏留 v2
- 2026-12-03：`independent_bridge_import`；禁止假映射 exportId
- 2026-12-03：不与元宝合并，按来源分流

## 复核结论

_尚未复核。_
