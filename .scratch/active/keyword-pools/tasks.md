# 任务清单 — `keyword-pools`

Shipped: no
Audit: none

> **单包硬上限 ≤ 8 条任务。** 超过就先 `收口` 归档本阶段，再开 `keyword-pools-v2`。
> 状态标记：`[ ]` 待办 · `[~]` 在做 · `[x]` 已验（必须附实测证据） · `[!]` 卡人/等拍板 · `[-]` 放弃

- [x] 01 关键词订阅模型：多词、可配 like 阈值、绑定生产 IP、持久化
  - 证据(2026-12-04)：`go test ./service/keywordpool`；POST 美食 → IP「关键词-美食」
- [x] 02 后台工人：搜页→like 过滤→独立导入（限速）→转写排队
  - 证据(2026-12-04)：假桥接单测通过；实桥 `本轮完成：扫描 49，新导入 1`；文件 `.local/downloads/local/15067055956011583808.mp4`
- [x] 03 金句段切分与入库（父文案+子段；drain pending）
  - 证据：`TestKeywordSegments*` / `TestIngest*` / `TestDrainPendingIngestsSegments` 通过
- [x] 04 前端：多关键词订阅页
  - 证据：导航「关键词金句池」；API 列表可读
- [!] 05 端到端含转写金句段：本机 Whisper/`tools_ready` 未就绪，卡环境
  - 缺口：`POST /videos/2/transcript` → 503「本地转写环境不完整」；导入链路已证
