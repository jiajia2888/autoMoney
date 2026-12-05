# 交接卡 — `keyword-pools`

- **一句话目标**：多关键词订阅；可配 like 阈值筛片；后台独立导入+转写；金句段写入绑定生产 IP 文案库
- **代码位置**：`HzTechGoBackService/service/keywordpool/`、`web/keyword_pool.go`、`HxTechPages` 关键词金句池页
- **当前状态**：`开发中`（当前该谁：开发方）

## 现在停在哪（3~5 行）

- 工人已通：搜页→like 过滤→`ImportDirect`→转写排队→pending 金句段入库；**每轮最多导入 1 条**
- 巡检间隔下限/默认改为 **10 分钟**；改间隔会清 `last_run_at`，下一 tick 即可跑
- 实测：俞敏洪已 PATCH `interval_minutes=10`；`go test ./service/keywordpool` ok；进程 9011 已重启
- 本机 Whisper 未就绪（`tools_ready=false`），文案库金句段仍卡环境

## 下一步

1. 本机补齐 Python/Whisper 后等一轮 tick，确认 `segments>0` 与文案库「金句·…」
2. 或喊 `收口：关键词池`（若接受「导入已证、转写待环境」）

## 怎么测

- `go test ./service/keywordpool -count=1`
- 桥接就绪：关键词金句池订阅 → 状态 searching/importing/idle，downloads/local 有新 mp4
- 转写就绪后：文案库出现分类 `金句·{关键词}` 的段

## 已拍板决策（≤ 10 条）

- 2026-12-04：`like_count` 可配阈值（默认 10000）
- 2026-12-04：内容池=绑生产 IP（A）；粒度=金句所在段
- 2026-12-04：下载=独立桥接导入，不走元宝；工人每轮最多导入 1 条（来一条处理一条）
- 2026-12-04：巡检间隔可调，下限/默认 10 分钟

## 复核结论

_尚未复核。_
