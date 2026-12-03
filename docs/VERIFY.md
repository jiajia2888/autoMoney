# 怎么跑 & 怎么测

> 换电脑或换 Agent 拉下仓库后，照本文件把环境跑起来并做回归。详细历史见 `docs/handoff.md`。

## 本地启动

- 首次：`make migrate`（迁移必须显式执行，启动不做 AutoMigrate）；可选 `make seed` 导入历史样本；采集适配器环境 `make collector-setup`
- 启动：`make run`，默认 http://127.0.0.1:9010
- 已知环境坑：本机可能继承 `HTTP_PROXY/HTTPS_PROXY`（Shadowrocket 127.0.0.1:1082），采集/外网接口失败先排查代理；config.json、.env 为本机配置不入库

## 核心回归命令

- 检查（gofmt / vet / 测试）：`make check`
- 构建：`make build`
- 端到端主链路：启动后打开页面走一遍对应功能，接口返回 `{code,message,data}` 且 code=0；采集类必须用真实接口结果验证，不得以历史样本或导入成功代替
