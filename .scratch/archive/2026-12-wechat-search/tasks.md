# 任务清单 — `wechat-search`

Shipped: no
Audit: none
Closed: 2026-12-03（收口归档）

> **单包硬上限 ≤ 8 条任务。** 超过就先 `收口` 归档本阶段，再开 `wechat-search-v2`。
> 状态标记：`[ ]` 待办 · `[~]` 在做 · `[x]` 已验（必须附实测证据） · `[!]` 卡人/等拍板 · `[-]` 放弃

- [x] 01 诊断桥接 `clients=0`：`handleFinder=false` 后页面注册成功
  - 证据(2026-12-03)：clients=1 / search_ready；备份 `engineConfig-backups/20261203-172208-fixed/`
- [x] 02 真实搜索少量验收：一页/下一页/详情
  - 证据：探针「美食」ok；9011 49→99 条；`lastBuff` 兼容；单测通过
- [x] 03 选中作者加入现有监控
  - 证据：用户确认「可以选作者加入，打通过来」
- [x] 03b 产品拍板 A：先下载兼容，再选作品进购物车
  - 证据：用户回复「A」
- [x] 04 分享/下载路径与桥接作品标识兼容性核验
  - 验证：明确不兼容现有元宝/投手路径；独立导入边界
  - 证据：`scripts/wechat_bridge_download_compat.py` → numeric object id≠exportId；profile 有 signed media+decodeKey；yuanbao state=idle；结论 `independent_bridge_import`；桥接 `/api/queue` 可入队但本机 pending 未落盘
- [x] 04b 搜索按作品勾选 → 独立导入/下载落盘 → 加入购物车
  - 证据(2026-12-03)：`美食` 搜索后 `import-cart` object=`15067637828928085418` → `imported_video_ids:[1]`；文件 `.local/downloads/local/15067637828928085418.mp4` size=103199457 ftyp=isom；`cart_entries(video_id=1)` 有行；`videos.source=wx_search_import`；Pending 因已下载为空属预期
- [x] 05 端到端集成验收（整包 `HANDOFF.md` 怎么测）
  - 证据(2026-12-03)：`wechat_bridge_download_compat.py` → ok、conclusion=independent_bridge_import、yuanbao不兼容；`import-cart` 实测落盘 ftyp=isom + cart_entries；status clients=1 search/detail ready；`node --check wechat-search.js` 通过
