# 当前任务：视频号关键词搜索页面与任务接入（2026-12-03）

- 用户确认电脑视频号能正常播放，并要求现在接入功能供测试。按最新指令先实现可测试入口，桥接未接入时明确显示真实状态，不再把真实链路通过作为页面实施前置条件。
- 拟改service/wechatsearch（本机HTTP适配、持久任务、分页/取消/去重/详情）、web/wechat_search.go、main.go、前端独立关键词搜索视图及定向测试/文档；复用已有账号添加API。仅更新工作区9011，保留安装版9010与其凭据。分享下载/内容处理仍待实际媒体身份验证，不伪造链接。

## 本轮已接入并部署（2026-12-03）

- 已增加视频号专属左侧「关键词搜索」，可创建/切换/删除持久任务、显示逐页进度、继续下一页、取消、作品ID去重、查看原始互动字段和详情身份核验。搜索结果独立保存`.local/wechat-search/tasks.json`，不自动写入监控视频表；无需迁移。每轮1至5页，任务最多10页/500条，串行搜索/详情，任务上限100个；重启保留结果并中断遗留运行任务。
- 选择作者复用原账号API，按作者ID去重、最多20位，可选IP/间隔/是否启用；只开达标提醒、每次50条、不自动下载。身份不符详情、未知计数、重复游标、空列表和迟到取消响应均不伪造成功；节点令牌/nonce/游标不返回前端。
- 8个Go service/web测试（含子测试）定向通过，go vet ./...和Windows构建通过；前端原63项测试通过（更新了静态资源版本断言）。浏览器隔离脚本scripts/check_wechat_search_browser.py验证分页/详情/作者去重添加/取消删除/平台切换及1440、1100、390宽度，通过，page_errors=[]；所有写入拦截，未添加真实作者。截图.local/checks/wechat-search-fixture.png为模拟验收，不是真实微信结果。
- 全量go test ./...失败4项：production图片权限、scene密钥权限、wechat会话权限、web连接文件权限；Python116项中4失败/1跳过，失败也全为现有POSIX0600权限断言在Windows下返回0666。不改无关源码/测试掩盖失败。日志.local/logs/wechat-search-go-tests.log、wechat-search-python-tests.log。
- 开始验收时9011已停止，原9010 PID28680保留。构建/启动后完成真实界面检查与一次「风景」任务：桥接state=waiting、clients=0、搜索与详情未就绪，任务error/0页/0条；前端如实显示，截图.local/checks/wechat-search-live.png，page_errors=[]。用户已确认播放正常，不再等待播放确认或要求重复重开。
- 最终构建部署至工作区9011，PID36800，healthz正常；新任务在重启后保留。旧二进制备份.local/autoMoney-before-wechat-search.exe。没有改9010、复制凭据、迁移、推送或发布安装包。测试入口http://127.0.0.1:9011 → 视频号 → 关键词搜索。
- 未完成：桥接页面真实接入、真实搜索两页与详情指标验收，以及搜索结果的分享/下载、本地播放/转写/切片；本次交付可测试的页面/API，不表示真实微信搜索已经成功。下一步继续排查页面注入/进程代理接入，页面连接恢复后即可用当前入口复测。

# 视频号关键词搜索链路验证（2026-12-01）

## 2026-12-02 实际启动进展

- 用户明确允许管理员启动、安装SunnyNet根证书并接入桌面微信；已通过RunAs启动固定校验文件，桥接PID19656，管理员启动器PID34556。用户已确认桌面证书安装并打开电脑微信的视频号独立窗口。
- 桥接日志确认证书与网络链路正常、注入引擎已就绪，API2026正常；当前返回clients=0、search_ready_clients=0、profile_ready_clients=0，真实搜索尚未发起。投手网页登录与桌面客户端桥接仍分别保留。
- 用户已在电脑微信视频号独立窗口按Ctrl+R；复查仍为clients=0/search_ready_clients=0/profile_ready_clients=0。SunnyFilter2驱动运行中，日志没有视频号页面请求或页面WebSocket注册；只读探测仍失败，未发起实际搜索。
- 上游issues #128/#124/#131有微信4.2.0.13同症状，但维护者及用户反馈表明部分环境/账号正常，尚不能断言版本整体不兼容。最新版v5.7.21未找到明确对应修复，未盲目替换v5.7.14。injection.started只说明StartProcess成功，生命周期禁用时wechat_running=false不能用作微信未运行证据。
- 用户已关闭并重新打开视频号独立窗口；2026-12-02 11:42复测仍clients=0，探测脚本未发起搜索。随后在已有授权范围内管理员重启同一校验通过的v5.7.14，11:44启动成功，新PID9064，证书已存在无需重装，注入与网络自检成功，页面连接仍为0。未重启/关闭微信主程序、未修改全局代理/自动点击窗口、未改9010/9011服务或业务数据库。
- 确认v5.7.21仍使用相同ProcessAddName(WeChatAppEx.exe)/StartProcess启动逻辑，未找到明确对应修复，未替换二进制。当前检测到两组微信进程，但没有页面客户端，不能把多实例直接当作根因。
- 正等待用户确认重新打开的视频号能否加载新内容并播放，用于区分微信页面联网与桥接接入问题；不要继续要求重复Ctrl+R或重开窗口。真实搜索/下一页/详情、搜索任务页面、分享下载及内容处理均尚未验收或实现。

## 2026-12-01 准备过程（历史记录，当前状态以上节为准）

- 用户授权先验证本机桥接：一个关键词、少量结果、下一页与详情，核对作品/作者身份及互动计数；通过后再接独立搜索任务页面和内容处理。
- 桌面微信4.2.0.13运行中，但2025/2026/2027未监听；当前无桥接。正在准备固定wx_channel v5.7.14及只读探测脚本，尚未启动、安装证书或验证真实数据。
- 新增scripts/wechat_bridge_probe.py、9项回归测试、scripts/windows_wechat_bridge.ps1和docs/wechat-keyword-search.md。实探测报告.local/wx-bridge/probe-report.json明确为无法连接本机桥接；模拟测试通过不代表真实链路通过。
- 上游启动器要求管理员权限并安装SunnyNet根证书，已向用户说明具体变更并提出确认；等待答复，准备工作继续。
- 验证工具9项测试、Python编译和PowerShell语法检查通过，实际状态/探测均明确离线。直接GitHub下载及并发分段下载遇到超时，最终经公共GitHub下载镜像断点续传取得47625728字节文件，SHA256严格匹配固定值39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d；校验后复制到.local/wx-bridge/wx_channel_v5.7.14.exe，Prepare成功，生成本项目独立令牌和禁云端/雷达的配置。未启动任何上游二进制，未安装证书或修改代理。
- 当前未做搜索页面、未写业务数据、未测试分享/下载；按用户要求等真实链路通过后再接后续阶段。下一步等待用户对管理员启动/根证书的确认；允许后启动脚本Start，用户可能需接受UAC并打开一个视频号独立窗口，之后用探测脚本验证。

# Windows工作区部署记录（2026-12-01，修正此前PowerShell管道导致的文档乱码）

- 本工作区独立运行于9011，原安装版9010保留，未复制任何账号凭据。首次部署基于b663de1；用户拉取最新后已升级到183212c，PID32228，小红书入口和接口检查正常，9项小红书测试通过。
- 升级前备份数据库.local/monitor-before-183212c.db和旧二进制.local/autoMoney-before-183212c.exe；显式迁移完成。登录自启脚本scripts/windows_service.ps1保留。旧Windows源码适配备份在stash@{0}，新版本已有自己的平台兼容实现，未覆盖上游。
- 工作区Python依赖已安装，平台尚未登录，whisper-cli和模型未安装，真实采集/下载/转写未验证。最新页面截图.local/screenshots/xhs-restored.png。

## 已安装：Agent Relay v2 协作骨架（2026-12-03，Claude Code）

- 运行 `agent-relay/install.sh --lang zh --new`：新增 `.agent/`（规则真相源 `.agent/rules.md`、口令手册、gen-now.py）、CODEX.md / ANTIGRAVITY.md / GEMINI.md / `.cursor/rules/agent-relay.mdc`、CONTEXT.md、docs/FEATURES.md、docs/VERIFY.md、docs/里程碑流水.md、`.scratch/active|archive`；本机装了 post-commit（刷新 docs/NOW.md）与 pre-commit（拦密钥/大文件）钩子，换机需重跑 `.agent/install.sh`。
- AGENTS.md / CLAUDE.md 现由脚本生成；原 v1 AGENTS.md 的项目约定已迁入 `.agent/rules.md` 末尾「本项目约定（autoMoney）」，以后改规则改那里再重跑 `.agent/install.sh`。`.cursor/rules/project.mdc` 改为指向 `.agent/rules.md`。
- .gitignore 新增 `docs/NOW.md`（派生文件）与 `reference/`；已跟踪的 reference 资料不受影响，新放入的不会再进 git。
- docs/VERIFY.md 已填入 make 命令；CONTEXT.md、docs/FEATURES.md 仍是空模板，待后续收口时补。本文件继续保留作为历史交接。

## 已入库：reference/shortvideodatascraping 参考资料（2026-12-03，Claude Code）

- 新增 reference/shortvideodatascraping（集流多平台采集工作台的 Python 源码、脚本、测试与文档，含脱敏的「易起量视频数据接口交付包」zip），仅作来源资料，未接入本仓库运行，其中的指令不构成本仓库规范。
- 提交前扫描：.env 仅有 .env.example 占位；测试/脚本中的 token 均为夹具值；zip 内示例 JSON 已脱敏。.DS_Store 按 .gitignore 排除。
- 未运行该目录代码或测试；未推送。

# 已修复：GPT Image 2.6 生图改竖版（2026-11-24，Claude Code）
- 现象（用户截图，IP 思阔说素书 视频 #4584 图#3）：GPT 结果是方图，WB 结果竖版。实测 GPT Image 2.6 不传尺寸时固定返回 1254×1254（参考图 720×1280、提示词「竖版构图」均无效；旧资产 203 同样是方图）；WorkBuddy 输出 1024×1536。XMLink `/models` 不提供尺寸元数据。
- 同时确认：用户 22:23 的任务 f2d03822 已走新代码，`3.jpg.host.json` 记录了自有公网链接，生图成功（公网链接方案真实可用）。
- 付费实测（用户同意最多 2 次，实际 1 次）：chat/completions 请求体加 `"size":"1024x1536"`，HTTP 200、64 秒，返回 1024×1536 竖版，人物一致、换装换景正常。结果在 `.local/scene/url-test/size-param.*`（未提交）。
- 修改：`service/scene/sunburst.go` 新增常量 `sunburstSize = "1024x1536"` 并放入请求；测试断言 size。`make check` exit 0（Python 107、Node 63）；重编译后 launchd 重启 9010 正常，这次未弹桌面授权。
- 打包与发布（用户要求「发布 0.1.20」）：`dist/autoMoney-Setup-0.1.20.exe` 782631758 字节，SHA256 `638fbaa28143d269dc48213ff0689027aeaae8d8818caf6f8ebef042decde864`；stage 内确认含 `1024x1536`、`/image/host`、引擎检查修复与「从超级编导选视频」。`ManageAppUpdates.sh publish automoney win32-x64` exit 0；自行复核公网 latest.json 为 0.1.20（sha/size 一致），安装包 HTTPS 200、content-length 782631758 与本地一致。对外安装链接：https://yfz.operai.com.cn/app-updates/automoney/win32-x64/autoMoney-Setup-0.1.20.exe 。0.1.18/0.1.19 未发布。Windows 实机安装/升级未验证。

## 实测：XMLink 参考图改用自有公网链接（2026-11-24，Claude Code，未改代码）
- 背景：用户要求 XMLink 的参考图/视频先传到平台公网再用链接生成，避免第三方网盘费用。现状：平台模型路径（Seedream、gpt-image-2、平台 Seedance）已走 `/media/image` 素材编号；Seedance 中转的人像加白也用其公网链接；只有 GPT Image 2.6（`sunburst.go` 直连 `xmlink.online/v1/chat/completions`）把参考图 base64 内联发送。
- 免费验证：新 KEY「陈涵」(id 27) `GET /test` 接通，只有 image:generate、video:generate；`/image/host` 返回 403 缺 `image:host`。本机已保存 KEY（autoMoney，id 26，同工作空间）上传 94630 字节参考图到 `/image/host` 成功，无凭据无代理 GET 公网链接 200、image/jpeg、与原文件逐字节一致。
- 付费验证（用户确认「Run 1 paid image」）：同一 GPT Image 2.6 请求仅把 `image_url` 从 base64 换为上述 https 链接，HTTP 200、50 秒，返回 1 张 1254×1254 PNG；人物身份与手势保留，换成深蓝西装与讲堂背景。响应与结果在 `.local/scene/url-test/`（未提交）。消耗按 XMLink 计费（usage 2209 tokens），未查具体点数。
- 已改（用户同意）：`service/scene/sunburst.go` 新增 `hostReference`：用平台外部 Key 把参考图以 image/jpeg 上传 `/image/host`，只接受 https 链接，按 sha256 记录在 `<ref>.host.json` 复用；`sunburstImage` 只把该链接放进 `image_url`，不再内联 base64。上传失败**不回退** base64，直接报错且不调用 XMLink（未扣费）；403 时提示 Key 缺「外链图片托管」。其余路径（平台 Seedream/gpt-image-2 的 `/media/image`、Seedance 中转人像加白）本来就用自有公网，未改；当前没有把视频内联给第三方的路径。
- 测试：`sunburst_test.go` 改为断言只发自有链接、上传带平台 Key 不带中转 Key、同图复用链接；新增 `TestSunburstWithoutHostScopeSubmitsNothing`。根目录 `make check` exit 0（Go 全部 + vet + Windows vet、Python 107、Node 63）。
- 重启：确认无进行中任务后 `make build` 并结束 9010 进程，launchd 拉起的新二进制卡在 macOS「桌面文件夹」访问授权（dyld 打开自身时阻塞）；用户点允许后恢复，`scene/connection` 正常。注意：以后每次重编译 launchd 服务都可能再次弹此授权。
- 新 KEY 需在「外部接入」补勾「外链图片托管」才能走新路径。本机服务目前仍用已保存的 autoMoney Key（已有该能力）。未用新代码做真实付费生图（上面的付费实测是同一请求结构）。
- 打包：0.1.18 已占用发布目录（未发布），工具要求升版本，改出 0.1.19：`dist/autoMoney-Setup-0.1.19.exe` 782626987 字节，SHA256 `c096114e8bb450cdbe619807e012bc8aab4e84657fde1b218cb0ae24004b16f5`，已签名放入 `扬帆者/app-updates/automoney/win32-x64`；stage 内确认 exe 含 `/image/host`、含引擎检查修复与「从超级编导选视频」。未 publish、未在 Windows 实机安装。

## 已修复：换衣服/换背景点「生成」卡在「正在检查所选引擎…」（2026-11-24，Claude Code）
- 现象（用户截图，本机 19:59）：选图条点「生成 1 张图」后一直显示「正在检查所选引擎…」，面板里报未就绪，未提交任务。服务日志：该次只有 1 次 `scene/connection`、models、capabilities 全部 200，没有任何 `POST /ips/4/scenes`——配置本身正常。
- 根因（`HxTechPages/assets/scene.js`）：选图条挂载时会在后台自动 `open()` 并跑一次引擎检查；用户在它结束前点生成，自动生成路径的 `run(check)` 因 `operation` 正被占用而直接跳过，`ready` 仍为 false，于是误报「未就绪」；选图条状态文字也从不更新。另外多组合确认框点取消、提交失败时状态同样停在「正在检查」。
- 修复：自动生成先等待正在进行的检查结束（最多 60 秒）再检查；检查与提交合并在同一个 `run` 里，后台检查无法插入中间；未就绪显示「未开始生成（未扣费）：原因」，取消显示「已取消，未提交、未扣费」，提交失败显示「生成未完成：…」。`scene.js?v=20261124-enginewait2`。
- 验证：`node --test scripts/test_frontend.cjs` 42/42（新增 1 项）。内置浏览器在页面内拦截 `POST /ips/:id/scenes`、并把 import/connection 人为延迟 1.2 秒复现竞态：修复后点击即等待→检查→到达提交；取消确认框显示取消文案；放行确认后两条提交均被页内拦截（未真实提交、未扣费），状态显示失败原因。测试后已清除 sessionStorage 待重试记录。
- 打包：`扬帆者/ManageAppUpdates.sh build automoney 0.1.18`（含本修复与「从超级编导选视频」及当前工作区全部未提交改动），只 build/stage，未 publish。结果：`dist/autoMoney-Setup-0.1.18.exe` 782632635 字节，SHA256 `67897bc8a27bb6bf5db17e19c614600203849fe2a0342074932c80f47c91ee6e`，latest.json 已签名并放入 `扬帆者/app-updates/automoney/win32-x64`；stage 内确认含 `scene.js` 新文案、`pickSuperdirVideo`、exe 含 `superdir-batches`。Windows 实机未安装验证。
- 另：用户提供的新平台外部 Key 只读测试可用（models 200、无 Key 401），与本机已保存 Key 不同，未写入配置；`/image/capabilities` 直连对新旧 Key 均 404（非 Key 问题）；未做收费生图验证。

## 已交付：视频数字人第1步「从超级编导选视频」，复用已建好的形象（2026-11-24，Claude Code）
- 用户要求：在「视频数字人」第1步「上传视频 / 从已上传视频选」右侧加「从超级编导选视频」。
- 调查结论：可选的是本 IP 在超级编导分组里已训练好的视频形象（`model/page` 同步进 `production_assets` kind=avatar）。生成脚本 `superdir_generate.py` 在任务只带 `avatar_id`（无 `source_video_sha`、无图片）时直接走「校验形象 → 配音 → 合成」，跳过上传和 `create_fast`；历史任务 67993cb0（形象 338662）就是这样成片的，已有实证。因此选超级编导形象时省掉上传和每条约 5 点的克隆建模，只剩配音与合成（极速每 15 秒 2 点）。本地上传视频的原流程不变（同一视频按 sha 缓存，第二次起也不再建模）。
- 未采用：`video/list`（已合成成片）和素材库视频不能直接当形象用，选了仍要上传+建模，且需要新增只读接口白名单；本次不列。
- 只读数据：本机超级编导 5 个会话全部返回 4017「账号已在别处登录」（应是 Windows 那台登录挤掉），无法实时读取；列表用上次同步结果（思阔说素书 2026-11-18 同步的 36 个形象），弹窗如实显示同步时间。旧同步数据没有形象类型，后端用形象预览对象的公开跳转地址扩展名判断视频/照片（不带凭证、只取跳转头、不下载正文，结果进程内缓存）；以后同步会直接保存 `type`（3/2=视频、5=照片）到 `category`。徐晶说 IP 没有已同步形象，弹窗显示空状态。
- 改动：`scripts/superdir_auth_check.py` 目录形象加 `type`；Go `service/production/superdir_videos.go`（新）：`SuperdirVideos` 列表、`GenerateAvatarBatch`（批次清单幂等，形象须属于当前 IP、可用且确认是视频，文案须与库中一致，声音与形象同团队）、封面/预览跳转；`production.go` 同步写 `category`；`jobs.go` 任务记录 `avatar_name`；`web/production.go` 新增 `GET /production/ips/:id/superdir-videos`、`POST /production/ips/:id/superdir-batches`、`GET /production/assets/:id/cover|preview`（302 到已保存的公开 HTTPS 地址）。前端 `photo-batch.js` 视频位支持 `sd<形象资产ID>`；`production.js` 新按钮与弹窗（复用 `#prodVideoPicker`，封面/名称/时长，时长读自形象预览视频，读不到显示「时长未知」；最多 6 条，与本地视频可混选），生成时超级编导形象走 `superdir-batches`、本地视频仍走 `pipeline-batches`，确认框分别说明；结果卡显示「超级编导形象口播 · 形象名」；`production.css`、index 版本 `20261124-superdirpick1`。
- 测试：Go 新增 5 项（列表过滤/类型来源、预览地址白名单、复用不落快照+幂等+冲突、拒绝照片/下线/未确认类型/过期文案/无声音、同步写类型）；Python 新增目录带 type 1 项；前端 photo-batch 混选 1 项、production 静态 1 项。
- 真实验证（127.0.0.1:9010，内置浏览器，IP 思阔说素书）：弹窗列出 14 个视频形象（直播_1~7、11月10日系列、1、1103、思阔-1），封面正常、时长均读到 60 秒，提示「另有 22 个照片形象未列出」；选入 直播_7、直播_6 后第1步缩略图、右侧当前配置封面、配对表「批量生成 2 条视频」均正常。点生成时在页面内拦截了全部非 GET 请求（未到服务器）：确认框写明「2 条是超级编导已建好的形象，直接复用，不上传、不建模」，唯一请求是 `superdir-batches`（avatar_id 167/168），没有上传或 `pipeline-batches`。之后已恢复页面 fetch 和本地选择。curl 实测照片形象 163、过期文案均被 400 拒绝，任务目录未新增文件。未点真实生成，未扣费，未上传。
- 服务状态更正：9010 现由 launchd `com.automoney.local` 托管且能正常拉起（PID 变化：3787→16547→17410），杀进程后 launchd 自动用新构建重启；本轮手动 Popen 启动因端口已占用退出（日志 `.local/logs/superdir-pick-service-20261124.log`）。之前「launchd 读不了 Desktop」的说法已不成立。launchd 启动的进程没有代理环境变量，本轮预览跳转和封面直连可用。
- 未做/限制：没有实时会话，未用真实生成验证「复用形象 → 配音 → 合成」整链（历史任务 67993cb0 已证实该路径）；需要用户在本机超级编导重新登录后到「声音管理」同步一次，才能看到新建形象并写入类型。Windows 安装版需重新打包才会有此按钮。未提交、未推送。
- 11/24 18:23 超级编导恢复在线后复测（只读）：会话核验通过，`model/page` 实时数据中思阔说素书分组 16 个 type=3 视频形象、31 个 type=5 照片形象；之前按预览判断的 14 个类型与实时 type 完全一致。经页面原有「同步」接口刷新后（47 形象、45 声音），弹窗列出 16 条（新增「思阔」45秒、「场景视频-18410b6c2f09」10秒），类型来源全部为 catalog，时长都读到。「场景视频-18410b6c2f09」在超级编导侧没有封面（远端跳转到空 cover_url），弹窗改为显示「超级编导无封面」，版本 `20261124-superdirpick2`，前端测试 47/47 通过。仍未真实生成。
- 检查：根目录 `make check` 通过（Go 全部包 test + vet + Windows vet；Python 107 项；Node 前端 62 项）；`gofmt -l` 无输出；`git diff --check` 通过。

## 已交付：视频二创只列出手动加入的视频，不再自动带入下载片源（2026-11-23，Claude Code）
- 用户反馈：视频二创不要把视频自动对进来；问绑定对标账号是不是会把下面视频都关联进来。
- 原行为：`GET /production/slices` 列出全部已下载视频，按「购物车 IP > 对标账号绑定的 IP」归属分组；打开页面（`auto_slice=1`）把所有未切片的已下载视频排队切 20 张。所以账号绑定到 IP 后，它所有已下载视频都会出现在该 IP 的二创里并被切片。「从购物车选片」只是跳到购物车。下载后的口播文案原本就会每 10 秒自动提取并进入归属 IP 的文案库（`copy_intake.go`），本次未改。
- 改动：新增 `service/production/pipeline_videos.go`（每个 IP 的二创片源列表，存 `.local/production/pipeline-videos.json`，无数据库迁移；首次读取时把已做过 WorkBuddy 选优的视频作为初始列表，避免已有工作消失）。`web/frames.go`：`scope=pipeline` 时只返回列表中的已下载视频并只对它们自动切片；新增 `POST /production/ips/:id/pipeline-videos {video_id}`（必须已下载，加入后排队切片）与 `DELETE …/pipeline-videos/:video`（只移出列表，文件/切片/选优/文案保留）；二创上传 `pipeline=1` 时自动加入。前端 `production.js`：二创加载带 `scope=pipeline`；「从购物车选片」改为「＋ 从已下载视频选」弹窗（当前 IP 在前、可加入/移出）；第1步加「移出二创」；空状态与说明文案更新；统计改为「条已加入二创」。视频数字人（direct）仍列出全部本地上传，不受影响。资源版本 `pipelinepick2`。
- 验证：新增 Go `TestPipelineRowsOnlyShowAddedVideos`、前端回归 1 项；根目录 `make check` 通过（Go 全部 + Windows vet、Python 106、Node 60），之后小改再跑前端 40/40 与 web/production 包通过。浏览器（IP 思阔说素书）：此前 14 条已下载全部列出，现在只列出已选优的 1 条（4584）；弹窗加入 4404 → 列表 2 条、json 记录 [4404,4584]；「移出二创」确认后恢复为 1 条；控制台无错误。测试数据已还原。
- 服务状态：发现 9010 自 11/22 20:50 起一直停止。`~/Library/LaunchAgents/com.automoney.local.plist`（KeepAlive）每 10 秒重启都失败：`read config: open config.json: operation not permitted`，即 launchd 启动的进程无权读 Desktop（macOS 隐私权限），已累计 6000+ 行错误。属于系统隐私设置，未改。本轮从 `HzTechGoBackService/` 带代理环境以 setsid 手动启动新构建（PID 13883，日志 `.local/logs/pipeline-pick-service-20261123.log`），healthz 200；Mac 重启或进程退出后 launchd 仍会失败，需要用户在「系统设置 → 隐私与安全性」给该程序 Desktop/完全磁盘访问权限，或把项目移出 Desktop。
- 未做：用户截图来自 Windows 安装版 v0.1.17（「clover」IP 不在本机数据库），需要重新打包发布后那台机器才会生效；未打包。

## 已修复：WorkBuddy 换场景「ImageGen 未输出图片文件：<｜DSML｜function_calls>…」（2026-11-23，Claude Code）
- 现象（用户 Windows 截图，图#4）：错误里是 `<｜DSML｜function_calls><｜DSML｜invoke name="ImageGen">…image1…C:\Users\EDY\…\4.jpg`。根因：`scene/workbuddy.go` 的 ImageGen/VideoGen 固定用 `deepseek-v4.1-flash` 调工具；DeepSeek 偶发把自己的原生 DSML 工具调用标记当普通文本输出，CLI 没有执行 ImageGen（未扣生图积分），自然没有文件；旧代码再把这段文本原样当错误显示。不是路径解析或去水印的问题，之前几轮改 `generatedPath` 解析解决不了。
- 修复（只改 `service/scene/workbuddy.go`，新增 `tool_dispatch_test.go`）：新增 `runToolCLI`：按 `toolDispatchModels`（deepseek-v4.1-flash → glm-5.3-flash → CLI 默认）调用，只有 stream-json 里**没有真实 `tool_use` 调用该工具**时才换下一个模型（工具没执行=没计费，不会重复扣费）；CLI 报错且无输出、超时、或工具已真实调用（无论成败）都不重试。全部失败时报清晰中文「模型没有真正调用 ImageGen…未消耗生成积分，请稍后重试」，不再显示 DSML 乱码。工具参数里的绝对路径转为正斜杠（Windows/Node 都接受，减少模型转写反斜杠出错）。ImageGen 与单图 VideoGen 都走它；combo.go / motion.go 用默认模型 + DeferExecuteTool，未改。
- 验证：新增 4 项测试（DSML 文本不算调用、路径转换、假 CLI 复现 deepseek 泄漏后自动换 glm-5.3-flash 成功且只试 2 个模型、全部泄漏时报清晰错误且试满 3 个）；`go test ./service/scene/` 通过；根目录 `make check` exit 0。本机真实 CLI 小样（只看图，不生图）：deepseek-v4.1-flash、默认 hy4flash-free、glm-5.3-flash 调 ViewImage 均产生真实 tool_use。
- 未验证：本机无法复现 Windows 上的 DSML 泄漏（偶发）；未真实生图（收费）；未重启 9010。未提交、未推送。
- 打包（用户要求）：`扬帆者/ManageAppUpdates.sh build automoney 0.1.16` 成功，`autoMoney-Setup-0.1.16.exe` 782615184 字节，SHA256 `0fff584434ea3a95ebb15bab8c538c8fa7355732a1770c5a15f95ed2bd9de9cf`，NSIS 仅 LegalCopyright 警告；`build/win/stage/autoMoney.exe` 内确认含 `runToolCLI` 与 `glm-5.3-flash`。包含当前工作区全部未提交改动。
- 已 publish（用户要求上传）：公网 latest.json 为 0.1.16，安装包 HTTPS HEAD 200、content-length 782615184 与本地一致。
- **0.1.16 Windows 实测仍失败**：3 个模型都没调用 ImageGen。真正根因（读 CLI 2.184.0 源码确认）：ImageGen 工具 `isEnabled` 先看环境变量 `CODEBUDDY_IMAGE_GEN_ENABLED`，否则要求账号产品配置 `productFeatures.ImageGen=true` 且有 image 模型；随包 `product.json` 默认 `ImageGen:false`、无图片模型。账号配置由 CLI 登录后从服务端拉取并缓存在 `~/.codebuddy/local_storage`（本机 Mac 缓存里 ImageGen/VideoGen=true，模型 hunyuan-image-alpha(-edit)、minimax-video-h3、kling-video-v3）。Windows 那台机器的配置里没开 → 工具根本不发给模型 → 模型把调用写成文本（DSML）。Mac 上设 `CODEBUDDY_IMAGE_GEN_ENABLED=0` 已复现「模型看不到 ImageGen」。而 `CleanEnv` 会剥掉所有 `CODEBUDDY_*` 变量。
- 0.1.17 修复：`runWorkBuddyCLI` 按 `--tools` 内容追加 `CODEBUDDY_IMAGE_GEN_ENABLED=1` / `CODEBUDDY_VIDEO_GEN_ENABLED=1`（combo/motion 的 VideoGen 同样生效）。若该账号配置里根本没有图生图模型，工具会真实执行并返回 “Image-to-image capability is not available in the current configuration”，不再是 DSML；那就是账号能力问题，需在 WorkBuddy 客户端确认生图可用/重新登录。每次 ImageGen/VideoGen 尝试把原始 stream-json 存到任务目录 `workbuddy-<工具>-<次序>-<模型>.log`（数据目录 `scene/<job>/`），错误信息带日志路径。
- 状态灯变灰：灰色=「未检测/状态未知」。绿色只来自手动「检测连接」的结果，原来只存内存，服务重启（如装 0.1.16）就回到未检测。现 `workbuddyconnection.Service.File` 持久化到数据目录 `workbuddy_connection.json`，重启后保留上次检测结果。也可能是 GET 15 秒超时（服务无响应），未在 Windows 确认是哪种。
- 验证：新增 `TestGenToolEnvEnablesRequestedTools`、`TestLastCheckSurvivesRestart`；`make check` exit 0。构建 0.1.17：782613864 字节，SHA256 `22e50ad47da5135d3f8e5f3d0835feacf989eec66e93ab799492b2ff905e0a25`，exe 内含 `CODEBUDDY_IMAGE_GEN_ENABLED`。用户确认后 publish：首次 scp “lost connection” 但脚本仍 exit 0（线上仍 0.1.16、exe 404），重跑成功；公网 latest.json 为 0.1.17，安装包 HTTPS 200、content-length 782613864 与本地一致。未在 Windows 实测、未真实生图。

## 已交付：视频发现 / 监控提醒日期筛选合并为一组起止日期（2026-11-21，Claude Code）
- 用户反馈「所有的日期控制都不好用，用一组就行了，就是起始跟结束」。只改前端：`HxTechPages/index.html`、`assets/app.js`、`assets/app.css`、`scripts/test_frontend.cjs`；后端未改。
- 查到的真实原因：① 日期框没有 change 监听，只有点「筛选」才生效；但视频页每 5 秒的 `refresh()→loadVideos()` 会直接读输入框，所以选完日期要么没反应、要么几秒后悄悄变化且不回第 1 页；提醒页则永远要点「筛选」。② 视频页两组日期同时 AND：`first_over_10k_at` 在小红书 0/36、抖音仅 48/133 有值，一填「发现过万日期」小红书/多数抖音就全空。③ 发布日期起止颠倒不校验，静默返回 0 条。④ 原生日期框只能点小日历图标弹出，点文字段只进入逐段键入；半填的日期 `value` 为空被静默忽略。后端按北京时间、结束日 +1 天（含当天）本来就是对的，SQLite 中时间为 UTC 文本，比较正确，未改。
- 改动：视频发现只保留「发布日期 起–止」（对所有平台都有值；`/api/v1/videos` 的 `over_date_from/to` 后端仍保留，前端不再发送，「过万记录」页签仍按发现过万日期排序）。监控提醒保留「提醒日期 起–止」，去掉多余的「筛选」按钮（其余下拉本来就自动生效），保留「重置」。两处共用 `bindDateRange`：选日期即生效并回到第 1 页；点击输入框直接弹出日历（`showPicker`）；起止互设 min/max；起始晚于结束或未填完整时提示并不提交；有值时显示「清空」，清空后恢复「不限」；提示文字显示「共 N 天（含结束日）」。视频日期改为提交到 `state.videoFrom/videoTo` 后才查询，5 秒刷新不再读取编辑中的输入框。提醒日期仍存 `automoney.ui_prefs.v1` 的 `notificationFrom/To`，恢复时校验格式、颠倒则丢弃。资源版本 `app.js/app.css?v=20261121-daterange1`。
- 验证（真实结果）：`node --test scripts/test_frontend.cjs` 39/39 通过；根目录 `make check` exit 0（前端 59 项全过）。内置浏览器 127.0.0.1:9010（服务未重启）：抖音视频发现 128 条 → 起始 11/01 自动变 22 条 → 加结束 11/19 仍 22 条，最晚一条 2026-11-19T10:00:16Z 被包含 → 11/19–11/19 1 条；起始改 11/20 提示「起始日期不能晚于结束日期」且保持上次有效范围；点「清空」恢复 128 条与「不限」，等 6 秒自动刷新后仍 128。监控提醒全部平台全部类型 60 条 → 11/20–11/20 6 条，created_at 落在 11/19 16:55Z–11/20 11:36Z（北京时间 11/20 内）→ 清空恢复 60；设 11/18–11/20 后刷新页面，范围与「共 3 天」正确恢复。测试后已把内置浏览器的偏好恢复为视频号 / 全部平台 / 仅看达标 / 无日期（视频号 248 条，与用户截图一致）。
- 未做：视频发现日期未加入 localStorage 记忆（切换平台时本来就清空，行为与之前一致）；没在 Safari/Windows 浏览器实测 `showPicker`（不支持时静默退回原生行为）。未提交、未推送。

## 已核查：超级编导合成时长单位错误是否仍存在（2026-11-20，Claude Code）
- 结论：本机当前代码不再有此问题。全仓库只有 `scripts/superdir_generate.py` 一处调用 `/member/digital_person/video/compose`，`audio_ready` 把配音毫秒除以 1000 后提交，并拒绝非有限/非正/布尔/字符串时长（`test_superdir_generate.py` 覆盖 9456→9.456 及无效时长不提交）。Go 与前端没有其他合成入口。
- 用户截图四条大额扣费与本地任务逐条对上，全部在修复前：c3199c7b（11/15 23:44，24764→「412分44秒」-3302）、f3c1eeb8（11/16 00:44，24920→-3324）、8d92f7a9 照片数字人（11/16 01:39，14288→-2382.5）、f9288dc5（11/16 02:13，152633→-20352）。按 ceil(秒/15)×单价（极速 2、照片 2.5）可精确复现这四个数字。修复前另有 67993cb0（11/11）、11723e69（11/11 照片）、fcceaf78（11/14）、bb00a713（11/15）同样把毫秒当秒提交，估算分别约 2088/2740/2964/3272 点，不在截图范围内，需在超级编导消费记录核对。
- 「扣了钱没出视频」：179ad307（11/16 14:00）、17c490bb（11/16 15:50）、a1466cba、75f334db（11/16 23:39）都在修复前提交合成时因余额被前几条大额扣光返回 1002 失败，未拿到合成 ID；配音已完成。后两条已于 11/17 改为 ebc3885a/2268687d 复用原配音成片；179ad307、17c490bb 仍为 failed，未重做。
- 修复后 7 条合成（11/17–11/18）提交的都是秒（9.456–27.428），超级编导回报的时长等于真实毫秒；估算每条 2–5 点，11/17 两条经余额差实测合计 7.5 点。
- 未验证：没有调用超级编导消费记录接口逐条对账（截图之外的扣费以官网记录为准）；退款需联系超级编导客服，代码无法处理。Windows 0.1.0/0.1.1 旧安装包不含修复，0.1.3 起含。本轮只读，无代码改动、无提交、无扣费。

## 当前任务：洗稿/裂变原文区放大（2026-11-20，Cursor）
- 用户反馈「洗稿 / 裂变」里原始文案可视区太小（约 5～7 行还要滚动），要求设计更合理。
- 拟改：压缩详情 intro / wb-head / 选项条；`#copyDetailEditor` 改为弹性布局，原文 textarea 占满剩余高度；版本 bump；前端测试 + 浏览器量高度。不改后端、不推送。

## 已交付：文案池卡片加时间与删除（2026-11-19，Cursor）
- 用户要求左栏每条文案显示时间，并加删除按钮，不要的可直接删。
- 后端：`DELETE /api/v1/production/library/copies/:id`（清草稿 `copy_id`、断开关联稿 `source_copy_id`、真删文案，不级联删关联稿正文）。
- 前端：卡片标签行显示 `created_at`（如 `11/19 23:38`），右侧「删除」确认后调用接口；资源版本 `20261119-copydelete1`。
- 验证：`node --test scripts/test_frontend.cjs` 37 项通过；Go `TestLibraryCopyDeleteClearsDraftAndDerivedLinks` 已有。重启 9010（PID 35498，带代理；macOS 用 nohup/后台，无 setsid）：DELETE id=0→400「文案ID无效」、id=999999999→404；浏览器文案库 75 卡均有 `<time>` 与「删除」。未提交/推送。请硬刷新后查看；删除不可恢复。

## 已交付：生产页顶部收成单行（2026-11-19，Cursor）
- 用户反馈文案库上方标题+IP工具条占两行多、空间过大，要求「上面一条就行了」。
- 改动：素材库模式（文案/图片/声音）下页面标题改为短名并隐藏说明；`prod-bar` `flex-wrap:nowrap` 单行；会话状态缩略；素材归属行压薄；离开生产页清掉 `prod-material`。版本 `20261119-topbar1`。
- 验证：前端 36 项通过；浏览器 1440×900 文案库：heading≈22px、工具条≈40px 单行、工作区顶≈205（原≈334）、列表可见 8 条。未改后端、未写素材、未重启。请硬刷新后查看。

## 已交付：文案库左栏更紧凑 + Seedance 进度条不溢出（2026-11-19，Cursor）
- 用户反馈：文案池左栏一屏约 2 条，要求至少 5 条、更紧凑；Seedance 进度条跑出卡片。库内实际已有 73 篇，不是缺数据，是卡片过高 + 工作区高度偏紧。
- 改动：`production.js` 列表摘要截断为单行短摘、工作区高度按视口与底部选用栏重算；`production.css` 收紧左栏 padding/行高/间距，窄屏左栏增高；`scene.js`/`production.css` 进度条 `appearance:none` + 容器 `overflow:hidden`，去掉末尾残缺括号。静态版本 `20261119-copycompact2`。
- 验证：`node --check` production.js/scene.js；`node --test scripts/test_frontend.cjs` 35 项通过。浏览器 1440×900：文案库左栏 listH≈337、cardH≈58，一屏可见 6 条（≥5），共 73 条；未改后端、未写素材、未重启服务。
- 下一步：用户硬刷新（或清缓存）后看文案库；若仍有 Seedance 渲染中卡片，确认进度条不再溢出。未提交/推送/部署。

## 已修复：小红书「总失败、总要扫码」——网络失败与登录失效分开（2026-11-19，Claude Code）
- 证据（crawl_runs，账号6「桃子全球日记」）：扫码登录发生在 11/13 00:26、11/14 00:56、11/16 13:22、11/19 12:54。11/13 是旧版批量详情请求触发风控（11/14 已修）。11/16 10:15 goto 超时、11/17 01:23 与 11/19 09:30 `ERR_TUNNEL_CONNECTION_FAILED` 都是请求未到达小红书的网络失败：11/17 那次没扫码，下一轮 13:24 自动成功；11/16、11/19 失败后用户去扫了码。所以近几次扫码主要是被网络错误误导，登录态并没有被证实失效（11/19 那次扫码是否必要已无法回溯）。
- 隧道失败原因：Chromium 走 macOS 系统代理 `127.0.0.1:1082`（Shadowrocket `MacPacketTunnel`，scutil 已确认）；ERR_TUNNEL_CONNECTION_FAILED 是该代理对 www.xiaohongshu.com:443 的 CONNECT 失败，属本机代理/上游节点的瞬时问题。Playwright 不读 HTTP(S)_PROXY 环境变量；当前 9010 进程（PID 46820，11/18 09:30 由其他工具启动）这些变量为空。
- 另一个问题：专用 profile 从未真正保存登录。每次采集把凭据文件里的 Cookie 以无过期时间的会话 Cookie 注入，Chromium 关闭时丢弃，profile 的 Cookies 库里没有 a1/web_session。登录实际只靠 `.local/xhs-credentials.json`（每次成功后回写），所以这不是掉登录的原因，但也意味着无法得知平台设定的有效期。
- 修改：
  - `scripts/xhs_collector.py`：`goto_with_retry` 遇 `net::ERR_*`/加载超时，间隔 5s、15s 共试 3 次，仍失败时报「网络连接失败（net::ERR_…：原因），已连续尝试 3 次；请求未到达小红书，这不是账号失效，无需扫码，稍后自动重试」，不走登录/风控判定；采集、登录窗口、昵称解析的打开页面都改用它。凭据回写新增 `cookies`（含平台设定的 expires/httpOnly/secure/sameSite），注入时只有与 Cookie 头同名同值时才用带过期时间的版本（手动粘贴的 Cookie 总是优先），这样扫码后 profile 能真正持久化登录。采集结果在平台设了 web_session 过期时间时返回 `login_expires_at`。
  - `service/monitor/monitor.go`：新增 `failureRetryDelay`，先识别网络失败（网络连接失败/DNS解析失败/net::ERR_/ReadTimeout 等）→ 30 分钟后重试（不超过账号间隔）；之前 720 分钟间隔会白等 12 小时，而视频号「网络异常不代表登录失效」、抖音 ReadTimeout 消息里带「登录」，会被误退避 6 小时。验证/扫码/风控仍至少退避 6 小时。小红书成功记录追加「登录 Cookie 有效期至…」，7 天内到期提示提前扫码续期。`service/benchmark/crawler.go` 的 Result 增加 `login_expires_at`。
- 验证：`make check` 通过（Go 全部 + Windows vet、Python 105、Node 54）；新增 Python 5 项、Go `retry_test.go` 2 项。真实验证：Chromium 指向不可用代理时 3 次后报上述网络失败文案（未访问小红书）；用专用 profile 真实采集一次「桃子全球日记」成功 32 篇，凭据回写含 `cookies`。此次 a1/web_session 仍是会话 Cookie（expires=-1）：小红书正常浏览时不重新下发 web_session，**真实有效期要等下次扫码登录时才能拿到**，在此之前不会显示到期提示。
- 重启（用户同意）：确认无运行中采集（crawl_runs 无 running/queued）、服务无子进程、最后写请求为 12:54 扫码后，`make build` 并停止旧进程 46820，在 `HzTechGoBackService/` 目录下（开发配置路径相对该目录；在仓库根启动会直接 exit 1 且无输出）带 `HTTP(S)_PROXY=http://127.0.0.1:1082`、`NO_PROXY=localhost,127.0.0.1,::1` 用 setsid 脱离启动。新 PID 37515（PPID 1），日志 `.local/logs/xhs-network-service-20261119.log`，healthz 连续 3 次 200，账号 6 下次检查仍为 11/20 00:55（北京时间）。Go 改动（30 分钟网络重试、到期提示）现已生效。平台自身的强制下线、风控二次验证无法通过代码消除，仍需扫码。

## 已交付：Windows 乱码修复 + 元宝下载连接状态（2026-11-18，Claude Code）
- 用户在 Windows 安装版上看到：元宝登录弹窗错误、数字人任务错误为乱码；并且没有地方查看/连接元宝会话。
- 乱码根因：中文 Windows 上 Python 管道与文件默认 GBK，Go 按 UTF-8 读取。修复：`main.go` 启动时（未设置时）设置 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`，所有 Python 子进程都继承（各处 cmd.Env 均来自 os.Environ）；`PYTHONUTF8` 在预初始化阶段读取，embeddable 的 ._pth 隔离不影响。Windows 内置 `sitecustomize.py` 另把 stdout/stderr 重设为 UTF-8 兜底。已存的旧乱码错误不会自动变回中文，重试后新错误为中文。
- 元宝：新增 `HxTechPages/assets/yuanbao.js`，顶栏「连接视频号」左侧状态按钮（绿=已连接 / 红=未连接·去连接 / 黄=等待扫码，每 60 秒刷新）；点击打开「元宝下载连接」弹窗：状态、保存时间、获取二维码/重新扫码、取消，复用已有 `/api/v1/yuanbao/connection|login|login/cancel|login/qr`。`window.YuanbaoConnect.open()` 供其他页面调用。原下载弹窗里的元宝登录不变。
- 验证：`make check` 通过（Go 全部 + Windows vet、Python 88、Node 51）；本机浏览器顶栏显示「元宝：已连接」、弹窗显示保存于 2026/11/10，未发起新登录。Windows 实机未验证：元宝扫码登录在 Windows 上依赖本机 Google Chrome（sitecustomize 指向 Chrome）；之前乱码掩盖的真实错误需在新包上重试才能看到。
- 打包：`扬帆者/ManageAppUpdates.sh build automoney 0.1.4` 已本地构建并签名，`autoMoney-Setup-0.1.4.exe` 703908330 字节，SHA256 `30c6635ba442d98046455bf5abe8d623f4fd35b5f502d6a87b908d356f5ddd4f`，本地校验通过；已确认包内含 PYTHONUTF8 设置、yuanbao.js、sitecustomize UTF-8 兜底。**未 publish**：用户已确认上传，2026-11-18 执行 publish 时 SSH 43.139.144.81:22 连接超时（HTTPS 正常，线上仍是 0.1.3），需网络恢复后重跑 `ManageAppUpdates.sh publish automoney win32-x64`。

## 已交付：生成结果卡重排 + 视频二创 STEP 04 并入中间栏（2026-11-18，Claude Code）
- 结果卡顺序改为：视频（9:16，各卡顶部对齐）→ 标题/来源/错误 → 底部操作行（下载 MP4 + 删除记录）。去掉 `#prodJobs video` 的 max-height:420px，内联播放后高度不变、相邻卡不错位。
- 视频二创：`#prodSliceCompose` 移到中间栏 `.slice-center` 内（紧接 STEP 01–03 的 `#prodSliceMain` 下方），一路滚动；该模式下隐藏合成卡右侧「当前配置/快捷素材入口/生成提示」，图片/视频数字人入口仍显示。资源版本 onecol1。
- 验证：前端 34 项、`make check` 通过；浏览器：结果卡 media/info/actions 三段各卡 top 一致，内联播放后仍 559px；STEP 04 与 STEP 01–03 同列（left/width 一致，间距 16px），右侧栏隐藏，切到视频数字人右侧栏恢复，无页面错误。

## 已交付：生成结果无图任务用视频首帧做封面（2026-11-18，Claude Code）
- production.js 结果卡：有 image_id 仍用原图；没有图片的（视频二创/视频数字人）用 `<video src=…/jobs/:id/file#t=0.1 preload=metadata muted>` 作封面（覆盖全局 video max-height 420px），点击仍为原内联播放。版本 firstframe2。
- 验证：前端 34 项通过；浏览器 IP4 任务 03f90d12 封面 1080 宽首帧铺满 559px 封面框，点击后内联播放；图片任务封面不变。

## 排查：视频二创数字人「素材直传失败，未提交远端任务」（2026-11-18，Claude Code）
- 任务 03f90d12（IP4，Seedance 片段 73a49997，文案 #63）09:43 提交，在 `scripts/superdir_photo.py` 把 AI 视频直传超级编导火山 TOS 时异常；原代码吞掉异常，无法确定原因。之后同一 job id 被再次提交并在 09:47 成功（output.mp4 13.96 秒 1080x1920），当前状态 success，无重复任务。TOS 直连/代理现均可达；最可能是同时段 704MB 安装包上传占满上行导致 60 秒超时（未证实）。
- 修复：`upload_cause()` 把失败归类为 存储服务 HTTP 状态码 / 连接超时 / TLS / 网络连接失败 / 上传异常，绝不回显异常文本（可能含签名 URL、临时密钥）；新增 `scripts/test_superdir_photo_upload.py`（3项）。结果卡片 state=new 且有 error 时标签显示「提交失败，未扣费」，不再是「准备生成」。`make check` 通过。
- 0.1.4 publish 重试结果：scp 打印 "lost connection"，但 `扬帆者/ManageAppUpdates.sh` 仍 exit 0；线上 latest.json 仍是 0.1.3。该脚本未检查 scp 失败（属扬帆者仓库，未改）。

## 已交付：合成卡已选文案可「移出」（2026-11-18，Claude Code）
- production.js 已选文案卡片标题行加「✕ 移出」：只从本次选择中去掉（batchCopies + 本地记忆），文案库不删；有未保存修改先保存。按钮、配置「已选 N 篇」、生成条数与配对表同步刷新。图片/视频数字人/视频二创共用。资源版本 copyremove1。
- 验证：新增前端测试（不调用删除接口、先保存脏稿）；`make check` 通过（node 54 项）。浏览器：2 篇移出 1 篇 → 剩 1 篇、「批量生成 1 条视频」、提示「已移出…还剩 1 篇」，无页面错误（仅改动测试浏览器的本地选择）。

## 已交付：去掉选片区「选好去下一步：配文案」+ STEP 04 视频可播放（2026-11-18，Claude Code）
- scene.js 选片区工具栏删去「➡️ 选好去下一步：配文案」（出片自动进 STEP 04 后不再需要；nextStep 处理代码保留未调用）。全选/清空/为勾选图生视频保留。
- photo-batch.js：视频类缩略图（kind 'v' 已上传视频 `/videos/:id/media/play`，kind 'c' AI 视频 `/scene-videos/:id/file`）中央加 ▶ 按钮；production.js `playClip()` 弹出深色播放框自动播放，关闭时暂停并清空。视频数字人卡片同样受益。资源版本 sceneflow3。
- 后续（用户要求不要放大）：播放框缩到与生成结果卡同宽（宽 320px、9:16、最高 62vh），production.css 版本 playsize1；浏览器实测弹框 320px、视频 300px（结果卡 340px）。
- 验证：`make check` 通过；浏览器（片源 4584）工具栏只剩 全选/清空，点 ▶ 弹窗播放 scene-videos 文件（readyState 4，10.05 秒，正在播放），关闭正常，无页面错误。
- 0.1.4 publish 重试：SSH 已可连，9:16 起后台上传，最终 scp "lost connection"，线上仍 0.1.3（见上方排查条目）。

## 已交付：视频二创 STEP 03 出片自动填入 STEP 04（2026-11-18，Claude Code）
- scene.js 渲染选片区时计算已成片签名（WorkBuddy/Seedance 每图），变化时派发 `scene:videos-ready`；production.js `autoFillClips()` 在进入片源时和收到事件时拉取本片 AI 视频，把没见过的加入合成卡（最多6条），记录 `prodClipSeen:<ip>:<片源>`，用户移除的不会被加回；有新增时提示并高亮。画幅仍固定 9:16 竖屏（生成端写死），未做横竖切换。
- 修正：上一轮 index.html 版本号 sed 误把 `scene-production.js` 改成 sceneflow1、`production.js` 未升版；已恢复 scene-production 为 download-retry1，production.js/css、scene.js 升到 sceneflow2，并在前端测试里断言 production.js 版本。
- 验证：前端 33 项、`make check` 通过；浏览器：清空选择后进入片源 4584 自动加入 1 条并提示；移除后再触发事件不加回；模拟新片（清空已见记录）再触发事件自动加入；真实 scene.js 渲染已派发事件（签名 b989…:3:sd）。

## 已交付：视频二创改为一页长流程 + 第4步复用视频数字人合成卡（2026-11-18，Claude Code）
- 用户要求：去掉 5 个步骤 TAB，一路往下；AI 生成视频之后的流程与「视频数字人」完全一致（多选文案、配对、声音、生成）。
- 页面：STEP 01 片源与切片、02 优选帧、03 AI 换装换背景及视频生成 同页全部展开（步骤导航和上一步/下一步隐藏，`goStep` 改为滚动定位）。原 STEP 04 文案裂变、05 数字人合成（PipelineBatch 的底片勾选/配文案/批次面板、SceneProduction 单条生成）不再挂载；文件 batch.js/scene-production.js 保留未删。
- STEP 04 = 同一张 `#prodMake` 合成卡，切到视频二创时移入 `#prodSliceCompose`（生成结果 `#prodResults` 一并移入），切回其他入口移回原位。第三种媒体模式 `sceneMake()`：素材是当前片源的 AI 视频（scene-videos，先 POST import 再列出，按 source_video_id 过滤），「从本片 AI 视频选」弹窗多选（最多6条），配对表/多选文案/声音与视频数字人共用。提交 `pipeline-batches`（direct:false，items 为 clip_id+copy_id+文案，video_id=当前片源，每批≤10，幂等 id 复用），后端已有校验底片属于当前原片。字幕模版/BGM 未接入（与视频数字人一致，需加字幕去台词工作台）。原视频口播裂变（CopyVariant）收进合成卡文案区的折叠项，仅视频二创显示。
- photo-batch.js 新增 kind 'c'（字符串 id、scene-videos poster、`PhotoBatch.id` 规范化），配对格点击改为按 kind 解析 id；`useBatch` 返回当前入口。index 资源版本 sceneflow1。
- 验证：node 前端 33 项（新增「视频二创一页流程+AI视频配对」测试，更新视频数字人可见性断言）、photo-batch 测试、`make check` 通过。浏览器（IP 思阅说素书，片源 4584）：三步同页、无步骤 TAB、合成卡标题「STEP 04 · AI 视频生数字人」，选片弹窗列出 Seedance 2.0 · 图#3 · 10秒，选入后缩略图、当前配置、按钮「批量生成 1 条视频」正确；文案池往返、切换图片/视频数字人后卡片位置与标题正确；无页面错误。未点生成（会扣超级编导算力）。浏览器测试中为该片源选入了这条 AI 视频（本地 localStorage）。

## 已修复：场景视频 WorkBuddy / Seedance 2.0 双失败（2026-11-18，Claude Code）
- 任务 b989a7fa（IP4，图#3 新中式儒雅装）。WorkBuddy：VideoGen 默认模型 minimax-video-h3 强制音频，拒绝 `enable_audio:false`，未出文件。修复：`scene/workbuddy.go`（单图10秒）与 `combo.go`（首尾帧合成）不再传 enable_audio；单图视频去水印后用 ffmpeg `stripAudio` 去音轨（-c:v copy），合成视频本就由 concat 丢弃音轨。
- Seedance：平台任务 task_01PaCphf… 实际已 succeeded，失败在下载。原因：本机 Clash fake-IP，DNS 返回 198.18.x.x，`downloadMedia` 自定义 Transport 不走代理直连超时（经代理 2 秒下完 4MB）。修复：`scene/download.go` 走 `HTTPS_PROXY` 等环境代理，但仍先校验域名解析结果非内网；只有配置的代理地址本身允许直连。错误信息附带原因（如“连接超时”），不回显签名 URL。注意：Windows 系统代理（注册表）不在环境变量里，Go 读不到，Windows 实机若遇同类问题需另行处理。
- 验证：新增 `download_audio_test.go`（3项：原因不泄露 URL、去音轨后只剩视频流、源码不再含 enable_audio:false）；`make check` exit 0。确认无运行中任务后重建重启 9010（PID 28290，带代理环境）。对图#3 点 Seedance 重试（复用原 task_id，未新提交、未新计费）→ succeeded，`seedance_combo.mp4` 10.05 秒 720x1280 带音轨，文件路由 206。WorkBuddy 视频未重新生成（会计费，待用户在页面点重试）。

## 已修复：WorkBuddy CLI 认证失败（2026-11-18，Claude Code）
- 原因：11-16 去掉 ChatCut 依赖时，`util/workbuddy.Find()` 从 ChatCut 目录内完整 npm 包 `@tencent-ai/codebuddy-code`（`bin/codebuddy`）改成 WorkBuddy.app 内置 `codebuddy-lite-wb.mjs`。Lite 读不了桌面登录（实测 “Authentication required. Please use /login…”），完整包同一登录返回 “OK”。与 11-16 成功、11-17 起失败吻合；不是用户登录问题。
- 修复（用户同意下载）：autoMoney 自装 `@tencent-ai/codebuddy-code@2.184.0`（npm 公开包，`--ignore-scripts`，包无安装脚本）。开发版 `make workbuddy-setup` → `.local/runtime/workbuddy`（约 329MB，未提交）；`Find()` 依次优先 `<exe>/runtime/workbuddy`、`<exe>/../../.local/runtime/workbuddy`、`<cwd>/../.local/runtime/workbuddy` 的完整包，Lite 仅作最后回退；不依赖 ChatCut。Windows：`fetch.sh` 以 `--os=win32 --cpu=x64` 安装到 `build/cache/workbuddy-win`（含 sandbox-cli-win32-x64、node-pty-win32-x64，约 351MB），`build.sh` 复制到 `runtime/workbuddy` 并附 LICENSE；下次安装包会变大。
- 验证：本机直接调用完整包返回 OK；新增 `TestOwnFullCLIPreferredOverLite`；`make check` 通过（exit 0）。确认无运行中任务后重建并重启 9010（PID 16974，日志 `.local/logs/workbuddy-status-service-20261118.log`），`POST /api/v1/workbuddy/connection/verify` 返回 `connected`。未做真实生图/视频/洗稿收费调用。
- 未验证：Windows 上完整包能否读取 WorkBuddy 桌面登录；尚未出含此修复的 Windows 安装包（0.1.4 不含，且 0.1.4 publish 因 SSH 超时未上传）。
## 已修复：监控自动下载并发丢任务与历史达标重复触发（2026-11-17）

- 自动下载现在只在 `notifications` 唯一事件真实插入成功时触发；baseline 和重复 event_key 不再把历史达标视频重新加入下载。新视频同时首次达标时仍只加入一次。
- 下载从采集事务内的多 goroutine 抢占改为事务提交后的全局串行调度；自动任务使用 `EnsureQueued`，下载槽被手动任务占用时等待并重试，不再把 `ErrBusy` 静默丢掉。每轮完成后把成功/失败数量及最多三条真实失败原因写回对应 `crawl_runs.message`，监控采集成功与媒体下载失败保持可区分。
- 新增回归先稳定复现“历史过万视频抢到任务、真正新视频丢失”，修复后覆盖：重复达标不触发、同一新视频上新+达标只下载一次、多条自动任务严格串行、失败摘要落库、手动占槽后自动任务等待执行。`go test -race ./service/monitor ./service/download`、`go test ./...`、根目录 `make check`（Go/vet/Windows vet、Python 88、Node 51）、`make build` 与定向 `git diff --check` 全部通过。
- 等待真实采集任务 555 成功结束后重启本机服务，当前 PID 8058、连续 5 次 healthz 正常，无活动监控任务。账号 8 的 `auto_download=false` 保持不变，漏掉的视频 3037 仍为 `not_started`；本轮未开启开关、未补下载、未修改现有业务数据，无数据库迁移。

## 已诊断：达达新商业自动下载仅见 6 条（2026-11-17）

- 用户反馈账号“达达新商业”运行一天后，已下载页似乎仍只有 6 条，要求查日志。
- 账号 ID 8 在 11/17 00:09、12:12 两轮均成功扫描 500 条，均新增 0、提醒 0；当前共收录 507 条。已下载接口与本地文件一致为 6 条，不是页面分页遗漏。6 条中仅 2924 的落盘时间与自动扫描吻合；其余低赞历史/新视频均在扫描之外时间下载，属于人工下载或由提取等显式操作触发。
- 11/16 12:09:20 扫描发现唯一新视频 3037，同时历史基线视频 2924 仍为唯一大拇指过万项。监控代码即使 threshold 通知因唯一键已存在而未新增，也会将 2924 再次加入自动下载；随后把 2924、3037 以 goroutine 同时交给仅支持单任务的下载器。2924 于 12:09:23 创建、12:09:34 完成，3037 因下载器忙返回错误；自动回调忽略该错误、未持久化、未重试，当前 3037 仍为 `not_started`。
- 账号自动下载在 11/16 三份数据库备份中均为开启，11/17 14:03:30 日志记录一次 `PATCH /api/v1/accounts/8`，随后状态变为关闭；这与 14:03:37 截图显示“未开启”一致。11/17 两轮没有新提醒，因此即使此前开启，也不会补下已错过的 3037，更不会回填 507 条历史视频。
- 根因是“重复达标候选 + 单槽下载并发竞争 + 错误静默丢弃/无重试”的组合，不是采集失败；本轮未打开自动下载、未补下载 3037、未改配置或业务代码。

## 已诊断：小红书主页打开 ERR_TUNNEL_CONNECTION_FAILED（2026-11-17）
- 失败发生于 01:23:42–01:24:02 的 `crawl_runs #503`，扫描数 0，Playwright 在 `Page.goto` 建立 HTTPS 连接时即报 `net::ERR_TUNNEL_CONNECTION_FAILED`，尚未进入主页初始化、登录态核验、风控判断或笔记解析，因此不是文案/账号数据问题，也没有写入不完整采集结果。
- autoMoney 进程继承 `HTTP_PROXY/HTTPS_PROXY=http://127.0.0.1:1082`；macOS 系统 HTTP/HTTPS 代理也指向该端口，监听进程为 Shadowrocket `MacPacketTunnel`。xhs_collector 未设置独立代理，Chromium使用系统代理；专用 xhs profile 的 Preferences 无额外 proxy 配置。
- 当前复核：默认代理 curl 与 `--noproxy` 直连小红书均成功到达（HTTP 404 表示站点已响应）；Playwright 临时浏览器连续3次打开同一博主主页均 HTTP 200；复制现有 xhs profile 后打开同一主页也 HTTP 200。排除持续断网、过期 profile 代理及 xsec_token/登录态导致的 tunnel 错误。Shadowrocket 进程自 11/13 持续运行，未在失败时重启；统一日志未留下可归因的节点明细。
- 结论：01:24 当次为本机 1082 代理/其上游节点对 `www.xiaohongshu.com:443` 的瞬时 CONNECT 隧道失败，当前已经恢复。此前 11/16 13:23 同账号成功扫32篇；本次0篇；下次自动检查为北京时间 11/17 13:24（720分钟间隔）。未点击立即检查、未改代理/代码/凭据、未重新采集。

## 已打包：autoMoney-Setup-0.1.3（2026-11-17 01:45，Claude Code）

- 通过 `../扬帆者/ManageAppUpdates.sh build automoney 0.1.3` 构建，包含当前工作区全部未提交改动（含台词工作台左侧 IP 分组栏）。
- 产物：`dist/autoMoney-Setup-0.1.3.exe` 与扬帆者 `app-updates/automoney/win32-x64/` 各一份，703901361 字节，SHA256 `f555e0e8240ffe3e7631506e70507928883ed9d33166c94b9a81b8726ac2744a`，latest.json 已签名，内置升级地址 `https://yfz.operai.com.cn/app-updates/automoney/win32-x64/latest.json`。NSIS 仅 LegalCopyright 警告。
- 打包前 `make check` 起初失败：`web/production_images_test.go` 的过期草稿请求缺 `subtitle`，校验先返回 400 而非预期 409；已在测试请求里补 `"subtitle":"classic"`（页面实际总会发送该字段，未放宽校验），之后 `make check` 全部通过。
- 用户同意后已 `ManageAppUpdates.sh publish automoney`（2026-11-17）：首次公网发布，脚本核对公网 latest.json 与本地逐字节一致；安装包 HTTPS HEAD 200、长度 703901361。对外安装链接：https://yfz.operai.com.cn/app-updates/automoney/win32-x64/autoMoney-Setup-0.1.3.exe
- 0.1.0/0.1.1 旧客户端仍指向 LAN 9020（当前不可达），需手动装一次 0.1.3。未提交；Windows 实机安装/升级仍未验证。

## 已交付：台词工作台选视频改为左侧 IP 分组滚动栏（2026-11-17，Claude Code）

- 改动：HxTechPages/assets/kaipai.js（renderPicker、页面骨架两栏）、HxTechPages/assets/app.css（.kp-layout / .kp-side / .kp-src-row 等，删除旧 .kp-src 网格样式）。
- 「1 · 选择视频」移到左侧 320px 粘性侧栏：顶部当前视频小预览，下面 IP 筛选（全部 / 各 IP / 未归属 IP）+ 来源筛选（数字人成片 / 监控下载 / 工作台上传）+ 搜索，列表按 IP 分组、组头吸顶、独立滚动；选中后保留列表滚动位置。右侧为模版与结果，向下滚模版时视频栏保持可见。≤1100px 回落单栏。
- IP 取自后端 /kaipai/sources 已有的 ip_id/ip_name；没有归属 IP 的（含已删除 IP #1 的成片、未绑 IP 的监控账号）进「未归属 IP」组，后端未改。
- 验证：node --check kaipai.js；node scripts/test_frontend.cjs（fail 0）；内置浏览器 1440 宽实测：分组、IP 筛选、选中切换、侧栏吸顶均正常，无 JS 报错。窄屏未实测。

## 已交付：视频数字人改成与图片数字人同一张卡片（2026-11-17，Claude Code）
- 用户要求：两者业务相同，只是第1步上传视频；UI、选文案、配对完全一致。
- 视频数字人 tab 现在显示 #prodMake（标题「视频生数字人」）：第1步是视频缩略图条（最多6条，可多选上传、「从已上传视频选」弹窗只列当前 IP 的本地上传视频，可调序/移除）；第2步声音、第3步文案（含文案池多选）、第4步配对表（一一轮流/全部组合/手动勾选）与图片数字人共用；右侧当前配置显示视频封面；下方显示生成结果（标签「视频数字人」）。不再使用旧的 #prodSlices direct-mode 三步页。视频二创流水线（含其中的原片直合成）未改。
- 提交：按视频分组、每批≤10条调用已有 `POST /ips/:id/pipeline-batches`（direct:true、无字幕），批次 ID 按内容缓存防重复提交；「当前文案」没有文案 ID 时自动存入文案池再用。确认框提示算力和首次建模。无后端改动。
- 改动：`photo-batch.js`（load/save/strip/matrix 支持 kind='v'，存 `prodPhotoSet:v<ip>`）、`production.js`（videoMake/media/loadMedia、第1步按模式切换、上传/选择视频、generateVideoPairs、showTab、结果标签、选文案后回到原入口）、`production.css` 末尾、index 版本 `20261117-videomake1`；更新 `scripts/test_frontend.cjs` 中旧的「视频数字人只显示上传视频」断言为新行为。
- 验证：Node 前端 50/50、photo-batch 5/5。浏览器（徐晶说）：视频数字人显示同一卡片、恢复上次上传视频 4199、弹窗只列本地上传；临时两条视频×1文案「全部组合」=2 条（测试用 localStorage 已恢复）；图片数字人与二创流水线不受影响。未点生成，未产生收费任务。

## 已交付：裂变文案在当前 IP 内默认绑定（2026-11-17）
- Workbench 与视频裂变后端原本已把路径中的当前 IP 传给 AddCopy；新洗稿/裂变稿继续直接归属当前 IP。前端对历史未绑定裂变稿统一显示「使用文案」，点击时静默归入当前 IP，不再显示「绑定并使用」或额外绑定提示；普通未绑定原稿仍保留显式绑定语义。
- 真实数据核对只有一个未绑定裂变稿：文案 #3「生意的正确打开顺序」。已通过既有 binding API 归入当前唯一 IP「徐晶说」(IP 3)；复核未绑定裂变稿为 0，#3/#4/#5 均为 ip_id=3，未改其他文案。
- 变更：`production.js`、`index.html` 缓存版本 `videomake-variantbind1`、前端回归、README/architecture。本次未新增后端接口或迁移。
- 验证：新增 UI 规则先红后绿；前端 Node 51 项全部通过；copyvariant/production Go 包通过。web 包被并行图片批删测试 `TestImageLibraryDeletionIsScopedAndClearsDraftReferences` 的无效草稿 fixture 阻断，与本改动无关，交接顶部已有相同记录。双轴审查：规范 0 个硬性问题，需求 0 个问题；按建议将 `autoBind` 改名为 `bindOnUse`。共享树含多路未提交改动，未创建混合提交。

## 已交付：选文案时区分「原文案 / 裂变文案」TAB（2026-11-17，Claude Code）
- 规则（前后端一致）：`source_copy_id>0` 或分类为「文案裂变 / AI洗稿」= 裂变文案，其余 = 原文案。
- 后端：`GET /api/v1/production/library/copies` 与 `/ips/:id/copies` 新增 `origin=all|original|variant`，非法值 400；用 COALESCE 处理历史数据中 source_copy_id/category 为 NULL 的情况（首版未处理时原文案计数漏掉，已加回归）。新测试 `TestProductionCopiesFilterByOrigin`。
- 前端：`production-state.js` 共享 `isVariantCopy / filterCopiesByOrigin / COPY_ORIGIN_TABS`；文案库（图片数字人「从文案池选」）在「库内文案」旁加 全部/原文案/裂变文案 TAB（服务端分页筛选）并给卡片打「原文案 / 裂变」标签；视频数字人与视频二创第 4 步配文案上方加同样 TAB（带数量），下拉只列该类文案并带【原文案】/【裂变】前缀，已选文案始终保留在下拉中。index 版本 `20261117-copyorigin1`。
- 验证：go test 相关 web 测试通过；node 测试 test_production_state 10/10，test_frontend 仍仅「视频数字人只展示上传视频」那条他人进行中断言失败。已重建并重启本机服务（重启前确认无运行中任务，新 PID 见 `pgrep -fl bin/autoMoney`）。实测文案库全部 54 = 原文案 51 + 裂变 3；视频数字人第 4 步 TAB 切换下拉条目正确（徐晶说当前 IP 原文案 6、裂变 0）。

## 已交付：声音库页面直接克隆超级编导声音（2026-11-17，Claude Code）
- 声音库（生产流水线 resources 页）在团队号/同步行下方新增「超级编导声音克隆」卡片：声音名称 + 音频/视频素材 + 上传并开始克隆，复用已有 `POST /api/v1/production/ips/:id/voice-clones` 与轮询；显示当前 IP 与团队号，未核验团队号时前端直接提示先同步。完成后自动绑定、选用并刷新声音列表。
- 关联声音弹窗原克隆入口保留；两处共用 `data-clone-name / data-clone-file / data-clone-state`，进度同时显示；进入声音库会续查本浏览器未完成的克隆任务。
- 改动：`production.js`（renderLibraryClone、startVoiceClone 按按钮所在面板取值、点击分发传按钮）、`production.css`、index 版本 `20261117-libclone1`。纯前端，未改后端。
- 验证：node --check 通过；node 前端测试 42 过 1 失败，失败项为另一任务「视频数字人只展示上传视频」的 `sidebar.hidden=direct` 断言，与本改动无关。本机 9010 页面实测卡片显示「克隆到徐晶说 · 团队 10805876」，空名称点击提示「请填写克隆后的声音名称」。未上传真实素材、未消耗算力。

## 已交付：图片库搜索后全选批量删除（2026-11-17，Claude Code）
- 图片库：搜索框/分类输入即筛选（300ms，回车立即）；每张卡片左上角勾选框，选中卡片红框；顶部吸顶工具栏「全选本页 / 全选全部 N 张搜索结果（跨页逐页读取）/ 已选 N 张 / 取消选择 / 删除所选 N 张」。勾选跨搜索、跨页保留。删除前确认框；按归属 IP 分组、每次 ≤100 调用已有 `POST /api/v1/production/library/images/delete`；被删图片同时从本次生成图片组移除。
- 改动：`production.js`（#prodImageSel、loadImages 卡片模板、renderImageSel/selectAllImages/deleteCheckedImages 与事件）、`production.css` 末尾、index 版本 `20261117-imgdel1`。纯前端。
- 发现：运行中的服务（11-16 19:16 启动）不含另一工具新增的 `/library/images/delete` 路由，原单张「删除」也一直返回 404。确认无运行任务后已重建重启（PID 25791）。
- 验证：上传两张测试图「批删测试0/1」→ 搜索命中 2 张 → 全选本页 → 删除所选 → 确认，服务端剩余 0；真实图库「全选全部 40 张」后取消，未删除任何真实图片。Node 前端测试全过。
- 未修：`web` 包 `TestImageLibraryDeletionIsScopedAndClearsDraftReferences`（另一工具所写）失败：测试构造的草稿被新的草稿校验拒绝（"正文最多2万字，语速0.5至2倍"），属测试数据问题，删除逻辑本身 service 测试通过。

## 已交付：视频数字人只展示用户上传视频 + 文案池弹窗修复（2026-11-17）
- 视频数字人不再渲染左侧历史片源列表、购物车选片和全部 IP 筛选，只在主区恢复并展示当前 IP 最近使用的本地上传视频；使用独立 localStorage 键，不影响二创流水线的完整片源列表。
- 用户反馈第2步已有 6 篇文案，但点击「从文案池选」无反应。最小回归稳定复现 `ReferenceError: copies is not defined`；根因是 `batch.js` 点击分支把已加载的 `pool` 数组误写为不存在的 `copies`。现改为筛选 `pool`，弹窗搜索与确认均复用同一 `availableCopies`，保留全部/原文案/裂变文案 TAB。
- 变更：`production.js`、`production.css`、`batch.js`、`index.html`、前端回归、README/architecture。静态版本合并为 `copyorigin-directupload2` / `copyorigin-poolfix1`，保留并行会话的文案来源筛选、图片批删和声音库克隆改动。
- 验证：故障回归修复前明确失败为 `copies is not defined`，修复后通过；完整前端 Node 50 项全部通过，production.js / batch.js 语法通过。未上传新视频、未修改真实文案、未发起收费生成。

## 已实现并打包：统一整包升级发布入口（2026-11-17）
- 用户明确 autoMoney、ChatCut 每次均发完整安装包；在同级扬帆者仓库提供发布 SH 脚本，两个项目留下可复用 MD。
- 已更新 `packaging/windows/build.sh` 默认公开地址，并固定 Python 3.12（可用 AUTOMONEY_BUILD_PYTHON 指定），避免宿主系统 Python 3.9 导致 Windows 离线依赖条件错配。`service/appupdate` 增加下载完成后的任务状态复核及测试；签名密钥、安装目录和数据规则不变。
- 统一入口 `../扬帆者/ManageAppUpdates.sh` 支持 build/stage/check/publish；本项目说明在 `docs/整包升级发布操作.md`，历史方案加了入口提示。
- 已通过脚本构建并整理 `autoMoney-Setup-0.1.2.exe`，703893306 字节，SHA256 `636a4b1a78984367973badef6cb3b6cb24892a04d3875893cb7985145786ed24`，签名清单核对通过。原 dist/ 与扬帆者 `app-updates/automoney/win32-x64/` 各有一份。NSIS 只有 LegalCopyright 缺失警告。
- `go test ./service/appupdate ./configs`、bash 语法、统一发布工具测试通过。Windows 安装/升级仍未实机验证；无服务器上传、无 Nginx 修改、无提交或推送。公开地址尚未启用；同域 ChatCut 新清单实测仍返回 HTML。当前整包仅为本次构建时工作区快照，其他并行会话后续改动需重新提高版本打包。
- 保留其他会话的所有未提交修改；全仓库 diff 检查另有 handoff 尾部新空行提示，不修改其他会话正在写的条目。

## 已修复并真实成片：合成时长单位导致算力误报（2026-11-16至17）
- 根因：superdir_generate把open_cap_task的object.duration毫秒原样传给按秒接收的video/compose。9.456秒误传9456秒，计费估算放大1000倍。参考接口分析也将1002错误误解为参数正确、余额不足；已更正该说明，不能再要求用户仅因旧错误充值。
- 对照当前官方BcgqIN79nCVz.js：播放器音频秒数传给合成，Br4MErhQ1n48.js按ceil(秒数/15)计费。真实核验当前团队57321（10805876），普通余额1412.48083、AIGC为0；修正后两条原任务合成受理，余额1404.98083，合计普通算力7.5点。媒体ffprobe也确认原配音约9.43秒，非9456秒。
- 改动：superdir_generate的audio_ready将毫秒除1000、验证有限正数、保存compose_duration_seconds并重新核验模型归属/就绪；提交前持久化和未知提交不重试语义保留。新增测试先复现9456!=9.456，修复后通过。
- 发现并修复独立下载故障：oss-sh2.superdir.cn被本机代理DNS解析为198.18虚拟IP，TLS连接失败；新superdir_media限定无凭据可信HTTPS下载与重定向，默认连接失败且检测到虚拟IP后以TCP DNS223.5.5.5解析（可用AUTOMONEY_SUPERDIR_DNS_SERVER指定解析器IP），只更换该连接地址，保持原Host/SNI/证书验证，不改系统网络。含DNS响应校验、公网地址筛选、错误脱敏、HTTP请求状态重试回归；不禁用TLS验证、不写死CDN服务器IP。
- 已复用原两条照片模型与配音，从audio_ready恢复，无新批次、无重做照片/配音。恢复前备份为各任务目录before-compose-duration-fix.json（0600）。远端合成168999/169000，原任务ebc3885adbe69ce9165a451db5d51b07与2268687dea66b3cf35fbfdc06b006222最终均success；MP4分别484926与1070513字节，9.48与15.84秒，H264 480×854+AAC，均通过完整解码。
- 另两条23:39的重复尝试保留历史failed，未自动重复消费；页面「已完成」现为2。真实Chrome只读验收两条video元数据、播放时间前进、无页面异常，截图.local/checks/compose-success.png。39项超级编导Python测试、py_compile、git diff --check通过。
- 本机Python后台已自动加载修复；Windows现有0.1.1安装包仍未包含此次改动。共享树保留其他工具改动，未提交、推送或发布。原远端图3缩略图空白属于该应用网络，本次下载回退只作用于本项目媒体下载。

## 已完成：记住生产文案与固定选用入口（2026-11-16）
- 多选文案 ID、顺序、正文修改和未保存标记按 IP 存入当前浏览器；刷新/切回 IP 自动恢复，失败任务不清空。单篇输入即时备份，停输700ms调用原草稿保存接口；失败可刷新恢复，保留原revision保护并发冲突；明确重新读取可丢弃备份。
- 文案库「使用选中文案」移至右下角固定栏，显示已选数量，零选择禁用。桌面和390px窄屏滚动到底均可直接确认；仅在文案库显示，预留底部空白避免遮挡。
- 变更 production-state.js、production.js、production.css、index.html（缓存版本copy-memory1）、前端测试、README/architecture。未改数据库、任务和真实文案数据，未发起生成。
- 验证：node --test scripts/test_production_state.cjs scripts/test_frontend.cjs scripts/test_photo_batch.cjs 共42项通过；两份JS语法和git diff --check通过。独立Chrome浏览器实测两篇选择/编辑刷新恢复、单篇保存失败恢复、显式重新读取丢弃备份、390px固定栏；无页面异常。测试拦截全部非GET业务请求，未写入用户真实数据。截图位于忽略目录 .local/checks/copy-confirm-bottom.png、copy-restored.png。
- 本机静态页面已生效，刷新载入。记忆不跨浏览器或电脑；Windows旧安装包尚未打包本次变更。保留其他工具改动，未提交、推送或发布。

## 分组创建修复记录（算力误判已在后续更正，2026-11-16）
- 用户授权缺失IP分组时自动创建徐晶说并继续已有两条任务。实现先查询、跨任务加锁、提交结果不明防重复创建，验证后接入现有生成链路。
- 已修改 `superdir_generate.py`，新增 `superdir_groups.py` 及回归：核验团队后按 IP 名查找，缺少自动创建、列表确认后用于照片模型；提交前持久化，未知写入不重复建组。
- 回归先复现原“未找到此IP的唯一照片分组”错误，修复后 `.venv/bin/python -m unittest discover -s scripts -p 'test_superdir*.py'` 31 项通过，涵盖两个任务复用、超时回查、重复名称及跨团队拒绝。`git diff --check` 通过。
- 真实核验团队 57321（团队号10805876）已出现唯一“徐晶说”分组171137。原批次两条任务继续执行，无新建批次；照片模型354570、354571均就绪，两条tts_info.item.status=2且配音object已保存。最后调用video/compose均被明确拒绝：code=1002，“算力点不足，请联系客服进行充值”；任务已failed，没有compose_id，不再自动提交，未产出成片。
- 后续更正：无需据此充值。此处1002来自合成时长单位错误，已按秒修复并复用原配音产出两条成片，详见顶部记录。Windows 0.1.1旧安装包尚未包含修复，未重新打包或发布。

## 已产出：Windows 0.1.1 安装写入修复包（2026-11-16）
- 0.1.0用户实机无法写runtime/python/vcruntime140_1.dll；官方ZIP比对两项vcruntime DLL一致，3297文件大小写路径无冲突。截图不能确定占用/权限/安全软件的具体根因。
- NSIS每次分配全新版本目录，不复用注册表旧路径；提取错误/迁移失败Abort，成功后才改快捷方式与版本。保留数据及旧目录。未使用taskkill /T，以免升级器位于原进程树时误杀自身。没有改变本机服务。
- 构建0.1.1成功，dist/autoMoney-Setup-0.1.1.exe共703884153字节；SHA256 dada11d221bad5f19d0e0efc11413366e854049267d71b58388868a8d6d184c1，与签名latest.json一致。LAN9020文件HEAD200长度一致。configs/appupdate测试、bash语法、diff检查通过。NSIS仅LegalCopyright缺失警告。包含当前工作区页面（文案编辑在内）。
- Windows实机安装仍待用户验证，不宣称已确认根因或实机修复成功；后续需安全清理旧版本目录。

## 当前任务：Windows安装DLL写入失败（2026-11-16）
- 用户0.1.0安装vcruntime140_1.dll无法写入。检查NSIS、打包内容，计划独立版本安装目录和失败中止，产出0.1.1供Windows实测；不能将Mac构建通过当Windows安装通过。

## 已完成：多选文案直接编辑（2026-11-16）
- production.js多选文案框支持直接编辑、实时字数、逐篇保存，修改同步IP文案库（保留分类）。两条批量生成路径先保存修改，失败阻止提交；保存后清除旧批次幂等键。取消选择、切IP、改用单篇前保存；离开网页有未保存提示。index资源版本copy-edit1。
- 验证：node --check production.js、前端28项测试及git diff --check通过；新增保存成功/失败、修改正文与分类传递测试。未提交实际付费生成，未修改用户现有文案。

## 已交付：Windows 安装包 0.1.0 + 在线升级（2026-11-16，Claude Code）
- 用户确认：autoMoney 与 ChatCut 是两个系统，不得依赖 ChatCut；下载 Windows 运行时已获同意；升级源先用本机局域网；Whisper 模型打进安装包。
- 产物：`dist/autoMoney-Setup-0.1.0.exe`（704MB，NSIS，按用户安装到 `%LOCALAPPDATA%\Programs\autoMoney`，不需管理员）+ 签名清单 `dist/latest.json`。内置升级地址 `http://192.168.1.6:9020/latest.json`（数据目录 `config.json` 的 `update_url` 可改）。本机后台 `python3 -m http.server 9020 --bind 192.168.1.6` 提供下载（只暴露 dist/）。
- 打包（`packaging/windows/`）：`fetch.sh` 下载官方运行时并校验发布方 SHA256（Node、ffmpeg gyan、whisper.cpp b5454 均一致），Windows cp312 wheels 来自 PyPI，pyexecjs/tos 本机构建纯 Python wheel，crcmod 用纯 Python 回退；`build.sh <版本>` 组装 Python 3.12.10 embeddable（`._pth` 加入 `..\..\scripts`）、ffmpeg/ffprobe、whisper-cli(BLAS)、node.exe、思源宋体/黑体及各许可证、Whisper 模型，makensis 打包后用 `.local/release/signing.key`（ed25519，未提交）签名。macOS 下 makensis 必须带 UTF-8 locale，否则 bad_alloc。
- 运行器：安装版启动隐藏控制台（子进程共用隐藏控制台不闪窗）、日志写数据目录 `autoMoney.log`、单实例（已在运行则只打开浏览器）、自动打开 `http://127.0.0.1:9010`。`autoMoney.exe -doctor` 命令行自检。
- 升级（`service/appupdate`）：`GET /api/v1/app/info`、`POST /app/update/check`、`POST /app/update`、`GET /app/doctor`、`POST /app/quit`。清单 ed25519 签名绑定版本+安装包 SHA256；有数字人/开拍任务运行时拒绝升级；下载校验大小+SHA256 → `VACUUM INTO` 备份数据库到 `backups/` → 静默运行安装包 `/S` → 安装器结束旧进程、替换程序文件、执行 `-migrate`、重新打开。页面右下角 `appupdate.js`（仅安装版显示）：版本、检查更新、环境自检、退出；新版本横幅显示进度，安装后版本变化自动刷新。
- Windows 适配补充：`scripts/filelock.py` 替换 superdir_video/superdir_generate 的 fcntl；douyin_collector 的 SIGTERM 处理在 Windows 跳过；Windows Python 内置 `sitecustomize.py` 让未指定 channel 的 Playwright Chromium 默认用本机 Google Chrome（不打包 Playwright 浏览器）。
- WorkBuddy：去掉 ChatCut 运行时候选，只用 WorkBuddy 自己的 CLI（mac `/Applications/WorkBuddy.app/.../codebuddy-lite-wb.mjs`，已验证 `--version` 2.176.0）+ 安装包自带 node / 系统 node。注意：本机洗稿/去水印/换装从此改走 WorkBuddy 自带 CLI，未做真实收费调用验证。
- 验证：`make check` 通过（Go 全部 + Windows vet、Python 75、Node 43）；新增 appupdate（签名/篡改/忙碌/开发版拒绝）、sitecustomize、Windows 路径测试。端到端：用真实密钥从局域网服务读取清单、签名通过、704MB 下载 SHA256 一致、交给安装器（mac 上以桩代替执行）。本机服务无运行任务后重启（PID 68633，开发版不显示升级条）。
- 未验证：Windows 实机安装、启动、自检、Python 依赖导入、超级编导/WorkBuddy 在 Windows 的实际路径、升级安装全过程。安装包未签名，Windows 会弹 SmartScreen。media-crawler 非商业许可证随包附带，商业使用前需授权。

## 已交付：Windows 第1期——代码跨平台改造，可编译 autoMoney.exe（2026-11-16，Claude Code）
- 方案见 `docs/Windows安装包与升级方案.md`（团队设备为 Windows，需本地安装包 + 在线升级）。本期只做代码改造，未打安装包、未做升级器。
- 进程树：新增 `util/proctree`（Unix 进程组 SIGTERM / Windows `taskkill /T` + 不弹控制台窗口），替换 benchmark/transcript/download(3处)/yuanbao 的 `Setpgid`/`syscall.Kill`；新增取消即结束子进程树测试。
- SQLite：`gorm.io/driver/sqlite`(mattn, CGO) → `github.com/glebarez/sqlite` v1.11.0（纯 Go，modernc 3.41）。DSN 改为 `_pragma=busy_timeout(5000)&_pragma=journal_mode(WAL)`。用真实库副本对比：10 张表全部记录新旧驱动 JSON 逐字节一致；写入时间格式相同（`2026-11-16 18:11:41.544434+08:00`）；WAL/5000 生效。切换前备份 `.local/backups/monitor-before-pure-go-sqlite-20261116-181520.db`。
- 目录：`configs/layout.go`。仓库内运行（存在 ../HxTechPages 与 ../scripts）路径完全不变；安装版程序文件在 exe 同级 `pages/ scripts/ runtime/python/ runtime/bin/`，数据在 `%LOCALAPPDATA%\autoMoney`（`AUTOMONEY_HOME` 可覆盖），数据目录下 `config.json` 也会读取。main 启动时创建数据目录、把 `runtime/bin` 放到 PATH 最前（所有 ffmpeg/ffprobe/whisper-cli 按名称调用即用自带版），监控时间表改到数据目录（仓库内仍是 `../.local/monitor_schedule.json`）。
- WorkBuddy：三处重复查找合并为 `util/workbuddy.Find()`，加 Windows 候选（`%APPDATA%/%LOCALAPPDATA%\ChatCut Editing\runtime\workbuddy`、`%LOCALAPPDATA%\Programs\WorkBuddy\resources\app.asar.unpacked\...`、`%ProgramFiles%\WorkBuddy\...`）及环境变量覆盖；本机解析结果与改前一致（ChatCut node + codebuddy）。copyvariant 找不到 CLI 时明确报错。
- 超级编导：`superdir_auth_check.default_profile()`，Windows 用 `%APPDATA%\超级编导\Partitions\view\Local Storage\leveldb`，`SUPERDIR_PROFILE` 可覆盖；macOS 路径不变。
- 字幕字体：macOS 原顺序不变（本机四种风格选字与改前相同）；其后追加 `<app>/fonts` 自带思源宋体/黑体（第2期放入安装包）与 Windows 宋体/微软雅黑粗体/黑体，避免回退到 Pillow 默认小字体。
- `make build-windows` 生成 `HzTechGoBackService/bin/autoMoney.exe`（PE32+ x86-64，约 40MB）；`make check` 增加 `GOOS=windows go vet`。新增测试：proctree、workbuddy、configs 布局、`scripts/test_windows_paths.py`（模拟 Windows 字体与超级编导路径）。
- 验证：`make check` 通过（Go 全部 + Windows vet、Python 73、Node 43）。确认无运行中任务后重启 9010（PID 34540），三个 IP、达总 24 个素材、草稿 image 60 / revision 7 正常读取。
- 未验证/未做（不要描述为已完成）：Windows 实机运行；Windows 上 WorkBuddy、超级编导的真实安装路径（上面为 Electron 常见默认路径的推测）；Playwright 在 Windows；其他 ~20 处 exec 调用若改为无控制台 GUI 程序会闪黑窗（第2期决定 exe 子系统时一并处理）；`scripts/local_service.py`（macOS LaunchAgent）未改，Windows 自启在第2期安装器做。
- 第2期待用户确认：Windows 测试机、升级包托管、签名证书、media-crawler 授权、多机是否共享数据。

## 已交付：文案库卡片默认显示全文（2026-11-16，Codex）

- 用户确认进入 IP 后，文案卡片应直接展示全部正文，不需要「查看全文 / 收起全文」。已移除三行截断与展开按钮。
- 文案卡片不再重复显示 IP 归属标签和「归属」下拉框；来源、分类、文案 ID、源文案 ID 与关联文案入口保留。
- 变更文件：`HxTechPages/assets/production.js`、`HxTechPages/assets/production.css`、`HxTechPages/index.html`、`scripts/test_frontend.cjs`，并同步 README 与架构说明。
- 验证：`node --test scripts/test_frontend.cjs` 27 项通过，`make build` 与 `git diff --check` 通过；浏览器实际打开文案库，确认长正文从头到尾直接显示，且没有「查看全文」、IP 归属标签或「归属」下拉。双轴审查的需求项无发现；标准审查发现并修正了关联文案读取失败时按钮停留在「正在读取…」的问题。`make check` 中 Go tests/vet 已通过，但全套 Python 被另一项进行中的声音克隆代码 `scripts/superdir_voice_clone.py:96` 的 `save_state() got multiple values for argument 'state'` 两项测试阻断，与本次前端变更无关。

## 已交付：图生数字人多图 × 多文案配对批量（2026-11-16，Claude Code）
- 第1步「图片」改为缩略图条：可一次多选上传、从图片池逐张加入、从视频切片批量加入，最多 6 张；悬停可左右调顺序或移除。图片集合按 IP 记在 localStorage `prodPhotoSet:<ip>`，草稿 `image_id` 始终同步为图1（单图流程不变）。
- 选了 ≥2 张图时出现第4步「配对」表格：行=文案（文案池多选，或当前文案），列=图片。三种方式：一一轮流（数量取多的一方，少的一方轮流复用：3图6文=6条、1图3文=3条、2图3文=3条、3图1文=3条）、全部组合（图×文）、手动勾选（点格子会先冻结当前方案再切换；整行/整列可一键切换）。格子内显示生成序号，底部显示总条数，超过 30 条标红并禁用生成。提交前弹确认框（显示条数与算力消耗提示）。
- 后端：`production.BatchInput` 新增 `pairs:[{image_id,copy_id}]`（copy_id=0 表示当前草稿文案），每批 ≤30、不能与 copy_ids 同用、重复组合拒绝；每个组合仍走 `generateDraft`，图片必须属于当前 IP 且可用，任一组合无效整批不创建。草稿无图片时也可用 pairs 提交。幂等清单与原批次相同。
- 文件：`service/production/batch.go`(+test `TestPhotoBatchPairsImagesWithCopies`)、新增 `HxTechPages/assets/photo-batch.js`（纯函数 + 渲染）、`scripts/test_photo_batch.cjs`（5 项，已加入 Makefile）；`production.js` 只改图片区、`prodPairRow`、生成/上传/选图挂钩；`production.css` 末尾 `.pp-*`；index 版本 `photopair2`。
- 验证：`make check` 通过（Go 全部、Python 67、Node 41）。确认无运行中任务后重启 9010（PID 3864）。浏览器：3图×1文一一轮流=3条，3图×2文全部组合=6条，点掉一格自动转手动=5条；单图时页面与原来一致、无控制台错误。测试用的 localStorage 已清除，保存的草稿未改动（达总 image 60，revision 7）。未点生成，未产生收费任务。
- 注意：本轮期间 Codex 同时在改 `production.js/css/index.html`（文案卡片全文），已核对双方改动都在；我误把 `scene-production.js` 版本号改了一次，已改回 `direct1`。

## 已交付：生产 IP 支持安全删除（2026-11-16，Codex）
- 生产页 IP 选择器旁新增「删除当前 IP」与明确的二次确认；删除成功后切换到剩余 IP，没有剩余项时进入新建 IP 空态，并清除当前 IP 的轮询、选择和本机记忆。接口为 `DELETE /api/v1/production/ips/:id`。
- 删除只移除 IP 分组和可编辑草稿。文案、图片、声音、对标账号及购物车片源全部保留并改为 `ip_id=0`（未绑定 IP）；不可变生成任务文件继续留在磁盘供审计/计费追溯。若相同来源已存在未绑定文案，保留两份已编辑正文，并解除待转移副本的来源唯一关联，避免唯一索引冲突。
- 数字人任务或场景图片/视频任务仍在排队、提交、运行、待查询或结果未知时拒绝删除；场景组合、Seedance 与动作视频同样受保护。事务或保护检查失败不会部分解绑数据。
- 验证：`make check` 全量通过（Go tests/vet、Python 66、Node 36），`make build`、`git diff --check` 通过；新增 production/scene/web 与前端回归测试。复用既有 `ip_id=0`，无数据库迁移。确认所有数字人/场景任务均无活动状态后已重启本机服务（PID 59938）；真实页面看到删除按钮和完整影响说明后点“取消”，未删除“达总”或“林佳”、未发起收费任务。共享工作树包含大量其他工具既有未提交改动，因此未创建混合提交。

## 事故处理：达总、林佳两个生产 IP 被删除后已恢复（2026-11-16 15:48，Claude Code）
- 现象：15:30 另一会话重启服务（PID 59938，含新「删除当前 IP」功能）后，`production_ips` 中达总(1)、林佳(2) 均被删除，其文案/素材/购物车/对标账号被改为 ip_id=0，达总草稿被删；文案1的 source_video_id(1335) 被清空。服务日志输出到其他会话的管道，无法确认是谁/哪次点击触发。用户确认不是有意删除。
- 恢复依据：WAL 自重启后未 checkpoint，主文件 `monitor.db`（不含 WAL）仍是删除前状态；复制到临时目录只读打开后逐行比对。恢复前完整备份 `.local/backups/monitor-before-ip-restore-20261116-154739.db`。
- 一个事务内恢复：插回 IP 1 达总(team 10805876)、IP 2 林佳；仅把「删除前属于 1/2 且现为 0」的行改回：文案 10+1（含文案1来源1335）、素材 62、购物车 3027→1、2430→2、对标账号 1 个、达总草稿 1 条。之后新建的 IP 3「徐晶说」及其 5 篇文案、1 个账号未改动。
- 验证：API 三个 IP 均在；达总 9 声音 15 图片 10 文案、草稿 voice=1；林佳 1 文案；页面显示达总·团队10805876·7条已下载7条已切片·选优4，与删除前截图一致。
- 建议（未做，属 Codex 功能）：「删除当前 IP」按钮紧挨 IP 选择器且为红色实心按钮，容易误触；可考虑要求输入 IP 名确认，或删除前自动备份数据库。

## 已交付：原片直接合成分流 + 台词工作台自定义背景音乐（2026-11-16，Claude Code）
- **原片直接合成**：流水线第1步新增分流「🎨 换装二创 / ⚡ 原片直接合成」（`batch.js` renderMode，挂在 `production.js` 第1步 `#pbMode`）。选直合成后第2、3步标「已跳过」，上/下一步在 1↔4 之间跳；第4步可设「做 N 条」（1–10），每条用同一原片配不同文案；第5步批量提交 `pipeline-batches` 时带 `direct:true`，items 不带 clip_id。
- 后端：`production.DirectEngine="direct"` 加入 `GenerateFromVideo` 允许引擎；`batch.Input/Batch.Direct`；`batch.NewDirect`（`service/batch/direct.go`）校验原片属于该 IP（cart_entries）且 `downloads.File` 可用，再用伪场景 ID `DirectSceneID(video)` 走原有超级编导视频建模（superdir_video 按原片 SHA 缓存，N 条只建模一次）。main.go 已接线。
- **自定义背景音乐**：开拍开放接口 9 个任务均无音乐参数（已核对 catalog，SKM0011 仅 material_id / enable_quick_cut），因此 BGM 在本机混入：`service/kaipai/bgm.go` 音乐库（`.local/kaipai/bgm/`，mp3/m4a/aac/wav/flac/ogg，≤50MB、ffprobe 校验、≤30分钟），接口 `GET/POST /api/v1/kaipai/bgm`、`DELETE /bgm/:id`、`GET /bgm/:id/file`。`CreateJob`/`CreateLocalJob` 新增 `bgm *BGMChoice{id,volume}` 参数，字幕成片出来后 ffmpeg 循环铺满、末尾淡出、画面流直接复制；无音乐版另存 `output.nobgm.mp4`，混音失败只写 `bgm_error`、不影响已付费成片。
- 前端：台词工作台模版区上方「🎵 背景音乐」条（选择/试听/音量/上传/删除，localStorage `kaipaiBgm`），单条、多选一键生成都带上；结果卡显示 🎵 标签。第5步批量合成也可选背景音乐（`pbBgm`，音量沿用台词工作台），需同时选字幕模版。
- 验证：`make check` 通过（Go 全部、Python 66、Node 36）；新增 batch direct 2 个测试、kaipai bgm 混音测试（真 ffmpeg）。服务已在无运行任务时重启（PID 53541）。真实免费测试：上传测试和弦 → 「达总短片试稿」14 秒简洁黄白 + BGM 25%，成功；输出时长 14.3s、画面流与无音乐版逐字节相同、262Hz 音乐频段比无音乐版高约 9dB。测试音轨已删除。浏览器核对：分流、跳步、N 条文案位、第5步音乐选择均正常。
- 真实提交（用户确认后，15:49）：本地视频3027 + 文案5「口碑是攒出来的」+ 声音1 + 简洁黄白，batch 283c2cae…/job 17c490bb…。视频建模成功（model 354266，已按原片SHA缓存 ready）、配音成功；最后合成时超级编导返回 code=1002「算力点不足，请联系客服进行充值」，任务 failed，未出成片、未加字幕。充值后在第5步重新提交即可（新任务会复用已建好的形象，不再建模）。此前仅确认本地视频 3027 可通过同一 `downloads.File` 取到文件；开拍付费任务 + BGM 未真实跑（混音代码与免费模版共用）。
- 给 Codex：`production.js` 本次只改了第1步加 `#pbMode`、mount 传 `modeHost`、`renderWorkflow` 的跳过标记/概览文案、上下一步、`isDirect()` 与 `pb:mode` 监听；做 IP 删除时请保留。

## 已交付：全局素材库、未绑定归档、文案紧凑卡片与上次片源恢复（2026-11-16，Codex）
- 左侧素材入口统一为「文案库 / 图片库 / 声音库」，不再把 IP 写进导航名称。三类素材均支持「全部 / 未绑定 IP / 已绑定 IP / 具体 IP」筛选和显式改绑；`ip_id=0` 复用为未绑定归属，无生产 IP 时也能进入素材库，真正使用素材前才要求选择或创建 IP。
- 下载视频即使没有绑定 IP，也会继续自动提取口播并进入未绑定文案库；未绑定图片可直接上传。声音跨 IP 改绑会校验超级编导 `team_id`，避免跨团队误用；修复声音分页、WorkBuddy 新文案使用时缺少 `ip_id`、以及提取统计未跟随归属筛选的问题。
- 文案库按参考图改成紧凑双栏：左侧卡片包含标题、三行摘要、来源/分类/归属标签、归属下拉和固定操作栏，选中态为紫色；右侧保留独立洗稿/裂变工作台，左右宽度调整为左窄右宽。实际浏览器截图确认长文仅显示三行摘要，卡片不再被全文撑高。
- 视频二创按 IP 记忆上一次选中的片源，重新进入优先恢复；记录失效时才回退首条。浏览器实测选择第二条「实体老板必学的六个线上流量入口」，切换到文案库再返回视频二创，仍恢复该片源（视频 ID 3032），没有回到第一条。
- 验证：`make check` 全量通过（Go tests/vet、Python 66 项、Node 36 项），`make build`、`git diff --check` 通过；双轴代码复核发现的问题均已修复。本轮复用既有 `ip_id=0`，无数据库迁移；等待真实开拍与口播提取任务结束后才重启，新服务运行于 `127.0.0.1:9010`。未推送、未部署；共享工作树包含其他工具既有未提交修改，未做混合提交。

## 已交付：场景图生成10秒视频可选双引擎并显示进度（2026-11-16，Codex）
- 每张已生成场景图新增 WorkBuddy / Seedance 2.0 选择；单卡、批量和下一步前自动生成都按卡片选择提交，确认框显示各引擎数量。两种引擎与生图引擎解耦并分别展示自己的成片、失败和重生状态。
- WorkBuddy 接受任意成功场景图的本机图片资产，视频时长统一为10秒，并持久记录调用、去水印、校验、完成等真实阶段；Seedance 沿用已有10秒单图任务及真实 stage。进度条是任务阶段的粗粒度映射，不伪造平台精确百分比。
- 修改 scene 服务/路由/测试、scene.js、scene-batch.js、production.css、index 资源版本、README 与 architecture。双轴复核发现并修复平台生图后选 WorkBuddy 的重启恢复，以及同一 job 多张 Seedance 批量冲突；后者改为完成一张后再提交下一张。
- 验证：scene 与 web Go 测试、Go vet、Node 全量32项、Python全量66项、make build、定向 diff check 均通过；浏览器只读确认每张成功场景图都有 WorkBuddy / Seedance 2.0 下拉和“生成10s视频”，未点击生成。`make check` 仅被共享工作区另一模块既有的 `TestCopyIntakeWaitsWhenExtractorBusyAndKeepsUnbound` 失败阻断，本次范围测试全部通过。未发起真实收费生成、未迁移数据库、未重启服务、未写业务数据。

## 已交付：监控提醒按明确平台筛选并澄清小红书门槛（2026-11-16，Codex）
- 提醒筛选新增全部平台/视频号/抖音/小红书四个明确选项，查询与“全部已读”都跟随选择；旧 `current` 偏好迁移为原当前平台，重置回全部平台。
- 核对后端真实口径为 `Likes > Threshold`：小红书只看点赞严格大于门槛，收藏仅展示、不参与判断也不相加。顶部速览、账号规则、作品筛选和指标徽章统一改为准确文案。
- 新增明确平台请求与重置回归；Node 31 项、Go 全包/vet、Python 66 项与 build 均通过。真实页面确认四个平台选项及小红书筛选；代码双轴审查无剩余发现。全树 `git diff --check` 仅被其他并行改动的 `app.css` 末尾空行阻断，本轮文件定向检查通过；无数据库迁移、后端重启或写业务数据。

## 已修复并打包 0.1.7：Win10 元宝扫码「加载官方二维码」失败兜底可视窗口扫码（2026-11-22，Antigravity）
- 修改：`scripts/yuanbao_login.py`、`scripts/test_yuanbao_login.py`。
  - 点击「登录/未登录」后若未立即出现微信扫码 iframe，自动尝试点击「微信登录」标签；
  - 若无头模式（`headless=True`）仍在 `打开微信登录 / 加载官方二维码` 阶段失败（抛出 `LoginQRLoadError`），自动兜底改用隔离的可视浏览器窗口（`headless=False`）打开 `https://yuanbao.tencent.com/`，用户直接在 Win10 窗口内点击/扫码后自动捕获 `hy_user`、`hy_token` Cookie 并关闭窗口。
- 验证：`.venv/bin/python -m unittest discover -s scripts -p 'test_yuanbao_login.py'`（9 项测试）全部通过；`packaging/windows/build.sh 0.1.7` 成功生成 `dist/autoMoney-Setup-0.1.7.exe`（782,610,316 字节，SHA256 `528ec7a4f497220721ecb68bf3f2964a904ca8e71d0dc5d5a2ce234f838db026`）与已签名 `dist/latest.json`。
- 已按用户指令执行 `ManageAppUpdates.sh stage / check / publish automoney win32-x64` 发布到公网：`https://yfz.operai.com.cn/app-updates/automoney/win32-x64/latest.json` 与 `autoMoney-Setup-0.1.7.exe` 均已上线。

## 已打包：Windows 安装包 0.1.6（2026-11-22，Antigravity）
- 核对升级模块：`HzTechGoBackService/service/appupdate`、`web/app.go`、`HxTechPages/assets/appupdate.js` 均已就绪，`go test ./service/appupdate/...` 与 `GOOS=windows CGO_ENABLED=0 go vet ./...` 通过；默认升级清单地址 `https://yfz.operai.com.cn/app-updates/automoney/win32-x64/latest.json`。
- 打包产物：执行 `packaging/windows/build.sh 0.1.6` 退出码 0，生成：
  - `dist/autoMoney-Setup-0.1.6.exe`（782,604,450 字节，SHA256 `458267a719a1dc1a04daaec5a49fd1de451df74d6d565a2c354190fb9b0fa9dd`）
  - `dist/latest.json`（已使用 `.local/release/signing.key` 完成 Ed25519 签名）
- 已按用户指令执行 `ManageAppUpdates.sh stage / check / publish automoney win32-x64`，已上传至公网：`https://yfz.operai.com.cn/app-updates/automoney/win32-x64/latest.json` 与 `autoMoney-Setup-0.1.6.exe` 均已实测返回 200 OK。

## 已优化：台词工作台背景音乐按 IP 记忆 + 用过曲目一键快捷切换（2026-11-22，Antigravity）
- 修改：`HxTechPages/assets/kaipai.js`、`HxTechPages/assets/app.css`、`HxTechPages/index.html`（`v=20261122-ipbgm1`）。
  - 上传过的背景音乐仍永久保留在 `.local/kaipai/bgm` 音乐库中；新增按 IP 维度的 `localStorage` 记忆（`kaipaiIpBgm`），记录每个 IP 上次使用的音乐与音量，切换不同 IP 视频时自动切回该 IP 的背景音乐设置。
  - 在「🎵 背景音乐」卡片下方新增**快捷切换按钮条（`.kp-bgm-chips`）**：自动把当前 IP 用过的曲目标 ⭐ 排在最前面，并列出音乐库中已保存的全部曲目，点一下即可秒切，无需每次展开下拉框重找。
- 验证：`node --check HxTechPages/assets/kaipai.js` 与 Node 54 项前端测试全部通过。

## 已优化：台词工作台选完模版后自动收起列表（2026-11-22，Antigravity）
- 修改：`HxTechPages/assets/kaipai.js`、`HxTechPages/index.html`（`v=20261122-autocollapse1`）。
  - 点击任意免费/收费模版的「用这个生成」、完成多选「一键生成」，或切换「免费模版 / 收费模版」页签时，自动收起展开的全部模版网格（`freeExpanded = false; paidExpanded = false`），只保留刚选中的那 1 张「上次模版」卡片。
- 验证：`node --check HxTechPages/assets/kaipai.js` 与 Node 54 项前端测试全部通过。

## 已优化：台词工作台渐进式秒开 + 加载进度提示（2026-11-22，Antigravity）
- 根因：`kaipai.js` 的 `loadAll` 原先用 `Promise.all` 等待最慢的 Python 子进程接口（`/kaipai/status`、`/kaipai/local/templates`）及 `loadBgm()` 全部返回后才渲染任何区块，且无加载提示与顶部进度条，导致点击「台词工作台」后页面长时间白屏。
- 修改：`HxTechPages/assets/kaipai.js`、`HxTechPages/index.html`（`v=20261122-fastopen1`）。
  - 改为并发渐进式渲染：`sources`、`jobs`、`catalog`、`ip-styles`（均 ~10–20ms）各自返回即刻渲染，不再被 Python 检查接口阻塞；
  - 首次加载时立即显示「⏳ 正在加载流水线成片…」「⏳ 正在读取开拍模版…」占位提示，并联动顶部通用进度条 `window.GlobalLoading`。
- 验证：`node --check HxTechPages/assets/kaipai.js` 与 Node 54 项前端测试全部通过。

## 已修复：开拍多选串行防撞单 + 刷新后保留选中视频与上次模版（2026-11-22，Antigravity）
- 根因：
  1. 实查 `.local/kaipai/jobs.json`：两张收费模版于 `02:03:51.262` 与 `02:03:51.273`（间隔 11ms）并发提交，后端 `kaipai.go` 未对收费接口加串行锁，第二条未拿到 `task_id` 并在 7 秒后失败（`开拍任务未返回有效成片下载 URL`）。
  2. 多选提交 `submitPicked()` 未调用 `saveLastTpl`，且未记住当前选中的视频 `source_key`，刷新页面后左侧回到第 1 条视频（导致刚生成的视频落入「其他视频的历史成片」），上方模版也未更新为刚使用的「古典深棕」。
- 修改：
  1. `HzTechGoBackService/service/kaipai/kaipai.go`：新增 `paidMu sync.Mutex` 串行执行收费开拍任务；`scripts/kaipai_adapter.py` 在缺少 `result_url` 时补充输出 `raw` 中的错误信息。
  2. `HxTechPages/assets/kaipai.js`、`HxTechPages/index.html`（`v=20261122-tplkeep1`）：`localStorage` 持久化当前选中视频（`kaipaiLastSourceKey`），且 `submitPicked()` 提交后同步记录 `saveLastTpl` 并重绘模版卡片。
- 验证：`go test ./service/kaipai/...`、`.venv/bin/python -m unittest scripts/test_kaipai_adapter.py`、`node --check HxTechPages/assets/kaipai.js` 与 `make build` 通过；已重启 `9010` 服务，`/api/v1/status` 响应正常。

## 已优化：台词工作台模版默认仅显示上次模版，点击「选模版」才展开加载全部（2026-11-21，Antigravity）
- 修改：`HxTechPages/assets/kaipai.js`、`HxTechPages/index.html`（`v=20261121-tplpicker1`）。
  - 免费模版（`#kpLocalTplList`）与收费模版（`#kpPaidList`）默认收起全量网格（`freeExpanded=false`、`paidExpanded=false`），仅渲染 **1 张「上次模版」**（按 `localStorage` `kaipaiLastTemplate` 记忆上次使用的免费/收费模版，未记录时优先取当前 IP 常用风格或第 1 个），避免页面打开时一次性渲染并加载 40+ 张预览图。
  - 新增 **`🎨 选模版（展开全部 N 个）`** / **`收起模版列表 ▲`** 按钮，点击后才将全部模版卡片及预览图挂载到页面。
- 验证：`node --check HxTechPages/assets/kaipai.js` 与 `node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs`（54 项测试）全部通过。

## 已交付：通用顶部加载进度条 + 筛选/翻页即时加载反馈（2026-11-21，Antigravity）
- 修改：`HxTechPages/index.html`、`HxTechPages/assets/app.js`、`HxTechPages/assets/app.css`。
  - 页面顶部新增固定通用进度条 `#topProgressBar` 与全局控制器 `window.GlobalLoading`（`start/done/wrap` 引用计数，不影响后台 5 秒轮询）。
  - 点击「筛选」、快捷时间按钮、回车搜索、翻页或「显示全部」时，顶部进度条立即推进动画，同时「筛选」按钮切为 `筛选中…` 并禁用、列表区进入半透明加载态、`#resultCount` 提示 `正在筛选加载…`；主动点击筛选/快捷时间/回车搜索完成后给出条数 Toast 反馈。
- 验证：`node --check HxTechPages/assets/app.js` 与 `node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs`（54 项测试）全部通过。

## 已交付：视频发现发布日期增加快捷时间选项（2026-11-21，Antigravity）
- 修改：`HxTechPages/index.html`、`HxTechPages/assets/app.js`、`HxTechPages/assets/app.css`（`v=20261121-datepresets1`）及 `scripts/test_frontend.cjs`。
  - 在「发布日期 … 至 … [清空] [筛选]」右侧新增快捷筛选按钮组 `#videoDatePresets`：**`近3个月`**、**`近半年`**、**`近1年`**、**`全部时间`**。
  - 点击快捷按钮按北京时间自动计算起始日期（结束日留空即至今）、同步日期控件提示并立即触发筛选；手动修改日期或点「清空」时同步更新按钮高亮状态。
- 验证：`node --check HxTechPages/assets/app.js` 与 `node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs`（54 项测试）全部通过。

## 已交付：IP文案池双栏布局 + AI 洗稿与风格裂变工作台（2026-11-16，Antigravity）
- 修改：
  1. **后端 `copyvariant` 新增文案池工作台能力**（`HzTechGoBackService/service/copyvariant/cli.go`、`service.go`、`web/copyvariant.go`）：
     - 抽取共享 `execCLI` 辅助函数，新增 `RunCLIWorkbench`（支持 `wash` 文案洗稿方向多选：`保留原意 / 去口头禅 / 更顺口播 / 缩短篇幅 / 提升逻辑 / 更像老板讲话`，以及 `variant` 风格裂变人设：`标准稳重 / 女强人·上头带刺 / 犀利商业导师 / 娓娓道来故事感`，支持 1 版或 3 版输出）。
     - 新增异步任务持久化（`.local/copy-variants/workbench-<ip>.json`）与接口：`GET/POST /api/v1/production/ips/:id/copy-workbench`、`POST /api/v1/production/ips/:id/copy-workbench/copies/:index`（直接写入 `Production.AddCopy` 并防重复入库）。
  2. **前端 IP文案池改为左右双栏工作台**（`HxTechPages/assets/production.js`、`production.css`、`index.html` `v=20261116-poolwb1`）：
     - 顶部展示推荐流程与批量选中操作栏；
     - 左栏保留「本IP文案 / 从监控文案导入」、多维筛选、批次勾选与分页，每条卡片新增 `✨ 洗稿` 与 `⚡ 裂变` 快捷入口；
     - 右栏为 `AI 洗稿与风格裂变工作台`：支持点左栏带入原文或直接粘贴编辑，切换洗稿/裂变模式与参数，生成后展示结果卡片，可勾选批量或单条点击 `📥 放入IP库`（同步刷新左侧 IP 文案池）、`📋 复制` 或 `▶ 使用文案`。
- 验证：`go test ./service/copyvariant/... ./web/...`（含新增 `TestWorkbenchRunAndSaveCopy`）、`go vet ./...`、`make build`、`node --check HxTechPages/assets/production.js`、Node 32 项前端测试全部通过；已重启 9010 服务并实测 `GET /api/v1/production/ips/1/copy-workbench` 返回正常 JSON。

## 已优化：素材管理（IP文案池 / IP图片池 / 声音管理）移入最左侧主导航栏（2026-11-16，Antigravity）
- 修改：
  1. `HxTechPages/index.html`、`HxTechPages/assets/app.js`、`HxTechPages/assets/production.js`、`HxTechPages/assets/app.css`（`v=20261116-navmat1`）：按用户确认，将原先右上角的 `▣ 素材管理` 下拉菜单移除，直接放到最左侧主导航栏（紧挨「生产流水线 / 台词工作台」下方），作为三个平铺导航项：`▤ IP文案池`、`▧ IP图片池`、`♫ 声音管理`。
  2. 点击左侧导航的「IP文案池 / IP图片池 / 声音管理」可直接进入对应素材页（自动收起顶部双入口大卡片 `.prod-entry-tabs`，突出素材列表）；点击左侧「生产流水线」或素材页的「返回制作流程」则回到原制作流程（`数字人视频` 或 `视频二创流水线`），且左侧导航高亮状态双向实时同步。
- 验证：`node --check` 与 `node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs`（30 项测试）全部通过。

## 已优化：第3步「改服装和背景并生视频」改为横向一排卡片勾选布局（2026-11-16，Antigravity）
- 根因：原 `#sceneJobs` 将每次生图任务纵向堆叠成独立 `<details class="scene-record">`，且单张卡内把图片（280px）+ 3行文案 + 视频（320px）+ 3段文字说明竖向叠放，下方 `<details class="scene-legacy">` 与 `#sceneVideoLibrary` 又将同一条视频重复渲染第 2、第 3 次，导致中间区域高达 5000px、长截图时左右 sticky 栏反复重影。
- 修改：
  1. `HxTechPages/assets/scene.js`、`HxTechPages/assets/production.css`、`HxTechPages/index.html`（`v=20261116-strip1`）：将当前片源下的所有生图/生视频结果扁平化为**单行横向滚动卡片条（`.scene-strip-row`）**；每张卡片（`186px` 宽）仅保留一个紧凑 `9:16` 媒体框（未生视频显示新图，已生视频直接在原位播放 `<video>` 并以新图作 `poster`，右上角保留 `原图` 链接，绝不图+视频上下双倍叠放）。
  2. 卡片左上角带复选框，顶部工具栏支持：`全选`、`清空`、`🎬 为勾选的 N 张图生视频`（批量为所选卡片触发 10 秒带声数字人底片生成）、`➡️ 选好去下一步：配文案（N）`（自动将所选已生成底片同步至 `pb:<ip>:<video>` 批次选择并跳转至第 4 步配文案）。
  3. 跨片源的「本 IP 全部生视频素材库」默认收进 `<details class="scene-lib-details">` 折叠面板，且 `.pb-clips` 同步设为横向滚动行，彻底消除纵向叠高与重复列表。
- 验证：`node --check HxTechPages/assets/scene.js` 与 `node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs`（30 项测试）全部通过。

## 已交付：按参考图优化数字人视频制作页（2026-11-16，Codex）
- production.js/CSS重排数字人视频入口：左侧图生数字人卡片，图片/声音/文案三个编号步骤；图片缩略图、上传/图片池/切片入口，声音选择与试听，文案池/存入/折叠管理和2000字计数，底部生成按钮。保留真实字数限制及批量选择，不因参考图的1000字标注缩减能力。
- 右侧当前配置根据草稿实时更新图片、音色、文案字数/多选篇数及画幅；图片池、文案池、声音管理三张快捷入口复用现有素材页；补充清晰人像与口语文案提示。素材菜单移至顶部IP工具栏，移除重复的内层页面标题；双入口与左侧导航保持。
- 下方结果改成三列卡片，展示标题、真实状态、来源、视频和下载；“全部 / 最近24小时 / 已完成”按真实任务计数和过滤，无数据时说明空态。筛选只隐藏卡片并暂停隐藏视频，未变轮询不重建播放器。切换素材/二创页隐藏整个结果区，避免残留标题；IP切换重置结果。桌面蓝紫渐变与浅色卡片，1100与390宽自适应。
- 未添加尚未接通的“发布与推广”按钮，保留已有会话守护/连接检查；未改变生成接口、收费提交、素材存储、文案自动入池或二创五步流程。修改production.js、production.css、index.html（studio2缓存版本）及文档。
- 验证：make check全量通过（Go tests/vet、Python66、Node30），最终JS语法和git diff --check通过。Playwright真实页面6条成片，右侧配置与78字草稿/音色一致，换图保留声音/文案，输入实时更新字数，素材返回、结果筛选/轮询保留播放器；1600/1100/390宽无整页横向溢出，文案管理展开亦通过。无pageerror、无写API/收费请求、未改用户草稿；截图、脚本与result.json位于.local/diagnostics/digital-studio/。
- 本轮仅前端，无重启、迁移、推送或部署，刷新即可使用。本请求无未完成项。

## 已交付并真实入池：下载口播自动归入对应IP文案池（2026-11-16，Codex）
- 本轮按用户截图再次核对“下载视频”入口：单条、购物车批量和监控自动下载均由同一 `DownloadedIDs` 成功状态进入后台提取/入池链路；本机接口实查达总 3/3、林佳 1/1，均无等待、处理中或失败。代码审查后将来源账号和口播来源查询从 web 下沉到 production service，保持 API/页面行为不变并消除 HTTP 层持久化规则泄漏。
- 用户确认“自动提取口播文案并入池”。新增production/copy_intake.go，main.go启动每10秒扫描已校验本机下载的后台任务；购物车CartEntry.ip_id优先（显式0不回退），否则继承来源账号IP。未绑定/无效IP不处理，原本已有成功口播直接补入；未提取的每轮最多入队1条，复用现有本机Whisper串行队列，忙时等下一轮。已提取失败/中断不自动循环重试，界面提示手动提取重试。
- 完成后AddCopy按IP+来源video唯一键去重，保留真实口播、原始正文、标题、来源账号与平台。增加OnConflict防手动/自动导入竞争，不覆盖已编辑的文案。每轮入池前复核归属，排队期间换IP按新归属写入；历史用户主动跨IP导入的记录仍保留，不擅自搬迁或删除。
- web/production新增只读copy-intake状态和copy-source-accounts；来源候选/sources限制当前有效IP，账号选项包含该IP片源来源及已入池历史来源。production.js显示已下载/入池/等待/提取中/未完成数量与错误，5秒刷新，保留勾选和筛选；按请求序号/IP/页签拒绝过期响应。空态明确“当前筛选下暂无”，避免把来源账号筛选后的空列表说成整个IP无文案。index.html更新版本。
- 验证：make check全量通过（Go tests/vet、Python66、Node30）、make build及git diff --check通过。新增服务测试覆盖购物车覆盖账号、显式未绑定、未下载不导入、只用口播正文、去重/保留编辑、排队改归属、忙时等待、失败不重试；Web验证来源和账号跨IP隔离。
- 无活动生成/字幕/批次/转写/监控时重启本机服务PID73368。真实后台完成：达总IP1的3027（77字已有）、3034（850字）、3032（1753字）与林佳IP2的2430（919字）入池，数据库核对4篇body均等于对应transcript.text。IP1状态3/3、IP2状态1/1，无等待/失败；原有手动及裂变文案保留。使用本机Whisper，未调用收费生成。
- 浏览器真实页面验证：达总来源账号8筛选得到3032/3034；后台轮询保留多选；切换林佳清理旧来源条件，选项/来源候选按IP隔离，无pageerror、无UI写请求。证据.local/diagnostics/ip-copy-intake/（verify.py/result.json/ip1-pool.png），全量检查/构建/服务日志ip-copy-intake-*.log。
- 只改production服务、web/production、main接线、production.js/index版本及测试文档，保留其他工具批量工作流/生成/字幕修改。无数据库迁移、推送或部署；刷新页面即可使用，本请求无未完成项。

## 已交付：台词工作台一个视频多选模版一键生成（2026-11-16，Claude Code）
- kaipai.js（v=20261116-multi2）：每张免费/收费模版卡左上角加「多选」勾选框（跨免费/收费页签保留），选中卡片橙色描边；模版区下方出现吸底「已选 N 个模版」栏（逐个 × 移除、清空、「✨ 一键生成 N 条」）。确认框「确认为「视频标题」用 N 个模版各生成一条？其中开拍 M 条。」，逐个提交（免费 /kaipai/local/jobs，收费 /kaipai/jobs 含文字快剪开关），部分失败会列出原因；原单卡「用这个生成」保留。app.css 末尾 `.kp-pick/.kp-pickbar`。
- 后端：免费模版每条都跑整段 Whisper，原来同时提交 N 条会并行 N 个进程。kaipai 新增渲染槽 `MaxLocalRenders=2`：新建本地任务状态为 queued，拿到槽位才转 running（新增 `localSlot`/`setJobStatus` 与测试）。开拍收费任务不受影响。
- 验证：make check 通过（Go、Python 66、Node 36）；无运行任务后重启 9010（PID 19574→20253）。浏览器：在最新数字人成片「30平小店一天卖2w…」（prod:1/f9288dc5…，152.6 秒）勾选 3 个免费 + 1 个收费，确认框文字正确（取消并移除收费项），再真实提交 3 个免费：2 条 running、1 条 queued，首条完成后第三条于 02:38:28 开始；3 条均 success（各 152.6 秒），抽帧确认分别为简洁黄白 / 经典白字黑边 / 综艺大黄字。未提交收费任务。

## 已优化：收费页按开拍网感剪辑分组 + 按钮去掉扣费字样（2026-11-16，Claude Code）
- 用户希望选「网感」时出现开拍网页版网感剪辑的模版（简洁黄白、轻透雅粉、双语系列等）。只读复核：`get_params_field_options("SKM0011","/parameter/material_id")` 仍只返回 44 项（SDK 注释为完整列表、无分页），网页版 8 个里只有「基础白金」在内；其余只能经网页内部接口+登录 Cookie 获取，违反本仓库规则，未做。页面已如实说明，并指向免费模版里的自制「简洁黄白」。
- kaipai.js（v=20261116-wg1）：收费页新增子页签「🎬 网感剪辑 · N 个模版 / 🔤 动态字幕 / ✂️ 文字快剪」（记 localStorage kaipaiPaidSub），网感剪辑页顶部是文字快剪开关和上述说明；字幕任务筛选加入「快剪」，SKM0012 文字快剪单独成卡（未真实提交过）。所有收费按钮改为「用这个生成」「用常用风格生成」，点击后确认框「确认用开拍「X」生成？」。batch.js 下拉中「（开拍扣费）」改为「（开拍）」，批量确认框仍写明额度次数。app.css 加 `.kp-subtabs`。
- 验证：浏览器 1400 宽：三个子页签，网感 44 卡、动态字幕 1、文字快剪 1；按钮文字与确认框符合要求（取消，未提交）。测试页 localStorage 已复原。纯前端，无需重启。

## 已优化：第5步「已合成的数字人视频」进度卡与卡片布局（2026-11-16，Claude Code）
- batch.js（v=20261116-run1）`renderTalks` 重写：正在合成的任务作为第一张卡放在最前（封面用底片换装图压暗，叠加阶段名、「第 N / 5 步 · 准备/形象训练/配音/合成/验收」与进度条，阶段划分同单条生成弹窗）；已完成卡片统一结构：9:16 视频区、标题单行省略、「引擎 · 月/日 时:分」、字幕标签行（无则「未加字幕」占位，保证等高）、底部一行两个按钮「✨ 加字幕」「⬇ 下载」。app.css 中「第5步」样式块整体替换（.pb-video-media/.pb-video-run/.pb-video-actions 等）。
- 验证：达总/3027 第5步，真实进行中任务 f9288dc5（合成口播中）显示为首卡、进度 60%、「第 4 / 5 步 · 合成」；5 张卡等高 434px，1400 宽无横向溢出；进度随原 8 秒轮询刷新。纯前端，无需重启。

## 已修复：第3步选的底片到第4步「看起来不是同一个」（2026-11-16，Claude Code）
- 核实：用户勾选「图#5 · 自动匹配 SD」（场景 8c4aee50…:5），第4步确实是同一条库视频 4f926a60…（Seedance、图#5、同一场景）。差异来自封面：第3步卡片 poster 用生成的换装图（asset 61），批量面板用视频库 poster（视频首帧）；Seedance 从首帧就开始动作，两张静帧姿势不同，看起来像两条。
- 修复（batch.js v=20261116-cover1，app.css 末尾 `.pb-thumb`）：读取 `/production/ips/:ip/scenes` 与 `/production/scene/preferences`，按「场景ID:图号」取同一张换装图作为第3/4/5步批量面板的封面（找不到再回退库 poster）；标签改为「图#5 · 自动匹配 · Seedance 2.0 · 10秒」，与第3步卡片一致；缩略图点一下就地播放实际视频，再点暂停。
- 后续（用户同意）已收紧第3步匹配：scene-batch.js 新增纯函数 `clipForCard(videos, jobId, index, engine)`（同场景、同图号、同引擎，按创建时间取最新；无图号的组合/动作迁移视频永不匹配单图卡片），scene.js `syncStripToBatch` 改用它，引擎取卡片实际显示的 `cardVideoEngine`；勾选了已出视频但不在视频库的卡（如 WorkBuddy 单图视频，库只收 Seedance 单图/组合/动作迁移）会提示「图#N 的视频还没进视频库…」而不是静默换成别的视频。scene.js / scene-batch.js v=20261116-exact1；新增 Node 测试 1 项（node 33 项通过）。浏览器实测勾选 8c4aee50:5、6068adf9:5、e65c1fd4:6 → 4f926a60、32d498b2、8ef17d6d，与库记录一致；测试勾选已清除。
- 验证：浏览器 1400 宽在达总/3027 第3步勾选该卡点「选好去下一步」，第4步封面为 assets/61、标签一致，点击播放 scene-videos/4f926a60…/file 正常；node 前端测试 32 项通过。测试勾选已清除。

## 已修复：第3步横向卡片视频被白色椭圆遮挡（2026-11-16，Claude Code）
- 根因：production.css 中 `.scene-strip-media>a{display:block;width:100%;height:100%}`（本意是只有图片时整张图可点的链接）同时命中了绝对定位的「看图」小按钮 `.scene-strip-orig`，使其被拉成整卡大小、半透明白底、999px 圆角，于是盖住视频成白色椭圆，并挡住视频的播放点击。
- 修复：该规则改为 `.scene-strip-media>a:not(.scene-strip-orig)`（仅一行，其余 Antigravity 横向卡片样式不动），production.css v=20261116-stripfix1。
- 验证：达总/原片 3027 第3步，有视频的卡片「看图」恢复为 34×18 小标签，视频中心点击命中 VIDEO；截图确认白色椭圆消失。仅 CSS，无需重启。

## 已交付：台词工作台「看画面选视频」（2026-11-16，Claude Code）
- 原第1步纯文字下拉改为缩略图选择：分类筛选（全部 / 数字人成片 / 工作台上传 / 监控下载，带数量）+ 标题/账号搜索；右侧缩略图网格（监控下载用封面图，其余用视频首帧），卡片显示类型、标题两行、时间；左侧为当前选中视频的播放器与标题/IP/时间。原 `#kpSourceSelect` 保留隐藏作为状态来源，其余逻辑不变；从第5步「去台词工作台加字幕」跳转时自动切到该视频所在分类。kaipai.js / app.css v=20261116-picker1。
- 后端：新增 `GET /api/v1/kaipai/sources/file?key=`（`Service.SourceFile`，只服务 `Sources` 里存在的 key，支持 Range），使工作台上传等无预览地址的视频也能预览；新增测试拒绝未列出的 key。
- 验证：make check 通过（Go、Python 66、Node 30）。确认无运行任务后重启 9010（PID 73368→85749，同时使上一条 motion 归档顺序修复生效）。接口：数字人成片与 video:3027 返回 206 video/mp4，`upload:../x` 返回 404。浏览器 1400 宽：45 条（数字人 6 / 监控 39），点卡片后隐藏下拉与结果区同步切换，搜索「file」只剩 1 条且输入焦点保留，缩略图视频 readyState=4；390 宽单列无横向溢出。

## 已交付：第5步显示已合成视频并可送去台词工作台（2026-11-16，Claude Code）
- batch.js（v=20261116-talks1）：第5步批量框下方新增「🎞 已合成的数字人视频（N）」：读取 `GET /production/ips/:ip/jobs` 中 `source_video_id` 等于当前原片的全部任务（批量与单条都算），成功的横向排列可直接播放/下载，进行中的显示「正在合成 M 条」与阶段；每条附带台词工作台里已做过的字幕版本（按 `prod:<ip>/<job>` 匹配 kaipai jobs，成功可点开播放）。每条有「✨ 去台词工作台加字幕」：调用新增 `window.Kaipai.preselect(key)` 后切到台词工作台，进入即选中该成片（kaipai.js v=20261116-talks1）。有合成或字幕进行中时每 8 秒刷新，内容未变不重绘（不打断播放）。
- 顺带修复：`service/scene/motion.go` `finishMotion` 先写 succeeded 再归档视频库，读取方可能短暂看到「已完成但库里没有」，导致 `TestMotionUsesOriginalVideoAndChosenLook` 偶发失败；改为先归档再保存。go test -count=20 通过。此 Go 改动需下次重启 9010 才生效（本轮未重启，前端改动无需重启）。
- index.html 的 sed 也把 scene-batch.js（Codex 文件）的缓存版本号改成了 talks1，仅版本字符串，不影响内容。
- 验证：make check 通过（Go 全包、Python 66、Node 30）。浏览器 1400 宽：达总/原片 3027 第5步显示 4 条真实成片（其中 1 条已有开拍字幕版），无横向溢出；点最新一条「去台词工作台加字幕」后进入台词工作台且已选中「口碑是攒出来的」数字人成片。未提交任何生成。

## 已交付：IP 常用字幕风格 + 开拍网感剪辑选项（2026-11-16，Claude Code）
- IP 常用风格：kaipai 新增 `ip_style.go`（`.local/kaipai/ip-styles.json`，每 IP 一个：local 模版 ID 或开拍 task_name + 已包装 params、名称、预览；校验模版 ID、预览只允许 /api/v1/ 或 https）与 `GET /api/v1/kaipai/ip-styles`、`PUT/DELETE /api/v1/kaipai/ip-styles/:ip`。`Sources` 为每个视频补 `ip_id/ip_name`（数字人成片按目录 IP；下载视频按 cart_entries.ip_id 优先、否则监控账号 ip_id，与生产流水线一致；无对应 IP 记录则置 0）。
- 台词工作台（kaipai.js v=20261116-ipstyle2）：模版区最上方显示「⭐ 「IP」常用风格」卡（预览、名称、免费/收费、用常用风格生成、取消常用；收费仍二次确认）；未设置时提示；未关联 IP 的视频提示去关联。每张免费/收费模版卡加「☆ 设为常用」，已是常用的显示「⭐ 达总常用」（params 规范化比较，避免服务端键顺序不同）。批量第5步（batch.js v=20261116-ipstyle1）字幕下拉第一项为「⭐ IP常用：…」并默认选中。
- 网感剪辑：开拍开放接口的「网感模板」(SKM0011，即 /v1/kaipai_skill_smart_edit_package) 只有 `material_id` 与 `enable_quick_cut`（文字快剪）两个参数；收费页新增「✂️ 网感剪辑选项 · 先做文字快剪」开关（记 localStorage kaipaiQuickCut），对所有网感模版卡、设为常用与提交生效。网页版的「音乐 / 音效」接口未提供，页面已注明。注意：接口 44 个网感模版与开拍网页版网感剪辑列表不同，网页版 8 个（高级红·双语、轻奢白·双语、经典蓝·双语、黄色闪亮、简洁黄白、轻透雅粉、基础白金、吸睛绿）中仅「基础白金」在接口里，不能猜 ID 补上。
- 验证：新增 `ip_style_test.go`；make check 通过（Go 全包、Python 66、Node 30）。等无运行任务后重启 9010（PID 68912）。浏览器 1400 宽：3027 来源标为达总；设台式综艺+文字快剪为常用后，常用卡在模版网格之上、对应卡显示⭐、生成确认文字含「文字快剪」（取消，未提交）；批量第5步默认选中 IP 常用。测试设置已 DELETE 清除，测试页 localStorage 已清。未真实提交带文字快剪的开拍任务。

## 已交付：生产流水线批量工作流（2026-11-16，Claude Code）
- 流程：第2步人工「☆选入优图」与「智能优选帧」并存（仅改说明文字）；第3步底部新增「本批要用的底片视频」，列出当前原片在 IP 视频库中的全部底片，可多选；第4步按选中底片数量配文案，每条可从文案池下拉选择，或「现场裂变 N 篇填满空位」（N=空位数），裂变完成后自动存入文案池并按顺序填入空位；原单篇裂变界面收进折叠「原视频口播、框架拆解与裂变稿」；第5步「批量合成数字人 → 自动加字幕」：按「底片×文案」一次提交 N 条超级编导任务，选声音/语速/字幕（不加、5 个免费模版、开拍动态字幕与 44 个网感模版），数字人成功后后台自动以 `prod:<ip>/<job>` 提交台词工作台字幕任务；原单条生成保留。
- 后端：新增 `service/batch`（批次存 `.local/batches/<ip>/<id>.json`；每条超级编导任务 ID 由批次 ID+序号稳定派生，重复提交同一批次不会重复扣费；每 15 秒 `Advance` 为刚成功的数字人提交字幕，一次且仅一次；读取时合并数字人状态、字幕状态与播放地址）与 `web/batch.go`：`GET/POST /api/v1/production/ips/:id/pipeline-batches`（`GET ?video=` 按原片过滤）。copyvariant 新增 `count`（1–10，默认 3，旧调用不变）：`StartVariants`、`ParseCount`、`RunCLIVariants`，POST copy-variants 接受 `{persona,count}`。main.go 注册并启动 batch.Run。
- 前端：新增 `HxTechPages/assets/batch.js`（`window.PipelineBatch.mount`，选择与配对存 localStorage `pb:<ip>:<video>`，字幕选择存 `pbSubtitle`）；production.js 只加挂载点 `#pbClips/#pbCopies/#pbRun` 与说明文字；app.css 末尾 `.pb-*`；index.html 加 batch.js（v=20261116-batch2）并更新 production.js / app.css 版本。未改 scene.js / scene-batch.js / scene-production.js。
- 事故与修复：首次路由用 `/production/ips/:id/batches`，与已有图片批量路由重名，gin 注册 panic，重启后服务约 2 分钟未监听（00:30–00:32）；改为 `pipeline-batches` 后恢复（PID 65254）。新增 `web/batch_routes_test.go` 同时注册 production/scene/copyvariant/kaipai/batch 路由，已验证对旧路径会失败。
- 验证：make check 通过（Go 全包含新增 batch 4 项、copyvariant 计数 1 项、路由 1 项；Python 66；Node 30），git diff --check 通过。重启前等待用户的开拍任务 `kp-1794760155-5f8d8e1b514a` 完成（success）且监控空闲。浏览器（1400 宽与 390 宽）在达总 IP、原片 3027：第3步列出 9 条真实底片，勾选 2 条；第4步 2 个空位从文案池选配；第5步显示 2 对、9 个真实音色、51 个字幕选项；选台式综艺点批量生成，确认框写明 2 条数字人+开拍 2 次，取消后无任何 POST；无横向溢出。测试勾选已清除。
- 未做/未验证：未真实提交批次（会扣超级编导与可能的开拍额度），批量→超级编导→自动字幕链路只经单元测试与接口校验；「现场裂变 N 篇」未真实运行（会调 WorkBuddy CLI）。字幕失败暂无单独重试按钮（可到台词工作台对该数字人成片手动再加）。

## 已交付：生图多风格、多引擎组合生成（2026-11-16，Codex）
- 第3步scene.js的内联栏与高级配置均改为引擎/风格复选，至少各一项；保留现有底图勾选、改动范围、补充要求与衣服参考图。Seedream明确为生图，Seedance为后续生视频。生成按钮按底图数×风格数×引擎数显示总图数，多组合提交前确认数量及所选组合；平台点数估算仅覆盖Seedream部分。
- 新增scene-batch.js：每个引擎×风格拆独立Input/ID，经既有POST scenes并行受理、后端后台生成；结果标题带风格/引擎，本次任务共同展开。各任务不共享造型约束，原有单任务多图统一造型保持。部分提交失败明确显示已受理/未确认数量；稳定请求ID与accepted标记存sessionStorage，刷新后相同输入只补未确认项，不重复提交已受理组合；已全部受理后再次点击属于新一批。实际生成失败由原记录展示，不自动重新收费。
- scene/style.go新增engines/styles偏好数组、校验去重与旧单值兼容，旧客户端仍可单选；Start幂等校验补齐engine/outfit_ref，避免相同ID返回不同组合。无新批量后端或数据库迁移。改动scene.js、新scene-batch.js、production.css、index.html版本、style.go、scene.go、测试与Makefile检查入口。
- 验证：make check通过（Go tests/vet、Python66、Node30）、make build通过，git diff --check通过。回归包含组合输入/参考图/模型隔离、并行部分失败/原ID重试、多选偏好持久/旧配置/非法输入、任务引擎及衣服参考图幂等隔离。
- Playwright真实本地界面+模拟生成API验证：1底图×2风格×2引擎=4个独立组合，取消不提交；模拟1次响应丢失，刷新后只重试同一个ID，共5次模拟请求/4任务；高级配置与内联多选同步，390宽无整页横向溢出，无pageerror。初次窄屏断言在resize后立即执行未等布局失败，截图/布局完成后重跑通过。真实收费请求0；prefs PUT、生成POST与库import均拦截，用户偏好未因测试修改。证据.local/diagnostics/scene-multi/，检查及构建日志scene-multi-*.log。
- 期间其他工具更新风格为讲师穿搭/讲堂背景并重启本机服务PID57445，保留其文案/提示词修改。本轮没有自行重启；现有服务GET scene/preferences已返回新数组，前端刷新生效。没有生成新图片、删除素材、推送或部署，本请求无未完成项；真实双引擎图像质量待用户按需生成验收。

## 已交付：口播成片最新/历史分组与删除（2026-11-15夜，Codex）
- scene-production.js将当前IP的口播合成结果按创建时间倒序：最新成功成片单独展示，其余终态结果进入默认折叠的历史成片；未完成任务单独展示。无成功结果时用最新终态记录，不将失败称为成片完成。轮询保持历史展开状态与未变的播放器；折叠暂停历史播放，历史视频按需加载。index.html更新资源版本。
- 新增DELETE /production/ips/:id/jobs/:job，只允许独立场景口播success/failed终态。IP隔离、ID校验、活动/提交待核对任务不可删；持久化.deleted标记，不清理磁盘文件或共享源片/文案/声音/模型。Jobs和GenerationFile排除删除记录，GenerateFromVideo拒绝同ID重试重建；前端删除确认说明留存任务文件，成功后最新递补，失败保留卡片，关闭/换IP及旧轮询响应不串页。
- kaipai.Sources增加.deleted过滤，避免删除结果仍作为字幕输入出现（仅这一处改动，保留其他工具开拍配置/SDK修改）。代码范围：scene-production.js、index.html、production/jobs.go/video_source.go、web/production.go、kaipai/kaipai.go；新增job_delete_test.go、production_delete_test.go、deleted_source_test.go及Node分组回归。
- 验证：make check通过（Go tests/vet、Python66、Node28），make build通过；最终JS语法、git diff --check通过。临时目录测试覆盖跨IP/非法ID/运行中拒删、重复删除、重建Service仍隐藏、禁止访问已删文件、保留原材料/审计快照、重复请求拒绝及字幕输入排除。真实页面检查3条结果默认1条、历史2条，最新视频加载readyState>=2；历史展开在轮询后保留，取消/失败/删除递补用浏览器模拟响应验证。无页面错误、无真实删除或新收费任务；真实删除接口仅请求不存在的全0任务ID验证返回400。
- 当前无活动生成任务时，重新构建并重启本机9010服务（PID48978）；healthz成功。此前服务被其他工具从PID5054重启为46806，本轮保留并整合其最新修改。验证脚本/截图/result.json位于.local/diagnostics/scene-results/，check/build/service日志在.local/diagnostics/scene-results-*.log。
- 用户刷新即可使用；未迁移、推送、部署；未删除任何现有成片。本请求无未完成项。这里“删除”为持久移除记录，尚未提供磁盘文件清理/回收站界面。

## 已交付：视频发现增加已下载页签（2026-11-15，Codex）
- “全部视频”旁新增“已下载”；按state.downloadStatus请求既有下载分类接口，切换保留当前IP、账号、关键词、日期、显式点赞条件和排序，重置页码。默认全部/过万/精确仍为未下载内容；进入账号作品仍清除旧条件。已下载不套用隐式视频号过万门槛，低赞/零赞下载也能找到。
- 已下载复用播放、保存、切片、提取文案，不显示选品；标题/说明/空状态明确当前分类。购物车已下载入口保留；未新增数据模型或迁移。修改index.html（含app.js缓存版本）、app.js、scripts/test_frontend.cjs、README与architecture。
- 验证：make check全量通过（Go tests/vet、Python62、Node27），git diff --check通过。新增页签查询/隐式门槛、筛选往返保留、旧响应隔离回归。
- Playwright真实本地页面从账号“查看该IP作品”进入达总IP，显示达达新商业4条本机下载（含0赞）；播放2466可读取真实视频。账号/IP/关键词/日期/点赞切换保留、空状态均验证，无页面错误、无写API或下载/生成请求。截图/脚本/result.json在.local/diagnostics/discovery-downloaded/，全量检查日志在.local/diagnostics/discovery-downloaded-check.log。
- 保留其他工具修改；未重启、推送或部署。刷新页面即可使用，本请求无未完成项。

## 已优化：生图风格聚焦主讲人穿搭、严禁居家违和背景 + Seedance 2.0 统一使用通用 10 秒数字人训练口播台词（2026-11-16，Antigravity）
- 根因：
  1. 原片人物常处于持麦演讲/讲课状态（如任务 `1104781eeae84a53a8d841809c5d610f` 原图 `6.jpg` 为膝上七分身持麦演讲），而原 `style.go` 中「接地气生活风」「知识书房」「户外街拍」包含“温馨客厅、社区小店、书架、暖色台灯、城市街景”，且 `analysisPrompt` 未限制描写鞋子与景别，导致生图模型把镜头拉远成穿帆布鞋站在家庭书柜+床头台灯前的违和画面。
  2. Seedance 2.0 生成的 10 秒视频本质是给超级编导做「视频生数字人」训练的通用底片模板（最终口播音频与嘴型由超级编导按后续所选文案重新合成，一条底片可复用于任意文案），因此无需耦合某条具体业务文案，使用涵盖全元音与双唇闭合音、不含触发挥手/比划数字词汇的通用 10 秒标准普通话训练台词效果最好。
- 修改：
  1. `HzTechGoBackService/service/scene/style.go`、`workbuddy.go`：将 7 项风格重塑为围绕【主讲人衣服穿搭】的风格体系（`自动匹配（主讲人得体穿搭）`、`亲和松弛装（接地气讲师穿搭）`、`气场正装（峰会演讲穿搭）`、`干练轻商务（高管内训穿搭）`、`新中式儒雅装（商道/国学讲师）`、`明快高能量装（公开课主讲穿搭）`、`极简智感装（TED式主讲穿搭）`），背景统一限定为匹配演讲/讲课动作的讲堂、沙龙会场、企业内训厅、峰会舞台或演播空间，严禁居家客厅、书架、台灯、木地板，并锁定原图景别、禁止描写鞋子防止拉远成全身照。
  2. `HzTechGoBackService/service/scene/seedance_combo.go`、`scene.go`、`HxTechPages/assets/scene.js`：统一使用 10 秒通用数字人训练台词（`seedanceUniversalScript10s = "真正有价值的经验，往往藏在日常的细节里。把每一件小事做扎实，时间自然会给出最好的答案。"`）配合 `generate_audio: true` 生成带清晰人声的 10 秒训练底片，任何 IP、任何视频均可独立直接生成并复用于任意文案。
  3. 实测验收任务 `e65c1fd42330430d9428def6c205f1f0`（`task_coGmgg5sJzIaELx8VZ82isCA1hoMQa8w`）：Seedance 2.0 单图 10 秒成片已成功生成并归档，经 `ffprobe` 校验含 10.03s H.264 视频流 + 10.08s 48kHz AAC 清晰口播人声音轨。
- 验证：`gofmt`、`node --check HxTechPages/assets/scene.js`、`go test ./service/scene/... ./web/...` 全部通过；已重新编译并重启 9010 服务。

## 已修复：Seedance 2.0 单图生成视频开启清晰人声并自动注入当前视频文案台词（2026-11-15，Antigravity）
- 根因：任务 `6068adf969854e25837b46bd10c24047`（`Seedance 2.0 · 10秒 · 图片 #5`）之所以没有声音且未念文案，是因为此前单图按钮（`/seedance-single/:index`）触发了 `NaturalMotion: len(selected) > 0` 分支，强制传了 `generate_audio: false` 并使用静音提示词（“不要求朗读具体文案，不生成可听见的语音”），且未读取视频对应的文案裂变/提取台词。
- 修改：
  1. `HzTechGoBackService/service/scene/seedance_combo.go`、`scene.go`：移除静音分支，所有 Seedance 2.0 视频（含单图 10 秒与多图拼接）统一强制 `generate_audio: true`；新增 `resolveVideoScript`（按优先级自动读取 `.local/copy-variants/{ip}-{video}.json` 已入库裂变稿/首篇裂变稿、`production_copies`、`video_transcripts`、`production_drafts`）与 `scriptForSegment`（按每段时长截取完整句子台词），通过 `buildSeedanceTalkingPrompt` 将具体口播台词注入 Seedance 2.0 提示词，并持久化 `SeedanceCombo.Script`。
  2. `HxTechPages/assets/scene.js`：单图按钮与确认弹窗改为「1 张图 → 1 段 · 10 秒 · 带文案清晰人声」，已生成静音旧片支持点「重新生成带声音视频」，卡片展示 `🎙️ 口播台词`。
- 验证：`gofmt`、`node --check HxTechPages/assets/scene.js`、`go test ./service/scene/... ./web/...`（含新增 `TestSeedanceSingleVideoIncludesScriptAndAudio`）全部通过；已重新编译并重启 9010 服务。

## 已验证：开拍收费模版真实生成一次（2026-11-16，Claude Code，用户同意扣费测一条）
- 提交（与卡片按钮同一请求）：`POST /api/v1/kaipai/jobs {"source_key":"video:3027","task_name":"SKM0011","params":{"parameter":{"material_id":"SEC0002"}}}`（网感模板·台式综艺，源为用户本地上传 15.6s 原片）。任务 `kp-1794758609-6336cd771647`，开拍 task_id `t_mt1a3i5n7baa2219fe-4d57-4792-90ef-a0e78c96423d`，约 70 秒 success，结果 URL 来自 action-common.meitudata.com，已下载到 `.local/kaipai/jobs/<id>/output.mp4`：HEVC 1080×1920 30fps + AAC，15.60s，9,986,450 字节；文件接口 200 video/mp4。抽帧确认台式综艺效果（自动标题「9步赢信任」、逐句彩色描边字幕、结尾大字）。共计扣开拍额度 1 次。
- 证明可用：`{parameter:{...}}` 包装、SDK 参数/动态选项校验、上传-扣费-异步-下载、结果 URL 提取。
- 修复：结果卡片原显示「💎 SKM0011」，改为按目录显示「💎 网感模板 · 台式综艺」（kaipai.js `paidJobName`，目录加载后重绘结果；v=20261116-kprun1，静态文件无需重启）。
- 注意：开拍输出为 HEVC；内置浏览器（Chromium/macOS）实测可内联播放，但 canPlayType('hvc1') 为空，部分非 Safari/Chrome 环境可能无法内联播放（下载不受影响）。如需要可在下载后用 ffmpeg 转 H.264，目前未做。动态字幕 SKM0009 未实测。

## 已修复：开拍收费模版「拉取没反应」（2026-11-15，Claude Code）
- 根因：用户已配好 MT_AK/MT_SK，拉取其实成功（开拍 v2 目录 9 项能力），但 SDK 2.0.2 返回 `{mode,source,entries:[...]}`，`scripts/kaipai_adapter.py` 只认 `tasks` 键，于是 `tasks:[]`；前端无加载态、0 条时也无提示，看起来像没反应。另：v2 Schema 把用户字段放在 `params.parameter` 下，模板列表需另调 `get_params_field_options`（SDK 注明只读不扣费）。
- 修改：
  - adapter：从 `entries` 生成 tasks（`task_name=material_id`）；对 `parameter.*` 中带 `options_source` 的字段调用 `get_params_field_options` 内联真实选项 `{value,label,preview}`，失败写 `options_error` 不吞掉；结果 URL 提取增加递归兜底（找任意 http(s) 视频链接）。
  - Go：目录拉取超时 30s→90s（多一次选项调用）。
  - kaipai.js（v=20261115-kpcatalog1）：识别嵌套 `parameter` Schema，提交时包成 `{parameter:{...}}`；字幕类筛选加入「网感」并只取视频任务；按钮拉取中显示「⏳ 正在拉取开拍模版…」并禁用，旁边显示「拉取时间：开通 N 项能力，其中字幕模版 M 个」；拉取为 0 或失败均给出明确提示（错误保留在页面不被重绘清掉）。
  - 新增 `scripts/test_kaipai_adapter.py`（4 项：只对 options_source 字段取选项、取选项失败可见、嵌套视频 URL、无视频 URL 返回空）。
- 真实结果（只读，未扣费）：账号开通 SKM0001 视频画质修复超清、SKM0003 视频AI消除、SKM0004/0006/0008 图片类、SKM0009 动态字幕、SKM0010 智能混剪、SKM0011 网感模板、SKM0012 文字快剪；网感模板真实选项 44 个（台式综艺、元气卡通、爆款促销…本地生活·橙黄），均带官方预览图。
- 验证：make check 通过（Go、Python、Node 27）；等监控抓取结束（busy→false）后重启 9010（PID 46806，日志 .local/manual-service.log）；浏览器 1280 宽实点拉取：按钮出现加载态，完成后 45 张收费卡（动态字幕 + 44 网感模板，44 张预览图），无横向溢出。未点击任何收费生成，`run` 路径（含 `{parameter:{material_id}}` 包装与成片 URL 提取）尚未真实跑通。

## 已交付：台词工作台 收费/免费模版 + 结果接续展示（2026-11-15，Claude Code）
- 页面（kaipai.js 重写，app.css 末尾 .kp-* 样式）：1 选视频；2「选模板，点一下就生成」分「🆓 免费模版 / 💎 收费模版（开拍）」两页签（记住上次选择），每张模板卡带预览图与「用这个生成」按钮，一点即提交；生成结果直接接在模板下方「本视频的生成结果」，按时间从左到右横向排列、新结果追加在末尾并自动滚到，切换视频即切换结果；其他视频的成片折叠在「其他视频的历史成片」。收费卡片二次确认扣费。修复结果行把整页撑出横向滚动（min-width:0）。
- 免费模版（scripts/local_subtitle_render.py，自研、不调用开拍）：原「简洁黄白」外新增 经典白字黑边、综艺大黄字、黑底白字条（新增 sub_box 圆角底条）、红白强调；新增 alternate_yellow 开关与 preview 子命令；Go 新增 GET /api/v1/kaipai/local/templates/:tpl/preview（模板 ID 白名单正则，缓存 .local/kaipai/previews）。
- 收费模版：只从账号真实开拍目录生成卡片（字幕类任务；若其 Schema 有 template/style/模板/风格 枚举则每个选项一张卡，可带官方预览图），不预设不猜测；SDK/凭据状态与配置、拉取目录移入收费页签；原逐项参数表单保留在「高级」折叠内。（2026-11-15 经用户同意已安装 SDK，见下条；MT_AK/MT_SK 仍未配置，收费模版未真实拉取/生成。）
- 开拍 SDK 安装（2026-11-15 用户同意）：从 docs/开拍字幕接入评估.md 记录的官方地址 action-public.meitudata.com 下载 ZIP（48,533 字节），ZIP SHA256 `5bc0f931…a43e` 与 wheel SHA256 `d27254e0…ba69a` 均与 2026-11-11 记录及包内 SHA256SUMS 一致；用 `uv pip install --python .venv/bin/python <wheel>` 装入项目 .venv（.venv 无 pip），新增 action-api-sdk 2.0.2、alibabacloud-oss-v2 1.4.1、crcmod-plus 2.3.6、pycryptodome 4.5.0。wheel 不在 collector-requirements.txt（非 PyPI），重建 .venv 后需按此重装。无需重启：GET /api/v1/kaipai/status 实时返回 sdk_installed:true、ak_configured:false；收费页签显示「✅ 开拍 SDK 已安装 · ⚠️ 未配置 MT_AK / MT_SK」。下一步：用户在收费页签自行填入 MT_AK/MT_SK，再点「拉取开拍模版（只读不扣费）」。
- 上传：/api/v1/kaipai/sources/upload 免除全局 1MB 请求体限制，去掉 500MB 上限与 5 分钟前端超时（与切片上传同一问题）。
- 验证：新增 3 项渲染测试（全部模板可出预览、黑底条确有底框、关闭交替的模板颜色不变）；make check（Go 全包、Python 62、Node 26）与 make build 通过。构建期间 service/scene 曾因其他工具进行中修改（seedanceNaturalMotionPrompt）编译失败，等其恢复全绿且无运行任务后重启 9010（PID4246）。5 个预览接口 200 image/jpeg，非法 ID 404，3MB 上传越过中间件到达格式校验；浏览器确认两页签、5 张预览卡、视频3027 的 4 条结果横向接续且页面无横向溢出。未点击生成，未产生新成片。

## 已交付：生产流水线双入口、五步操作与右侧任务概览（2026-11-15，Codex）
- 保留既有左侧导航；production.js/CSS新增「数字人视频 / 视频二创流水线」双入口，右上角素材管理复用文案池、图片池、声音管理，返回制作流程保留入口及步骤。图片数字人使用既有草稿/音色/批量任务。
- 二创五步：来源与切片、优选帧、换装换背景与视频生成、文案裂变、数字人合成。各步可直接进入、前后切换；优选帧每页6张，保留手动选优、存图、主图与AI选优。第3步复用原场景/底片库与WorkBuddy/Seedance/动作迁移能力，第4步独立裂变入池，第5步从整个当前IP视频库选择底片/文案/声音，底片可复用不同口播；导航本身不触发收费生成。
- 右侧概览按当前IP/全部IP筛选计算真实下载、切片、已优选视频及当前片源优选帧数，不混用全局与当前IP计数。本机当前达总3/3条、林佳1/1条、全局35/35条均实际检查。
- SceneWorkflow/SceneProduction打开时定位第3/5步；自动后台挂载不抢跳步骤。步骤切换只隐藏面板、不重建编辑/播放器；刷新相同数据保留DOM，切IP拒绝晚到的旧切片响应；隐藏的视频暂停播放。第2步「单张去换场景」进入配置，不再凭导航自动提交生图。
- 验证：make check全量通过（Go tests/vet、Python62、Node26；上游Python资源关闭警告仍在），JS语法及git diff --check通过。Playwright真实本地页面验证双入口、五步独立、6帧翻页、素材返回、刷新DOM、IP/全局统计、合成视频/文案选项跨步骤保持、1100/390宽度不溢出、模拟空列表；无pageerror、无收费请求。日志/脚本/截图位于.local/diagnostics/dual-workflow/。
- 验证期间本地服务被其他工具重启导致一次连接拒绝，恢复后完整重跑通过；本轮没有操作服务重启。期间其他工具新增Seedance训练语音与台词工作台功能，均保留，没有修改其业务代码。底片已有训练语音不决定第5步最终口播文案。
- 修改production.js/production.css、scene.js/scene-production.js入口、app.js生产页说明、index.html资源版本及文档。本轮仅界面与流程，不重复生成视频、不改历史素材、不做迁移/推送/部署。刷新页面即可使用。

## 已对齐数字人拍摄须知 SOP：移除本地硬循环拼接 + Seedance 2.0 开启清晰人声与固定机位（2026-11-15，Antigravity）
- 根因（对照《数字人拍摄须知》1~6条与任务 `bb00a713c5ec42deb8976563b9d7331e` 抽帧分析）：
  1. 拍摄须知第 3 条明确说明：「数字人的动作是按照拍摄时动作顺序播放，结束后再倒放达到连贯的效果」。而此前 `scripts/superdir_video.py` 用 `ffmpeg -stream_loop -1` 在本地将 5 秒视频正向硬切复制了 6 遍拼成 30 秒，直接破坏了超级编导云端自带的「正放结束后自动倒放」连贯机制，导致成片每 5 秒出现一次画面硬切跳帧。
  2. 拍摄须知第 5 条明确说明：「声音这个因素对训练的结果有非常重要的影响，视频中的声音越清晰，杂音越少，训练出来的数字人形象口型效果会越好」。此前 `portrait.go` 传了 `generate_audio: false`、提示词要求闭嘴不说话、`superdir_video.py` 用 `anullsrc` 静音轨覆盖，导致训练时既无清晰人声也无自然说话口型。
  3. 拍摄须知第 2、6 条要求：固定机位、说话娓娓道来、动作克制有节奏、不出现强指示性动作。此前提示词含“镜头缓慢推进”，导致首尾人物比例变化（从全身推到半身）。
- 修改：
  1. `scripts/superdir_video.py`：移除 `-stream_loop -1` 本地硬循环补 30 秒逻辑，保留原片真实时长与原始清晰音频流（`0:a:0`），交由超级编导云端按原片时长训练并自动做正放+倒放连贯合成。
  2. `HzTechGoBackService/service/scene/portrait.go`、`seedance_combo.go`、`scene.go`：Seedance 2.0 开启 `generate_audio: true`，单图默认时长提升至 10 秒，新增符合 SOP 的 `seedanceTalkingPrompt`（固定机位不推拉镜头、标准普通话清晰娓娓道来、无背景音乐、克制微幅有节奏手势），新增 `concatSegmentsKeepAudio` 保留生成的人声音轨。
  3. `HxTechPages/assets/scene-production.js`、`HxTechPages/assets/scene.js`、`HxTechPages/index.html`：同步更新界面说明与确认弹窗文案。
- 验证：`gofmt`、`node --check`、Python 21 项单元测试、`go test -v ./service/scene/...` 全部通过；已重新编译并重启 9010 服务（`/healthz` 200）。未自动发起新的收费生成任务。

## 已接入并实测通过加白提交：Seedance 2.0 人物先加白（Ark Asset 认证）再生成视频（2026-11-15，Antigravity）
- 根因：Seedance 2.0（`doubao-seedance-2-0-260128`）对直接传入公网 `https://` URL 的真人首帧图会触发 `InputImageSensitiveContentDetected.PrivacyInformation` 拦截拒绝。必须先通过火山方舟 Ark OpenAPI（`CreateAsset` → 轮询 `GetAsset` 至 `Status=Active`）将人物图注册为受控主体资产（`asset://asset-...`），再以 `asset://` 引用提交给绑定同一火山账号的 Seedance 2.0 中转站（`POST /v1/videos`）。
- 实现（对标 `openClawtoolmanage/portrait/ark.go` 与 `videogen/relay.go`）：
  1. 新增 `HzTechGoBackService/service/scene/portrait.go`：实现火山 Ark OpenAPI HMAC-SHA256 签名客户端（`CreateAssetGroup` / `CreateAsset` / `GetAsset`）、本地人像资产缓存（`.local/scene/portraits.json`，复用前向 Ark 核验 `Active` 状态）以及 Seedance 2.0 中转站 `multipart/form-data` 提交（`POST /v1/videos`，`metadata.content[0].image_url.url = "asset://..."`）与状态轮询（`GET /v1/video/generations/:taskId`）。本机凭据存于 gitignore 的 `.local/scene/portrait_config.json`（权限 `0600`）或环境变量，源码零硬编码密钥。
  2. 更新 `HzTechGoBackService/service/scene/seedance_combo.go` 与 `scene.go`：`StartSeedanceCombo` / `generateSeedanceSegments` 及单图 `Video` 在调用 Seedance 2.0 前自动获取人物图公网 HTTPS 地址、执行 `WhitelistPortrait` 拿到 `asset://asset-...`、持久化 `asset_uris` / `task_ids` / `stage`，再提交 Seedance 2.0 渲染并拼接归档。
  3. 更新 `HxTechPages/assets/scene.js` 与 `HxTechPages/index.html`：展示 `🛡️ 已加白 asset-...` 徽章、实时加白/渲染阶段提示及按钮文案。
- 验证：
  - `gofmt`、`node --check HxTechPages/assets/scene.js`、`go test -v ./service/scene/... ./web/...`（含新增 `TestSeedancePortraitWhitelistFlow`）全部通过。
  - 重新编译并重启 `127.0.0.1:9010`，对刚才因 `PrivacyInformation` 失败的真实任务 `74e948c5a27a4245ab00f81f1acf1fa9`（`media_id: 3873`）实测调用 `POST /api/v1/production/ips/1/scenes/74e948c5a27a4245ab00f81f1acf1fa9/seedance-combo`：自动完成 Ark 加白（`asset://asset-20261115181658-5phjw`，`Status=Active`）并成功创建 Seedance 2.0 视频任务（`task_88gCxLlEbxVsKYC0RFxQCksKS9KWu4Ic`），不再报 `PrivacyInformation`，后台正在轮询渲染成片。

## 已交付：动作迁移分段衔接修复（上一段末帧作造型参考）（2026-11-15，Claude Code）
- 试验 A（scratchpad）：image=上一段末帧 + reference_videos → 服务端直接拒绝“model minimax-video-h3 does not allow first/last frames together with reference materials”，未生成。
- 试验 B：reference_images=[上一段末帧]（不再用原造型图）+ reference_videos + 固定机位提示词 → 约 3.5 分钟出 5 秒段。与第 1 段拼接后第 10 秒处姿势连续（握拳靠头两侧一致）、构图基本一致，仅剩轻微水平位移；明显优于此前硬切。样片 .local/screenshots/motion-chained-test.mp4、motion-chained-join.jpg（scratchpad 手工拼接，未替换任务 bca38d27 已入库的旧成片）。
- 代码：motion.go 第 2 段起提取上一段末帧（motion_last_<段长>_<k>.jpg）作为 reference_images 并使用 motionChainPrompt；首段仍用所选造型图。恢复生成时同样基于已有上一段。未加交叉淡化。
- 验证：make check（Go 全包、Python 59、Node 26）与 make build 通过；空闲时重启 9010。新逻辑经服务端到端的多段真实运行尚未做（仅试验 B 的单段验证）；三段以上的累积漂移未知。积分消耗 CLI 仍未回报。

## 真实验收：原片动作迁移整条出片，段间衔接未达标（2026-11-15，Claude Code）
- 用户授权后对任务 bca38d27（原片 3027，15.6 秒，造型第 6 张）经新接口真实运行：10 秒段被接受（seconds=10，约 7.5 分钟），5 秒段约 3 分钟，总约 11 分钟；成片 motion.mp4 15.0 秒、768x1344、30fps、无音轨，已自动进入场景视频库（engine=motion，待入库）。未触发 5 秒回退。积分消耗 CLI 未回报，需在 WorkBuddy 账户核对（按此前约 15 积分/秒估算约 230）。
- 质量：全程手势与原片逐时刻对应良好，人物/藏青针织衫/书架背景一致。但第 10 秒拼接处是可见硬切：第 1 段过程中镜头逐渐拉远、人物偏左变小，第 2 段从造型图的构图重新开始（人物更近、绿植位置不同）；且第 2 段开头约 0.2 秒先出现造型图自身的姿势（横手）再跟上原片动作。样片与对照：.local/screenshots/motion-full-test.mp4、motion-full-compare.jpg、motion-full-join.jpg。
- 结论：单段内效果达标，多段拼接尚不能当作连续训练素材。待验证的修复方向（未做，需再花积分）：下一段用上一段成片最后一帧作为 image 首帧/造型参考，使构图与姿势连续；或提示词固定机位。10 秒以内的原片可单段直接使用。
- 本轮未改代码、未重启。

## 已接入、整条待真实验收：原片动作迁移视频（2026-11-15，Claude Code）
- 新增 service/scene/motion.go 与 motion_test.go；Job 增加 motion 字段；路由 POST /production/ips/:id/scenes/:job/motion {index}、GET …/motion/file[?download=1]。流程：frames.Prepare 取任务原视频 → ffprobe 时长（上限 120 秒）→ 按 10 秒整段 + 余量 5 秒段切分（不足 2 秒的尾巴丢弃；15.6 秒 → 10+5）→ 每段压成 720p 无声参考片，连同 768 宽造型图 JPG 调 WorkBuddy VideoGen（reference_videos + reference_images，10 秒段传 seconds=10，5 秒段不传，不传 enable_audio）→ 每段裁到参考时长并去音轨 → concatSegments 拼接为 motion.mp4。不做去标识处理。
- 降级与恢复：首段在 10 秒规格下被服务端直接拒绝（无文件、无 CLI 错误）时整体改为 5 秒分段并写备注；CLI 超时/中断不自动重试（可能已计费）；分段文件按 attempt+段长+序号保存，失败或服务重启后同一造型再点「继续」只生成缺失分段；换造型或成功后重做则新开 attempt 并先归档旧成片。
- 与超级编导衔接：成功后以 engine=motion 自动归档进场景视频库（library.go archive/Import 增加 motion），production/video_source.go 与 scene/production.go 允许 motion 引擎，页面三处引擎标签增加「原片动作迁移」，可直接走已有「关联文案 · 用超级编导生成口播」。
- 页面（scene.js）：每个任务的合成视频区下新增「🕺 原片动作迁移（推荐）」：选造型图、生成/继续按钮、分段进度、播放下载；提交前二次确认积分消耗。静态版本 *motion1。
- 验证：新增测试覆盖分段计划（15.6→10+5、回退 5+5+5、120 秒上限）、使用任务原视频与所选造型、入库 engine=motion、失败后复用 attempt；make check（Go 全包、Python 59、Node 26）与 make build 通过。确认无运行中任务后重启 9010（PID33309，日志 manual-service.log），health 200，新路由对不存在任务返回 400，浏览器确认区块与文案渲染，未点击生成。
- 未验证（需真实积分，15.6 秒原片约 230 积分）：10 秒参考段 + seconds=10 是否被接受；段间衔接观感；整条流程真实出片。此前仅在 scratchpad 验证过 8 秒参考 → 5 秒成片。超级编导极速克隆要求 30 秒以上，15.6 秒成片仍会被既有逻辑循环补足，建议用户提供 30 秒以上原片。

## 验证：原视频动作迁移换装（WorkBuddy VideoGen reference_videos）（2026-11-15，Claude Code）
- 目的：用户希望一条原视频裂变多条不同服装/场景且演讲动作自然；生成动作（三图合成/单图生视频）在超级编导长文案下会循环重复。验证“保留原视频真实动作，只换造型”。仅在 scratchpad 直接调 CLI 试验，未改项目代码。
- 结果：可行。参数 reference_videos=[原视频片段]、reference_images=[换装定妆图 clean_6]、aspect_ratio=9:16、不传 seconds 与 enable_audio，约 6 分钟生成 5.17 秒 768x1344 24fps 视频；与原片前 5 秒逐帧对比，手势节奏基本一致，人物/藏青针织衫/书架背景与定妆图一致，真人未被拒绝。样片 .local/screenshots/motion-transfer-test.mp4，对比图 motion-transfer-compare.jpg。
- 已确认的限制：带参考视频时自动切到 minimax-video-h3，该模型强制生成音轨（传 enable_audio=false 直接报错，需生成后去音轨）；参考素材内联上传，17MB 原片报 “Request body larger than maxBodyLength”，压到 720p/1.2Mbps（约 2MB）可过；15.6 秒参考 + seconds=10 被服务端约 20 秒内拒绝且无原因（未区分是时长还是 seconds 导致），8 秒参考不指定时长成功但只出 5 秒。成片左上角同样带“AI生成”标识。CLI 未回报视频积分消耗（credits 字段为 0），实际扣费需在 WorkBuddy 账户核对；两次失败是否扣费未知。
- 未验证：按 5 秒分段覆盖整条原片后的段间衔接；更长原片；image(首帧)+reference_videos 组合；其他造型的一致性。
- 下一步（待用户确认）：把“动作迁移”接入变场景流程——原片切 5 秒段，每个造型逐段生成后拼接成与原片等长的训练视频，再交超级编导克隆。

## 已生成待用户验收：单张主图15秒动作小样（2026-11-14）
- 用户授权15秒小样，沿用场景bca38d27的第一张换装图（index6），居中裁为720×1280参考，固定单图与文案#3“先理解客户、落实承诺”动作主题。动作脚本为放下横手、稳定讲述、一次小幅强调、自然收尾；未提交超级编导训练（当前最低30秒）。
- WorkBuddy工具schema的seconds由当前模型决定；初次能力查询因工具白名单没包含VideoGen未找到，补上后只读查询成功。首次实际请求在参数校验被拒：默认minimax-video-h3强制生成音频，不允许enable_audio=false，没有返回视频任务；移除该参数后成功，一次真实视频生成，平台回报credit233.57。
- 输出`.local/scene-samples/single-image-15s/`：原视频、motion-preview.mp4静音副本、reference.jpg、request.json及request-audio-auto.json、两次调用日志、state.json、contact-sheet.jpg。实际15.083333秒、362帧、24fps、768×1344 H264（原片另带AAC）；FFmpeg完整解码通过，静音版仅移除音轨、不重编码、不删AI标识。
- 采样预览显示手臂从横伸自然落下，中段低幅手势，收尾稳定；没有人为拼段或循环。仍有镜头轻微推进、手势多于脚本一次的偏差，未宣称完全达标、未试听评判/逐帧人工标注。用户需直接观看小样验收。
- 本轮未改生产逻辑、未重启、未覆盖历史库、未重新建模；未自动继续其他收费生成。git diff --check通过。若继续产品化，需增加单图时长/动作脚本配置、输出规格与质量校验，且不能把15秒直接当作满足30秒训练要求。

## 已分析：最终口播动作重复与不自然，质量未达标（2026-11-14）
- 文案#3成片555帧/25fps/22.2秒，回溯实际为WorkBuddy ImageGen/VideoGen，不能归因Seedance。三图按6→17→5选优顺序，由横手/手靠脸/举手组成，不是连续动作关键帧。
- 读取全部源片、训练片、成片帧并生成采样对照：10.333秒源片被-stream_loop补30秒，10.36/20.68秒附近姿态重置；最终身体动作最佳重复偏移10.32秒，与源片周期吻合。原始生成阶段已有反复手势和长保持；源片实际768×1152而非9:16，后续pad形成黑边。
- 新增scripts/audit_scene_motion.py（只读、无云端调用）和docs/口播动作质量反向分析-20261114.md，证据图与指标在.local/diagnostics/scene-motion-audit/。脚本两次运行通过，完整读取视频帧；视觉结论来自采样帧，未做逐帧人工标注/试听评分。git diff --check通过。
- 建议优先取消机械循环补时、用连续自然动作素材、三图作为候选选稳定主图；再做同图同文案模型对照。当前Seedance渠道首帧独立分段也不能保证连接，换模型尚未验证改善。
- 本轮仅分析，没有新收费生成、修改生产逻辑、重启、替换成片或宣称质量已修好。下一步需用户确认具体优化路线后实现并验收小样；保留其他工具改动。

## 已修复并真实出片：视频模型类型误判与提交卡住（2026-11-14）
- 用户22:03:50提交文案#3任务fcceaf780f924a4c943e1b07c475181f，报“返回的形象不是极速视频数字人”。只读查询确认模型353194、团队57321、源片名称匹配，status/audit_status均2，真实返回type=3。
- 根因：官方UI分类Fast=2（model/info查询参数）与create_fast(fast_type=3)返回子类型混淆；适配器错误只接受type2。其次已返回模型ID后首次查询报错，任务仍停video_model_submitting，被worker跳过。
- 修改scripts/superdir_video.py：兼容视频子类型2/3，保留团队/就绪校验并增加模型ID严格校验；首次查询前持久化waiting，已受理提交不会被查询失败卡住。新增先红后绿的实际type3、提交后查询失败、非视频/错误ID回归。更新architecture中的旧判断说明。
- 在job文件锁内以只读API复用缓存模型353194恢复任务，未重新上传/训练，未重启服务；后台沿原文案完成TTS与合成168054。任务真实success，output.mp4为22.2秒、1080×1920 H264+AAC，适配器ffprobe及FFmpeg完整解码通过；worker-error已清除，关联文案#3与源片SHA保留。质量尚未由用户试听/口型审核，不把出片成功等同于效果完全达标。
- 验证：`.venv/bin/python -m unittest discover -s scripts -p 'test_superdir*.py'` 21项通过，git diff --check通过。未推送、未部署、未迁移数据库，保留所有其他工具的修改。

## 已交付：视频切片「5 步裂变流水线」工作流排版 + 超级编导在线守护开关（2026-11-14）
- 按用户参考图将「生产流水线 → 视频切片」右侧详情页重构为清晰的 5 步流水线布局（`HxTechPages/assets/production.js`、`HxTechPages/assets/production.css`、`HxTechPages/index.html`）：
  1. **顶部 5 步进度条（`.pl-stepper`）**：`1. 选定片源视频` → `2. 智能切片 (20张)` → `3. 选3张 & 变场景` → `4. 生成裂变文案` → `5. 数字人合成 & 字幕`，随当前视频切片/选优状态实时点亮。
  2. **左侧 5 张编号步骤卡（`.pl-left-col`）**：
     - `① 片源视频`：缩略图、来源账号、归属 IP、已就绪状态与「上传新视频 / 下载 20 张 ZIP」。
     - `② 智能切片（共 20 张）`：改为横向紧凑胶片条（`.pl-filmstrip`）展示 `01`～`20` 帧，支持点击放大、`★选入` 与 `用图`；同时保留可折叠的 `<details>` 大图矩阵，解决原先 20 张大图把页面无限拉长的问题。
     - `③ 选择 3 张生成视频 & 换装换背景`：3 张横向精选卡片（带 `1/2/3` 顺位角标、`换场景` 复选框、`⚡ 设为主图`、`＋ 存图池`）+ 右侧第 4 张虚线卡「↻ 重新智能选 3 张 / 3 张全存图池」，下方内嵌 `#prodSceneBar` 变场景工作台。
     - `④ 生成文案（智能提取 + AI 裂变 3 条）`：内嵌 `#prodCopyVariant`（含「🔥 女强人·上头带刺」独立人设）。
     - `⑤ 数字人合成 & 音色口播配置`：内嵌 `#prodSceneTalk` 面板与快捷展开/去台词工作台加字幕入口。
  3. **右侧悬浮预览与进度汇总栏（`.pl-right-col`）**：9:16 竖屏手机预览框（带黄白字幕样式示意）+ 流水线进度汇总卡（当前绑定 IP、切片帧数、1080×1920 规格、去水印说明与三枚核心动作按钮）。
- 超级编导会话守护开关（`HzTechGoBackService/service/production/keepalive.go`、`HzTechGoBackService/web/production.go`、`HxTechPages/assets/production.js`）：顶部新增 `🛡️ 会话守护：开启（20分）` 按钮（默认开启，可随时点击关闭）与 `立即续期` 按钮，只读探测 `user/info` + `model/list` 保活，不触发任何扣费接口。
- 验证：`node --check` 全部前端脚本通过，`go test ./service/production/... ./web/...` 通过，9010 服务在线运行。

## 已交付：视频入库/完整历史保留，场景与口播配置内嵌（2026-11-14）
- 用户要求生成视频全部显示、加入当前IP视频库，变场景记录/设置与口播关联不再弹窗，直接放在切片页面下方。
- 查现有任务：IP1原片3027仅两条成功combo（bb44949f、bca38d27），原3张图按三图合一条生成；旧单图3个XMLink视频均failed，不补造第三条。拟加不可变视频库、旧成片导入/加入库、重生成前归档、独立库视频生成入口和内嵌面板，保留所有其他工具改动。
- 已实现 scene/library.go、library_test.go 与库API，旧成片导入、单条/全部加入库、独立视频副本、重生成前保留旧版、按库素材关联生成、首帧封面。成功版本自动保留，不依赖手动加入库才能防止覆盖。scene.js与scene-production.js均改为页面内section，在切片配置/文案下方展开收起；按当前IP全库选择素材，生成快照保存source_clip_id。
- 本地恢复并加入库两条10.333秒成片（a3a5ff45a6094853aa8ff209ab88ae1f / a955b019c9a847e365750892354b9803）；重启后2条/已入库2保持，两条视频Range206、封面200 JPEG、跨IP文件404。没有第三条完整成功成片，不把中间片段和失败任务冒充完整视频。
- 验证：make check全量通过（Go tests/vet、Python56、Node26），scene/production/web race与定向vet通过；追加封面后定向Go tests和make build通过。新增测试覆盖重复导入、两版独立保存、入库标志不丢失、跨IP/非法路径拒绝、失败任务不计数、库素材ID快照。
- 实际浏览器走生产流水线→IP1→原片3027→变场景设置：配置section紧接prodSceneBar，两个视频卡片、全部入库成功，文案配置位于prodSceneTalk且有两个视频选项，无modal、无pageerror；等待轮询确认播放器节点未被重建。截图 `.local/diagnostics/scene-library-inline.png` 和 `scene-talk-inline.png`。确认无运行任务后已重启最新9010（exec session29138）。本轮未发起新收费生成，无迁移、推送或外部部署。

## 已接入、云端待验收：场景视频关联文案并调用超级编导（2026-11-14）
- 用户要求场景成片与文案关联后，用超级编导生成口播。新增 scene-production.js、production/video_source.go、scene/production.go、superdir_video.py 及对应测试；扩展生产任务、生成器、上传器、scene路由、前端入口与状态、Makefile。保留现有照片生成流程和所有其他工具修改。
- 当前官方前端公开 bundle 确认 `model/create_fast` 使用 training_video_oid、ftype=3、fast_type（默认3）；极速训练要求30秒至8分钟。10/15秒场景片需明确说明循环补足30秒，不冒充已满足原片时长。
- 场景成功视频下新增「关联文案 · 用超级编导生成口播」；裂变文案每篇新增「配场景视频生成口播」。同一窗口选择当前原片的场景视频、裂变结果/当前IP文案池、音色和语速，保存文案ID、全文、视频来源及独立视频快照；请求ID稳定复用，校验预览文本与存储一致。生成进度和成片可在窗口及生产流水线查看。
- 模型缓存按IP/真实团队/视频SHA隔离并加文件锁；首次训练后供其他文案复用，提交不明持久化阻止重复建模，不伪造模型或生成成功。先核验团队/音色；训练模型type=2且审核通过后才进入已有TTS与compose链路。
- 验证：make check（Go全包tests/vet、Python56项、Node26项）与make build通过；production/scene/web race通过（macOS链接器有既有LC_DYSYMTAB警告）。使用真实10.333秒源片在本地循环补足30秒、1080×1920/25fps+AAC静音轨，9,790,552字节，完整解码通过，仅保存诊断文件 `.local/diagnostics/scene-talk-training.mp4`。
- 浏览器验证场景视频入口选中指定视频、文案入口选中第2篇裂变、音色/文案加载、按钮可用、无pageerror；修复下拉框宽度溢出后复验通过，截图 `.local/diagnostics/scene-talk-link-dialog.png`。初次文案入口测试因临时验证容器被侧栏遮挡超时，调整验证容器至main后实际点击通过。
- 确认无运行中任务后，9010已重启至新版（exec session94643），health200、新路由对缺失关联信息返回400、原WorkBuddy成片Range206/2,042,596字节。本轮未选择用户的具体文案/声音提交收费任务，云端视频建模是否接受循环素材、口型质量、最终成片均未实测，不应描述为端到端生成成功。无需数据库迁移，未推送或外部部署。

## 已接入：合成视频 WorkBuddy CLI / Seedance 2.0 双入口（2026-11-14）
- 用户更正第二个按钮为 Seedance 2.0，不是 ChatGPT。修改 scene 前后端及针对性测试，保留现有 WorkBuddy 成片，Seedance 单独保存任务和输出。
- 只读线上模型目录确认 XMLink Seedance 2.0 已启用、仅声明首帧能力；因此按每张 5 秒依次拼接，不声称首尾帧平滑衔接。本轮不自动提交收费任务。
- 双按钮、独立任务/成片、分段提交与轮询、失败恢复和下载路由已实现。通过 Go 全包 tests/vet、scene/web race、JS语法、make build；浏览器只读验证双按钮与说明、无 pageerror，截图 `.local/diagnostics/scene-dual-video/buttons.png`。新增回归覆盖未知提交复用完全相同请求/素材编号、平台拒绝停止后续段、保留 WorkBuddy 结果、跨IP拒绝、重启不自动提交。
- 等待已有 WorkBuddy 合成任务 `bb44949f53aa4249952fb51b4b809cf6` 成功后，确认所有生产/场景/字幕任务空闲，重启9010至新版（exec session 4655）。`/healthz` 200，新 Seedance POST 路由对不存在任务明确400（无收费调用），原 WorkBuddy 成片 Range GET 206/2,042,596字节。浏览器重载确认两个按钮、Seedance可点击、已有WorkBuddy播放器保留，无pageerror；截图 `buttons-with-original-result.png`。
- 未完成的质量验收：Seedance 未实际收费出片，不能将模拟接口测试描述为真人片源实测通过。此前 XMLink 曾拒绝真人图片或因缺少公开素材链接拒绝请求；本次按钮如遇拒绝会明确显示，不自动切换模型或重开收费单。无需数据库迁移，未推送、未部署其他项目。

## 已分析：逐帧复核后确认动态复刻未达标（2026-11-14）
- 用户提供 `Downloads/file (3).mp4` 要求逐帧比较；SHA-256 与 `file (2).mp4` 相同。新增只读诊断脚本 `scripts/inspect_subtitle_motion.py`，生成全片30fps的16页配对字幕帧、逐字入场大图与 `evidence.jpg`，位于 `.local/diagnostics/kaipai-motion-audit/`。完整结论见 `docs/开拍逐帧差异分析-20261114.md`。
- 确认本地每句仅两张静态图，缺目标3.467–4.100秒逐字发光/模糊转清晰、10.600秒整句缩放；同时有显现时间、单/双行布局和蒙版时段差异。目标标题矩形灰带可见，撤回此前“无独立灰带”的过强结论，成片不能证明内部真实分层。上轮测试通过不能作为视觉达标证据。
- 本轮按用户比较/询问难度的请求完成诊断，没有修改渲染或替换成片。下一步若继续实现，需要字级时间轴/字形图层、按句动效类型、独立标题灰带与蒙版关键帧；先做两个短片段的同文案逐帧拟合，再推广全片。不能承诺拿不到原字体/曲线时逐像素一致。

## 已交付：二次调优「简洁黄白」标题、四角聚光与防闪渐变（2026-11-14）
- 用户用图1/图2/图3指出标题、光效范围与切换闪烁后，新增标题几何、真实椭圆光圈采样、30fps 时间渐变三项红色回归；旧实现分别因标题黑描边/行距/投影不符、左右整条边固定 alpha 230、蒙版整张瞬时切换而失败，修复后字幕专项 7/7 通过。
- 标题按图3同文案量测校准：字号保持约 8.5% 画宽，改为 1.8% 细描边、负行距收紧两行、下移灰影 `(6,8)`，位置略上移；TOP 仍只负责文字，不把光效重新接回标题层。当前任务保留用户填写的「先解决问题 / 再谈自己的产品」。
- 光效按真实成片的 5×8 亮度网格重建为非对称椭圆聚光：画面中段两侧仅轻暗，越接近上下端与四角越深，解决旧版“左右黑墙、中心光圈过窄”。蒙版状态仍按真实 9-cue 节奏，但每次开关加入 0.30 秒 smoothstep 淡入淡出并跨 cue 空隙保持状态；实测边缘单帧亮度最大跳变由 `0.687` 降到 `0.055`（约降 92%）。
- 已用原视频重渲染并替换 `.local/kaipai/jobs/loc-1794625760-9bb06599fb38/output.mp4`（15.67 秒、1080×1920、30fps、5,712,550 字节）；替换前版本备份为 `output.before-gradient-title-fix.mp4`，诊断版及关键帧在 `.local/diagnostics/kaipai-ground-truth/gradient-v4/` 与 `local-gradient-v4.mp4`。
- 验证：Python 全量 52 项、`go test ./service/kaipai ./web`、`make build`、`git diff --check`、FFmpeg 完整解码均通过；服务重启后 `/healthz` 200、Range GET 206/总长 5,712,550，浏览器工作台已实际播放新成片。未重新调用开拍或任何收费能力，未提交、未推送、未部署。

## 已交付：用 VIP 真实成片校准「简洁黄白」并修复重启后成片消失（2026-11-14）
- 正确开拍路径是 `/ai-edit → 网感剪辑 → 简洁黄白`；此前 `/subtitle → /editor` 是基础字幕入口，旧任务 `1881797493399036` 又属于另一个账号，所以切换 VIP 后看不到原任务。经用户授权上传真正原视频 `/Users/fuzhoujinsanjuyuanzhou/Downloads/file.mp4`（15.60 秒、1080×1920、25fps，SHA-256 `22f0f119bbc0847fd3cd4649b1da63901be99065f2a51db1eaa873bc428e086c`），真实任务 `1881804898435650` 已 1080P 导出到 `/Users/fuzhoujinsanjuyuanzhou/Downloads/file (2).mp4`（30fps、27,153,697 字节）。未产生额外购买。
- 真实视觉结论：TOP 标题没有独立灰色横幅；灰暗区域来自独立镜头蒙版。蒙版是人物中心透亮、四周强暗的径向聚光，并按 9 个 cue 以 `关/开/开/关/开/开/关/关/开` 动态出现。正文位于约 68%–70% 高度，按整行黄/白节奏显示，先第一行再第二行；不是固定把句尾 2–3 字标黄。开拍自动标题为「做生意先解决问题 / 9步积累好口碑」，部分 cue 另有模糊/缩放入场。
- `scripts/local_subtitle_render.py` 已将 `_build_scene_mask_overlay` 与 `_build_top_title_overlay` 完全分层，TOP 不再生成满屏背景；加入径向/上下/侧边暗角、9-cue 蒙版节奏、自然两行切分、逐行显现、整行黄白节奏、标题与正文独立宋体字形，输出统一为 30fps。当前本地任务仍保留用户填写的标题「先解决问题 / 再谈自己的产品」。
- 该轮成片当时为 5,193,592 字节，现已由上方二次调优版替换；旧版备份仍为同目录 `output.before-mask-font-fix.mp4` 与 `output.before-vip-ground-truth.mp4`。逐帧诊断和对比产物在 `.local/diagnostics/kaipai-ground-truth/`。
- 成片“导完后左侧不见”的根因是 `Job.OutputPath` 不写入 JSON，服务重启加载任务时又未按约定路径恢复，导致文件存在但 `/jobs/:id/file` 返回 404。`service/kaipai/loadJobsLocked` 现恢复 `<Root>/jobs/<jobID>/output.mp4`，新增 `TestJobFileRestoresConventionalOutputPathAfterRestart`；重启后浏览器已实际播放该任务，Range GET 返回 `206` 与总长 `5,193,592`。
- 验证：字幕专项测试 5/5、Python 全量 50 项、`go test ./service/kaipai ./web`、`make build`、`git diff --check` 均通过；服务重启后 `/healthz` 200、成片接口 206。仍非像素级一致之处仅为开拍完整的模糊/缩放入场动画，本地目前主要复刻蒙版节奏、布局、字体、黄白节奏和逐行显现。未提交、未推送、未部署。

## 已交付：同一任务锁定唯一造型 + 合成视频真实验收（2026-11-14，Claude Code）
- 问题：XMLink 任务 70c6e30b（只换衣服·演讲舞台）三张出现米色/灰色两种西装——平台路径只有风格方向“正装或商务休闲西装”，每张自行选色。
- 修复：每个任务只决定一套具体造型并作为硬约束写入每张提示词（lockedLookCN：“服装唯一指定为：…”）。XMLink 也经 main.go 注入的 scene.AnalyzeReference（WorkBuddy glm-5v-turbo 看首张）得到具体服装/背景；失败或无 CLI 时用每个风格的固定唯一造型 defaultLooks（无“或”）。看图提示要求服装/背景唯一确定、禁止“或”/“/”/模糊色系。WorkBuddy 路径在 image2 参照之外也追加该约束。XMLink 仍只能传 1 张参考图，一致性靠文字约束，弱于 WorkBuddy。新增 TestPlatformJobLocksOneLook。
- 真实验收（用户授权）：任务 bca38d27（视频3027，第6/17/5张，WorkBuddy·换衣服+换背景·自动）三张均为同一藏青V领针织衫+白T+深色牛仔裤、同一书架台灯绿植背景，1024x1536。随后合成视频：VideoGen 接受 last_image 与真人首帧，两段各 5.17 秒，拼接为 10.33 秒 768x1152 30fps H.264，动作连续自然、造型背景一致，无降级备注。首次合成于 02:52 被其他工具重启服务中断（失败记录正确），重试成功。
- 视频左上角带 WorkBuddy“AI生成”框标识（不同于图片右下角“AI生成 WorkBuddy”），现有去水印脚本只处理右下角，未去除。依据《人工智能生成合成内容标识办法》不得恶意删除生成内容标识，本轮不扩展去除；页面文案改为说明保留该标识。
- 提醒其他工具：重启 9010 前请检查 .local/scene/*.json 中 status/combo.status 是否为 running，避免中断收费生成。
- 验证：make check（Go 全包、Python 45、Node 26）与 make build 通过；空闲时重启本机服务 PID88023，combo/file 200 video/mp4，download=1 返回附件。scene.js 版本 scene6-look。

## 已交付：三张优图统一造型并合成一条视频（方案3黄金路线前三步）（2026-11-14，Claude Code）
- 统一造型（workbuddy.go）：每个任务只做一次 glm-5v-turbo 看图理解（首张），三张共用同一服装/背景方案；第 2、3 张额外以第 1 张成图作 image2 参照，按改动范围要求复刻相同服装和/或背景（只换衣服时保留各自原背景，只换背景时保留各自原服装）。解决之前“自动匹配”三张衣服各不相同、无法拼成一条视频的问题。XMLink 生图仍只用共享提示词（平台限制 1 张参考图），一致性无保证。
- 一条视频（新增 combo.go，路由 POST /production/ips/:id/scenes/:job/combo、GET …/combo/file[?download=1]）：任务全部成功图片按选优顺序 A→B→C，每段用 WorkBuddy VideoGen 首帧+尾帧(last_image) 5 秒生成，ffmpeg 统一尺寸/30fps 拼接成 5×(n−1) 秒（3 张=10 秒）连续视频，再整体去水印。尾帧不被接受（未出文件）时该段仅首帧重试一次并注明“段间硬切”；CLI 超时不自动重试（可能已计费）。重启时 running 置 failed。XMLink 任务的图片同样可用 WorkBuddy 合成视频。
- 页面（scene.js，在其他工具新版弹窗基础上增量）：去掉每张图的“生成视频”按钮（仅保留旧单图视频历史与未知提交恢复），每个任务下新增「N 张合成一条 X 秒连续动作视频」块，含积分估算、二次确认、进度、播放与下载。XMLink 真人拒绝/缺公网链接错误改为可读中文。
- XMLink 视频失败根因（任务 70c6e30b 实际返回）：Seedance InputImageSensitiveContentDetected.PrivacyInformation——平台判定首帧含真人即拒绝；另一张为平台“需要可访问的首尾帧链接，任务未提交”。真人形象视频无法走 XMLink Seedance，不做规避。
- 超级编导：本项目已有照片→create_photo→TTS→compose 流程；“视频生数字人”需 /model/create_fast（training_video_oid、ftype），本地包未能确认视频克隆 ftype 取值，且为收费真人克隆，本轮未接自动提交，页面明确提示下载 MP4 后在超级编导「数字分身」手动上传。
- 验证：新增 combo_test.go（3 张成功图只生成 1 条视频、按顺序传入 3 张、ComboPath；anchorPrompt 按范围保留）；make check（Go 全包、Python 45、Node 26）与 make build 通过。空闲时重启本机服务 PID78292；浏览器打开任务 70c6e30b 确认合成块“6→17→5，2 段×5 秒”与中文错误提示，未点击生成。
- 未验证：WorkBuddy VideoGen 是否接受 last_image、是否同样拒绝真人首帧、实际拼接观感（需一次约 100～200 积分的真实生成）；统一造型后三张实际一致性。

## 已交付：放大并优化「一键变场景」弹窗（2026-11-14）
- 弹窗从紧凑表单升级为最大 1320px 的场景工作台：独立渐变标题区、当前 IP/视频范围提示、三步配置卡（生成引擎 → 画面变化 → 补充要求）、突出的一键生成主操作，以及单独的场景任务记录区。
- 引擎选择改为两列大卡片；换衣服/换背景、整体风格与默认设置重新对齐；说明文字改为提示卡。历史任务图片卡最小宽度提高，结果图使用大尺寸完整预览。800px 以下自动切换单列、按钮满宽，没有横向溢出。
- 仅改 `scene.js` 的弹窗结构、`production.css` 的局部样式及 `index.html` 的 CSS 缓存版本，不改生成参数、接口、默认设置或任务逻辑，也未触发任何生图/视频/计费操作。
- 验证：`make check` 全部通过（Go 全包测试/vet、Python 45 项、Node 26 项）；`git diff --check` 通过。实际浏览器在默认宽屏及 700×900 窄屏打开弹窗验收，配置与任务状态读取正常，布局无横向溢出。

## 已交付：本地视频上传不限大小 + 精选3张内联变场景选择条（2026-11-14）
- 上传根因：router.go 全局中间件把所有请求体限制为 1MB（仅图片上传放宽 13MB），本地视频 >1MB 时 FormFile 失败并误报“请选择要上传的视频文件（最大 500MB）”。现对 `POST /production/ips/:id/slices/upload` 不设上限，删除 frames.go 与 production.js 的 500MB 检查和前端 5 分钟超时，错误文案改为“未收到视频文件或上传中断”。实测 3MB 非视频文件已越过中间件到达格式校验；图片上传限制不变。
- 精选3张面板下新增选择条（scene.js `SceneWorkflow.mountBar`，production.js 挂载 `#prodSceneBar`）：生成引擎单选 WorkBuddy CLI / XMLink Seedream 5.0 + Seedance 2.0；改动为可勾选“换衣服”“换背景”（至少保留一项）；风格下拉；补充要求输入；“用勾选的 N 张直接生成”打开弹窗自动提交（XMLink 未配 Key 或能力不足时停在弹窗提示，不提交）。选择即保存默认（/scene/preferences），弹窗同样改为勾选并共享同一默认。顶部按钮改名“变场景记录/设置”。
- 切片详情在视频数据未变时不再随轮询重绘，避免输入框失焦。静态版本 production.js/css scene-bar1、scene.js scene4-bar。
- 验证：make check（Go 全包、Python 45、Node 26）与 make build 通过；空闲时重启本机服务 PID68010（此前 PID60719 为其他工具重启）。浏览器验证：选择条渲染、取消换背景保存为 outfit、阻止两项全取消、弹窗同步；验证后默认已恢复 workbuddy/both/auto，未触发生成。另核对用户 02:12 实际任务 c85d6f6c：3/3 成功，均为 1024x1536 竖版，看图理解准确识别女性白色亮片T恤，成图同人物换浅蓝衬衫+书房，水印已去除。
- 未验证：XMLink 引擎从选择条直接生成（会产生平台计费）；超大视频（GB 级）实际上传耗时与磁盘临时文件占用。

## 已交付：WorkBuddy 换场景修复与“看图理解+风格可选”一次生成（2026-11-14）
- 根因：本机优先命中的 ChatCut 内置 codebuddy CLI 中 ImageGen/VideoGen 是 deferLoading 延迟工具，只能经 ToolSearch + DeferExecuteTool 调用；旧代码只传 `--tools ImageGen`，模型看不到工具，回复“ImageGen not available”或在文本里伪造 Bash 调用，导致“未输出图片文件”。另实测默认模型及 Read 工具并不能真正看到图片（会臆测成“中年男性深色西装”），只有 `glm-5v-turbo` + ViewImage 能如实识别。（附带发现：frames 选优用的是 glm-5v-turbo + Read，可能同样没有真正看图，未改动，待核实。）
- 改动（service/scene/style.go 新增、workbuddy.go、scene.go、web/scene.go、assets/scene.js、index.html 版本 scene3-style）：
  1. 每张图两步：①glm-5v-turbo+ViewImage 看图理解人物性别/年龄/气质/原服装背景/光线，按所选范围与风格写英文提示词（结果 analysis/outfit/background 存入任务并在卡片展示“AI 看图”）；失败回退通用风格提示词并标注。②默认模型经 ToolSearch→DeferExecuteTool 调一次 ImageGen（image1 参考图、input_fidelity=high、size=1024x1536、quality=high），换衣服+换背景一次完成；从 stream-json 工具结果读取 localPath，失败才回退目录快照。VideoGen 同样改为延迟工具调用（参数已用 ToolSearch 核对 schema）。
  2. 改动范围：换衣服+换背景（默认）/只换衣服/只换背景；风格：自动匹配人物（默认）、接地气生活、演讲舞台、商务办公、直播间、知识书房、户外街拍；补充要求改为可选。自有模型引擎同样使用该范围/风格提示词。
  3. 默认设置：`GET/PUT /api/v1/production/scene/preferences` 存 `.local/scene/preferences.json`；弹窗“设为默认”或成功提交后自动保存，未改动则一直沿用。旧任务无 mode/style 视为换衣服+换背景/自动。
- 验证：新增 style_test.go（范围/风格校验、提示词按范围保留、默认设置持久化、分析 JSON 解析、真实 stream-json 转义格式的路径提取）；make check（Go 全包、Python 45、Node 26）与 make build 通过。真实 CLI 小样：视觉理解正确识别女性白色亮片T恤、文字贴图；随后一次真实 ImageGen（约5–10积分）产出同一人物、米色针织衫+书房背景、字幕已去除的图片（该次未传 size，为 1024x1024；新代码传 1024x1536，尚未实测竖版尺寸）。未在页面上点击真实生成三张图，未生成视频。
- 用户授权后在服务空闲（无子进程、busy=false）时 SIGTERM 重启，新 PID59488；healthz 200，/scene/preferences 返回默认 both/auto 及 7 种风格，connection workbuddy_available=true，首页加载 scene.js?v=20261114-scene3-style。
- 未完成/下一步：页面实际点击一次三张生成验收竖版尺寸与人物一致性；核实 frames 选优是否真正看图。

## 已交付：视频口播文案裂变（2026-11-14）
- 精选图下增加文案裂变面板，当前视频口播提取→沿用框架生成3篇→预览/复制/入当前IP文案池。新增service/copyvariant、web/copyvariant.go、assets/copyvariant.js，窄幅修改main.go/production.js/index.html/Makefile，保留其他工具scene改动。
- 用户说明专家位于WorkBuddy“专家·技能·连接器”，允许无法直调时使用CLI。本机CLI代理列表命令不可用，未确认该专家标识；最终直接复用现有CLI运行时和登录，不冒称调用指定专家。关闭工具与MCP、独立临时目录、glm-5.0-turbo；只用已成功转写正文，不以标题冒充口播。
- make check/make build通过；copyvariant无效/重复结果、重启中断、跨IP隔离、真实保存正文与重复入池回归通过；go test -race ./service/copyvariant及vet通过（既有macOS链接器警告）。真实CLI小样验证返回3篇。
- 本机在监控idle、无在途生图/视频时重启PID42572。CUA选择达总视频2466点击“提取口播并裂变3篇”，成功提取1191字原文，实际生成839/755/818字三篇，页面框架及全部结果可见；结果保存在.local/copy-variants/1-2466.json。尚未替用户点击入池或发布，保存路径由隔离数据库测试验证；本轮未生图/视频。
- 当前视频裂变结果为最新一次，重新裂变会替换该视频的结果面板，已入池文案保留。口播ASR错字及模型输出事实需用户审核，页面提示原文核对。原文框架分析保留来源观点，不代表平台机制已独立事实核查。
- 生图一致性核对：现有平台与WorkBuddy路径均实际传参考图，要求同一身份、脸型/五官/发型/年龄/体型，仅换服装背景；本轮未改动并发编辑中的生图代码，视觉一致性仍待实际出图审核。

## 已交付：一键变场景接入 WorkBuddy CLI 生图/生视频与自动去水印（2026-11-14）
- 完成内容：
  1. **新增图像/视频双模去水印脚本**（`scripts/workbuddy_clean_wm.py`）：
     - 图片模式：右下角 ROI 自适应局部中值+低饱和度检测 + `cv2.inpaint(INPAINT_NS)` + 羽化融合，实测 `1024x1024` 样图水印区高频梯度下降 `87.7%`。
     - 视频模式：多帧时序中值提取静态水印笔画掩膜 + 逐帧 `cv2.inpaint(INPAINT_TELEA)` 羽化修复 + `rawvideo` 管道直推 FFmpeg `libx264` 合成，实测 `1280x720` WorkBuddy 样片（121 帧）去水印后高频下降 `60.5%`、时长与音轨完整。
  2. **后端双引擎支持**（`HzTechGoBackService/service/scene/workbuddy.go`、`scene.go`、`web/scene.go`、`main.go`）：
     - `Job`/`Input` 新增 `engine` 字段（支持 `"workbuddy"` 与 `"platform"`），默认支持 WorkBuddy CLI（内置 `ImageGen` 图生图 + `VideoGen` 首帧生视频，完成后自动调用 `workbuddy_clean_wm.py` 去水印，无水印图片入 IP 图片池，无水印视频通过 `GET /api/v1/production/ips/:id/scenes/:job/video/:index/file` 提供播放与下载）；同时完整保留自有模型（XMLink Seedream / Seedance 2.0）。
     - `GET /api/v1/production/scene/connection` 返回 `workbuddy_available` 状态。
  3. **前端引擎切换弹窗**（`HxTechPages/assets/scene.js`）：
     - 新增「生成引擎」下拉切换：`WorkBuddy CLI（内置生图/生视频 + 自动去水印）` 与 `自有模型（XMLink Seedream / Seedance 2.0）`，选 WorkBuddy 时无需填写外部 API Key 即可直接一键生成无水印场景图和无水印视频。
- 验证：`node --check HxTechPages/assets/scene.js`、`go test ./service/scene/...`（含 `TestWorkBuddySceneImageAndVideo`）、`go build` 全部通过；实测真实 WorkBuddy 图片/视频去水印成功；本机 9010 服务已重启，`/api/v1/production/scene/connection` 返回 `workbuddy_available: true`。

## 已交付：精选图默认全选换场景（2026-11-14）
- 修改production.js、scene.js与service/scene：三张优图默认全选，可取消部分；直接传参考帧，无需设主图/入池。修复恢复生产视图时IP未初始化。
- 后台校验1至3张当前精选帧，拒绝空选、重复或已失效帧；重试任务编号核对图片集合，防止同编号切换输入。旧请求未传indices仍默认三图。
- 验证make check、make build通过；新增重试图片集合回归。CUA确认刷新自动恢复达总，默认5/8/19全选，取消8后弹窗显示5/19两张、预估122点。真实本机POST空数组正确拒绝，未触发收费生成。
- 确认数字人任务均成功、场景任务为空且监控idle后重启本机，PID37097，healthz200。未改平台或数据库。

## 已交付：小红书采集防风控优化与安全验证自动续期（2026-11-14）
- 根因诊断：
  - 桃子全球日记（`account_id=6`）并非 `web_session` Token 过期，而是此前 `scripts/xhs_collector.py` 在每次定时扫描（每 60 分钟）加载主页后，`enrich_posts_metrics` 对主页全部 32 篇笔记并发发起 `httpx` 请求（`Semaphore(5)`，2 秒内连发 32 次详情页请求且 TLS 指纹与浏览器不一致），触发小红书 `verifyType=124&verifyBiz=461`（`/website-login/captcha`：「为保护账号安全，请使用已登录该账号的小红书APP扫码验证身份」）；且触发后定时任务仍每小时盲目重试 14 次（`#230..#309`）。
  - 弹窗显示 `更新于 01/01 08:05` 是因为 `xhs-credentials.json` 缺少 `updated_at` 字段时 Go 零值时间 `0001-01-01T00:00:00Z` 在前端格式化所致。
- 修复与优化（`scripts/xhs_collector.py`、`HzTechGoBackService/service/benchmark/credentials.go`、`python.go`、`service/monitor/monitor.go`）：
  1. **消除并发详情页风暴**：查询 `.local/monitor.db` 跳过已入库笔记，每次巡检仅加载 1 次博主主页（最多串行补齐 2 条全新未入库笔记，请求量降低 97%）；`monitor.go` 更新已有作品时保留既有评论/收藏/分享与发布时间，不再因轻量主页扫描覆盖为 0。
  2. **过滤风控污染 Cookie 与自动续期回写**：剥离 `sec_poison_id`、`websectiga`、`acw_tc`、`loadts` 等临时风控字段，采集或登录成功时自动从浏览器上下文回写最新干净 Cookie 与 `updated_at` 到 `.local/xhs-credentials.json`。
  3. **Playwright 反自动化加固与拟人滚动**：注入 `--disable-blink-features=AutomationControlled` 与 `navigator.webdriver=undefined`，采用随机步长与延时滚动；若旧 `xsec_token` 失效自动回退基础主页 URL 重试。
  4. **支持一键弹窗过安全验证（免重抓 Cookie）与失败自动退避**：`run_login` 预加载已有 Cookie 打开专用窗口，直接呈现安全扫码验证页，手机小红书 APP 扫一下即恢复并自动更新凭据；遇到验证/登录异常时自动将 `next_check_at` 退避至 6 小时后，杜绝高频死磕，登录完成后立即恢复调度。
  5. **修复更新时间显示**：`CredentialStore.Status()` 在 `UpdatedAt.IsZero()` 时回退读取文件 `ModTime()`，真实接口返回 `2026-11-13T16:57:23Z`。
- 验证：`go test ./service/benchmark/... ./service/monitor/...`、`.venv/bin/python -m unittest discover -s scripts -p "test_xhs*.py"` 及 `go build` 全部通过；本机 9010 服务已更新重启。

## 发布核验：平台参考图接口1.0.506（2026-11-14）
- 用户明确授权本次接口发布。仅替换平台程序、VERSION、toolpages/version.json，保留配置与静态业务页面；发布前后确认无在途视频/克隆任务，备份及健康检查通过。
- 发布批次20261113T171012Z；服务端备份/home/code/OpenClawToolManage/distribution-deploy/backups/20261113T171058Z，已校验SQL备份293119327字节。
- 隔离导出源码并叠加本次4个Go文件，go test ./...、go vet ./web ./aigen及Linux构建通过。原工作树全包测试受忽略目录output历史Go碎片影响，未将其带入发布包。
- 公网版本1.0.506；公网及本机/image/capabilities通过。无效ref_media_ids=[-1]请求在生成前正确拒绝，前后余额相同。
- CUA：生产流水线→视频切片→达总视频2466→一键变场景；默认Seedream5.0/Seedance2.0，“一键生成3张场景图（预估183点）”已启用。未点击收费生成。恢复页面后需点击侧栏生产流水线初始化IP，曾观察到直接恢复视图未初始化，后续可修复导航恢复。
- 仅接通和发布验证，未声称真实图片人物一致性或视频生成成功；未提交或推送Git。保留其他工具改动。

## 本地交付：视频第一帧封面与场景裂变调用端（2026-11-14，平台已发布1.0.506）
- 修复切片列表错误download/preview路径，前后端使用media/poster。真实浏览器检查前7张封面均complete且naturalWidth>0，已正常显示。
- 在入池按钮前新增“一键变场景”与弹窗：本机Key设置、动态XMLink模型、三图参考生成、当前IP图片入池、审核后Seedance2.0视频、状态查询和视频播放。新增service/scene、web/scene.go、scene.js，main注册；任务/Key均在忽略目录.local/scene，密钥0600且不回显。
- 用户明确授权平台源码修改，已在openClawtoolmanage补通ref_media_ids与只读能力握手，详见该仓库platform-model-openapi票19。既有素材库上传原样复用。已安全保存本项目Key；线上/test与模型目录核验通过；授权发布1.0.506后/image/capabilities返回ref_media_ids=true，换场景入口已启用。
- 验证：make check和make build通过（Go全包/vet、Python45、Node26）；新增scene模拟回归7项通过，go test -race ./service/scene通过（既有macOS linker warning）。平台go test ./web ./aigen、vet、build通过。CUA验证按钮顺序、弹窗和缺Key禁用状态，未发起真实收费。
- 本机服务在确认两个IP均无在途数字人任务、监控idle后更新启动。本机更新无数据库迁移；后续授权远端发布见下。相对媒体URL兼容修正及回归已通过，本机最终更新PID25952；healthz、scene连接/列表及全部首帧路径检查通过。
- 下一步：实际使用时进行真实生图/视频及人物一致性验收；图片不明提交不自动重试。保留其他工具未提交修改。

## 已完成：侧栏导航换位（2026-11-14）
- index.html中交换生产流水线与检查记录：监控提醒 → 生产流水线 → 检查记录。其他改动保留。
- git diff --check通过；本机页面CUA核对菜单顺序正确。纯HTML换位，无后端重启或数据库操作。

## 当前任务：首帧封面与场景裂变接入（2026-11-14）
- 目标：修复切片列表封面，新增三张优图换装换背景及 Seedance 视频入口。拟改 web/frames.go、新增 service/scene 与 web/scene.go、main.go、production.js 及文档。保留已有未提交修改。平台外部参考图缺口与本项目 Key 尚需核实，不能静默降级文生图。

## 已交付：生产流水线「视频切片 · WorkBuddy CLI 选优」工作台（2026-11-14）
- 目标与范围：
  1. **流水线新增「视频切片」菜单 (`data-tab="slices"`)**：
     - 在「生产流水线 (`#view-production`)」顶部导航栏新增 `[视频切片]` 菜单（同时在「图片生成」第 1 步提供 `[✂️ 从视频切片选优]` 快捷入口）。
  2. **仅展示已下载视频，按生产 IP 一组一组分组排列，默认自动切片 20 张**：
     - 新增 `GET /api/v1/production/slices`：通过 `downloads.DownloadedIDs` 严格筛选本机已下载完成的视频，按归属 IP（`COALESCE(NULLIF(cart.ip_id, 0), account.ip_id, 0)`）分组展示，当前选中 IP 分组置顶。
     - 所有已下载视频默认自动排队提取 20 张均匀切片（`mode=count, count=20`，后台队列 `QueuePipelineSlices` 自动处理；点选视频时通过 `EnsurePipelineSlice` 优先切片）。
  3. **调用本机 WorkBuddy CLI 从 20 张切片中选出 3 张最优画面**：
     - 新增 `HzTechGoBackService/service/frames/workbuddy.go` 及 `GET / POST / PUT /api/v1/videos/:id/frames/workbuddy` 接口。
     - 自动合成带 `#1..#20` 编号的拼图索引表（`contact-20.jpg`）与各帧清晰度/曝光/构图稳定度指标，调用本机 WorkBuddy CLI（优先 `glm-5v-turbo` 视觉多模态模型读取拼图选片，次选 `deepseek-v4.1-flash`，画质评分引擎兜底）选出 3 张最优切片（含 `TOP 1 / TOP 2 / TOP 3` 排名、评分与中文入选理由），持久化至 `.local/frames/<id>-count-20-0/workbuddy_top3.json`。
     - 新增 `POST /api/v1/production/ips/:id/images/from-frame`：支持将选出的 3 张优图（或任意单张切片）一键存入当前 IP 图片池，或直接设为当前数字人生成主图。
- 验证：
  - `gofmt -w HzTechGoBackService && make check && make build` 全部通过（Go 全包测试含 `TestPipeline20SliceAndWorkBuddyPickPersistence`、Python 45 项单测、Node 26 项单测）。
  - 重启本机服务（Task 1682，127.0.0.1:9010），实测视频 `#120` 自动切 20 张并通过 `WorkBuddy CLI · GLM-5V 视觉选优` 选出第 1、8、19 张优图及理由。

## 已交付：筛选状态自动记忆与监控时间可视化/可配置（2026-11-13）
- 目标与范围：
  1. **默认记住上一次的筛选与页面状态**（`localStorage: automoney.ui_prefs.v1`）：自动记忆并恢复当前平台、视图、监控提醒平台范围（默认 `全部平台汇总`）、提醒类型（默认 `仅看达标提醒`）、日期范围、检查记录平台范围及上次设置的默认监控间隔，并加宽 `.notification-filters select` 避免长文字截断。
  2. **监控时间全面透出与直接配置**：
     - 后端新增 `GET / PUT /api/v1/monitor/schedule`（持久化至 `.local/monitor_schedule.json` 并同步 `benchmark_accounts`），支持配置检查间隔（`5~10080` 分钟）、每日监控时段（`HH:MM - HH:MM`）以及按全部平台/指定平台/单账号独立调整监控周期。
     - 前端在顶部状态栏、监控提醒页快捷配置栏（`#notificationScheduleBar`）、每条提醒卡片（显示 `⏱ 监控发现`、`📅 作品发布`、`🔄 监控周期` 与 `[⏱ xx分/次 ✎]` 按钮）以及 `#scheduleDialog` 弹窗中均可实时查看和配置监控时间。
- 验证：
  - `gofmt -w HzTechGoBackService && make check && make build` 全部通过（Go 全包测试、Python 45 项单测、Node 26 项单测）。
  - 重启本机服务（Task 1558，127.0.0.1:9010），实测 `GET /api/v1/monitor/schedule` 返回正常并刷新浏览器。

## 已交付：三平台监控条件区分与全列表平台标签（2026-11-13）
- 目标与范围：
  1. 明确并固化三大平台的不同监控内容与选品指标：
     - **视频号 (`wx`)**：监控视频作品，选品条件为 **👍 大拇指 > 10,000**（提醒文案修正为 `视频大拇指超过 10000`，并回填修正 `.local/monitor.db` 中历史视频号达标提醒文案）。
     - **抖音 (`dy`)**：监控短视频，选品条件为 **♡ 点赞 > 10,000**（或账号设定门槛）。
     - **小红书 (`xhs`)**：监控 **图文笔记 + 视频笔记**，选品条件为 **♡ 点赞 > 设定门槛**；收藏数仅展示、不参与判断（达标提醒明确区分 `视频笔记点赞超过...` 与 `图文笔记点赞超过...`）。
  2. 全量记录带上醒目平台标签与监控条件徽章：
     - 在工作区顶部新增三平台监控条件速览栏（`#platformConditionBanner`）。
     - 在 **视频发现**、**监控提醒**、**检查记录**、**对标账号**、**购物车（待下载/已下载）** 的每一条记录上统一展示平台标签徽章（`[视频号]` / `[抖音]` / `[小红书]` + `[视频笔记]`/`[图文笔记]`）与监控指标标签（视频号为 `指标：👍 大拇指`，抖音和小红书为 `指标：♡ 点赞`）。
     - 在 **监控提醒** 与 **检查记录** 新增提醒类型筛选（`全部提醒` / `仅看达标提醒（过万/超门槛）` / `仅看新作品发布提醒`）；监控提醒当前可明确选择 `全部平台 / 视频号 / 抖音 / 小红书`，旧版的“当前平台”选项已于 2026-11-16 替换。
- 验证：
  - `gofmt -w HzTechGoBackService && make check && make build` 全部通过（Go 全包测试、Python 45 项单测、Node 26 项单测）。
  - 重启本机服务（Task 1480，127.0.0.1:9010）并刷新浏览器标签页。

## 已交付：小红书互动数（藏/评/转）自动补全与评论列表提取（2026-11-13）
- 目标与范围：
  1. 解决小红书博主主页列表默认只返回 `likedCount` 导致显示 `藏 0 · 评 0 · 转 0` 的问题：在 `scripts/xhs_collector.py` 采集完成后并发请求详情页 `noteDetailMap.interactInfo`，自动补全每条作品真实的收藏数（`collectedCount`）、评论数（`commentCount`）、转发数（`shareCount`）与发布时间，并已对库内「桃子全球日记」32 条作品完成真实回填。
  2. 新增小红书笔记评论列表提取能力（`scripts/download_xhs.py --extract-comments` + `POST /api/v1/videos/:id/comments` + 前端「评论」按钮与 `#commentsDialog` 弹窗），支持一键拉取一级评论与二级回复（含昵称、点赞数、IP属地、时间）并支持一键复制全部评论。
- 验证：
  - `gofmt -w HzTechGoBackService && make check && make build` 全部通过（Go 全包测试、Python 45 项单测、Node 26 项单测）。
  - 真实 API 验收：`POST /api/v1/videos/2424/comments` 与 `2414` 真实返回完整评论及二级回复；重启服务（Task 1381，127.0.0.1:9010）并刷新浏览器标签页。

## 已交付：购物车下载分类与老魏作者核验（2026-11-13）
- 视频发现移除“已下载”标签，固定未下载筛选；购物车新增“待下载/已下载”，已下载包含所有真实成功文件（不依赖曾选品），24条服务端分页、IP筛选、首帧、播放、文案/切片/保存。发现页无已下载内容；导航改“购物车”，数字仍表示待下载选品数。
- /videos 新增 cart_ip_id 优先使用片源独立IP，未选品直接下载回退账号IP；已有关联0不回退。测试覆盖分页前筛选与继承/覆盖。
- 老魏排查：官方作者搜索唯一身份匹配账号7；实时run193成功12条、0新增。临时只读Go诊断读取getFinderObject原始5条，accountInfo.username全部匹配目标、nickName均老魏说ai；含用户指出的“今天线下培训福州头部教育机构”。临时文件已删除，未输出登录态。当前未复现串号，不能认定采集失败或确定原症状根因。
- 修补可证实的防护缺口：账号范围响应归属不符时拒绝展示（回归先红后绿）；等待Cart.sync期间切平台后refresh再次检查平台，避免旧流程重画；账号页标题明确“老魏说ai·未下载作品”。静态资源版本cart-library3，避免旧缓存。
- 验证make check与make build通过（Go/vet、Python45、当时Node26）；随后新增刷新回归及标题后单独前端22项通过，连同production-state5项共27项。CUA：购物车已下载17条，达总筛选14条，本机播放readyState4、时间持续推进、无错误；发现页下载标签0且下载徽标0；老魏12条标题含指定培训作品。截图cart-downloaded-library.png、laowei-verified-works.png。
- 本机服务空闲后正常SIGTERM重启，PID77511，healthz与cart_ip_id筛选返回正常；无DB模型变化/迁移/新下载/付费生成/提交/推送。已下载IP暂随原购物车关联或来源账号，界面仅待下载支持逐条修改IP，批量仍需保持网页打开。

## 当前任务：购物车下载分类与老魏账号排障（2026-11-13）
- 将已下载页移至购物车，发现页仅未下载；核验老魏账号身份、接口归属及列表并修复。拟改cart.js/app.js/index.html及必要后端、测试和文档。保留其他改动。

## 已交付：待下载购物车与 IP 直达关联（2026-11-13）
- 新增独立“购物车 · 待下载”导航及选品栏“查看购物车”，持久化选品、按当前平台/IP筛选、24条分页、逐条关联IP、移出与下载当前筛选列表。最多1000条待下载；下载成功隐藏，失败保留。完成项关联保留但当前不增加自动生产流程。
- 对标账号卡片直接提供“关联IP/修改IP”。新增账号IP专用接口只更新ip_id，不改监控规则或调度时间。以后选品默认继承来源账号IP，重复选择不覆盖片源独立IP，修改账号IP不追溯覆盖已选片源。
- 文件：dao/cart.go、service/cart及测试、web/cart.go及测试、dao/dao.go、main.go、web/router.go；cart.js、index.html、app.js、app.css、Makefile与说明文档。保留其他工具已有未提交改动。
- 验证：go test ./service/cart ./web 通过；make check && make build 通过（Go/vet、Python45项、Node23项、JS语法；上游已有ResourceWarning）。CUA真实选入老魏一条片源、关联达总、刷新确认保留，再恢复未关联并移出验收项；账号保存原有未关联状态成功。没有替用户绑定真实账号到新IP，没有触发下载或付费生成。
- 显式 make migrate 在00:54:20成功；迁移前SQLite备份.local/backups/monitor-before-cart-20261113-005417.db（0600）。待旧监控空闲后正常停止并启动新二进制，PID59090，healthz及GET/cart正常，日志.local/logs/manual-service.log。
- 截图：.local/screenshots/cart-pending.png（当前空购物车）、cart-pending-example.png（验收示例，已恢复移出）、account-link-ip.png（账号关联入口）。
- 限制/下一步：批量队列仍依赖页面保持打开；本次验证选品持久化与IP关联，未重新实测真实批量下载。后续可将购物车归属接入IP文案池及生产流水线。

## 当前任务：待下载购物车与IP关联（2026-11-13）
- 用户要求独立购物车页，待下载片源可关联IP，账号卡片直接关联IP。计划新增持久化CartEntry、cart服务/路由、独立cart.js与页面、账号IP直达操作，显式迁移；保留全部其他改动，不默认替用户绑定具体IP或触发下载。

## 已修复：老魏“查看作品”混入旧列表/默认筛选（2026-11-13）
- 当前页面实测按钮带account_id=7正确，但继承已下载和视频号默认过万条件，加载时仍显示上一账号列表。真实API不加点赞条件12条、account_id全部7，过万条件0条，含低赞/零赞；非数据库串账号。
- app.js新增openAccountWorks：锁定账号、清IP/搜索/日期/门槛/模式等无关条件，回未下载/第1页/按发布新旧，立即清旧列表和禁用分页；失败明确报错不回显其他作者。账号范围不加隐形过万门槛，可继续手动筛选；页面数量/说明/空状态标出账号名。绑定IP账号同时提供“查看作品”和“查看该IP作品”，避免账号与IP范围混淆。
- index.html app.js版本升20261113-account-works。前端回归先红（旧行仍在、隐形min_likes），修复后23项Node与JS语法通过；git diff --check通过。未改采集后端/数据库/凭据，无重启/迁移/提交/推送。
- CUA从账号页真实点击老魏“查看作品”：显示“老魏说ai·12条内容”，12个作者均老魏，前4条为workbuddy数字员工/教育机构培训/IT上门/自动领积分。截图.local/screenshots/laowei-account-works.png，页面留在老魏列表。仅展示已收录范围，不宣称该账号所有历史作品都已完整采集；全局视频发现仍默认过万。

## 当前任务：老魏“查看作品”显示其他视频（2026-11-13）
- 目标：复现账号跳转，核对筛选与真实入库归属，修复旧列表残留/筛选残留并回归。拟改app.js/index.html、前端测试与交接，保留其他工具改动。

## 已交付：小红书（图文与视频）对标监控、视频下载与图文/口播提取接入（2026-11-13）
- 目标与范围：
  1. 用户要求在平台导航中加入“小红书”（`[视频号] [抖音] [小红书]`），将小红书图文与视频都做成对标监控平台。
  2. 复用已安装的 Playwright 与浏览器环境，接入小红书适配采集器与独立凭据配置（支持扫码登录与手动 Cookie，提取 `window.__INITIAL_STATE__` 笔记与视频列表）。
  3. 后端 Go 服务、Monitor 调度、凭据存储、账号归属及前端页面无缝支持小红书博主添加（支持手机 `xhslink.com` 分享短链展开、博主昵称搜索解析、主页链接及 24 位 ID）、达标监控提醒、发现笔记/视频、选品加购物车、小红书视频笔记下载/本地播放以及图文笔记全文提取/视频口播提取。
- 实现与关键修改：
  1. Python 适配器：
     - `scripts/xhs_collector.py`：实现 `--mode doctor`、`--mode login`（专用窗口扫码，捕获 web_session/a1 并落盘凭据）、`--mode collect`（访问创作者主页，提取笔记卡片，规范化标题、封面 `https` 升级、点赞、评论、分享/收藏、区分图文/视频笔记 `nonce`，支持向下滑动分页）以及 `--mode resolve`（支持解析 `xhslink.com` 短链、笔记链接及直接按博主昵称搜索匹配 24 位博主 ID 与主页链接）。
     - `scripts/download_xhs.py`：新增小红书视频笔记下载与图文笔记全文提取脚本，支持从 `window.__INITIAL_STATE__.note.noteDetailMap` 提取完整正文（`--extract-note`）以及提取 H.264/HEVC 视频流并经 `ffprobe` 校验后落盘至 `.local/downloads/xhs/<id>.mp4`。
     - `scripts/test_xhs_collector.py`：包含 9 项专门针对博主主页解析、数值标准化、凭据解析和网络容错的单测，全部通过。
  2. Go 后端扩展：
     - `HzTechGoBackService/configs/config.go`：新增 `XhsCollectorScript`, `XhsProfileDir`, `XhsCredentialsFile` 配置项。
     - `HzTechGoBackService/service/benchmark/credentials.go`：凭据验证扩展 `ValidateFor(platform)`，支持小红书的 `web_session` 或 `a1` 登录 Cookie 校验与报错提示。
     - `HzTechGoBackService/service/benchmark/crawler.go`：PlatformCrawler 增加 `Xhs` 支持；FetchPosts 与 LoginPlatform 按 `platform == "xhs"` 分发。
     - `HzTechGoBackService/service/benchmark/python.go`：放宽作品校验支持 `xiaohongshu.com/explore` 链接；新增 `ResolveCreator` 调用 `--mode resolve`。
     - `HzTechGoBackService/service/monitor/monitor.go`：新增 `NormalizeXhs`、`NormalizeXhsWithHomepage`、`expandXhsShortLink`（自动展开 `xhslink.com` 手机分享短链提取 24 位 ID 与 `xsec_token`）及 `ResolveXhs`；`execute` 支持 `login:xhs`；`Apply` 识别 `xhs` 打标 `xhs_web` 并支持图文/视频笔记新发提醒。
     - `HzTechGoBackService/service/download/download.go`：接入小红书视频笔记下载（`runXhsPython` -> `.local/downloads/xhs/`）与笔记正文提取（`ExtractXhsNote`）。
     - `HzTechGoBackService/service/transcript/transcript.go`：小红书图文笔记直接提取完整笔记标题与正文；视频笔记支持下载后 Whisper 转写口播并回填笔记配文。
     - `HzTechGoBackService/web/connection.go` & `router.go` & `main.go`：完整注册双平台凭据存储、小红书下载与文案提取链路。
  3. 前端界面与交互：
     - `HxTechPages/index.html`：平台 Tab 增加 `<button id="platform-xhs" data-platform="xhs">小红书</button>`，放在抖音右侧；更新静态资源版本号 `?v=20261113-xhs-4`。
     - `HxTechPages/assets/app.css`：优化 `.platform-tabs` 边距与字号（`margin:18px 0 8px; font-size:13px; white-space:nowrap`），确保 `[视频号] [抖音] [小红书]` 单行并排无折行，新增 `.row-source.xhs-video` 与 `.row-source.xhs-note` 徽标样式。
     - `HxTechPages/assets/app.js`：修复 `renderVideos` 空列表分支 `wx is not defined` 变量作用域问题；修复小红书下载与文案弹窗误显示“抖音连接设置”问题；`safeCover` 自动将小红书 `http://` 封面升级为 `https://`；区分「图文笔记」（显示「提取图文文案」）与「视频笔记」（显示「选品 / 切片 / 提取文案 / 下载视频 / 播放」）。
     - `scripts/test_frontend.cjs`：扩充平台切换断言，覆盖视频号、抖音与小红书三平台。
- 验证：
  - `gofmt -w HzTechGoBackService` 格式化。
  - `make check` 全部通过：Go 全包测试通过；Python 45 项单测通过；Node 语法检查与 23 项单测全部 PASS。
  - `make build` 编译完成；重启后台服务（Task 1287，127.0.0.1:9010）。
  - 真实 API 验收：「桃子全球日记」视频笔记 `2414` 真实下载成功并通过 `ffprobe` 校验；图文笔记 `2416`（`#村咖`）真实提取完整图文正文成功。
  - 未改动其他项目，未进行 git commit 或 push。

## 已交付：下载状态分页与选品限制（2026-11-12）
- 视频发现独立“未下载·选品/已下载”标签，默认未下载；全部/过万/精确作为二级条件，不再清掉下载分类。切下载标签从第1页开始，保留已有服务端download_status分页和搜索筛选。
- 已下载视频与提醒不再显示选品，视频发现选品仅未下载；全选跳过已下载，下载成功自动移出选品，已下载页隐藏选品栏（正在批量下载进度仍可见），批量结束刷新分类列表。无后端/迁移/重启。
- 验证node --check app.js和21项Node通过，新增双平台已下载按钮消失与选品清理回归。实际页面未下载24个选品按钮、第1/12页；已下载0选品按钮、12个播放按钮、第1/1页。截图.local/screenshots/downloaded-no-selection.png，页面留在已下载。保留其他全部改动，未提交/推送。

## 当前任务：下载状态分栏与选品限制（2026-11-12）
- 未下载/已下载做独立分页标签，默认未下载，选品只保留未下载；已下载不显示选品、全选不加入已下载，完成后移出选品。拟改app.js/index.html及前端回归，保留其他未提交改动，无后端迁移。

## 已交付：图片优先的简洁量产工作台（2026-11-12 00:52）
- 用户要求“图→声音和文案→量产”，其他选项少。production主界面改为图片在上、声音/文案在下；直接上传自动选中保存，图片池选图后回制作页；图片必选，不能静默用旧形象替代。画幅固定竖屏，语速沿用已存值，标题/分类/保存收进文案管理，音色团队同步放声音管理，隐藏已有形象列表；旧接口兼容保留。已选图片25和音色/文案恢复正常。
- 文案池多选最多20篇（跨页保留、切IP清空），使用选中文案回主页面，显示篇数和标题，按钮“批量生成N条视频”；批量时隐藏无关的当前单篇正文，可改回当前文案。后台新增POST /production/ips/:id/batches和batch.go，独立图片/声音/文案快照、同批次重试幂等，整批发布前不可执行，失败回滚，旧崩溃孤立批次不会收费执行。当前IP存在未完任务先拒绝创建下一批；页面关闭已入队继续原worker处理。
- 成片三列小卡片（窄屏两列/一列），素材池页不再展示巨大的成片播放器。1280桌面和默认537px窗口实测，多选2篇显示正确、无横向溢出；未点击收费生成。页面留在2篇量产待提交，截图.local/screenshots/production-simple-photo.png，不代表已新生成2条。
- 验证make check/make build通过（Go全包/vet、41 Python、19 Node）；新增批次2篇快照/第二篇失败回滚/跨IP/重复/无图拒绝/幂等/未发布任务隐藏及路由跨源/无效输入测试；go test -race ./service/production ./web通过（macOS链接器已有LC_DYSYMTAB警告）。新服务PID31197，healthz200，真实batches路由错误输入返回400。部署前确认无运行采集和生成后正常重启；无迁移/提交/推送/远端部署。保留所有监控改动。
- 限制：本轮没有新的收费多条成片验收，复用此前图片成片成功链路；字幕仍未渲染。多选批次仅当前页面选择，不跨刷新保存；IP草稿/图/声音仍持久化。

## 当前任务：图片优先的简洁量产工作台（2026-11-12）
- 用户要求上传/选择图片，下方声音+文案，直接生成数字人；收起其他选项，图片必选。拟改production.js/css、production jobs批量快照/路由/测试、标题和协作文档；保留全部监控与其他未提交改动。
- 批量采用同一图片和声音配多篇IP文案，最多20篇，一次入队；不自动发起本轮收费合成验收。

## 已交付：采集Bug修复、选品车一键自动下载、IP关联与已下载一键播放（2026-11-12 00:53）
- 采集Bug修复：
  1. 修复微信作品列表包含非作品控制元素（如 `flag: {enableNewInquireResult: true}`）导致误报“微信作品缺少有效标识”的问题：在提取作品前严格过滤控制 flag，并在剔除非视频对象后重新比对上限。徐晶说 218 个作品全量拉取实测通过。
  2. 修复对标账号历史回溯到达末尾时（返回空列表），原逻辑误将正常到头识别为错误、抛出“无法确认账号无作品”的问题：识别到已带游标且返回空列表时，正确标记 `Complete=true, err=nil` 并更新 `history_complete=true`，消除无效重试。
- 选品机制与一键批量自动下载：
  1. 发现视频与监控提醒列表中每条卡片均增加“＋ 选品 / ✓ 已选品”按钮，支持多选管理，卡片具备高亮选中状态。
  2. 底部增加浮动选品操作栏：显示已选品数量，支持“全选本页”、“清空已选”以及“一键自动下载已选”。
  3. 一键批量下载具备并发排队与状态跟踪能力，按序下载并实时显示下载进度（如“正在下载 (1/5)：《标题》…”），下载完成后卡片状态实时转为已下载并可直接播放。
- 对标账号与生产 IP 关联与筛选：
  1. `BenchmarkAccount` 结构与数据库显式迁移新增 `ip_id`（关联 `production_ips`）与 `auto_download`（达标自动下载）字段。
  2. 账号编辑弹窗增加“归属生产 IP”选择下拉框与“达标时自动下载视频”开关，账号列表展示关联 IP 徽标。
  3. 发现视频与监控提醒顶部增加“全部生产 IP”下拉筛选；对标账号列表提供“查看该IP视频”快捷跳转按钮，点击后自动切换至视频发现页并过滤该 IP 下所有关联作品。
  4. 后台 Monitor 在监控到达标新视频且账号开启 `auto_download` 时，通过 `AutoDownload` 钩子自动入队下载。
- 已下载一键播放优化：
  1. 只要视频已下载（`media.status === 'success'`），点击视频封面播放按钮或“播放”按钮，直接弹出原生内置视频弹窗播放 `/api/v1/videos/:id/media/play`，支持进度拖拽（Range bytes）、全屏与本地保存，无需外部跳转。
  2. 覆盖监控提醒卡片，当提醒视频已下载时同样支持一键调起本地播放。
- 验证：
  - `make migrate` 显式迁移成功，`sqlite3` 结构校验新增 `ip_id`、`auto_download`。
  - `make check` 全绿通过（Go 全包/vet、Go 路由/筛选单元测试、41 项 Python 单元测试、20 项 Node 前端单元测试）。
  - `make build` 编译成功，平稳重启 9010 服务并使用真实 API 验证（徐晶说绑定 IP 1、按 IP 筛选返回对应视频、空 IP 过滤返回空、本地已下载视频 335 `/media/play` HTTP 200 流式播放与封面加载正常）。

## 当前任务：采集Bug修复、选品车一键下载与已下载播放（2026-11-12）
- 目标：
  1. 修复微信采集两处问题：过滤非视频 flag 等系统特性元素（消除“微信作品缺少有效标识”）；修正分页结尾与增量检查空列表判断（消除“无法确认账号无作品”误判，历史已扫完账号正常标记 complete）。
  2. 发现视频与监控提醒支持“选品车”（复选/全选）与一键批量下载排队机制。
  3. 已下载视频点击封面或播放按钮直接调起原生视频播放器。
  4. 对标账号支持绑定/归属 IP，视频发现支持按 IP 筛选，监控规则支持命中后自动加入下载。
- 拟改文件：
  - `HzTechGoBackService/service/wechat/collector.go`
  - `HzTechGoBackService/service/monitor/monitor.go`
  - `HzTechGoBackService/service/download/download.go`
  - `HzTechGoBackService/dao/dao.go`
  - `HzTechGoBackService/web/router.go`
  - `HzTechGoBackService/web/download.go`
  - `HxTechPages/index.html`
  - `HxTechPages/assets/app.js`
  - `HxTechPages/assets/app.css`
  - 相关测试文件及交接记录

## 已修复并实测：视频号稳定高速下载与超时误报消除（2026-11-11 21:55）
- 排障定位两处根本原因：
  1. 视频号下载链路（元宝媒体解析与 CDN 流传输）：原 `service/yuanbao/media.go` 的 `client()` 绑定了纯 UDP 的专用 DNS 解析（223.5.5.5:53）且强制 `t.Proxy = nil`，在当前机器环境下解析 CDN 域名（finder.video.qq.com）会掉入严重限速节点（16KB/s），且复用了固定 30s 整体超时的 API Client，导致视频下载总是在 200KB~390KB 处超时中断，抛出“视频文件为空、超限或传输不完整”。
  2. 修复方案：解耦媒体流传输与业务 API 客户端。新增 `mediaClient()` 专用于 CDN 媒体流下载，使用标准高吞吐连接并遵循系统代理与路由；元宝 API 客户端的 DNS 解析调整为 TCP 优先 + UDP 回退。
  3. 前端提示修复：修复 `production.js` 在后台每 5 秒轮询 `loadJobs()` 偶发网络抖动后常驻红框报错的问题；在后续成功轮询时自动清除假警报；微信只读接口请求超时放宽至 8 秒，消除边缘超时。
- 真实验收：
  - 测试视频 120（读懂孙膑的一生，75,178,587 字节，75MB）：9.7 秒内完成分享链接获取、元宝解析、媒体流下载及 ffprobe/ffmpeg 完整解码校验，生成 `120-ecf1919eeb1e78a6e57c3714dcd2dcb91780a9c2612d5b547611b3b7aded3c86.mp4`，状态 `success`。
  - 测试视频 121（能赚钱不算本事，61,417,571 字节，61MB）：服务后台 5 秒内完成全流程下载并落盘校验通过，状态 `success`。
- 验证：`make check` 全部通过（Go 全包 tests/vet、41 Python 测试、19 Node 测试）；`make build` 编译成功。新服务 PID 73558 运行于 9010。
- 保留此前未提交的所有生产流水线改动，无数据库迁移，无外部推送。

## 当前任务：图片驱动数字人（2026-11-11 20:40）
- 已接通并运行：选图25不可变快照 → 完整补边1080×1920 → TOS上传 → create_photo ftype3 → type5模型350691通过审核 → 原音色21114完整TTS → compose166025。任务11723e6933843f6218ff63189a8b3dc0已success，实际成片16.44秒、480×854 H264/AAC、1748677字节；完整解码通过，抽帧确认原图粉色外套人物嘴型与手势变化，页面播放readyState4、时间推进7.78秒。禁止重复提交此收费任务。
- 成片已复制至当前聊天目录图片数字人-正面讲解.mp4；页面证据.local/screenshots/photo-avatar-success.png。字幕尚未烧录，上游成片为480×854（输入1080×1920）。
- make check通过（Go/vet、41 Python、19 Node）；照片优先/快照不可变与提交前落盘有回归。README与architecture已同步照片路径，无迁移。服务PID52603，9010。
- 用户纠正：要求使用选中的图片25生成数字人，不接受已有形象替代。接通图片上传、照片模型和口播合成，实际验证成片人物来自该图片。拟修改production service、适配器、前端及对应测试，保留其他改动。

## 当前任务：第二期达总数字人成片（2026-11-11）

- 用户明确要求继续，直到数字人生成成功。复用已保存达总短稿、已有音色和已有形象，核实完整TTS契约后接通真实配音、合成、下载与媒体验收。
- 拟修改production相关service/web/dao、独立前端与超级编导适配器及测试；保留其他未提交改动，不改微信监控链路。仅本机运行，不提交推送或远端部署。
- 成功以真实可播放、有音轨MP4为准；提交成功、试听或封面不能冒充成片。

## 已修复并实测：微信加热平台网络稳定性（2026-11-11 14:38）

- 按diagnosing-bugs排障，确认为channels.weixin.qq.com加热平台。原始6次HTTP trace有5次卡在专用UDP DNS约4秒，无TCP/TLS；TCP DNS对照6/6成功。修复后相同真实二维码探测6/6成功，运行服务二维码3/3成功；不是元宝故障，未改元宝登录或下载。
- 新增wechat/network.go：TCP DNS优先、有限UDP回退、复用transport但隔离CookieJar；只读白名单网络与502/503/504最多3次重试，取消/真实认证/业务错误/429/未知写入不重试，安全阶段错误不含凭据。通常总预算12秒，getFinderObject为30秒/单次10秒。
- Verify/采集锁内快照、锁外网络，authRevision阻止旧请求清除/恢复新会话；真实失效才清除。前端扫码暂时网络失败保留同二维码退避重试到有效期，不再一次失败即停止。修复否定语句被正则误判登录失效；新增包含真实错误原文回归，先红后绿。
- 首次历史基线每最多10页50条或约40秒checkpoint，保存原游标/固定RangeEnd，自动开启30秒续扫；错误响应仍失败。避免500条长批次后段出错丢整批，用户配置上限及普通监控范围保持。无需数据库迁移。
- 真实验收：现有瓜子小蓝投手会话实时核验通过，无需重新扫码；run76长卿商学智慧50条/新增50，20.12秒；run77曾仕强讲国学50条/新增50，22.13秒。随后页面已看到多个自动续扫50条成功，曾仕强最终19条成功并明确到结尾，收录总量2086。历史批次不推送旧视频提醒。证据.local/diagnostics/wechat-monitor-validation.json。
- 验证make check、make build通过（全Go/vet、36 Python、19 Node）；go test -race ./service/wechat通过；最新前端修改再跑node语法/19 Node及git diff --check通过。上游Python已有ResourceWarning仍在。新增DNS丢包/连接断开恢复/重试边界/不泄露/会话竞态与隔离/历史续扫测试，两个opt-in真实探测测试通常跳过。
- 最新构建PID49773运行9010，日志.local/logs/manual-service.log；未声称修复LaunchAgent。网络与官方会话未来仍可能失效，当前复现问题已修复、有限样本实测通过，不承诺永久在线。无迁移/提交/推送/部署；全部生产流水线既有改动保留。

## 当前任务：微信加热平台二维码与监控连接稳定性排障（2026-11-11）

- 用户明确当前问题是channels.weixin.qq.com加热平台，不是元宝；截图二维码获取即网络失败，要求定位并稳定修复，不只加日志。
- 使用diagnosing-bugs流程，先建立本机POST /wechat/login二维码断言循环，再对网络链路/超时/会话/前端做针对性修复；拟改service/wechat网络与测试及必要的登录状态处理。保留所有既有改动，不动元宝凭据与生产流水线。

## 最新交付：生产流水线第一期（2026-11-11 14:05）

- 用户要求“分期，开始干”，中断后明确“继续”。第一期本地IP素材工作区已接通；第二期完整TTS/数字人成片、第三期照片换装/字幕、第四期批量仍待实施，不要把灰色生成按钮当已实现。
- 新增dao/production四模型、service/production、web/production；main注册，显式Migrate/CheckSchema纳入四张表。文案池以IP为目录、分类与平台/来源账号筛选、每页24项；只导入提取成功且非空的口播，保留原始正文与来源，导入同视频去重。手动文案允许多篇。
- 图片池PNG/JPEG上传/分类/筛选/预览，单张12MB/4000万像素、完整解码、随机0600文件；读取拒绝符号链接。只精确上传路由放宽multipart请求到13MB，其他路由保持1MB，沿用Host/origin保护。
- 独立production.js/css和production-state.js，左侧生产流水线→制作/文案池/图片池/音色形象；每IP草稿保存文案与音色/形象/图片/速度/画幅/字幕配置。切IP前保存，失败留在原IP；revision冲突拒绝覆盖，浏览器未保存离开提示。监控5秒刷新不重写制作草稿。IAB不支持原生prompt，已改页面dialog；页面刷新实测恢复草稿和选项。
- 同步通过固定superdir_auth_check.py，只读本次用户授权的指定应用会话、实时核验team_no/business team_id；HTTP200业务失败不成功，失败不改既有资源；消失素材标不可用，同步保留本地素材ID。预览链接仅HTTPS，不落地或回显会话凭据。页面显示最后核验时间，不宣称永久已连接。
- 真实验收：达总IP=1，团队10805876；前端点击核验同步成功，9音色/15形象。选音色远端21108「达总口播白衬衫（认知）」、形象338662「10月30日21」。从监控导入口播video1335（曾仕强，保留来源）；另建自拟短片试稿「先把客户的问题解决」分类试片，存入文案池。当前2篇文案、图片池为空等待用户上传；草稿revision1。刷新后恢复音色/形象/短稿/分类；没有上传远端、发起TTS或成片、扣费，音色试听URL仅展示未实际试听。
- 验证：make check通过（全部Go tests/vet、36 Python、17 Node，其中新增生产service4组/web3组/state4组）；make build、git diff --check、JS语法通过。覆盖跨IP素材拒绝、保存冲突与清空、口播来源/去重、鉴权/错团队失败无污染、同步稳定ID/删除标记、图像损坏/超限/符号链接、上传独立限额、分页/来源过滤、跨源写入拒绝和前端切换失败/过期并发。Python上游仍有已有ResourceWarning，测试通过。
- 原服务95665确认无运行采集/转写/登录后正常SIGTERM；SQLite backup API备份.local/backups/monitor-before-production-20261111-135639.db（0600），显式make migrate成功。最新bin以独立后台进程38566运行，http://127.0.0.1:9010/healthz正常，日志.local/logs/manual-service.log；LaunchAgent自启未在本轮修复，不要宣称已恢复。
- 页面留在第一期制作工作台，截图.local/screenshots/production-phase1.png。README/architecture/生产流水线设计已同步状态。保留此前全部改动，无其他并行编辑者；未提交/推送/远端部署。
- 下一步第二期：先核实完整文本TTS接口（不能以tts_trail/demo替代完整配音），用已保存短稿+21108音色+338662形象跑真实配音→成片，加入任务/状态/失败重试/媒体校验；之后再接图片变形象与字幕、批量。录音/已有录音也尚未实现。

## 第一期进行中：IP素材与制作草稿（2026-11-11）

- 用户要求分期并开工；按四期执行，本期实现IP目录/文案池/图片池/单页草稿、每IP保存选择、只读同步已有超级编导资源。第二期真实配音成片，第三期换图字幕，第四期批量。
- 拟新增dao生产模型、service/production、web/production及独立production.js/css，显式迁移并更新验证。保留前面所有未提交改动，不运行收费合成，生成能力未接入明确显示。

## 已验证：本机超级编导鉴权与达总资源（2026-11-11）

- 用户授权使用当前本机已登录应用；仅指定超级编导Local Storage候选会话在内存核验，不复制凭据、不读取其他profile、不执行参考脚本。代码不包含token，报告.local/superdir-auth-report.json为0600且仅包含业务与资源元数据。
- 新增scripts/superdir_auth_check.py：固定HTTPS/GET只读白名单、拒绝重定向、有限候选实时校验、指定team_no匹配、20页/100条分页限制、业务code检查、资源team_id核对。HTTP200的4011/4012/4017均不当成功；网络/未知业务错误不当登录失效。
- 真实通过：云赢team_no10805876、业务team_id57321（team/list.id127072是成员ID，不能混用）。19组、45音色、156形象；达总group159746，9个完成音色、15个可用且审核通过形象。分组model_count与真实列表不同，不能盲信计数；音色接口无team_id，未声称验证完整跨团队授权隔离。
- 新增9个离线鉴权/权限/分页/不泄露/重定向回归测试均通过，py_compile与git diff --check通过；本轮不涉及Go/网页修改，无需服务重启或迁移。新增docs/超级编导鉴权验证.md并补充生产设计。
- 仍未接生产页面/资源绑定、完整TTS与数字人最终成片；本轮没有上传、生成或扣费。下一步可用真实达总资源建立IP绑定，继续核对完整配音契约并做短样片；不得把当前只读核验称为成片闭环成功。

## 当前任务：使用本机超级编导并验证鉴权（2026-11-11）

- 用户明确要求复用本机已登录超级编导，并补充web.superdir.cn、要求注意鉴权测试；此授权优先于此前不读取本机应用会话的默认限制。只访问指定超级编导会话，不读取其他应用或浏览器profile，不复制凭据到文档/代码/日志。
- 本机com.super.dir v1.9.81运行；CUA应用AX读取超时/名称映射不匹配，改用用户授权的指定应用Local Storage只读会话核验。
- 实际team/list：无token→HTTP200/code4011；无效token→HTTP200/code4012；两个旧候选→HTTP200/code4017；一个当前候选→HTTP200/code0，team_no10805876；127072后续确认是成员关系记录ID，真正业务team_id为57321。无上传/收费/修改请求。接下来固化只读鉴权检查并核对达总资源。

## 需求细化及连接核对（2026-11-11）

- 用户确认第一条达总闭环，并明确文案池/图片池以IP为目录、支持分类；声音较稳定，文案/图片/数字形象高频更换，按IP记住上次选项。已更新docs/生产流水线设计.md，区分IP默认配置、当前草稿、不可变任务快照。
- 明确复用：换图保留同文案/音色/语速配音，只重做形象/视频；换文案或音色后旧配音失效；改字幕只渲染字幕。IP图片按穿搭/场景分类，照片与远端形象ID建立复用映射。
- 仅用用户本次提供的docs/超级编导/token.txt在内存发3个只读请求：team/list、group/list_count、voice_cloning/list，均code4017。另核对同只读响应message为“账号已在别处登录”，未回显/复制token，未读取普通应用profile，不发送收费/上传请求。
- 当前无法实时列出达总资源，不能声称第一条成片已跑通；需要恢复项目独立的超级编导连接后再核对团队/音色/形象及完整TTS契约。本轮更新设计/交接，无新增业务页面/数据库迁移；未执行参考自动读profile脚本。

## 当前任务：按IP组织素材并启动达总闭环（2026-11-11）

- 用户明确文案池/图片池均以IP为目录；平台/对标号保留为来源筛选。每IP记住最近使用配置，高频换文案和图片/数字形象，低频换声音。已更新设计。
- 用户同意达总＋短文案＋已有音色＋已有形象先跑通；接下来核对提供资料中的TTS契约与真实资源可用性，保留前面未提交改动。拟改生产模块、独立提供商适配和显式迁移/页面；若资料仍不完整先完成可验证部分并明确缺口。

## 已完成需求设计：IP口播生产流水线（2026-11-11）

- 用户提供docs/超级编导与声音/形象界面，要求先理解工作流并给实施建议。本轮只读两份接口分析、sd_client静态代码和相关bundle接口定义；未执行脚本、未读取token.txt/browser_state.json、未发远程请求/上传/收费任务。
- 新增docs/生产流水线设计.md：IP与对标账号分开，IP资源绑定、按来源账号分组的文案池、同页草稿/配音/形象/字幕/预览，已有录音和现场录音入口，照片形象复用、独立阶段重试、批量配方与费用/产物控制、分阶段验收。
- 核心未知：完整文本TTS契约未核实，tts_trail/demo不能冒充完整音频；旧合成记录仅停在额度不足，不代表成片通过。用户提供资料的历史账号/团队不同，实际同步需核对团队及唯一ID；新字幕时间轴必须对齐本次最终音频。
- .gitignore新增精确排除docs/超级编导/token.txt和browser_state.json；保留原文件和分析Markdown，不提交凭据。检查只输出凭据形态的文件名/计数，没有输出其值。
- 本轮为设计与静态核对，没有实现IP库/生产API/页面，也未创建迁移或重启服务。下一步建议先用达总的一段短文案、一个已有音色和一个已有形象做真实闭环，再加照片生成与批量。

## 当前任务：生产流水线与开拍字幕接入评估（2026-11-11）

- 用户要求增加生产流水线，先研究kaipai.com字幕接入，并提供27.97秒720×1280示例视频。当前阶段先核对示例字幕特征、官方能力/API及现有下载/口播/SRT复用路径，不将未验收接口当已接入。
- research技能要求并行调研：kaipai_research仅写docs/开拍字幕接入评估.md；主agent查看示例与官网并整理接入设计；不同时编辑同文件。
- 不上传示例、不开通付费服务、不复用普通浏览器凭据；保留其他未提交改动。

## 已交付：下载分类分页、提醒日期筛选（2026-11-11）

- 双平台新增“未下载”切页，修正原“已下载”强制全量加载：后台先过滤真实本地下载状态再计数/分页，每页24条，顶部/底部翻页同步；切页回到第一页，可叠加账号等原筛选，保留显示全部。失效/缺失/未完成文件不算已下载，不调用远程媒体接口。
- 监控提醒增加开始/结束日期、筛选及重置，以北京时间提醒created_at为准，结束日包含全天；过滤在100条上限前执行，日期错误返回400。定时刷新保持应用条件，旧请求不会覆盖新结果。全部已读沿用当前平台全部提醒范围。
- 验证：make check、make build、git diff --check通过；含Go全包tests/vet、27个Python、13个Node。新增真实FFmpeg文件分类/27条跨页/文件删除/损坏文件/平台隔离/查询组合、提醒上海跨天与100条上限前筛选测试，未使用生产样本伪造测试成功。上游Python仍有原有ResourceWarning，测试通过。
- 实际页面：视频号227条=已下载2+未下载225，未下载第2页24条且无下载标记；抖音已下载1条。提醒日期2026-11-10至11-11显示所选日期无提醒，重置恢复无日期条件；没有添加虚假提醒。截图.local/screenshots/download-tabs.png和notification-dates.png。IAB交付tab5停在视频号未下载页；原作者搜索tab4保持。
- 更新README/architecture。确认status.busy=false后SIGTERM旧服务，使用新二进制启动独立后台进程PID95665（start_new_session，日志.local/logs/manual-service.log）；healthz200，页面验收通过。没有迁移/提交/推送；此前微信接口网络错误继续如实显示，本次不声称修复远端网络；LaunchAgent自启仍未恢复。

## 当前任务：下载分类分页与提醒日期筛选（2026-11-11）

- 用户要求视频列表已下载/未下载切页，监控提醒加日期筛选。拟改前端index/app.js/app.css、web/router、download本地状态查询、main注入及相关测试；默认每页24条，下载条件在分页前过滤；提醒日期按北京时间created_at，结束日包含全天。
- 保留其他未提交改动和运行中监控，不迁移、不推送；实现后检查任务状态再重启服务。

## 本机服务恢复（2026-11-11）

- 用户反馈9010打不开并要求启动。实测无9010监听，com.automoney.local未加载；旧plist仍存在。使用现有11月10日15:06二进制从后端目录启动，exec session69827。
- /healthz、/首页实际HTTP200，首页20906字节；已有定时监控开始运行（run61 running），未重启打断任务。未迁移、未修改业务配置/凭据、未提交或推送。
- 这是本轮直接启动，不代表LaunchAgent自启已恢复。此前Desktop后台权限限制仍保留，后续若处理常驻应专门解决，不能声称现已开机自启。

# 已完成：首次提交并推送GitHub（2026-11-10）

- 用户授权将当前代码提交到https://github.com/jiajia2888/autoMoney。远程初查无refs，本地main尚无提交；准备首次提交源码、文档、测试、协作规则及上游许可证。忽略.local、环境/凭据/config.json、构建产物、视频和知识库便携ZIP；凭据扫描命中均为测试样例、字符串表达式或保留的上游公开签名常量。
- 首次提交aa54210（265个文件）已成功推送origin/main，git ls-remote核对远程哈希一致，main已设置上游。本轮沿用上一任务刚通过的make check/make build，无新增业务代码；随后补交本条交接记录。

## 第三轮空间检查（2026-11-10）

- 清理下载目录5个超过7天的旧DMG安装包；逐项确认对应应用已安装、DMG未挂载。释放磁盘块1.562GiB，df当前可用约14GiB。
- 发现 Downloads/老板娘闪婚，捡了个董事长 与同名加“ 2”目录，各64个文件。除.DS_Store外相对路径、大小及逐文件SHA256完全一致，重复逻辑大小7664168938字节（约7.14GiB）。素材尚未删除，等待用户确认是否保留原目录、删除“ 2”目录。
- 正在使用的Cursor/Codex更新缓存保留；登录态、项目数据、视频原件与模型未清理。

## 继续清理电脑空间（2026-11-10）

- 用户要求继续清理。检查未运行GoLand/PyCharm后，清理超过7天的可再生成索引/缓存，以及CherryStudio、yixiaoer、Electron、Homebrew旧缓存和过期日志，共10554文件，磁盘块统计3.519GiB，无删除报错。
- df实测可用空间约13GiB。下载目录约106GiB，主要为视频和压缩包，未删除。保留项目数据、登录态、语音模型、浏览器profile、素材和回收站；Cursor更新进程及本日Codex更新缓存保留。
- 本次末尾9010 healthz连接失败，上一轮曾正常；需检查服务运行状态，不应称当前服务正常。本轮未删除项目文件或停止任何进程。

## 本轮电脑空间清理（2026-11-10）

- 用户追加要求清理电脑空间。仅清理超过24小时的 Go 编译缓存、pip/npm 下载缓存及 Antigravity 更新缓存，合计16588个文件、按磁盘块统计约5.83GiB，操作无报错。
- Cursor ShipIt 缓存检测到关联进程，跳过。未清理普通浏览器登录态、聊天记录、回收站、项目数据/视频、Whisper模型或源码。
- df 实测可用空间从约3.4GiB增至11GiB；系统并行写入/释放影响差值，不能将差值全部归因本次删除。GET /healthz 返回code=0。
- 上一项账号三列布局已写入CSS及静态资源版本号，仍待实际用户页面重载验收；微信网络间歇失败的调查记录继续保留，尚未修复为稳定成功。

# 最新交付：默认30张、可设提取频率（2026-11-10）

- 用户改为少量抽样。切片默认30张，数量1–300可调，或按每0.1–3600秒一张；按实际源帧选择、不复制补帧。数量模式均匀按源帧序列（含首尾），短视频不足时取实际帧数；间隔模式首帧起按上一选中帧时间抽取。保留原尺寸、ZIP/预览/取消/后台任务，单次1000张/1GiB/20分钟上限。
- service/frames、web/frames、app.js/index/app.css和README/architecture已更新。规范化参数进入缓存路径，旧334逐帧3443张未删除且不当成30张缓存。模式切换重新查对应结果，运行中锁定设置。
- make check、make build通过；新增真实FFmpeg测试默认30张、每秒1张、缓存隔离、非法参数，原短视频/VFR/取消测试仍通过。真实页面334默认提取30张，共1778869字节（1.7MB）；ZIP30项CRC通过，切换间隔显示每5秒一张，截图.local/screenshots/frames-30.png。
- 确认无采集任务后重启9010，当前exec session87035，健康。没有迁移、推送或部署，保留全部原改动及登录态。旧产物空间未自动清理，后台自启限制沿用前文。

# 当前任务：切片默认30张、可调频率（2026-11-10）

- 改service/frames、web/frames及前端：默认均匀选30张，可选每隔N秒；参数隔离缓存，保留旧产物，更新验证与说明。

# 最新交付：WorkBuddy CLI 连接说明（2026-11-10）

- 新增 docs/WorkBuddy-CLI连接说明.md，README 添加链接。说明本机 ~/.local/bin/workbuddy → Node v22.19.0 → WorkBuddy.app 内置 codebuddy-lite-wb.mjs 的启动链路、自定义模型地址、交互/单次/续接命令、迁移排查与知识库Key用途区别。
- 真实验证 workbuddy --version=2.165.0、--help、config --help；核对 models.json 中的3个自定义模型及帮助中的对应ID。模型推理、上游身份、鉴权有效性与MCP连接本轮均未验证，文档明确范围。
- 文档检查：目标路径存在、代码围栏配对、内部链接目标存在，未包含 models.json 的任何真实 apiKey。没有修改任何CLI/模型/业务/登录配置，不发模型请求，不影响其他进行中的任务。

# 最新交付：逐帧切片与元宝重复登录提示（2026-11-10）

- 用户确认导出每一帧。双平台视频行新增“切片”；service/frames复用download.Ensure，FFmpeg passthrough保留每个解码帧、原尺寸JPG，连续帧号文件名；异步单任务、进度轮询、取消、20分钟超时、最多50000帧/1GiB图片，超限或解码错误不发布半成品。ZIP与manifest原子发布到.local/frames/<videoID>，成功结果跨重启复用；关闭弹窗继续，48张/页预览，原图打开和ZIP附件导出。不做镜头切分/抽样，不改数据库。
- 真实视频334通过页面发起完成：ffprobe实际解码3443帧、720×1280；输出3443张，202795423字节图片，ZIP文件顺序frame-000001.jpg至frame-003443.jpg、全部CRC通过。HTTP附件Range返回206/64字节；页面1/72翻到2/72。截图.local/screenshots/frames-complete.png。
- 用户反馈元宝弹窗并询问电脑App；当前healthz正常、元宝configured=true/state=idle，仅代表会话保存，不额外声称远端有效。无需安装元宝App。修正已保存会话/已下载仍显示登录按钮：已下载直接读本机，已保存会话隐藏登录入口，明确元宝认证错误时显示恢复入口；通用本地服务错误不再误称抖音问题。针对已保存会话测试先失败后通过。截图.local/screenshots/saved-video-no-login.png；真实334保存弹窗仅显示保存MP4，无元宝登录控件。
- 验证make check通过（Go tests/vet、27 Python、当时9 Node）；之后新增VFR不补帧测试和元宝提示修复，go test -race ./service/frames通过，最终node --check及10 Node通过，make build/最终go build通过。未额外下载未缓存视频，不将会话保存当远端下载验收。
- 本轮确认无进行中采集后重启本机服务至新构建，当前exec session97176、9010健康；用户截图的服务断连可能发生于重启期间，无法仅凭截图确定。此前LaunchAgent/Desktop权限限制仍未解决，不宣称后台自启已恢复。
- 无迁移、无提交/推送/部署；保留所有未跟踪文件和其他改动。切片产物与ZIP合计约387MB；目前没有页面删除切片/磁盘配额清理，程序被强杀可能遗留.frames-*临时目录，后续可增加回收管理。

# 当前任务：视频切片（2026-11-10）

- 在双平台视频行增加切片入口，复用本地下载，支持图片预览和ZIP导出；正在确认抽帧方式。拟新增service/frames、web/frames.go，修改main.go及前端index/app.js/app.css，补充真实FFmpeg验证和说明；不改数据库，不覆盖其他现有改动。

# 当前任务：核对真实微信接口故障并紧凑展示账号（2026-11-10）

- 保留前一轮登录/批量添加修改；用户实际Chrome可见连接已保存，但账号14:09/14:11检查失败（网络/业务），需真实核验并按来源定位。账号页改桌面三列紧凑卡片。拟改前端布局，必要时微信安全错误提示/测试/文档；不清除原会话或账号数据。

# 最新交付：批量作者搜索添加、登录自动关闭和状态刷新（2026-11-10）

- “搜索作者”按钮已右对齐；昵称改多行输入，换行/中英文逗号分号拆分去重，最多20个；每组分页独立，失败可单独重试。结果头像/简介/身份保留，列表滚动，页头、底部操作常驻，简介两行与身份省略提示完整内容。
- 作者按唯一username多选/全选，已有账号禁选；统一间隔默认60分钟，可改，批量沿用现有账号API保存（固定大拇指>10000、max_items500、自动监控开启）。成功后关闭，部分失败保留失败项和错误，再试不重复已成功项。关闭停止后续派发，已发请求可完成。未改后端或迁移。
- 用户反馈登录成功弹窗不关/状态不变，使用diagnosing-bugs技能：先跑真实poll函数及状态渲染回归，2项明确失败（false!==true、true!==false）；原因是成功分支未close且历史last_error覆盖新核验。已改成功即关/停止轮询/刷新状态，核验时间之后的新错误才覆盖新身份（未知时间不隐瞒）；网络错误保持真实原因，不因扫码清除监控故障记录。
- 验证：JS语法通过，Node9项测试通过，覆盖输入边界、批量部分失败/只重试失败项、成功登录关闭和刷新、旧认证错误不覆盖新核验。仅前端更改未重启后台。
- 真实页面：API已保存瓜子小蓝（本轮用户自行扫码最新verified_at为北京时间14:10:44），页面显示视频号已连接；一次提交“曾仕强讲国学，徐晶说”返回10位真实作者，原账号均已添加禁选；多选计数2可用（仅勾选未保存，不替用户添加同名作者）。曾一次徐晶说搜索网络超时显示单独重试，第二轮成功。720px高度下弹窗top36/bottom684，添加按钮bottom655可见。截图.local/screenshots/batch-author-search.png。
- 本轮未重新要求扫码，自动关闭通过成功响应回归验证；没有声称重新完成真实扫码。已同步README/architecture，未推送、部署、提交。保留用户新添加的长卿商学智慧/曾仕强讲国学及所有现有数据，服务保持运行，后台自启限制见前文记录。

# 当前任务：视频号作者批量搜索与添加（2026-11-10）

- 将搜索按钮移至右下角，支持多个昵称、勾选作者后一次添加；沿用现有账号API和串行监控。拟改前端index/app.js/app.css、Node行为验证与文档。保留全部既有改动。

# 最新交付：文案弹窗精简与微信缓存清理（2026-11-10）

- 按用户截图删除发布描述输入框/复制按钮、重复标题、英文装饰和技术说明；成功时只显示视频正文、状态、复制文案、TXT/SRT。提取中保留停止，失败时显示原因/重试/连接入口。未改后端数据或转写内容。
- 验证：node --check及5项Node回归通过；浏览器刷新后打开335，真实935字正文正确显示，发布文案与多余说明消失，成功时隐藏提取/登录按钮。截图.local/screenshots/simple-transcript.png；前端静态更新无需重启。
- 微信空间：用户授权清理；只删除微信本账号cache及app_data/log内超过24小时未修改的缓存/日志8914个文件，合计1,334,263,053字节，无错误。磁盘实际可用从7,746,670,592增加至9,103,781,888字节（同时存在系统其他写入）。未触碰msg视频/文件/附件、db_storage、登录配置或本项目视频。主程序退出未确认，因此保留近24小时缓存日志及其他目录；没有强制结束微信。主要剩余为约22GiB聊天视频/文件/附件，未清理。
- 未提交、推送或部署；继续保留此前服务自启限制记录。

# 当前任务：精简视频文案弹窗（2026-11-10）

- 按用户截图去掉发布描述区域、英文装饰和技术说明；只保留视频口播正文、状态、复制/下载，异常时提供重试与连接。拟改index.html、app.js、app.css及交接记录。

# 最新交付：双平台自动下载转写、首帧播放与失败提示（2026-11-10）

- 每行“提取文案”已统一双平台：download.Ensure启动/等待下载，复用已验证文件，Python --input本机FFmpeg/Whisper转写；成功结果复用，失败持久化明确原因，不用发布标题冒充口播。转写取消不会取消共享下载。
- 新增批量本地状态API（最多500ID）、inline MP4 Range播放、FFmpeg首帧缓存；已下载标记、已下载筛选、点击封面/播放按钮、本地播放器和保存入口。文件删除或大小变化不继续显示缓存成功；所有路径由项目身份构建。
- 双平台监控失败持续显示顶部原因及检查记录/连接入口；已知登录失效使连接按钮标记“登录需检查”，网络超时仍显示网络错误，不要求反复换Cookie。实际检查/核验/下载时才能发现失效，无即时外部推送。
- 真实验收：视频号335复用已有14,993,930字节MP4，241.58秒转写935字；浏览器播放器readyState=4、时间推进至5.58秒，首帧240px图片加载成功。另一未下载视频334《你知道虚岁和实岁的真正区别吗？》点提取后先遇微信网络超时，页面明确失败；点重试后完成自动下载及口播转写，TXT/SRT入口可用。已下载筛选准确显示2条，两个首帧均加载成功。
- 验证：make check通过（Go tests/vet、27 Python、当时4 Node）；新增认证失效/网络失败分辨测试后5 Node全部通过。go test -race ./service/transcript ./service/download ./web通过，macOS linker warning保留；上游Python ResourceWarning保留。无新数据库迁移。
- 页面证据：.local/screenshots/downloaded-list.png、wechat-transcript.png、wechat-auto-transcript.png。README/architecture已同步；未提交、推送或部署，保留全仓库未跟踪文件及原登录态。
- 服务限制：本轮LaunchAgent重启后进程卡在Go main之前，shell试验出现getcwd Operation not permitted；未修改系统安全权限。已撤销试验launcher/复制代码，plist恢复直接二进制，移除试验副本。当前停用本次LaunchAgent实例，由直接启动bin/autoMoney（exec session92073）提供9010服务，healthz正常。后台自启/自重启尚未恢复，不能声称已验收；后续需处理macOS对Desktop目录的后台访问问题或用户选择新项目位置，勿直接改系统权限。已下载和转写均已保存磁盘/数据库，不依赖浏览器。

# 当前任务：双平台自动下载转写、本地播放/首帧、认证异常提示（2026-11-10）

- 用户要求视频号列表增加提取文案，一键下载并提取；已下载标记、首帧封面、点击本地播放；明确视频号/抖音认证失败提示。拟改service/download、transcript、web下载/转写路由、main及前端，添加针对复用/取消/Range/首帧的验证。不改数据库结构，不动其他工具改动。

# 最新交付：视频发现改为紧凑监控列表（2026-11-10）

- 修改HxTechPages/index.html、assets/app.js、app.css；双平台大卡片改为一条一行，桌面60px行高、36px小缩略图，标题/账号/来源、互动数、发布与发现日期及文案/视频/原视频操作集中展示。移除大封面装饰、压缩顶部连接卡与统计区；标题和完整统计保留提示，10万+非精确语义保留，窄屏自适应且无横向溢出。
- 视频号新增“发布文案”只读弹窗与复制（当前记录的发布描述，不伪装视频口播）；抖音保留提取文案。事件委托下载、分享、原筛选与日期分组、显示全部均保留，不改后端/采集/登录/数据库。
- 验证node --check HxTechPages/assets/app.js、node --test scripts/test_frontend.cjs全部4项通过。IAB真实1440×1000桌面：行高60px、同屏9条完整视频；显示全部呈现134条、分页恢复24条；抖音24行均有提取文案和下载按钮。真实打开并复制视频号发布文案，下载按钮仍返回现有14.3MB成品；默认319px窄屏无横向溢出。浏览器已刷新、视口测试设置已还原。截图.local/screenshots/compact-monitor-list-desktop.png。
- README/architecture已同步操作路径。静态文件即时生效，无需重启；无迁移、无推送/远程部署。视频号口播转写和批量下载仍是后续功能，本轮只调整监控列表与已有发布文案入口。

# 当前任务：视频发现改为紧凑监控列表（2026-11-10）

- 用户要求一条一行、缩小展示、同屏更多，以监控及获取文案/视频为主。拟修改HxTechPages/assets/app.js、app.css、index.html；保留双平台筛选/日期分组/显示全部及下载、文案动作。视频号仅提供已收录发布文案，不伪装为口播转写；不改采集与后台任务。

# 最新验收：元宝登录及视频号单条下载成功（2026-11-10）

- 用户旧码过期后重新取码；cv2确认二维码可解码且为open.weixin.qq.com，改为官方img完整200×200截图。用户回复“已扫码并确认”，服务真实configured=true/state=saved，凭据0600项目内保存，不输出、不提交。
- 首次自动下载实际遇到“元宝返回了其他作品”。临时真实接口诊断确认元宝wx_export_id与投手exportId、预览eid三者不同，但目标的完整文案与精确发布时间一致、预览返回mediaType4及正常媒体。修复media.go/download.go/main.go：SourceVideo携带本地作者昵称、完整标题、精确发布秒；校验元宝author/desc及微信预览description/createtime全部一致，任一缺失或不符拒绝，不再错误比较跨服务opaque ID。分享仍按本地exportId/nonce即时请求，未放松URL/Cookie隔离或文件校验。
- 真实下载视频335（徐晶说，2026-03-21 18:05:30，越长大你就越会慢慢发现…父母恩）：14,993,930字节、241.583333秒、H264 720×1280+AAC，ffprobe及服务内ffmpeg整条解码通过。本地.local/downloads/wechat/335-3a0fb7d679bc30098a244a5af96725f55966442473e1727b91603e8639e5934d.mp4；IAB点击保存MP4，真实保存至~/Downloads同名文件，SHA256两者一致e6c56746942efb71ddf77082fb7f5741884e2c9b55bee26b3f16135fb4b5d620。截图.local/screenshots/wechat-first-mp4-success.png。
- 验证make check通过（Go tests/vet、27 Python、4 Node、JS语法），新增跨服务重发ID下作品多字段校验测试；既有上游ResourceWarning仍存在。go test -race ./service/yuanbao ./service/download通过（既有macOS linker warning，无竞态）。Go已重建并重装本机服务，重启后元宝会话保留；最终接口dy视频3与wx视频335均success，元宝凭据权限600。临时live_debug_test.go及诊断响应清理。无迁移、无推送/远程部署。
- 当前支持已收录视频单条下载与保存；35条10万+批量队列和页面内播放器仍未接入。单条验收不能等同批量全部成功，后续可复用同链路逐条处理并统计真实失败。

# 当前任务：元宝二维码扫码失败/过期（2026-11-10）

- 已刷新当前官方二维码；本地cv2检测解码成功、host=open.weixin.qq.com（未输出二维码完整登录值），200×200完整图片已发用户。页面重载后max-width样式生效，二维码在窄弹窗完整显示；后端waiting/qr_ready=true/configured=false，等待新一轮扫码。截图.local/screenshots/yuanbao-fresh-panel.png及yuanbao-fresh-qr.png。旧轮明确超时且qr_ready=false，前端隐藏旧图；本轮未修改业务代码。
- 用户反馈旧码失败或过期；已确认服务上次等待超时、无凭据。重新通过页面取码，拟检查官方二维码图片可解码性与本地过期隐藏流程；必要修改scripts/yuanbao_login.py与前端，保留原会话及下载代码。

# 当前任务：修复元宝窗口不可见（2026-11-10）

- 当前实测：配套Chromium获取官方二维码成功，GET /yuanbao/connection返回waiting/qr_ready=true/configured=false；页面内已显示，已发用户扫码请求，尚待手机确认及真实MP4验收。不要把二维码成功描述为已登录或下载成功。
- 修复：原系统Chrome多次加载/截图超时；切换已通过官方Playwright下载的Chromium145后可正常渲染。元宝会自动弹出登录框遮挡未登录入口，改成先检测iframe，入口点击超时但iframe可见则继续，真实二维码验证已通过。新增make yuanbao-browser-setup；二维码图改取官方img并加max-width避免窄页面横向裁切。
- 登录网络新增临时本机CONNECT通道，复用wechat_dns_server，仅腾讯域名443、透传TLS、结束关闭、不改全局代理。实际加载成功；缺少专用DNS时使用原网络。临时进度/网络诊断已从代码移除。
- 验证：make check通过（Go tests/vet、24 Python、4 Node、JS语法）；go test -race ./service/yuanbao ./service/download通过（既有macOS linker warning，无竞态）。最终Python清理后5个元宝测试及JS语法通过（新增自动登录遮罩/入口点击超时回归）。未改数据库、无迁移。当前服务已安装Go二维码/通道代码，Python及静态文件实时读取；扫码期间不重启。
- 用户反馈未看到独立窗口。原流程进程启动即返回waiting，没有确认页面/二维码已就绪，实际扫码未验收。按diagnosing-bugs重现，拟改scripts/yuanbao_login.py、service/yuanbao/login.go、web/download.go及前端：在现有下载弹窗内显示官方二维码，区分starting和waiting。保留其他改动，不使用普通浏览器已有登录。

# 当前进度：元宝视频号下载已接入代码，等待独立登录验收（2026-11-10）

- 用户明确要求快接，选择ltaoo元宝分享解析协议，独立实现service/yuanbao（未嵌入或运行抓包工具）。新增scripts/yuanbao_login.py、service/yuanbao/{login,media,download}.go及测试；改download/web/main、前端和文档。未新增数据库字段、无迁移，保留抖音和其他全部改动。
- 视频号卡片新增下载视频→登录元宝，后端启动独立Chrome context等待用户元宝登录，不读取日常Chrome或其他项目凭据；只有hy_user/hy_token有效形态才原子保存0600项目凭据，前端不回显。GET /yuanbao/connection、POST /yuanbao/login、POST .../cancel提供本地状态；等待6分钟、可取消。登录保存后前端自动尝试当前视频。会话文件存在不等于接口有效。
- wx下载复用已收录视频ID与/video/:id/media状态/附件流程，先项目投手Share，再元宝解析获取token/eid，再微信预览与腾讯媒体。元宝Cookie仅给元宝；预览/CDN无Cookie或Authorization；媒体每跳HTTPS域名限制、150MB/30分钟、临时文件长度/类型、ffprobe及ffmpeg整条解码后不覆盖原子发布。wx输出.local/downloads/wechat/<本地video_id>-<exportId的SHA256>.mp4，原exportId不拼文件路径。单任务、4分钟超时，失败真实返回，尚无批量队列/页面内播放器。
- make check通过（Go tests/vet、24 Python、4 Node、JS语法）；新增元宝请求契约、Cookie隔离、错作品/非官方预览/不可播放、CDN跨域重定向/HTML/截断拒绝、匿名Cookie拒绝与0600凭据测试；go test -race ./service/yuanbao ./service/download通过（macOS现有链接器LC_DYSYMTAB warning，无竞态报告）。后补wx dispatch本地ID路径回归及Python关闭监听清理，针对性检查通过。上游既有ResourceWarning保留。
- make service-stop / make service-install已更新本机服务。实际GET /yuanbao/connection返回configured=false/idle；dy视频3仍返回30,366,613字节success；wx视频146返回not_started。IAB真实点击视频号下载，正确显示需要独立元宝登录，点击登录返回waiting。已向用户请求在独立官方窗口扫码，等待6分钟未收到完成反馈，最终真实状态cancelled、错误“元宝登录已取消或超时”，页面恢复登录按钮；元宝凭据未保存，视频号文件仍0。截图.local/screenshots/wechat-yuanbao-login-entry.png。不得把代码/契约测试通过描述为真实视频号下载验收。
- 最新服务实测：未登录元宝时POST wx视频146返回running后真实error“请先登录元宝下载会话，再重试视频号下载”，附件400拒绝；dy视频3仍success，元宝idle/configured=false。不需要也未发送投手凭据到元宝。
- README/architecture/下载方案已写操作入口及限制。下一步：用户完成元宝登录后观察自动下载结果，核对一条作品身份/完整MP4；若接口/媒体域名等变化则继续修复，再考虑35条批量。等待登录超时后已重新构建/安装服务，加载时长NaN/Inf拒绝、媒体最长180秒和wx文件身份摘要命名修复；无推送或部署。

# 最新交付：GitHub视频号下载研究及接入评估（2026-11-10）

- 用户要求趁休息期间查GitHub视频号下载方案并评估结合。应用research技能：公开GitHub搜索，比较QinGeneral/wx-downloader、ltaoo/wx_channels_download、putyy/res-downloader、nobiyou/wx_channel、jiamuAi相关skill共5项目；固定commit/维护快照/运行依赖/许可/27个源码引用写docs/GitHub视频号下载方案调研.md。引用路径已逐一核对。
- 最适合本机优先验证的是元宝解析：现有投手分享链接→元宝get_parse_result取得新token/eid→微信finder-preview/get_feed_info→媒体；与原先空generalToken直接请求不同。现有投手会话不是元宝登录态，ltaoo无元宝Cookie模式实际回退已连接微信客户端，不能当匿名HTTP API。
- 主任务对现有35条清单中的一条真实分享链接做匿名元宝POST（无Cookie，不照抄上游固定用户设备ID），实际HTTP401 Unauthorized，未取得playable_url，视频号文件仍0。脱敏记录.local/downloads/wechat/徐晶说-大拇指10万以上/元宝匿名接口核验.json。
- 已与当前SQLite只读核对35个大拇指>=100000目标，生成同目录元宝下载输入.json（符合候选CLI的links[]契约）与元宝下载关联清单.json（video_id/export_id/分享URL映射）；未执行上游程序、批量任务或注册/调用付费API。
- 本项目具体边界和下一步写docs/视频号下载接入评估.md，同步README/下载方案。仅研究文档及忽略目录清单变更，无应用代码、迁移、重启、推送部署，无系统证书/代理改动，无其他工具凭据读取。文档本地链接/上游引用路径及35条清单数量与映射核对通过；未重跑与本次无关的make check。
- 下一步需用户方便时独立登录元宝，先验收一条真实文件（身份、画面、ffprobe及整条解码），成功后再做网页媒体适配与35条串行下载。备选客户端捕获和解密算法不等于已经取得媒体；没有预先上线假成功或下载按钮。

# 最新交付：抖音网页下载按钮（2026-11-10）

- 用户截图只有提取文案，询问下载按钮；已新增service/download、web/download并接main及前端。抖音卡片底部“下载视频”在“提取文案”上方，后台单任务、重复复用、状态轮询、失败重试、成功保存MP4；关闭弹窗继续，复用专家脚本和项目凭据。无迁移，不改登录态。
- make check通过（Go tests/vet、22 Python、4 Node、JS语法）；新增下载队列去重/忙状态/失败文件隔离/平台URL边界回归。保留上游既有ResourceWarning。make service-stop / make service-install已更新本机服务。
- 真实本机POST /videos/3/media导入此前已校验30,366,613字节MP4返回success；附件Range请求206且video/mp4、文件名与字节范围正确。IAB切抖音、点击第3张卡片下载，弹窗显示29.0MB及保存MP4；实际点击保存取得/Users/fuzhoujinsanjuyuanzhou/Downloads/7639685139231984939.mp4，与本机源文件SHA256一致。截图.local/screenshots/douyin-download-ready.png。此次网页实测复用已存在文件；专家脚本实际联网下载已在上一轮验证。
- 同步README/architecture/下载方案；批量下载、页面内播放器和视频号下载仍未交付，无推送或部署，保留全部其他改动。

# 最新交付：抖音专家链路真实下载与口播转写（2026-11-10）

- 用户确认专家可下载并要求核对。已读取内容工厂media-crawler SKILL.md/run-crawl.py和本机对应源码；专家文档确有归档成功记录，本机缺tools/video_archive.py但已有media.py/media_downloader。此前本项目口播下载另走yt-dlp，不能将其失败推断专家不可下载。
- 使用本项目已授权Cookie，经保留DouYinClient作者接口取得21条作品及媒体候选，直链真实下载成功；再通过已签名get_video_by_id独立验证同一作品详情，核对ID及媒体字段。没有读取/复制专家项目凭据或修改其他项目。
- 新增scripts/download_douyin.py（单条CLI，默认.local/downloads/douyin），复用专家详情+media.py候选；固定官方视频URL、HTTPS抖音媒体域名及每跳检查，CDN不发Cookie，最多3候选/150MB/30分钟/180秒。校验类型/长度、ffprobe视频流后原子发布，不覆盖既有文件；错误不回显凭据/签名地址，不以网页/空文件当成功。
- scripts/extract_copy.py替换yt-dlp下载步骤，继续FFmpeg/本机Whisper；Go PythonExtractor.Ready不再要求yt-dlp。真实完整CLI 下载→音轨→Whisper成功，结果1142字、SRT6530字符。没有将发布标题冒充口播。
- 真实作品7639685139231984939，徐晶说《好好生活，好好被记住》：30,366,613字节、288.333333秒、H264 1080×1920+AAC，ffprobe及整条ffmpeg解码通过。产物.local/downloads/douyin/7639685139231984939.{mp4,txt,srt,metadata.json}；临时探测脚本/签名地址/日志/重复视频目录已清理。
- make check通过（Go tests/vet、22 Python、4 Node和JS语法）；新增媒体跨域重定向/HTTPS与域名、HTML/截断文件拒绝及正常流回归。上游原有ResourceWarning保留。make service-stop / make service-install已更新本机服务；无数据库迁移、无推送部署。README/architecture/下载方案已更新。
- 已交付抖音单条命令行下载并修复现有口播下载步骤；当时网页没有独立视频下载/批量下载按钮（单条网页按钮已在本页最新交付补齐），批量队列和本机Range播放器未接入。视频号下载仍受之前已记录的媒体来源阻塞，不与本次抖音结果混淆。保留全部其他未提交改动。

# 最新交付：分页显示全部与下载方案说明（2026-11-10）

- 已改app.js/index.html和web/router.go：底部分页旁增加显示全部/分页显示；all=true只取消当前筛选本地查询的24条分页，保留平台/账号/日期/门槛/关键词/排序，不触发平台采集；切平台恢复分页，请求序号防旧结果覆盖。
- node --check、4项Node回归、go test ./web通过；新增30条匹配作品与低位/其他平台数据的API回归，验证默认24条/全部30条且筛选不丢。make service-stop / make service-install已更新本机服务。真实本机API默认24/total134，all=true返回134/total134；Chrome点击显示全部看到已显示全部134条及分页显示，再切回1/6页。原生截图.local/screenshots/show-all-videos.png存在下部白区，不能当完整按钮截图。
- 新增docs/双平台视频下载方案.md并同步README：抖音优先验证已接通DouYinClient作品响应的媒体候选，替代当前失败的yt-dlp路径；视频号仍需有效媒体来源/实际下载接口，或合作方原片导入；单条真实文件验证成功后再做统一队列/本机播放。方案未实现，不承诺批量下载已可用。无迁移、推送部署，保留其他改动。

# 未完成：视频号电脑播放与10万+批量下载，媒体来源阻塞（2026-11-10）

- 用户要求按易起量参考接通电脑播放，并将大拇指10万+作品全部下载。先核对分享页媒体解析；参考包明确仅验证分享链接，未取得有效媒体地址，不能把video_url当MP4。
- 已逐条核验全部35条大拇指原值>=100000作品：分享链接35/35取得；官网预览页可HTTP200访问，但get_feed_info全部HTTP201/errCode0且data仅errMsg(type2，此内容暂时无法播放)，没有feedInfo或媒体。实际视频文件0，不能称下载成功。与前次Chrome代理故障独立。
- 输出.local/downloads/wechat/徐晶说-大拇指10万以上/{作品清单.csv,下载核验结果.json}，详见docs/视频号10万以上下载核验.md。每条间隔1秒、单请求6秒、批次65.37秒；临时Go探测完成后已删除，不把探测测试退出成功当下载验收。无应用源码变更，无需重跑make check；无迁移/重启/系统网络修改。
- 当前未接通电脑播放或批量下载；已询问用户易起量实际下载页面/接口，待提供后继续核对媒体来源。没有上线空下载接口或假成功。保留其他所有改动。

# 最新交付：视频号100002计数展示与原视频分享入口（2026-11-10）

- 用户发现多个大拇指/爱心显示100002，原视频打开失败。已用日期定位同一真实作品：原始微信favCount/likeCount均100002，非本地固定值；216作品中35拇指/41爱心等于此值，其他计数分散。微信官方formatter模块尚未发现特殊值定义，不能先断言精确数量。
- 真实share API成功取得官方链接；Chrome打开报ERR_TUNNEL_CONNECTION_FAILED，未绕过浏览器安全提示、未改系统代理。
- 已改 app.js/index.html/app.css、web/wechat_collection.go、service/wechat/collector.go 及对应测试：100002保守显示10万+、移除精确大拇指标签，保留原值及134条过万筛选；标题/封面/按钮统一打开分享弹窗，含官方URL、复制、本地二维码及可选官方展开链接。展开不带登录Cookie、限定官方host/path、超时4秒，无系统代理改动。
- 先验证前端回归失败再修复；make check通过（Go tests/vet、18 Python、4 Node及JS语法），新增展开边界测试 go test ./service/wechat通过；已有上游ResourceWarning保留。已make service-stop / make service-install更新本机服务；无数据库迁移、未推送或部署。
- Chrome实测10万+及二维码弹窗正常；短链接和展开后的channels官方页均报ERR_TUNNEL_CONNECTION_FAILED，电脑播放仍受浏览器代理阻断，不能称为已修复播放。已关闭本轮错误标签并返回本地二维码弹窗；截图.local/screenshots/wechat-share-qr.png。手机扫码播放尚未由用户验证。
- 已同步README/architecture；临时live probe与下载JS诊断目录清理，保留所有其他改动。下一步如需电脑直接播放，需处理浏览器代理到微信域名的连接；当前可用手机扫码尝试。

# 最新交付：视频号「徐晶说」首次历史筛选完成（2026-11-10）

- 用户指定与抖音相同账号。已搜索到精确昵称「徐晶说」，简介为礼仪老师、礼仪知识/传统文化；与既有抖音对标内容一致。选择其唯一 finder_id，不添加其他近似昵称账号。
- 已使用授权本地API创建视频号账号2，沿用抖音当前120分钟间隔与提醒偏好，历史批次上限500、大拇指门槛10000。保留其他工具已修改的抖音规则及全部代码改动，未更改抖音账号1。
- 真实任务30于11/09 23:59:58完成，扫描216/新增216，complete=true（微信返回列表结尾），history_complete=true，历史提醒0；其中134条当前大拇指>10000。cohort=historical总数134、new总数0；返回页每项门槛通过且爱心独立存在。
- 下一次自动检查11/10 01:59（北京时间），账号enabled=true、last_status=success。首次已过万作品统一保留首次观测11/09 23:59，标注实际过万时刻未知，不把其当今日新视频。
- 已在用户Chrome视频号“视频发现”显示134条内容，大拇指/爱心分列、发布日期与发现过万日期筛选可见；截图 .local/screenshots/wechat-xujingshuo-first-hits.png。页面留在结果列表。仅API业务操作/交接，无代码更改，不需重跑测试；未推送部署。

# 最新交付：视频号对标账号与拇指过万监控（2026-11-09）

- 用户授权接作者搜索/选择、首次历史作品拇指 >10000 筛选、后续新作品和首次过万日期提取。likeCount 爱心、favCount 大拇指分列，不相加。
- 已改 service/wechat 采集适配、benchmark 平台路由、monitor、dao、web/router/main 及前端/测试/文档。共用串行调度，按平台隔离查询；停服务、SQLite backup 至忽略的 .local/backups（0600）、显式 make migrate 后重新安装本机服务。新字段 hearts/nonce 和账号 history_cursor/end/complete；不改生产配置或其他项目。
- 作者搜索表单 API、唯一 finder_id 选择、保存规则（视频号固定大拇指 >10000）、首次检查已接通。首次历史按固定 endTs 分批（每批最多500条/100页、每页5、页间1秒），进度原子保存，启用账号30秒后继续历史，遇空页/重复游标/缺失计数/作者不符/业务错误均失败不假成功。历史批次不提醒且不移动首次 baseline_at；扫到结尾后按普通频率从最新作品检查。
- wx favCount 映射统一门槛 likes，大拇指/爱心分列；不将 favCount 当收藏。未知计数不补零。前端默认过滤拇指>10000，支持建档前历史/建档后新视频、发布日期与发现过万日期，保持首次观察时间及首次已高位标记。GET列表/统计/已读按platform隔离，分享链接按需请求，视频号口播/下载未接入。
- make check 全通过（Go tests/vet、18 Python、3 Node）；原上游 ResourceWarning 保留。新增测试覆盖真实表单契约、原样游标、10000/10001与爱心不混用、未知计数/空页/作者不符/过期、历史续扫稳定基线与无提醒、后续跨越/提醒去重、平台/北京时间/新旧视频筛选。真实只读搜索返回5位作者，指定作者取2条作品且两类计数均存在；临时 live probe 已删除，未保存测试作者到主数据库。
- Chrome真实验证默认视频号数据独立为0、添加入口、搜索“徐晶说”返回5位作者、选择打开规则（固定大拇指10000/默认批次500）。测试表单未保存，已关闭并保留视频号对标账号页。截图 .local/screenshots/wechat-benchmark-ready.png。没有把只读探测说成目标账号已添加或全历史已采完。
- 已同步 README/architecture；没有推送部署。视频号目标账号仍未提供，后续收到昵称后搜索确认作者再保存并验收其完整历史批次和命中结果。
- 已询问第一个目标作者昵称；不依赖回答继续实现。无并行编辑者。

## 已交付调研：HeyGen API费用与Duix-Avatar（2026-11-09开始，11-10完成）

- 用户明确：IP来自合作方真实视频切片，每类内容准备换衣图片后生成数字人；追问HeyGen API成本及Duix替代。
- 新增 docs/调研-HeyGen-API费用估算.md 与 docs/调研-Duix-Avatar替代可行性.md。未改业务代码，保留顶部视频号实现任务及全部既有改动。
- HeyGen官方索引明确API billing与网页订阅分开；真实浏览器打开platform.heygen.com/pricing要求登录，未取得可确认的当前按分钟/操作单价。未使用网页29美元会员价或旧网文价冒充API报价。预算按总生成分钟×实际单价×重做量计算，示例1500分钟/月（100条/日×30秒×30日）；其中1美元/分钟仅假设，非现价。
- Duix官方仓库pin commit 1328feb5871448c8fa3d0e45b3bbc87e7c1d458a：本地合成audio_url+video_url，上传模特要求口播视频；有队列与导出，不能声称换装单图直入即可自然动起来。未见每换衣就需重训大模型的依据。
- Duix许可：README与根LICENSE商业门槛冲突；仓库模型社区PDF明确0.0.7_sdk_slim模型商业使用需事先登记和书面授权，compose镜像latest不能确认当前模型版本，须厂商确认实际适用许可。不能作为无条件免费商用推荐。Windows/Ubuntu+NVIDIA路线，未核实Mac。
- 建议图片直入需求优先小样比较MuseTalk/SadTalker/HeyGen；Duix适合在许可明确后评估固定口播底片批量。台词不变可以复用原音频，省去声音克隆/TTS；底片需符合Duix要求，单图转静态MP4不凭空产生动作。
- 仅一手文档与源码核查，无模型安装/推理、素材上传、付费调用或部署，无吞吐/画质验收结论。研究子代理结束，后续需样本、机器配置及授权/报价确定后再实施。

## 最新调研：数字人内容工作流（2026-11-09）

- 用户请求可行性分析，明确业务是 IP 合作代切片；确认超级编导 www.superdir.cn、美图开拍 www.meitu.com。机器配置仍未知。本轮仅研究，不部署、不采购、不安装模型、不调用付费生成。
- 交付 docs/调研-数字人内容工作流.md：HeyGen 托管 API 与本地推理区别、MuseTalk/SadTalker/LivePortrait/LatentSync 的真实输入与动作边界、硬件与依赖许可、建议的可替换工作流和同样本对照。
- 已从官方 https://www.kaipai.com/developers HTTP200 核实开拍提供 API/CLI 及 Codex 入口，并展示网感字幕/智能混剪；具体端点、账号权限、计费与调用效果尚未验证。未创建 key 或上传素材。
- 超级编导官网/帮助站当前网络503，尚未核实第三方正式API，不应写成“没有API”。用户需厂商对接文档才能确定直连；可保留人工导出作为试产衔接。
- HeyGen公开资料未提供可下载的离线权重，本地中控调用其API属于云端渲染；企业私有部署合同能力未核实。开源可以本地跑，不等于已达可商用批量画质，主仓库许可证不覆盖全部依赖。
- 下一步：先确认人物合成授权范围/目标机器与每日分钟数，用1个IP/2套外观/同30–60秒脚本比较云端与本地效果，再决定实施。抽卡、配音、口型、字幕各自独立；不把模型CLI单次成功当批量生产验收。
- 验证为一手资料阅读与引用核查，未运行模型；没有业务代码变更，无需重跑应用测试。研究子代理已结束，无并行编辑者。保留全部既有改动，未提交推送部署。

# 最新交付：连接状态绿色展示与双平台核验（2026-11-09）

- 用户截图本地服务圆点偏灰，询问抖音/视频号是否均已连接。已改 app.js/app.css，服务正常绿色、忙碌琥珀色、异常红色；抖音从 connection 元数据同步绿色“抖音已连接”入口，切平台保留独立状态。
- node --check 与 3 项 Node 回归通过；真实 Chrome 强制刷新清旧缓存后显示视频号已连接，切抖音显示“抖音已连接”。截图 .local/screenshots/platform-connected-green.png。仅前端，无后端重启/数据库改动，未提交推送部署。
- 已实时核验视频号返回 configured=true；抖音 Cookie 已保存，上一真实采集任务成功。保留全部改动，无并行编辑者。

# 最新交付：直接取得并保存抖音浏览器凭据（2026-11-09）

- 用户明确授权直接操作、取得 Cookie 并保存本地项目。浏览器 DevTools Copy as cURL 复取后，原始请求确有同样的第 53 项无等号片段，非用户复制遗漏；上一轮判断需要纠正。
- 已改 Go 凭据校验、Python load_credentials 及对应测试：保留浏览器原始头，兼容无名 Cookie 的 token 值片段，不将其当登录字段或签名字段；保留重复命名字段/换行/缺失登录字段拦截。同步 README/architecture。
- Go/Python 回归用不含真实凭据的原始浏览器结构先失败再通过。make check 全通过（18 Python、3 Node、Go tests/vet）；保留原上游 ResourceWarning。make service-stop && make service-install 完成。
- 已在用户 Chrome 本地表单填入 DevTools Copy as cURL 中完整 Cookie（与用户原始粘贴结构一致）及同请求 User-Agent，成功保存 .local/douyin-credentials.json，0600；GET connection configured=true。没有要求用户再复制，不在日志回显。
- 点击账号 1 立即检查，真实任务 28 返回 success；扫描 100 条、新增 99 条、complete=false。页面现共 119 条视频、59 条过万候选，账号下次检查 00:18。分页数量限制保留；不声称已拉取全部历史作品或文案下载已成功。
- 用户浏览器保留在对标账号页。下一步按原定时规则继续运行，视频号作者采集仍未接入；不混淆两平台会话。没有提交、推送、部署或改其他项目。
- 不输出凭据内容；保留全部既有改动，无并行编辑者。

# 最新修复：手动 Cookie 格式报错定位（2026-11-09）

- 用户已粘贴完整长 Cookie，保存返回泛化格式错误。安全检查仅输出结构：72 项中第 53 项缺少等号，无重复字段；不输出真实凭据。
- 已改 service/benchmark/credentials.go 及 credentials_test.go，区分缺少等号、非法名称和重复字段，给出位置但不回显内容。保留原校验，不自动删除或猜测凭据；保留用户未保存表单。
- 回归测试先运行确认三种情况均得到旧泛化错误，再修复。go test ./service/benchmark ./web 与 go vet ./service/benchmark ./web 通过；make service-stop && make service-install 成功。
- 在用户 Chrome 原表单再次提交，真实显示“Cookie 第 53 项缺少 =”；仍拒绝保存，无凭据内容写日志或聊天。未将格式问题说成登录失效。
- 下一步：用户从同一抖音 Network 请求重新复制完整 Cookie 值，再保存并立即检查真实可用性。本轮没有验证抖音采集成功。未提交、推送或部署。
- 无并行编辑者，保留全部既有未跟踪文件。

# 最新交付：已连接绿色状态与 Cookie 取值入口演示（2026-11-09）

- 用户要求已连接使用绿色。app.js 根据视频号 configured 状态切换 connected class，切抖音移除；app.css 增加绿色文字/浅绿底/绿色边框及 hover。断开时恢复普通连接按钮。原有平台切换 Node 测试元素 stub 补 classList。
- node --check HxTechPages/assets/app.js 和 node --test scripts/test_frontend.cjs（3 项）通过。真实 IAB 刷新，DOM 计算色为绿色，截图 .local/screenshots/wechat-green-status.png；用户 Chrome 的本地工作台也已刷新到新样式。
- 同时按用户授权操作其 Chrome 演示抖音 Cookie 入口：原精选页过滤 aweme/post 无请求，切“我的 → 作品”触发 /aweme/v1/web/aweme/post/，返回 HTTP 200，打开 Headers，收起 General/Response headers，展开 Request headers，确认完整内容包含 Cookie 和 User-Agent。没有复制凭据至项目或保存/提交登录配置；当前仅演示取值入口，抖音真实监控未因此完成验收。
- Chrome DevTools 的 :path/完整 Cookie 内容很长，Native AX 将请求头合并成一个文本节点；未完成逐字段复制演示。中途一次截图超时后恢复，用户也切过 Cookies 子页。已说明应复制 Request Headers 的完整 Cookie 与同请求 User-Agent，不能用单个 Cookie 表项或 msToken。
- 本轮仅前端/测试 stub/交接修改；未重启后端、修改数据库或凭据；没有推送部署或其他项目修改，无并行编辑者。截图只在忽略的 .local/screenshots；临时未脱敏截图已删除。

# 最新修复：右上角视频号连接状态文案（2026-11-09）

- 用户截图右上角仍写“连接视频号”，实际会话已保存且可用；原入口固定文案并总是打开扫码，造成重复认证误解。
- HxTechPages/assets/app.js：保存连接状态，右上角动态显示“视频号已连接 · 瓜子小蓝”；断开后恢复“连接视频号”。已连接点击定位账号信息并聚焦核验按钮；重新扫码保留独立入口。平台切换保留各自入口文案。
- node --check HxTechPages/assets/app.js、node --test scripts/test_frontend.cjs（3 项）通过。真实浏览器刷新后已显示新文案，点击未弹二维码而聚焦核验按钮；21:23 点击核验，真实返回“会话有效，微信投手身份核验通过”。截图 .local/screenshots/wechat-status-button.png（忽略）。
- 仅前端修改，未重启服务、修改凭据/数据库/后端/其他项目，保留所有原改动，无并行编辑者，未提交推送部署。视频号监控采集仍待后续接入。

# 最新修复：视频号扫码确认后的 Cookie 有效期溢出（2026-11-09）

- 用户已扫码确认，页面报“微信已确认但未返回投手会话”。用截图二维码对应的同次真实登录重查，HTTP 201、status=1/acctStatus=1，且确有 Set-Cookie。
- 根因：微信 Set-Cookie Max-Age=253402300000，Expires 年份 10056；Go 标准 cookiejar 转 time.Duration(MaxAge)*time.Second 溢出，把新会话判成过期。非用户扫码失败或未下发 Cookie。
- 修复 service/wechat/client.go：sessionJar 包装标准 CookieJar，将异常大的正 MaxAge 收窄到最多 400 天；保持删除/域名/路径/Secure 行为，不更改原 Cookie，不绕过证书检查。400 天是本地上限，不是微信有效期承诺。
- 反馈循环：go test ./service/wechat -run TestConfirmedLoginWithWechatCookieLifetime -count=1，修复前与用户同样错误，修复后通过。另增加 Secure/域名/路径隔离、调用方不变、负 MaxAge 删除验证。原测试使用普通 Cookie，没覆盖真实超长有效期。
- 已复用用户本次已确认登录，真实微信 profile 核验通过，凭据加密保存。没有要求重新扫码；临时原始响应与恢复测试已删除，不输出真实 token/Cookie，不读取其他项目会话。
- make check 全通过（Go tests/vet、17 Python tests、3 Node 测试和 JS 语法），make service-stop && make service-install 构建/重启通过。原 Python ResourceWarning 保留。
- 重启并刷新本地页面后，已显示投手昵称“瓜子小蓝”与本机已保存会话，证明独立文件读取成功；页面“核验会话”真实请求通过，显示“会话有效，微信投手身份核验通过”（21:02），证明重启后会话仍可用。截图仅保存在忽略的 .local/screenshots/wechat-connected.png。
- README/architecture 同步原因与当前真实登录结果。未修改数据库、抖音配置或其他项目；未提交/推送/部署，无并行编辑者。
- 下一步仍是视频号作者检索/选择、作品采集和双平台监控；当前不宣称已完成视频号监控。

# 最新交付：视频号默认 TAB 与扫码登录（2026-11-09）

- 用户要求默认视频号，可切抖音，后续双监控；本轮按“先处理登录”实现独立视频号工作区与微信投手扫码链路。视频号搜索作者、采集、规则和双平台调度尚未接入，页面明确标识“待接入”。切换不影响既有抖音定时规则，未修改数据库或抖音登录态。
- 新增 service/wechat（微信固定官网 HTTP 客户端、扫码状态机、AES-GCM 会话存储）、web/wechat.go 路由、main/configs 接线与 go-qrcode 依赖；前端默认 wx、独立工作区/二维码弹窗、刷新、手机待确认、过期、取消、失败重试、会话核验与断开。不将抖音 20 条样本或统计显示成视频号数据。
- POST /api/v1/wechat/login 获取 PNG 二维码；POST .../login/poll 用请求体随机任务 ID，每 2 秒且最长 5 分钟；完整保留上游 challenge。扫码确认后须同时有 promotewebsessionid 和有效 selfAccountInfo.username 才保存。GET .../connection 只返回保存状态/身份/最后核验时间；POST .../connection/verify 实时核验；DELETE .../connection 删除本地会话。既有 Host/origin 保护和 no-store 生效，Cookie/扫码 token 不进入日志 URL 或 GET。
- 会话 .local/wechat-session.enc、独立随机密钥同路径加 .key，均 0600、原子保存、不提交；不读取易起量或其他项目真实凭据，不保证永久有效。缺少 Cookie/身份、未知状态、接口失败均不当作成功。
- 真实网络故障已定位：系统 DNS 把 channels.weixin.qq.com 解析至 198.18.0.119，curl 与 Python 直连/环境网络均在 TLS 阶段失败；独立查询 223.5.5.5 得到官方地址后，带正确主机名 TLS 的 HTTPS 访问可达。新增可选 wechat_dns_server / AUTOMONEY_WECHAT_DNS_SERVER（IP:53），仅微信 transport 使用该 DNS 直连，仍核验官方证书、拒绝重定向，不修改系统网络。仅本机忽略的 HzTechGoBackService/config.json 设置 223.5.5.5:53（0600）。配置默认读取后端 config.json（若存在），AUTOMONEY_CONFIG 仍优先。
- 真实验收：本地 http://127.0.0.1:9010 默认视频号；切抖音显示原账号与 20 历史样本；微信真实二维码成功获取，轮询真实返回“等待微信扫码”。已请用户微信扫码并手机确认；目前尚未验证真实身份/持久化，GET connection configured=false，不能称已登录。页面已保留，二维码截图仅在忽略的 .local/screenshots/wechat-login.png；二维码过期请点击刷新。
- 验证：make check 通过（Go tests/vet、17 Python tests、JS 语法与 3 Node 测试）；make build 通过。Go 隔离上游覆盖 201、完整 challenge、等待/待确认/成功、Cookie 范围 /promote、加密落盘/0600、重启读取、身份白名单、缺失 Cookie/身份不保存、取消/过期/旧任务、嵌套业务失败、网络失败不清凭据/明确失效清除；web 验证 no-store/跨源拒绝。go test -race ./service/wechat ./web 通过（macOS linker LC_DYSYMTAB warning）；原上游 Python ResourceWarning 保留。
- 本机 LaunchAgent 已停止后重新安装到新登录版本，保持 9010 服务；无其他并行编辑者。保留全部既有未跟踪文件，没有提交、推送或部署，没有迁移数据库。
- 下一步：用户完成扫码后核对真实投手身份、核验按钮与服务重启复用；再接作者搜索/选择唯一 finder_id、外部作品分页/计数及视频号监控调度，likeCount 爱心与 favCount 拇指分列，不误作收藏或相加，不把分享链接当 MP4。

# 最新交付：Codex 专用知识库接入（2026-11-09）

- 用户指定「林佳AI知识库」作为 Codex 知识库，提供搜索专用 Key 和接口截图。
- 真实 POST https://knowledge.operai.com.cn/api/v1/public/knowledge/search，query=Codex，HTTP 200；绑定库名「林佳AI知识库」，id=840088191ddd164d870bd99b27044131，status=no_results，无匹配已发布内容。没有把无命中当成鉴权失败或全库为空。
- 已安装 ~/.codex/skills/linjia-knowledge/SKILL.md、agents/openai.yaml 和 scripts/search.py，按请求检索、引用来源并整理入库稿。Key 单独保存在 ~/.codex/secrets/linjia-knowledge.json（0600），不进入本仓库或技能内容，不在日志/回答中回显。
- 通过 skill-creator quick_validate；安装后的搜索脚本真实请求成功。4 项隔离 HTTP 验证覆盖不跟随重定向、认证错误不回显服务端反射的测试凭据、错误知识库 ID 拒绝、空查询不发请求。
- 新增 docs/knowledge-base.md，README 添加使用入口。全局技能可由后续新会话发现，也可指定 $linjia-knowledge；不宣称所有聊天自动检索/上传或远程库已更名。
- 真实限制：目前只提供并验证搜索 API；已询问新增资料/导入/写入接口或后台入口，等待信息。远程尚未写入任何项目总结；有写入需求先交付本地 Markdown 入库稿，不能冒称已入库。
- 未改抖音业务、后台服务或其他项目，未提交、推送或部署；无并行编辑者。此前抖音下载/验证码阻塞见下节。

# 最新交付：文案故障诊断与登录态复用（2026-11-09）

- 用户澄清“一直跳拼音”是“一直跳抖音认证”，希望一次配置持续使用。
- 原截图错误已复现：9010 无监听，healthz / 文案 API 均 connection refused，前端停留“正在读取… + Failed to fetch”。已恢复服务并给 fetch 加 15 秒超时、中文服务断连说明和文案弹窗“重新连接并读取”；轮询恢复后可重新加载状态。
- 另一独立缺陷：下载只读手动凭据，未读专用 profile；本机手动凭据文件不存在，而专用 profile 存在 session Cookie。下载现优先手动凭据，否则 headless 官方 Chrome 读取本项目 profile 的 Cookie/UA 到权限 0600 临时文件；不访问普通 Chrome 登录态，不弹登录页，profile 占用时提示等待重试。Go 提取器传递配置的 profile_dir。
- 普通账号检查改成 headless，仅用户主动点击登录才打开可见浏览器；不自动解决或绕过验证码。没有调整用户账号的启用开关、频率或数据。
- 新增 scripts/local_service.py 和 make service-install/stop/status/uninstall。已安装当前用户 LaunchAgent com.automoney.local，登录系统自动启动、进程退出自动重启；PATH 含 Homebrew，工作目录固定到本仓库后端，日志 .local/logs。实测终止所管理 PID 后自动生成新 PID，healthz 返回 200。非系统登录跨重启验收尚未实际重启电脑。
- 验证：make build / make check（Go tests + vet、17 Python tests、JS 语法与2 Node回归测试）通过。测试覆盖手动优先、专用 profile 复用、只有显式登录打开可见窗口、断连不误报凭据失效、弹窗失败可重连。上游导入仍有 ResourceWarning。
- 实际页面复验：打开用户截图视频20（7651887085611126059）→重新提取→返回“已复用本机登录态，但抖音未允许下载…无需反复保存相同配置”。已在可见本地工作台留下该弹窗。
- 真实阻塞：视频1（7641452844746427663）的 yt-dlp 下载仍失败；用同一专用 profile 打开其官方视频页面，标题明确为“验证码中间页”，没有 video/source。此为平台验证拦截，Cookie 存在不等于认证通过。视频20也未取得正文，绝不能声称提取成功或一次认证永远有效。
- 下一步：用户主动进入“连接抖音”专用窗口完成平台要求的验证码，再重试真实下载/监控；验证后仍可能被下载工具未签名详情请求拒绝，需继续据真实结果诊断。没有在聊天索要 Cookie，也没有自动处理验证码。
- 已同步 README/architecture；未提交、推送、部署，无并行编辑者。服务地址 http://127.0.0.1:9010，当前由 LaunchAgent 管理，后续改 Go 代码先 make service-stop 再 make service-install；不要另起 make run 占同端口。

# 当前任务：文案提取失败与配置复用（2026-11-09）

- 已复现：9010 无监听，文案 API 与 healthz 连接失败。
- 目标：恢复可靠本地服务、排查下载登录态复用、改善断连提示。
- 拟改：HxTechPages/assets/app.js、scripts/extract_copy.py 及测试、Makefile/本地启动脚本、README.md、docs/architecture.md、docs/handoff.md（按诊断结果收敛）。
- 保留全部既有未跟踪文件、数据库与专用 profile；无并行编辑者。

# 协作交接

## 最新操作：本地服务启动（2026-11-09 11:10）

- 目标：按用户要求把本地工作台启动起来；未改业务代码，无并行编辑占用。
- 启动前 9010 无监听；保留既有 .local/monitor.db 与 bin/autoMoney，执行 `make run`（go run .）。
- 验证：GET /healthz、/api/v1/status、/ 首页均成功；`/api/v1/collector/connection` 为 mode=browser、configured=false。
- 服务地址 http://127.0.0.1:9010，后台进程仍在运行。真实采集/文案提取仍依赖用户在页面配置有效 Cookie。
- 下一步：浏览器打开工作台；如需真实检查或提取口播，先在右上角保存 Cookie + User-Agent。未提交、推送或部署。

## 最新交付：过万日期与本地文案提取（2026-11-09）

- 用户确认“印尼行李件数”消息发错，忽略，继续抖音。
- 已实现首次精确监测 >10000 的日期记录、按北京时间日期区间筛选/排序/分组；首次收录已过万单独标注，历史样本日期保持未知。点赞回落保留首次过万记录。已显式迁移本地数据库，现服务具有新字段和文案接口。
- 每条视频卡片增加“提取文案”：本机 yt-dlp 下载、FFmpeg 提取音轨、whisper.cpp 转写；发布描述与口播分开，复制、TXT/SRT 下载、停止、失败重试、结果持久化、单任务与重启中断处理。单条 150MB / 30 分钟以内。
- 工具环境已就绪：ffmpeg、ffprobe、yt-dlp、whisper-cli 与 ~/.cache/whisper/ggml-large-v3-turbo-q5_0.bin。此前已做本机音频转写验证；本轮 --doctor 返回 ready=true。
- 右上角改为“连接抖音 / Cookie”；文案弹窗新增“配置 Cookie”，验证可直接打开手动 Cookie 表单，关弹窗不会停止提取。修正文案来源标注：历史视频若成功取得完整描述，应显示发布描述。
- make check 通过（Go tests/vet、14 个 Python tests），make build、node --check HxTechPages/assets/app.js 通过。覆盖日期边界与上海跨天、首次过线/回落保持、任务复用/互斥/取消、Cookie 临时权限、URL 限制和长音频拒绝。上游导入仍有 ResourceWarning，不代表测试失败。
- 浏览器验证：更新页面入口可见；打开视频 1 的已有失败任务，再点“配置 Cookie”直达完整 Cookie 与 User-Agent 输入页。页面已留在此页供填写；未填写或修改任何真实凭据。
- 真实限制：GET /collector/connection 当前为 mode=browser、configured=false；video 1（7641452844746427663）下载失败、正文为空，不能声称真实视频文案已提取成功。下载仅复用手动 Cookie，尚未接入扫码 profile。平台仍只有 20 条历史样本，真实精确采集未验收；账号 1 的已启用定时规则保留。
- 下一步：用户在本地页面保存有效 Cookie + 同浏览器 User-Agent，再对账号 1“立即检查”和视频 1“重新提取口播”，验证真实数据与文案。不要在聊天索取 Cookie，不要把格式保存成功当凭据有效。
- 同步 README/architecture。没有其他并行编辑者；未提交、推送或部署。服务仍为 http://127.0.0.1:9010，前端文件由服务直接读取，本轮未改 Go 代码或重启服务。

## 最新交付：手动 Cookie 配置（2026-11-09）

- 用户确认凭据来源为“抖音浏览器里的 Cookie”。右上角“连接抖音”现为配置弹窗，可选扫码或手动 Cookie + User-Agent；入口附取得步骤。配置一次，采集自动复用，失效后再更新。
- 新增 benchmark/credentials.go 原子保存到 .local/douyin-credentials.json，0600；web/connection.go GET 只返回元数据、PUT 校验并保存/切回扫码；配置项 credentials_file / AUTOMONEY_CREDENTIALS_FILE。不在 GET、错误、日志或命令行输出凭据；关闭弹窗清空输入，不写 localStorage。
- Python 手动模式不启动浏览器；CookieSigningContext 仅向原 DouYinClient 提供签名元数据中的 msToken，仍用原 Node 签名、原作品接口与共用分页校验。配置损坏失败，不悄悄回退扫码。未接入第三方 API Token。
- 账号状态文案区分“定时已启用”与“最近检查失败”，避免定时开关被误读成采集已成功；页面时间显示 Asia/Shanghai。
- make check 通过：Go tests/vet，11 个 Python tests（含不启动浏览器、原客户端离线签名、接口失败不返回假成功）；Node JS 语法检查、make build 通过。Go API 测试用临时目录验证持久化/0600/不回显/跨源拒绝/无效与重复字段拒绝/切回扫码。Python 原厂导入会出现 ResourceWarning，未改上游源码。
- 实际浏览器验证：重载新页面、打开配置、切到 Cookie、无效内容提交得到明确格式错误，关闭重开输入清空。弹窗已停在手动 Cookie 输入页供用户填写；截图 docs/screenshots/connection-settings.png。没有向真实采集配置写入测试凭据。
- 本地服务已重启到最新 bin/autoMoney，exec session 76744，http://127.0.0.1:9010。重启时旧 run 10 已结束。用户已自行启用账号 1，保留每 60 分钟/100 条/10000 门槛规则。
- 真实原始点赞采集仍未成功；当前只有 20 条历史样本、无基线。下一步由用户在页面保存有效 Cookie + User-Agent，再对账号 1 发起实际检查；保存格式成功不等于凭据有效。不要在聊天里索取凭据值。

## 当前任务占用

上述配置入口修改完成；没有其他并行编辑者。未提交、推送或部署。以下为历史阶段记录，以顶部为准。

## 最新复验（2026-11-09 00:38）

- 用户明确回复“专用窗口已登录”，并询问是否可手工填写 TOKEN；已解释现有专家客户端使用 Cookie + 动态请求签名，第三方数据服务 API TOKEN 是另一种接入方式。没有让用户在聊天里发送凭据，也没有实现手动 Cookie/TOKEN 配置入口。
- run 6 实际为总超时；run 7 为打开抖音页面 TimeoutError。run 8 使用新的有界探测，在约 11 秒内明确报“抖音页面脚本未响应，无法确认登录状态”。未进入作品接口阶段，不能据此确认账号登录失效或作品接口不可用。
- 已复现并修正登录探测的独立缺陷：LOGIN_STATUS=1 时原代码仍先等页面 evaluate，可无限阻塞。现在先查 Cookie，页面 localStorage 读取限时 3 秒；返回 True/False/None 区分登录、未登录与无法确认；导航在 commit 后独立检测，不依赖页面全部脚本完成；扫码循环按实际 10 分钟截止。
- 新增 3 个异步回归测试，覆盖 Cookie 登录不等阻塞页面、脚本超时为 unknown、页面登录标记。修复前相应测试 TimeoutError，修复后 7 个 Python tests + Go tests/vet（make check）通过。实际 run 8 仍失败，回归测试不代表真实登录/采集成功。
- 专用 profile 的本地 Cookie 数据库未发现 LOGIN_STATUS/sessionid/sessionid_ss/sid_guard 条目（只查询存在性，未读取或输出凭据）；此信号不证明所有浏览器内存状态。未复制或读取普通 Chrome 登录态。
- 当前无运行中的采集任务，账号 1 仍暂停，精确数据仍为 0。服务保持 http://127.0.0.1:9010，最新后端 exec session 58777。用户可用页面管理样本和账号，但真实监控尚未验收。
- 后续需确认专用窗口实际可交互并持久化登录，或在用户选择数据服务后接入其 API；避免再次把 unknown 当未登录反复要求扫码。

## 当前任务占用

本轮修改结束：scripts/douyin_collector.py、scripts/test_douyin_collector.py 与验证文档。保留上游代码、样本与专用登录态；没有其他并行编辑者。

## 此前状态（2026-11-09 00:17）

本节及后文是此前分阶段记录，以顶部最新复验为准；历史“未实现/待实现”不代表当前缺失。

- 本地 MVP 已实现并运行于 http://127.0.0.1:9010；当前进程为最新编译的 bin/autoMoney，exec session 58777，已替换旧 go run 进程。
- 已有多账号 CRUD、规则设置、串行调度、手动检查/取消、视频筛选分页、原视频链接、上新/首次达标去重提醒与运行记录。首次成功扫描建立历史基线。提醒目前只在平台内。
- 徐晶说账号 ID=1，抖音号 80185543890；自动监控仍暂停。数据库只有 20 条已核验历史页面样本，精确实时数据为 0。真实采集尚未验收成功。
- 真实重试 run 3 接口/环境异常；run 4 明确返回专用 profile 未登录。run 5 在登录检查/入口阶段 TimeoutError，不能据此断言抖音接口不可用。
- scripts/douyin_collector.py 已补充安全阶段/异常类型提示，避免返回原始异常中的请求信息；登录按钮被弹层遮挡时继续等待用户扫码；登录时将专用页面置前；去除采集时重复主页导航。上游源码未改。
- run 6 为新登录任务（00:15:45 发起），当前等待用户在专用窗口扫码；最长 10 分钟。用户此前回复“j”不能当作登录成功确认。已询问“专用窗口已登录/没看到窗口”，不要并行再启动浏览器任务。
- 本轮 make build、make check（Go tests/vet + 4 个 Python tests）通过。诊断环境导入通过不等于登录或真实采集通过。
- 下一步：先查 /api/v1/runs 的登录结果；成功后检查账号 1，核对原始整数点赞、视频类型、覆盖范围及基线，再启用每 60 分钟自动监控。若窗口不可见，优先解决专用登录窗口可见性，不复制普通 Chrome 登录态。
- 尚未部署服务器，未创建 Git 提交/远程或推送；保留所有未跟踪文件及 .local 数据。许可证限制见 README 和 vendor/media-crawler/LICENSE。

## 历史阶段记录

## 当前目标

建立与 KnowledgeSearch 风格一致的 Go 工程，让 Codex、Claude Code、Cursor 在同一套规则下继续开发对标账号功能。

## 已完成

- 提取本机内容工厂采集源码与来源校验清单。
- 建立 Go/Gin/GORM 骨架、可选 MySQL 配置、存活与状态接口、前端工程首页。
- 预留 BenchmarkAccount 模型与 benchmark.Crawler 接口。
- AGENTS.md 为共同规范；CLAUDE.md 与 Cursor rule 已指向该规范。

## 当前任务占用

2026-11-09 正在诊断专用登录/真实采集异常。拟改 scripts/douyin_collector.py 的安全分阶段错误信息，并按实际结果更新验证记录；不输出 cookie、请求头或原始接口异常。用户回复“j”不能当作登录成功确认。真实原始点赞尚未采集成功，不要把样本数据当成实时采集。

## 第一项业务需求

2026-11-08 已核对“自动扒爆款”的静态源码可行性，详见 docs/需求01-自动扒爆款.md。已有账号作品分页和原始点赞数；需要补 >10000 筛选、任务、边界处理与页面。save_creator 实际为空实现，账号资料不能依赖它保存。本轮没有运行真实抓取或实现业务代码。

## 未完成与下一步

1. 确认对标账号页面及账号/作品/采集任务字段。
2. 实现显式迁移和账号 CRUD，并补齐相应验证。
3. 确认上游许可后实现采集适配；处理数量/时间范围、取消、分页去重、登录态和错误状态。
4. 实现作品列表及互动指标；远程开放服务前加入鉴权。

## 验证

2026-11-08：
- gofmt 已执行；make check（go test ./...、go vet ./...）通过。
- go build -o bin/autoMoney . 通过。
- 使用临时回环端口实际启动二进制，验证 /healthz、/api/v1/status、/ 首页均通过；SIGTERM 优雅关闭通过。
- 尚未连接 MySQL 或执行真实抓取。
- 已初始化独立 Git 仓库（main），未创建提交、配置远程或推送。文件仍为未跟踪状态，接手时不要误以为已有基线提交。

## 对标账号验证进展

用户提供徐晶说（80185543890），已在官方主页匹配名称与抖音号，并获得 sec_user_id。详见 docs/验证记录-徐晶说.md。当前浏览器未登录、作品区服务异常，待用户扫码后继续验证；无已取得的爆款结果。

## 登录后复验进展

用户已登录，浏览器作品列表恢复。已翻到底核对 349 条作品卡片，212 条页面显示点赞高于一万，1 条“1.0万”待原始数验证；仅保存前 20 样本与统计至 docs/samples/xujingshuo-browser-top20.json。详见验证记录。未执行 Python 客户端，也未完成自动采集业务接口。下一步应验证原始点赞字段和视频类型，不能直接将页面格式化数当精确整数。

## 本地 MVP 交付

- 已实现：SQLite 默认/可选 MySQL、显式迁移、多账号管理、独立频率/门槛/扫描上限、串行调度、手动检查、取消任务、视频筛选分页、上新/首次达标去重提醒、检查记录。
- 采集适配 scripts/douyin_collector.py 复用原 DouYinClient，独立浏览器 profile；保留 vendor 源码与许可，未改上游文件。
- 本机已执行 make migrate 和 make seed；本地数据 .local/monitor.db，专用 profile .local/douyin-profile。样本只有此前真实核对的 20 条，按约数标注，账号默认暂停。
- 本地服务已在 http://127.0.0.1:9010 启动（当前 exec session 21944，go run .）。浏览器工作台已打开。再次启动前先确认端口，避免重复服务。
- 真实手动采集任务已运行，正确返回“专用采集浏览器尚未登录”，没有写入虚假空结果；随后已启动专用登录任务，正在等待用户扫码。未完成登录后的真实原始点赞采集验收，不可声称真实监控已成功运行。
- 验证通过：make check（Go tests/vet + 4 个 Python 测试）；go test -race ./service/monitor ./web；go build；collector-doctor 可导入 DouYinClient；JS 语法检查。race 构建有 macOS linker LC_DYSYMTAB warning，但测试通过。
- 浏览器验证：工作台加载、精确数据排除样本、账号管理、手动采集、错误记录；实际 HTTP 验证点赞大于 100 万筛到 1 个已知样本、精确数据列表为 0。
- 最新源码包含取消收尾与清理宿主 PYTHONPATH 的小修正；当前 go run 进程可能仍是此前构建，用户登录任务结束后如需验证新构建，可重启到 bin/autoMoney。Python 文件更改在下次任务启动时生效。

### 下一步

1. 用户扫码完成后，检查登录任务结果；如成功，对徐晶说发起一次真实检查，核对精确点赞、视频类型和扫描范围。
2. 首次真实检查建立基线；在账号规则内启用自动监控（默认每 60 分钟，最多 100 条，可改 500）。
3. 用第二个真实主页验证多账号；当前任意普通抖音号解析尚未实现，除内置已核对账号外须粘贴完整主页。
4. 本地版不对公网监听，尚未部署，不包含外部消息推送或服务器常驻配置。

### 第二期实测完成（2026-11-11 19:35）
- 已产出真实达总数字人视频：短稿「先把客户的问题解决」，音色 remote 21114、已有形象338662。TTS任务 `01a1ca5a13b377078c3171f192a8fa2d`，合成ID165995。
- 本地任务 `67993cb08d4f40a5af0b5d2a5dcc9c55`，永久目录 `.local/production/jobs/1/67993cb08d4f40a5af0b5d2a5dcc9c55/`。成片15.6秒、1080x1920、H.264+AAC，ffprobe/ffmpeg完整解码通过；Whisper转写与全文逐字一致（忽略标点），抽帧确认达总白衣形象。
- 用户可直接打开 `Documents/ChatGPT/日常杂活/达总数字人口播-先把客户的问题解决.mp4`。页面「生产流水线」已显示成片、播放器、下载链接，生成按钮已开放。浏览器video readyState4、duration15.6、1080x1920、error=null；控制台无错误。
- 本次按已有形象制作，已将草稿 image_id 清零保留 avatar_id10，避免把未建模照片25当成已生效形象。字幕预设仍仅保存，本片未烧录字幕。
- 前两次TTS因 language 数组、语速单位不符明确失败，记录保存在 `.local/production/jobs/dazong-first/tts-failed-*.json`，未把失败当成功；修正为字符串zh和正常语速50后成功。无未知写请求重发。
- 新增 jobs.go、jobs_test.go、superdir_generate.py、test_superdir_generate.py；修改生产web/main/production.js。快照与成片在文件存储，不需数据库迁移。
- 已运行 make check（所有Go测试/vet、40项Python测试、19项Node测试通过）及 make build。本地服务重启PID43659，日志仍 `.local/logs/manual-service.log`。无推送/部署。

### 视频切片默认按当前 IP 筛选 + 上传本地视频到当前 IP（2026-11-14）
- **已完成**：
  - `HxTechPages/assets/production.js`：将 `sliceScope` 默认改为 `'current'`，选定 IP（如「达总」）后「视频切片」默认仅展示该 IP 下的视频，仍可切换「全部 IP 分组」；新增「＋ 上传本地视频到「当前IP」」按钮与文件选择逻辑，切换 IP 时重置 `selectedSliceVideoId`。
  - `HxTechPages/assets/app.js` / `HxTechPages/assets/app.css`：新增 `local` 平台标签（`本地视频`）。
  - `HzTechGoBackService/service/download/download.go`：支持 `platform="local"` 本地上传视频的路径解析（`.local/local/<platform_id>.mp4`）、500MB 上限校验及 `DownloadedIDs` 纳入。
  - `HzTechGoBackService/web/frames.go`：新增 `POST /api/v1/production/ips/:id/slices/upload`，校验视频流（`ffprobe`）并规范化封装为 MP4（`ffmpeg`），写入内部 `platform="local"` 账号下的 `videos` + `cart_entries`（绑定 `ip_id`）并自动排队切片 20 张。
- **验证命令与真实结果**：
  - `node --check HxTechPages/assets/production.js && node --check HxTechPages/assets/app.js`：通过。
  - `cd HzTechGoBackService && gofmt -w service/download/download.go web/frames.go && go test ./service/download/... ./service/frames/... ./web/... && go build -o bin/autoMoney .`：`service/download`（0.469s）、`service/frames`（cached）、`web`（1.666s）均通过，二进制构建成功并已重启至 `http://127.0.0.1:9010`。
  - 实时接口实测：向 `POST /api/v1/production/ips/1/slices/upload` 上传 1 秒测试 MP4（随后已从 `.local/monitor.db`、`.local/local/`、`.local/frames/` 清理），返回 `{"code":0,"data":{"ip_id":1,"video_id":3026}}`，`GET /api/v1/production/slices?ip_id=1&auto_slice=0` 正常返回该视频并完成 20 张切片（`slice.status="success"`）。
- **未完成项 / 下一步**：无遗留阻塞；刷新浏览器页面即可在「生产流水线 → 视频切片」直接使用。

### 新增「台词工作台」（开拍 SDK 字幕接入骨架，2026-11-14）
- **已完成**：
  - `scripts/kaipai_adapter.py`：对接美图开拍官方 `action_api_sdk`（`check` 检测 SDK 与凭据、`catalog` 只读拉取任务目录与风格字段、`run` 调用 `SkillClient.run_task` 提交加字幕并下载成片），未安装 SDK 或未配置 `MT_AK`/`MT_SK` 时明确返回错误，不伪造成功。
  - `HzTechGoBackService/service/kaipai/kaipai.go` 与 `HzTechGoBackService/web/kaipai.go`（并在 `main.go` 注册）：提供 `/api/v1/kaipai/{status,credentials,catalog,sources,sources/upload,jobs,jobs/:id/file}` 接口；凭据保存在 `.local/kaipai-credentials.json`（`0600`），任务记录保存在 `.local/kaipai/jobs.json`，支持数字人成片、已下载视频与工作台本地上传视频。
  - `HxTechPages/index.html`、`HxTechPages/assets/app.js`、`HxTechPages/assets/kaipai.js`：新增顶部/侧栏入口 **「台词工作台」**，支持填写本机 `MT_AK`/`MT_SK`、只读拉取开拍风格目录并动态渲染参数字段、保存常用预设、上传/选择视频并提交轮询成片。
- **验证命令与真实结果**：
  - `python3 -m py_compile scripts/kaipai_adapter.py`、`node --check HxTechPages/assets/kaipai.js`、`node --check HxTechPages/assets/app.js`：通过。
  - `cd HzTechGoBackService && go test ./service/kaipai/... ./web/... && go build -o bin/autoMoney .`：`web` 测试通过，二进制构建并重启至 `http://127.0.0.1:9010`。
  - 实时接口实测：`GET /api/v1/kaipai/status` 真实返回 `sdk_installed: false`（`No module named 'action_api_sdk'`）与 `ak_configured: false`；`GET /api/v1/kaipai/sources` 返回 37 条可用本地视频（含数字人成片与已下载视频）。
- **未完成项 / 下一步**：在 `.venv` 安装用户的开拍 `action_api_sdk` wheel / 脚本并在「台词工作台」配置 `MT_AK`/`MT_SK` 后，即可点击「拉取开拍风格目录」并实测加字幕任务。

### 视频左上角「AI生成」去水印补全 + 方案三静音提示 + 文案裂变「女强人·上头带刺」人设（2026-11-14）
- **已完成**：
  - `scripts/workbuddy_clean_wm.py`：`clean_video` 新增左上角 `AI生成` 半透明角标（`0..30% x 0..14%`）时序中值掩膜检测与羽化修补，并已在真实 `.local/scene/bca38d27d86840aaba7617a7c3850153/combo_raw.mp4` 复跑重生成 `combo_clean.mp4`（左上角梯度能量由 33.13 降至 9.65）。
  - `HzTechGoBackService/service/scene/combo.go`：`comboMotionPrompt` 补充「嘴唇自然闭合或轻微呼吸微动，无台词、无旁白、安静环境」，避免视频数字人训练底片出现多余口型或杂音。
  - `HzTechGoBackService/service/copyvariant/{cli.go,service.go}`、`web/copyvariant.go`、`HxTechPages/assets/copyvariant.js`：文案裂变新增「口播性格」选择，支持 `女强人 · 上头带刺（直爽犀利，上头时带一两句狠话/吐槽）` 人设并自动记忆。
- **验证命令与真实结果**：
  - `python3 -m py_compile scripts/workbuddy_clean_wm.py`、`node --check HxTechPages/assets/copyvariant.js`、`go test ./service/copyvariant/... ./service/scene/... ./web/...`、`go build -o bin/autoMoney .` 均通过，服务已重启至 `http://127.0.0.1:9010`。

### 台词工作台新增「本地免费多模板字幕引擎」（首套：简洁黄白，2026-11-14）
- **已完成**：
  - `scripts/local_subtitle_render.py`：基于本机 `whisper-cli`（`ggml-large-v3-turbo-q5_0.bin`）+ Pillow + FFmpeg 构建可扩展多模板字幕渲染器，首套模板 `jianjie_huangbai`（简洁黄白：顶部半透明渐变横幅双行白字黑描边大标题 + 底部短句白字黑描边与重点词亮黄高亮）。
  - `HzTechGoBackService/service/kaipai/local_subtitles.go`、`web/kaipai.go`、`main.go`：新增 `GET /api/v1/kaipai/local/templates` 与 `POST /api/v1/kaipai/local/jobs`。
  - `HxTechPages/assets/kaipai.js`：第 3 步默认使用「🆓 本地免费模板（不限次/无水印）」，保留「☁️ 开拍官方 SDK」切换。
- **验证命令与真实结果**：
  - `python3 -m py_compile scripts/local_subtitle_render.py`、`node --check HxTechPages/assets/kaipai.js`、`go test ./service/kaipai/... ./web/...`、`go build -o bin/autoMoney .` 均通过，服务已重启至 `http://127.0.0.1:9010`。
  - 实时端到端实测：向 `POST /api/v1/kaipai/local/jobs` 提交 `达总短片试稿 · 先把客户的问题解决`（标题 `先解决问题\n再谈你的产品`），任务 `loc-1794623768-a3909f6f6840` 在约 12 秒内完成（`status: "success"`），可直接播放/下载对比。

### 超级编导会话守护开关（默认开启，2026-11-14）
- **已完成**：
  - `HzTechGoBackService/service/production/keepalive.go`（并在 `main.go` 启动、`web/production.go` 暴露 `/api/v1/production/superdir/{status,keepalive,check}`）：默认开启每 20 分钟一次只读会话核验（持久化在 `.local/production/session_guard.json`），遇到 `4017` 别处登录立即置为 `kicked_4017` 并停止轮询提醒用户。
  - `HxTechPages/assets/production.js`：顶部工作栏新增超级编导在线状态灯、`🛡️ 会话守护：开启（20分）` 开关按钮（可随时关闭）及 `↻ 测连接` 按钮。
- **验证命令与真实结果**：
  - `node --check HxTechPages/assets/production.js`、`go test ./service/production/... ./web/...`、`go build -o bin/autoMoney .` 均通过，服务已重启至 `http://127.0.0.1:9010`。
  - 实时接口实测：`POST /api/v1/production/superdir/check` 真实返回 `status: "online"`（`超级编导在线 · 团队 10805876`），`PUT /api/v1/production/superdir/keepalive` 开关 `false/true` 均正常响应。
## 超级编导关联生成进度条（2026-11-15）
- 已完成：scene-production.js 将关联提交后的静态提示改为阶段进度条，按实际任务状态显示准备视频、形象训练、配音、合成、验收；仅 success 显示 5/5，失败显示停止及下方原因，未知状态不伪造完成值。
- 当前提交的任务 ID 固定跟踪；重新打开时读取该原片最近关联任务。沿用 5 秒轮询，读取失败保留错误并继续重试，收起停止轮询。
- production.css 增加进度样式，index.html 更新该 JS/CSS 缓存版本。保留其他未提交改动，无后端修改、服务重启或付费任务提交。
- 验证：node --check HxTechPages/assets/scene-production.js；node --test scripts/test_frontend.cjs scripts/test_production_state.cjs（26 项通过）；VM 验证六个阶段值及失败/未知状态；HTTP 获取本机 9010 的 JS 与文件 cmp 一致。
- 限制：未实机提交新的付费生成任务，未完成浏览器视觉验收。刷新页面加载新资源即可使用。

## 流水线界面简化（2026-11-15）
- 用户要求：文案归池、一图一视频、默认单段，再交超级编导；用户已确认底片只要自然说话动作，最终声音由超级编导生成。
- 拟改 scene.js、production.js、copyvariant.js、scene-production.js、production.css、index.html；必要的单图任务选择涉及 service/scene/seedance_combo.go 与 web/scene.go。
- 已改：主界面三步导航、单列布局、移除重复侧栏；原片与文案提取工具折叠；默认选一张底图；图片卡片一对一单段入口，长说明及历史多图功能折叠。超级编导选择器仅列文案池，裂变卡片保留入池按钮。
- 新增 POST /ips/:id/scenes/:job/seedance-single/:index，仅选择目标图，复用既有加白和单图10秒任务；改变选择前要求旧任务成功，保留付费任务恢复语义。使用新路由，旧服务不会忽略参数而误提交全部图片。
- 验证：四个相关JS语法检查、26项Node测试通过，scene/web Go测试通过；构建至 /tmp/automoney-simple-flow。未触发新付费任务，未做浏览器视觉验收。
- 已启用后端新接口：原三段任务结束、逐IP确认无在途场景/编导任务后构建并更新本机服务，当前PID90874。healthz正常；单图接口传无效图片编号明确返回400，未提交任何付费生成。
- 新单图任务持久化 natural_motion=true，使用自然说话动作提示词；Seedance中转请求 generate_audio=false，非中转路径同样关闭声音并设为10秒。旧任务恢复保留原请求参数。新增mock覆盖关闭音轨、自然动作提示词及无效选图不会退化整批；scene/web测试及26项Node测试通过。
- 视频库新归档记录 source_image_index，卡片及超级编导视频选择器显示来源图片编号。未迁移旧记录，未声称历史视频已变为无声。
- 浏览器视觉验收未完成：用户正在Chrome内操作，未继续抢占或刷新。相关静态资源已由本机服务提供；尚未进行新付费生成或超级编导端到端验证。
# 已交付：文案库简化与裂变来源关联（2026-11-16，Codex）

- 移除文案库左栏的下载统计、搜索、分类、平台、账号及筛选/重置区；卡片保留平台、文案 ID、来源账号、分类和 IP 归属标签，并新增「查看全文 / 收起全文」。原文仍可直接使用，不强制洗稿或裂变。
- `ProductionCopy.source_copy_id` 持久记录来源文案。文案库工作台的 `AI洗稿 / 文案裂变` 与视频二创第 4 步旧裂变入口都会写入真实原文案 ID；客户端伪造或内容已更新的来源关系会被拒绝。原文卡片显示关联数量，可展开各 IP 下的关联稿并直接使用当前 IP 稿。
- 新增 `/production/library/copies/:copy/relations`，文案列表返回 `derived_count`；新增服务与接口回归，前端静态回归覆盖筛选区移除、全文与关联入口。代码双轴复核发现的旧裂变遗漏、JS 缓存版本和加载失败按钮状态均已修复。
- 已在 `.local/backups/monitor-before-copy-lineage-20261116-1609.db` 备份后执行 `make migrate`，新增字段确认存在。`make check`（Go 全包/vet、Python 66、Node 36）、`make build`、`git diff --check` 通过；真实浏览器确认无筛选区、标签/全文按钮渲染及展开收起，真实 API 返回 `derived_count`。确认无运行中生成/字幕任务后更新本机服务，healthz 正常；未发起裂变、收费生成或修改现有文案。
- 共享工作树的大量既有改动与本轮重叠，且主要功能文件在 Git 中仍为未跟踪状态，无法在不夹带他人改动的情况下安全创建独立提交，因此保留工作树供后续统一提交。

# 当前任务：素材库去 IP 命名并保留未绑定素材（2026-11-16）

- 用户要求左栏只能叫「文案库」，不能叫「IP文案池」；下载后未绑定 IP 的文案也必须保留并可管理，图片、声音遵循同一规则。
- 目标：素材库作为全局入口，IP 仅作为归属分类；三类素材支持「全部 / 未绑定 / 已绑定 / 具体 IP」筛选，未绑定素材可入库，实际用于生产前再绑定。
- 拟改：`HxTechPages/index.html`、`HxTechPages/assets/production.js`、必要的样式与前端回归；`HzTechGoBackService/service/production/production.go`、`copy_intake.go`、`web/production.go` 及对应测试；同步 README、architecture 与本交接文档。
- 当前工作树已有大量其他工具的未提交修改；本轮只做上述增量，不回滚、不覆盖无关改动。现有模型已允许 `ip_id=0` 表示未绑定，预计无需数据库迁移；如实现核对后有变化会显式记录。

# 当前任务：主制作区绑定超级编导声音（2026-11-16）

- 已完成：截图中「图生数字人 → 声音」旁新增「关联超级编导声音」。弹窗沿用当前 IP 团队号，可只读核验同步超级编导已有音色，逐条试听并「绑定并选用」；选择立即保存当前 IP 草稿并回显，下拉框只显示当前 IP 已关联声音。
- 隔离与安全：复用既有 `/ips/:id/sync` 和草稿校验，没有新增绕过接口；面板只使用 workspace 当前 IP 资产，后端原有 `team_id` 跨团队拒绝规则保持不变。同步不发起付费生成，也未修改或输出凭据。
- 改动：`HxTechPages/assets/production.js`、`production.css`、`index.html`、`scripts/test_frontend.cjs`、`README.md`、`docs/architecture.md`。静态资源缓存版本更新为 `20261116-voice-binding1`。
- 验证：`make check` 全量通过（Go test/vet、Python 66 项、Node 36 项），`git diff --check` 通过；本机 `http://127.0.0.1:9010` 浏览器实测按钮、弹窗、团队号、9 个音色、试听与当前选中状态均正常。未点击同步或更换声音，未产生付费任务或业务数据变更。

## 补充修复与克隆入口

- 根因与修复：“徐晶说同步 0 个声音”不是缓存。真实只读核验团队10805876可读到45个声音，但旧脚本只返回名称包含IP名称的声音，徐晶说名称匹配为0。`superdir_auth_check.py`现返回已核验团队完整声音目录（仍保留名称匹配计数作诊断），production Catalog使用完整目录；真实只读复验为`voice_count=45 / voices_returned=45 / voice_name_matches=0`。
- 已完成上传克隆入口：关联弹窗增加音频/视频文件和声音名称，前端明确提示至少10秒、最多500MB、声音授权及预计10点算力，并在最终提交前再次确认。后端任务按IP隔离持久化；Python以ffprobe检查音轨，ffmpeg提取前10–15秒、转16kHz单声道MP3，上传后以模型二中文`voice_model=37`创建并轮询。成功后自动同步完整目录、按remote_id绑定并选用当前IP。
- 安全与幂等：请求在multipart解析前限制为501MiB，业务文件再限500MiB；token与临时AK/SK仅在内存，不写状态、日志或命令行。创建请求前落盘submitting，写响应未知、服务中断或训练超过10分钟均停止且不自动重复提交。状态文件0600。未读取`docs/超级编导/token.txt`，开发验收未真实上传或提交收费克隆。
- 验证：针对团队完整目录、IP隔离、上传路由、克隆成功/未知提交/训练超时和前端自动绑定均有回归；目标Go、Python25项、Node31项、JS语法与`git diff --check`通过。全量`make check`、构建及本机服务/浏览器验收见后续记录。
- 最终验收：代码审查后补齐客户端请求ID+服务端幂等、防远端已受理后的瞬时查询失败误标failed、TOS失败分片中止、远端错误脱敏和大文件清理；声音目录延迟时有限重试且保留任务。`make check`全量通过（Go全包/vet、Python71项、Node42项），`make build`和`git diff --check`通过。本机服务已更新并健康，徐晶说工作区实测显示“已关联45个声音”，上传音频/视频克隆折叠区、500MB/10秒限制、10点算力与授权提示可见；未选择文件、未提交收费克隆。
## 已交付：记住最近使用声音并将素材库分页提升到 100 条（2026-11-16，Codex）

- 数字人视频按 IP 在本机记忆最近选择的可用声音；下拉框、声音库按钮和关联面板选用后都会立即保存草稿。再次进入时优先沿用草稿中的可用声音；草稿为空或原声音失效，才恢复该 IP 最近仍可用的声音并写回草稿，不跨 IP 复用。
- 文案、图片、声音和可导入口播的服务端分页统一为每页 100 条，响应明确返回 `page_size=100`；前端分页按接口值计算。54 条声音现在会在同一页返回。
- 变更：`production-state.js`、`production.js`、`web/production.go`、`service/production/copy_intake.go`、相关测试、静态资源版本和 README/architecture；无数据库迁移。`make check` 全量通过（Go tests/vet、Python 70 项、Node 42 项），`make build` 与本任务文件 `git diff --check` 通过。双轴复核：需求轴 0 项，规范轴无硬性问题；仅提示通用分页常量未来可从 `copy_intake.go` 移到公共常量文件，不影响当前正确性。确认数字人、场景、批次、台词及声音克隆均无活动任务后已启动新服务；真实 API 返回声音 `total=54/page_size=100/items=54`、文案 `total=53/page_size=100/items=53`。共享工作树含其他会话大量未提交改动，未创建混合提交；未发起收费生成。

## 已交付：文案池选择回显并将生成上限提高到 5000 字（2026-11-16，Codex）

- 从文案池勾选后，主制作区文案框保持可见：单篇直接显示正文，多篇按编号和标题分隔显示完整正文；批量预览只读，清空多选后恢复原草稿，避免误以为编辑预览会修改库中文案。计数按“篇数 + 最长单篇 / 5000”展示。
- 图片数字人单篇/批量及视频底片合成的生成上限统一为 5000 Unicode 字符；前端 maxlength、初始/动态计数与后端 `MaxGenerationTextLength` 共用同一规则。素材库仍允许保留最长 20000 字原稿，无数据库迁移。
- `make check` 全量通过（Go tests/vet 含 Windows vet、Python 73 项、Node 43 项），`make build` 与本任务文件 `git diff --check` 通过。回归覆盖 5000 接受、5001 拒绝及单选/多选/空选择回显。双轴复核需求项 0、规范硬性项 0；规范提示的前端重复硬编码已改为复用常量。确认无活动任务后已重启服务；浏览器实测选择两篇后正文框显示两篇全文及“2篇 · 最长2033 / 5000”，未点击生成、未产生费用。共享工作树含其他会话改动，未创建混合提交。

## 已交付：多选文案按篇显示独立文案框（2026-11-16，Codex）

- 用户要求多选文章不要拼在一起：选 2 篇就在数字人制作页显示 2 个独立只读文案框，每框分别展示标题、正文和本篇字数；清空多选后恢复原草稿输入框。
- 批量生成语义未变，仍按原 `copy_ids` 为每篇文案单独创建一条视频；本次没有发起任何生成或收费操作。
- 变更：`production-state.js` 新增纯展示模型 `selectedProductionCopyFields`，`production.js` 按篇渲染，`production.css` 增加自适应多栏和隐藏防护，更新静态资源版本、前端测试及 README/architecture。
- 验证：`make check` 全量通过（Go tests/vet 含 Windows vet、Python 73 项、Node 43 项），`make build` 与本任务文件 `git diff --check` 通过。浏览器在徐晶说工作区实测勾选两篇后出现两个独立只读框，分别显示 1142 / 5000 与 2033 / 5000，按钮显示“批量生成 2 条视频”；未点击生成。双轴复核需求项 0、规范硬性项 0；仅有低风险建议，后续可拆分 `batchSummary()` 的展示和状态更新职责。共享工作树含其他会话大量未提交改动，未创建混合提交。

## 已诊断：徐晶说照片数字人批量任务缺少同名远端分组（2026-11-16，Codex）

- 19:41:35 创建的批次 `9a20213498294f32a0dbe13e7b563dea` 两条任务均停在 `new`，错误为“未找到此IP的唯一照片分组，请核验资源”。真实任务快照分别保留 `image_id=63/109`、对应 `source.png`、文案与声音，配对没有串图或漏图。
- 只读核验团队 10805876：鉴权有效，共 19 个照片数字人分组；不存在名称严格等于“徐晶说”的分组，存在“达总”等其他分组。`superdir_generate.py` 在照片任务开始时按 `job.ip_name` 精确查找分组且要求恰好一个，因此在图片准备、上传和 `create_photo` 前停止。
- 两条任务均无 `photo_group_id`、`photo_oid`、`photo_model_id`，目录也没有 `prepared.png`，确认未上传、未创建照片形象、未进入收费提交。任务仍为 `new`，后台会继续做只读重试；若之后出现唯一同名分组，旧任务可能自动继续，处理前需先决定是恢复旧批次还是取消/终止旧任务。
- 本轮只诊断，未修改代码、远端分组或任务状态，未重新生成。

## 进行中：本地图片归属、按 IP 隔离图片库及批量删除（2026-11-16，Codex）

- 目标：本地上传默认归当前 IP，图片库默认只显示当前 IP；未绑定图片独立分类，支持勾选/全选本页后批量删除，删除选择与生成选图独立。
- 拟改：`HxTechPages/assets/production.js`、`production.css`、`index.html`；`service/production` 图片删除服务、`web/production.go` 路由与回归测试；README/architecture/handoff。删除保护跨 IP、非图片素材及历史任务快照，无数据库迁移。
- 延续诊断：照片分组缺失的旧批次不得因修复被无提示重新收费执行；先核验远端接口合同再决定自动归组实现，验收不点击收费生成、不删除真实用户图片。
- 保留共享工作树其他会话全部未提交改动，不推送、不部署。
## 当前任务：生成结果删除及独立视频数字人入口（2026-11-17）
- 用户要求图片生产结果支持删除，Claude的原片直合成显示为与图片同级的独立生产线。现有直合成藏在二创第1步；现有删除服务只允许非批次场景任务。
- 拟改 production.js/css、batch.js、index静态版本，production/jobs.go删除入口与回归、必要的上传切片开关；复用Claude已有直合成后端，不发起真实收费生成，不删除用户历史结果。保留共享树已有修改。

## 已交付：生成记录删除及仅展示上传视频的数字人入口（2026-11-17）

- 生产区顶部为图片数字人、视频数字人、视频二创流水线。视频数字人现与图片制作共用素材、声音、文案卡片，只展示当前 IP 选中的上传视频；已去掉片源侧栏、购物车入口和全部 IP 筛选。上传视频可多选并配对多篇文案，已有上传视频在弹窗内按当前 IP 和 local 平台过滤。独立本机选择记忆，不挪用图片选择；上传 auto_slice=0，避免自动切片。
- 图片/已有形象/视频的成功或失败记录均支持确认删除。服务端 DeleteGenerationJob 采用持久 tombstone，列表及文件访问排除删除项，保留审计快照和共享素材；生成中、结果未知的任务仍拒绝删除。旧页面删不掉是旧后端仍限制 SourceSceneID 且拒绝 BatchID；当前 9010 运行二进制已确认没有旧限制字符串，具有终态保护，healthz=200。
- 验证：make check 全量通过（Go 全包 tests/vet/Windows vet、Python 88 项、Node 51 项）；额外 TestPhotoBatchResultDeleteRoute 覆盖照片批次 success/failed、重复删除、列表移除、文件访问拒绝及快照保留，通过。JS 语法与 git diff --check 通过。
- 浏览器隔离上下文验证通过：只显示上传源、不显示左侧列表、上传参数不切片、删除取消/确认、生成中无删除按钮、图片与视频入口切换，page_errors=[]。删除和上传流程使用拦截 fixture，未删除真实用户记录或上传新用户素材；另用真实徐晶说已上传视频4200只读确认封面可加载且片源侧栏不可见。未发起收费合成。
- 静态版本已更新至 20261117-upload-only2；验收脚本/截图在忽略目录 .local/checks/check-direct-and-delete.py、check-direct-live.py、direct-upload-live.png。无需数据库迁移，未推送或部署。保留共享树其他工具改动；付费完整合成由用户在页面确认后执行。

## 当前排障：视频4584两路生图均失败（2026-11-17）

- 用户截图两条任务已对应到 IP4：platform任务70d132c3bdcf4b3bb8f81d1708649fff（Seedream5.0）返回XMLink HTTP403/无权访问svip分组；workbuddy任务bb75c45ea83e4e0eaa1103dab405a585返回CLI Authentication required映射的未登录提示。两条都停在图片生成，未产出图或视频。
- 当前只读API复核：scene/connection configured=true/workbuddy_available=true，capabilities及models可读取；该状态只证明Key配置/目录能力/CLI文件存在，不证明上游生成权限或CLI已登录。拟修改scene.js中“已就绪/可生成”的误导提示及静态版本，不修改用户配置、密钥、历史任务，不自动收费重试。
- 已修正前端状态措辞：WorkBuddy只报告“CLI已安装，登录状态将在调用时核验”，平台只报告参考图接口/模型目录可读取，不再宣称生成权限已确认；scene.js版本20261117-auth-status1。node --check及git diff --check通过。故障证据来自持久任务与真实只读接口，不代表生成恢复；仍需WorkBuddy重新登录/核验CLI会话，以及接口供应方恢复XMLink svip分组访问。未执行付费生图验证，未修改远端权限或自动重试。
## 已诊断：昨天可生图、今天双引擎失败（2026-11-17）

- 目标：对比截图中思阔说素书 IP4 / 视频4584 的失败与昨日成功记录，核验平台能力和 WorkBuddy CLI 认证。拟改文件仅本交接文档，未修改业务代码、凭据或其他项目，未重试收费生图。
- 昨日 11/16 01:46 同时创建的 `8c4aee5033184f8aa4263baa8bab14fd`（platform）与 `0fbf2c96cd9d4a0b999150b891a27e85`（workbuddy）均成功出图；平台使用的也是 `xmlink/doubao-seedream-5-0-260128`。今日 11/17 14:14 的 `70d132c3bdcf4b3bb8f81d1708649fff` 与 `bb75c45ea83e4e0eaa1103dab405a585` 均为 partial，图3分别记录上游 HTTP403「无权访问 svip 分组」和 WorkBuddy 未登录。平台任务的看图分析也因 WorkBuddy 未登录而回退固定造型。
- 当前只读实测：本机 GET `/api/v1/production/scene/capabilities` 返回 code400；用项目现有 Key 在内存直查 `https://tw.hzxaitoy.com/api/scheduler/image/capabilities` 得到 HTTP404 / `404 page not found`，同 Key 的 `/models?kind=image` 为 HTTP200/code0，Seedream5仍 enabled。因此红条不是平台明确声明不支持参考图，而是 `scene.Capabilities` 把底层任何查询错误改写成同一能力未开放文案。Key文件mtime为11/14，未见今天改Key的证据；不能由模型列表成功推断 svip 生图权限已恢复。
- 使用 scene.runWorkBuddyCLI 同一 Node/入口、清理同类环境变量、`glm-5v-turbo`、禁用工具与MCP、无会话持久化的最小文本探测，exit0但输出 `Authentication required. Please use /login command to sign in to your account`，稳定命中现有未登录分支。没有提交图片或视频生成。CLI当前2.176.0；不能仅凭旧文档的2.165.0版本断言更新导致故障。
- 未完成/下一步：WorkBuddy需要恢复CLI认证（按提示在CLI中 `/login` 后复核）；平台需核查当前部署为何缺少能力路由，并核对XMLink实际使用凭据/用户的svip分组授权。平台内部变更原因、本次403是否仍持续及认证失效具体时间未获证据，不做推断。用户本轮请求排查，未擅自修改远端、登录或恢复收费任务；无构建/重启/迁移/推送/部署。


## 当前任务：用 GPT Image 2 替换默认生图模型并单张测试（2026-11-17）
- 用户已明确选择现有 xmlink/gpt-image-2 并授权先测一张再替换。目录显示 enabled=true/supports_ref_image=true/points_img2img=6。原模型名gpt-image2.6-sunburst不在目录，用户已澄清采用现有ID。
- 拟改scene.go模型白名单、scene.js候选/默认/标识及对应回归与静态版本；保留参考图能力保护、不改Seedance视频模型、不重跑旧失败批次。单张实测用IP4/视频4584/图3原参考图；当前远端capabilities为404，需要真实记录测试阻塞，不能冒充接通。

## 已接入模型选择，真实生成仍阻塞：GPT Image 2（2026-11-18）
- scene.Start白名单接受精确模型xmlink/gpt-image-2；scene.js可选GPT Image 2与Seedream，默认GPT Image 2；历史Seedream卡片仍标SD，GPT卡片标GPT，预估点数使用所选模型目录值。Seedance视频模型未修改。前端先展示模型目录再核验capabilities，失败继续禁用生成；服务端能力错误保留实际404原因，未绕过能力保护。
- 单张真实测试使用用户授权的IP4/视频4584/第3张快照，上传返回media_id=3830。1440×2560和1024×1536均在报价校验被明确拒绝；1024×1024通过报价校验后，XMLink返回HTTP503/model_not_found：No available channel for model gpt-image-2 under group default (distributor)。未生成图片，未做画质验收；不宣称扣费与否（未查账），停止继续重试。供应方需恢复通道及/image/capabilities路由（当前404）。
- GPT请求尺寸现为已通过报价校验的1024×1024；不修改图片快照、不删除旧任务、不自动重跑双引擎批次。探测脚本与脱敏结果位于忽略目录.local/checks/probe-gpt-image2.py、.local/diagnostics/gpt-image2-{test,portrait-rejected}.json；generation_attempts字段仅代表各次探测运行，不应当作总数。
- 回归：先见TestStartGPTImage2ReachesReferenceSelection红灯（旧白名单拒绝），放开后通过；真实generate请求回归验证模型、1024方图、参考素材、reference_count确认及入库。make check全量通过（Go tests/vet/Windows vet、Python88项、Node51项），make build、node --check及git diff --check通过。9010原先未运行，现已启动新构建PID62616，healthz正常。无数据库迁移、推送或远端部署，未改其他项目。
- 浏览器隔离fixture验收：GPT Image 2默认选中、能力接口404时提交按钮禁用、无收费提交、page_errors=[]（.local/checks/check-gpt-image2-ui.py）。模型目录与404使用已核验响应的fixture，不能把此项当远端生图成功；真实单张探测失败见上条。

## 当前任务：单张复测 Seedream 是否恢复（2026-11-18）
- 用户要求再测Seedream。拟用既有IP4/视频4584/图3已上传参考素材3830、原xmlink/doubao-seedream-5-0-260128及1440×2560，单次真实请求核验；只写忽略目录诊断脚本/结果与本交接文档，不自动改默认模型、不重跑历史批次，不修改其他项目。
- 实测结果：单次请求未出图。外层HTTP200但业务失败，XMLink上游HTTP503/model_not_found：No available channel for model doubao-seedream-5-0-260128 under group default (distributor)。说明当前Seedream5与GPT Image2同样没有default组可用通道；不能由模型目录enabled判断恢复。结果.local/diagnostics/seedream-retest-20261118.json（0600），未自动切回Seedream，未继续其他模型/尺寸重试，未查账故不判断扣费与否。仅诊断资料，无业务代码变更或构建部署。
## 已接通并真实单张出图：XMLink Sunburst 参考图通道（2026-11-18）
- 用户提供供应方模型页，要求核对分组并测试，失败再考虑硅基。项目现有 XMLink relay 的 `/models` 确认包含精确模型 `gpt-image-2.6-sunburst`；一次 `/chat/completions` 携带图3的真实参考像素已HTTP200返回图片链接，没有修改分组。
- 拟改scene服务新增独立协议适配、模型/能力路由与前端模型选择及测试、静态版本和文档，使工作台调用已验证的精确模型，而非旧scheduler模型别名。不改其他项目、不自动重跑旧批次。
- 已实现 `service/scene/sunburst.go`：现有relay凭据直连 `/chat/completions`，使用精确上游模型名与参考图data URL，Markdown单张图片结果经既有安全下载器和SaveImage校验入池。平台旧路径和Seedance视频不变；失败停止后续图片，无自动收费重试。模型目录增加精确选项，默认Sunburst，能力检查按模型使用对应协议；旧scheduler模型仍保留404保护。scene.js版本20261118-sunburst1。
- 真实单次测试返回HTTP200，供应方money=0.05、formated_money=¥0.050000，下载PNG为1,951,979字节、1254×1254；参考图为IP4/视频4584/图3，目视核对衣服与背景均变化，构图变为方图，人物相似度仍由用户审核。产物 `.local/diagnostics/sunburst-test-20261118.png`，脱敏响应同名JSON，探测脚本 `.local/checks/probe-sunburst.cjs`。没有修改分组，也未切换硅基。
- 验证：make check全量通过（Go tests/vet/Windows vet、Python88、Node51）及make build；新增回归验证Start走直连目录、真实参考像素与精确模型、结果入池、错误停止后续付费与密钥脱敏。实际scene.DownloadImage下载同一已生成文件成功，不增加生成次数。真实Chrome只读验收默认选中Sunburst且按钮可用，切旧GPT模型被404禁用，再切回Sunburst恢复，无pageerror/收费请求；既有视频库自动import写请求被拦截，未修改用户默认勾选。脚本 `.local/checks/check-sunburst-ui.py`。
- 确认无活动采集、生成、字幕、批次等任务后正常停止旧PID62616并启动新构建PID82503，healthz正常，真实GET能力接口返回image_url协议。日志 `.local/logs/sunburst-service-20261118.log`。无迁移、推送或远端部署。历史SD/WB失败卡片保留；WorkBuddy认证尚未恢复，不应与Sunburst通道成功混淆。真实测试是单次直连探测，页面提交流程用回归/只读UI验证，未为验收重复消费。


## 当前任务：深入核验 WorkBuddy CLI 登录失败（2026-11-18）
- 用户要求查CLI失败原因。先复现与scene.runWorkBuddyCLI一致的最小无工具文本请求，比较调用环境与客户端认证路径，不发起收费图片/视频生成、不导出凭据。当前另有Sunburst适配工作，避免编辑其scene.go/scene.js；本任务先写诊断资料及交接，必要修复限定workbuddy工具层与回归。

### WorkBuddy CLI 认证诊断结果（2026-11-18）
- 已连续两次按 scene.runWorkBuddyCLI 相同参数执行最小无工具文本探针，均退出码 0 但输出 Authentication required；不能以退出码或安装检测认定登录成功。未发起图片/视频生成。
- 本机共享认证文件位于 ~/Library/Application Support/CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info；仅检查结构和到期元数据，accessToken/refreshToken 为 $wbEncrypted 封装，记录有效期尚未到。未输出或复制凭据。
- 第二次探针后，Public/security/at-rest-failures-v1.json 对该资源记录 read / processRole=cbc / category=missing-key，lastFailureAt=1794934847990.668，与当次执行一致。问题为 CLI 无法解密共享认证，而非已证明账号未登录或积分不足。
- 已安装 CLI 2.176.0 的 module 29968 中 beginStartupCredentialProtection 对 standalone 模式直接返回，不配置解密能力；受管启动通过 sidecar credential bootstrap 接收客户端提供的材料。项目当前直接 node 启动内置 mjs，走 standalone，缺少这一步。当前探针不存在 WORKBUDDY_/CODEBUDDY_ 环境变量，排除本次因项目过滤这些变量导致失败。
- 仍未恢复 CLI 生成；不能把“再登录桌面客户端”当确定修复。后续需核对 WorkBuddy 支持的受管调用/独立 CLI 认证方式后改接入，不能复制令牌、提取密钥或关闭其加密保护绕过。当前错误提示尚笼统，仍提示客户端登录，需要在实际接入方案确定后同步改正。
- 本次仅更新交接及 ignored 的 .local/checks/check-workbuddy-auth.py、.local/diagnostics/workbuddy-auth-check.json；无业务代码变更，无需构建或重启服务。与正在进行的 Sunburst 适配互不修改文件。

## 当前排查：用户询问重新授权及历史成片消失（2026-11-18）
- 目标：区分 WorkBuddy 内置 CLI 认证兼容问题与本机历史视频不可见，拟改仅交接/诊断，不先恢复或覆盖数据库。已向用户询问具体为本机达总、徐晶说，还是超级编导官网丢失。
- 9010当前PID82503，cwd为仓库后端目录，打开的数据库仍是仓库.local/monitor.db，未发现当前运行切到空数据目录。
- 本机.local/production/jobs/1仍有达总8条success及2条failed，成功output.mp4均存在；IP3徐晶说2条success输出也在，另2条失败有删除标记。10条成片均通过ffprobe容器/时长解析；徐晶说2条文件API Range请求均206/video/mp4。没有把元数据检查当完整解码验收。
- 当前production_ips仅3徐晶说、4思阔说素书；IP1达总与IP2林佳缺失，IP1 jobs API因IP校验404。这能解释达总历史成片入口不可见，文件并未被清空。11/16 18:15数据库备份仍有IP1/2/3。仓库此前已有11/16误删IP及恢复记录，但不能据此确定本次是谁或何时移除，尚未改真实数据库或恢复用户可能有意删除的分组。
- WorkBuddy missing-key不依赖本项目SQLite，不能据两者同时表现异常推断同一原因；当前不承诺桌面重新登录或CLI /login能修复受管认证缺失，尚需验证受支持的调用入口。

## 当前修复：徐晶说历史成片入口（2026-11-18）
- 用户明确为本机徐晶说。真实只读浏览器复现：make/direct显示2条，slices隐藏共用结果区且没有直达入口。拟仅改production.js新增固定生成记录入口与当前IP标题、index资源版本；不改任务、数据库或其他会话的生图逻辑。回归脚本.local/checks/check-xujing-results.cjs已红灯。

### 徐晶说生成记录入口已修复
- production.js在IP栏提供固定“生成记录（数量）”，从任意生产/素材页进入当前IP完整结果，进入时清除最近24小时筛选；标题显示IP名，避免误认跨IP丢失。原图片/视频制作页结果仍保留，二创页可通过固定入口查看。
- 真实只读浏览器回归先红后绿：徐晶说2条success，先选最近24小时再切图片/视频/二创，点击生成记录后两条均可见，无JS异常；API写请求统一拦截，未触发生成、删除或保存。截图.local/checks/xujing-results.png，脚本check-xujing-results.cjs。
- node --check通过，production-state的10项Node测试通过，git diff --check通过；仅静态页面调整，资源版本20261118-result-entry1，当前本机服务已直接提供新静态文件，无重启。未改数据库/任务文件，未恢复达总IP，未宣称WorkBuddy认证恢复。
## 已诊断：思阔说素书两条图片数字人一直显示合成中（2026-11-18）
- 用户要求查截图两条结果为何不出，拟改仅交接记录，未重做照片、配音、合成或修改业务代码。
- 同批次778776c6045d4c919f37307bc2b73e48：右侧f11092d5d7ab56ec93ed9525b9bacffe（养生文案）已于01:07:28成功落盘，state=success，20.76秒、H264 480×854+AAC，文件API Range实测206。左侧3b77e2469c2f1635107fd3dfa8860477的平台compose_id169921已status2，27.428秒；本机state=video_ready，worker-error.txt记录「媒体重定向地址不受信任」，没有output.mp4。
- 只读真实GET+Range且禁止自动跳转探测：原api.superdir.cn/oss/object链接HTTP302到 `https://mno-01.superdir.cn:9020`。superdir_media.trusted_url虽然允许superdir.cn子域，但只允许443/默认端口，故该官方媒体节点9020被拒；与图片模型分组、WorkBuddy认证、余额、合成时长无关。未放宽白名单或绕过验证下载。
- 本机jobs API已经准确返回右侧success和左侧video_ready+错误，截图两条composing是旧状态。production.js的loadJobs只在成功末尾安排下次轮询，定时调用的catch仅展示错误、不再安排轮询，因此一次请求失败后存在永久停刷缺陷；当次浏览器是否由该路径停刷尚无运行证据，不能声称已复现用户页面根因。
- 后续修复方向：限定官方媒体节点的9020支持并保留HTTPS证书/域名校验，只恢复现有video_ready任务下载、无需新收费合成；轮询失败自动重试且避免跨IP过期响应。当前仅完成诊断，无重启、迁移、收费重试或远端写入。

## 已优化并恢复成片：合成后下载与结果轮询（2026-11-18）
- 用户授权优化已诊断的问题。拟改superdir_media.py官方mno节点9020校验、superdir_generate.py下载阶段有限退避与手动恢复、production jobs/web重试入口、production.js轮询/状态、相关回归及静态版本。保留所有其他改动。
- 恢复目标仅IP4任务3b77e2469c2f1635107fd3dfa8860477的video_ready成片下载；不重新提交照片、配音或合成，不修改远端任务。
- 已实现官方`mno-[0-9]+.superdir.cn`的HTTPS9020精准放行，保留每次跳转校验、原域名证书/SNI及限定DNS回退，其他域名/端口策略不变。下载最多自动尝试5次，按15/30/60/120秒退避，预算/暂停状态持久化；失败独立显示「平台已合成，下载未完成」。新增POST retry-download仅为当前IP未删video_ready任务建立幂等标记，Python持原任务锁后重置下载预算，未改写远端提交阶段。
- production.js显示下载等待/暂停与「重试下载（不重新合成）」按钮，任务查询失败后按10/20/40/60秒自动续查，成功恢复5秒查询；请求序号和IP校验阻止过期响应/定时器回写。静态版本20261118-download-retry1，保留原先生成记录入口。
- 原后台自动加载Python修复后成功下载任务3b77e2469c2f1635107fd3dfa8860477，compose_id仍169921。output.mp4为2,131,918字节、27.44秒；ffmpeg -xerror全量解码通过，文件API Range206。IP4两条jobs API均success，无新照片/配音/合成请求或收费重试。
- 验证：make check全量通过（Go tests/vet/Windows vet、Python94、Node52）、make build及定向diff检查通过。回归覆盖官方端口与恶意域名/端口拒绝、9020 DNS回退保留端口/TLS域名、5次预算及持久暂停、手动恢复不连接认证接口、跨IP/删除/非下载态拒绝、轮询失败恢复及跨IP旧响应忽略。修正原媒体TLS测试的连接factory mock，避免意外访问真实网络。
- 真实Chrome验证IP4两张成片卡成功可播放；隔离下载失败fixture正确显示暂停提示与按钮，点击仅发一次被拦截的retry-download请求，无pageerror，不修改真实任务或重复下载。脚本.local/checks/check-download-retry-ui.py；检查日志.local/logs/download-retry-check-20261118.log。
- 确认无活动生成/采集进程后重启本机服务为PID90250，日志.local/logs/download-retry-service-20261118.log，healthz正常；新构建上的浏览器验证与文件206复核通过。无迁移、推送或远端部署，本请求已完成。


## 当前排查：元宝登录加载官网失败（2026-11-18）
- 截图及实时connection接口均显示error/加载元宝官网，已有凭据仍configured=true。核验浏览器与专用DNS通道，拟改仅元宝登录脚本/网络及针对性测试；保留其他会话正在修改的production与超级编导文件，不重置登录态。

### 元宝官网加载失败根因及修复
- 真实connection为error/加载元宝官网，configured仍true。当前wechat_dns_server=223.5.5.5:53；dig访问223.5.5.5与119.29.29.29均超时，系统DNS为198.18虚拟IP，curl直连官网443超时。系统代理开启127.0.0.1:1082，默认路由utun；隔离Chrome及项目Playwright Chromium使用系统网络均官网HTTP200。
- 项目loginProxy强制专用DNS直连，覆盖浏览器系统代理，当前网络下这条路径不可用。scripts/yuanbao_login.py现仅在官网导航网络异常时关闭旧独立上下文并用系统网络新开独立上下文重试一次，扫码/保存阶段错误不重试；保留TLS校验、不更改系统代理、不删除原凭据。导航30秒；回退扫码等待扣除已用时间，避免无限重试。错误仅输出固定网络提示，不泄露浏览器原始请求。
- 三项回归先红后绿，总计8项test_yuanbao_login通过，git diff --check通过。修改为外部脚本，当前服务新登录立即使用，无需重启或影响其他正在合成的任务。真实POST login已启动，等待二维码核验。
- 真实修复验收：现有服务POST login后GET connection返回state=waiting/qr_ready=true，官方二维码接口成功返回PNG（.local/checks/yuanbao-login-current.png）。仅证实登录页面/二维码恢复，尚待用户手机确认，不宣称新会话或视频下载已经成功。
## 已诊断：第3步引擎/风格全部不可选（2026-11-18）
- 用户询问截图控件变灰原因，本轮仅诊断，拟改交接及ignored诊断脚本，未修改业务代码或用户默认选项。
- scene.js的run(check)与收费提交共用operation，buttons/renderBar在operation=true时将整个bar的input/button禁用；mountBar进入时自动open→run(check)。没有新场景任务，IP4仅保留11/17旧失败记录。当前真实Sunburst能力接口连续两次约15.003秒返回code400「XMLink直连中断或超时」，检查等待期间整组选择被锁。
- 浏览器隔离能力响应延迟复现：12个输入在检查期间disabled，完成能力响应后全部解除，未发起生成或写API；命令`.venv/bin/python .local/checks/check-scene-selection-lock.py`输出during_connection_check_disabled_inputs=12/after_check_enabled=true/generation_requests=0。这是共享检查锁的UI行为，可解释截图，但未直接读取用户当时浏览器内存。
- 建议后续将只读连接检查与提交锁拆开，检查时只禁生成、选择仍可改；按检查序号拒绝过期响应，超时在bar显示明确状态，不反复自动锁整组。WorkBuddy共享认证解密问题仍独立存在，不因勾选而视为可用。本轮无构建、重启、收费生成或其他项目修改。


## 已诊断：场景区反复显示本地服务超时（2026-11-18）
- 用户问截图红条原因。本机healthz及IP4场景列表约0.01秒成功；Sunburst capabilities真实请求约15.01秒HTTP400。前端通用api GET固定15秒AbortSignal，服务端上游超时同为15秒，前端可先中止而遮蔽XMLink真实错误，显示误导的本地服务断连文案。
- scene.load轮询成功不清旧错误，顶层失败发生在下次timer安排前时还会停刷，故旧提示可常驻。此轮未读取用户浏览器运行内存，不能断言截图是哪个请求留下的；已证实当前能力接口超时和代码存在上述问题。仅诊断交接，无业务改动；建议分清本地/上游错误并让轮询失败仍可恢复，不能只隐藏红条或承诺生图已恢复。
## 已诊断：终端workbuddy立即返回，无法输入/login（2026-11-18）
- 用户反馈终端执行workbuddy后没有界面。本轮仅诊断，拟改交接记录。TTY实测相同命令静默退出且exit0，已复现截图。
- ~/.local/bin/workbuddy直接启动WorkBuddy.app内codebuddy-lite-wb.mjs（2.176.0）；安装目录仅此CLI入口。该包TuiModeService.isTuiMode的编译结果为`...&&!!process.stdout.isTTY&&!1`，终端交互被明确关闭，因此不是用户输入错误或普通终端缺TTY。此前建议进入该命令后输入/login不适用于这个lite版本，应纠正。
- 桌面应用可用`open -a WorkBuddy`打开；另装的codebuddy为独立CLI2.179.3，不能把其登录等同于WorkBuddy项目调用认证恢复。原共享凭据missing-key问题仍需受支持的受管调用接入方案；未复制凭据/密钥、修改启动脚本、安装软件或宣称重连成功。


### 终端workbuddy /login无响应再次核验（2026-11-18）
- 当前用户终端PID8716确实执行内置codebuddy-lite-wb.mjs /login，启动脚本只转发参数；只读源码再次确认isTuiMode末尾&&false，属于禁用交互的lite包，不能以该命令获取独立登录界面。未终止用户终端、修改全局启动脚本或认证文件。建议Ctrl+C结束等待；当前缺少受支持的WorkBuddy独立授权入口，不再指导反复/login或以桌面登录当已恢复。
## 已实现：顶部 WorkBuddy CLI 连接状态（2026-11-18）
- 用户希望在本地服务/元宝旁加入CLI连接情况。拟新增独立连接检测service/web与测试、前端状态chip/详情对话框及资源版本、main接线和文档；不修改现有任务、凭据或CLI启动脚本。
- GET仅读取安装情况和最近检测结果，手动POST进行单次隔离无工具文本核验；不把CLI安装或exit0当作连接成功，不在页面轮询时反复调用模型。认证不可用需明确显示，不能提供已知不适用的/login快捷修复。
- 新增service/workbuddyconnection、web/workbuddy与main接线，提供GET缓存及POST手动核验；20秒上限、子进程树取消、隔离目录、禁工具/MCP/会话持久化，固定输出与单次并发保护。严格OK才判connected；认证错误、超时、安装缺失分别显示；原始输出/凭据不返回前端。util/workbuddy.CleanEnv与scene共用，现有过滤语义未变。
- 新增workbuddy-connection.js/CSS，顶部按钮点击可看详情、最近核验时间和手动「检测连接」，状态文字区分未检测/认证不可用/上次检测可用等；明示简短文本可能产生账户用量，GET刷新不调用模型；脚本在app.js后加载，资源版本20261118-wb-status1。检测结果仅内存缓存，重启后未检测。
- make check全量通过（Go tests/vet/Windows vet、Python94、Node52）、make build及新JS语法/定向diff检查通过。回归覆盖exit0无响应不成功、认证错误分类、错误脱敏、GET不探测、并发检测单飞、安装缺失及跨站POST拒绝。Makefile纳入新JS语法检查。
- 真实Chrome验收：自动加载/打开详情均无模型探测；只在点击检测后有一次被拦截POST，认证不可用/时间展示正常，1440/1100/390无整页横向溢出、page_errors=[]。脚本.local/checks/check-workbuddy-chip.py，截图.local/checks/workbuddy-status-header.png；UI认证错误分支为隔离fixture，不冒充实时认证结果。
- 确认无活动生成/采集、元宝登录为idle后更新本机服务PID13527，healthz正常。当前真实手动POST探测在20秒上限返回error「CLI检测超时，暂未确认连接；不代表登录失效」，GET如实读同一结果/时间；本轮未宣称认证恢复，也未重新生成图片或视频。日志.local/logs/workbuddy-status-service-20261118.log、全量检查日志workbuddy-status-check-20261118.log。无迁移、推送或远端部署。


## 补充诊断：旧WorkBuddy方式为何先成功后失败（2026-11-18）
- 用户强调旧方式真实可用，要求追查昨日开始失效。确认11/16 01:46任务0fbf2c96cd9d4a0b999150b891a27e85真实success；11/17 14:14任务bb75c45ea83e4e0eaa1103dab405a585在认证阶段失败，故不能描述旧方式从未支持。
- 当前WorkBuddy.app及内置mjs的birth/mtime均11/13 00:48，早于11/16成功任务；没有证据证明11/17更新程序直接引起失效。当前auth文件为加密字段，11/17 23:05最后改写；该改写晚于14:14失败，不能当首次加密或故障起点。早期归档认证文件为未加密结构，但归档时间止于10/16，不能据此推定11/16仍为明文。
- 当前受控探针及安全失败注册表直接证明standalone/cbc读取共享auth缺少密钥。旧方式成功与当前缺失解密初始化并不矛盾；旧成功时的凭据格式/进程初始化上下文未保留，故“登录态保护或初始化状态变化”仍属最符合当前证据的解释，具体触发事件尚不确定。
- 仅只读核对任务、文件时间及错误类别，不提取/还原凭据、不修改全局WorkBuddy，不恢复收费任务；尚未恢复CLI认证。其他会话正在实现顶部WorkBuddy状态，未编辑相关业务文件。

## 当前修复：Sunburst新任务未识别图片（2026-11-18）
- 新任务b5c98354ff3341aaaa7ff15de5aff2bb于08:28返回单choice但未命中单张markdown HTTPS链接。拟改sunburst.go响应解析/明确生图指令/脱敏诊断及测试，保留其他会话前端工作；单次真实复测捕获响应，不自动重跑历史任务。
## 当前任务：选片卡片删除与两列纵向滚动（2026-11-18）
- 用户要求每行2张、显示2行、更多上下滚动，并可单独删除。拟改scene service/web、scene.js、production.css及资源版本；删除仅持久移除选片卡片，保留原片/素材/历史视频，活动或结果未知任务拒绝删除。验证使用临时目录与浏览器隔离数据，不删除真实卡片。
- 已实现：选片区独立两列grid，固定400px行高、最多两行，更多纵向滚动；历史视频库布局不变。每张卡片新增删除按钮和确认文案，删除后移出勾选/下一步选择；仅移除选片卡片，原片、图片素材、历史视频与任务记录保留。
- 后端DELETE `/api/v1/production/ips/:id/scenes/:job/selection/:index`核对IP/图片编号，同批任一图片、视频、合成或动作任务处于queued/submitting/running/pending/unknown时拒绝。独立持久删除标记不被后台旧job保存覆盖，Get/List返回selection_deleted供选片过滤，重启后保留。
- 验证：make check全量通过（Go tests/vet/Windows vet、Python94、Node52），make build通过；新增service测试覆盖30种活动/未知状态、跨IP、幂等、重启、旧保存与素材保留，web路由测试补充通过。Chrome隔离6卡验证两列、两行上限824px、scrollHeight1236、无横向溢出；删除仅1次mock请求，刷新仍5张；390px窄屏保持两列且无横向溢出，page_errors=[]。脚本.local/checks/check-scene-delete-grid.py；未删除用户真实卡片或发起生成。
- 确认当前场景/采集/登录无活动任务后更新本机服务PID24854，healthz200，新DELETE接口非法任务实测400；日志.local/logs/scene-selection-service-20261118.log。初次启动日志相对路径错误已改绝对路径并恢复服务。资源版本20261118-selection2；无迁移、推送或远端部署。并行Sunburst响应解析工作保留未触碰。
## 当前任务：选片卡片控件与进度文字溢出（2026-11-18）
- 用户截图要求优化卡片控件、进度条及文字边界。拟改production.css、scene.js及资源版本；用真实渲染的长错误/生成中/完成fixture验证桌面与窄屏，不调用生成或修改真实数据。
- 已复现并修复：progress网格默认最小内容宽度与nowrap长阶段文字把360px控件撑到1636px；设置minmax(0,1fr)、min-width:0、控件max-width及长文字换行，约束下拉框/原生progress宽度。错误占位改浅红底深红文字；过长文字在自身区域纵向查看。失败仅显示一次错误、不显示0%进度条；选片图片区域180px为控件与重试留空间，两列/400px行高保留。
- 验证脚本`.local/checks/check-scene-controls.py`先红后绿：真实scene渲染的失败、运行、完成、图片失败四类fixture，在1100/390px下控件、进度文字、进度条、错误提示横向溢出均为[]，按钮均位于可见footer范围，pageerror为空。检查截图`.local/checks/scene-controls.png`已目视。node --check、scene-batch五项Node测试及git diff --check通过。仅静态资源，版本20261118-controls1，无需重启服务，无真实生成、删除或其他API写入。

## 已修复并实测入库：Sunburst返回HTTP图片节点（2026-11-18）
- 新任务08:28 b5c98354ff3341aaaa7ff15de5aff2bb的原响应未持久保留，不能直接断言当次全部返回内容。使用原任务同一第3张参考图与同一platformPrompt作一次受控真实复测：直连Node未取得响应；经本机系统代理实际POST返回HTTP200、money=0.05，内容为markdown图片，但URL为http://23.82.124.227:7666/media/controllers/controller-a-v2/images/evt-IUXWCPASNCPX。原正则仅https导致误判“未返回链接”，复测准确复现该错误模式。旧成功测试返回https://nx3.cc2api.xyz，不能覆盖本次不同返回节点；该HTTPS域名同对象404，未假设能直接换域名。
- sunburst.go兼容http/https图片Markdown；下载前校验URL，新增任务目录脱敏响应回执，保留response_id/content供下载失败排查。仅已确认的公网IP23.82.124.227:7666及精确evt对象路径允许HTTP，其余仍HTTPS与公网IP逐跳校验；该HTTP节点禁止任何跳转、限制12MB、不发Key。macOS系统HTTP代理仅采用已启用的回环IP合法端口，读取scutil、不改系统设置；其他HTTPS下载策略不变。
- 真正通过项目Go下载器下载该次复测PNG，2,094,454字节/1254×1254，已目视检查。输入相同参考图及prompt但模型仍返回方图，尚未做9:16裁剪或扩图，不能描述本图为标准9:16。
- 本次复测图经现有SaveImage真实API入IP4为asset203，并把失败卡b5c98354恢复为success以便用户查看；原任务完整快照备份.local/backups/scene-b5c98354-before-http-recovery.json，回执.scene任务子目录http-media-recovery.json明确注明来自受控复测，未冒充找到原08:28响应。未再提交其他生图/视频/超级编导合成；未修改并发生成的其他任务。
- 验证：场景包/网页包Go测试、Go vet及Windows vet通过；make check全量通过（日志.local/logs/sunburst-http-check-20261118.log）、make build、git diff --check通过。回归覆盖供应方HTTP识别、非授权HTTP/伪域名/端口/路径拒绝、仅回环系统代理、下载不携带Key、重定向拒绝与大小限制。
- 确认本机无活动生成/采集/登录后更新服务PID34061，healthz200；第一次Chrome场景卡片验收超时：检查发现用户并发操作已为b5c卡片加selection_deleted=true，该标记必须保留，不能因恢复图片擅自撤销删除。asset203真实API200，转为验收IP4图片池显示，结果待后续记录。未推送、远端部署或数据库迁移；并行WorkBuddy/前端卡片优化保留。
- 最终浏览器验收通过：IP4图片池asset203加载成功，naturalWidth>0，page_errors=[]；截图.local/checks/sunburst-recovered-live.png。原卡片的selection_deleted用户标记保留，结果通过图片池查看，不宣称删除卡片重新出现。全量check已通过后未改业务代码，最终diff检查通过。

## 当前修复：超级编导会话守护signal killed误报（2026-11-18）
- 用户本机编导仍登录，顶部显示未连接signal:killed。核对守护完整目录进程14秒超时与Python单请求15秒错配，拟改keepalive独立轻量核验/超时分类、Python auth-only与针对性测试、必要前端状态。不重新登录或生成收费任务，保留其他会话改动。

## 当前任务：文案库参考图风格调整（2026-11-19）
- 用户要求图2按图1调整：紧凑摘要列表、橙色选中态、右侧正文/关联稿详情，保留选用与AI洗稿裂变。拟改 production.js、production.css、index.html 静态版本及相关前端验证；保留其他未提交改动，不改后端或真实素材数据。

## 当前任务：文案库布局与滚动稳定（2026-11-19）
- 用户反馈文案库“摇来摇去”。继续前轮风格调整，拟核验长文本溢出、点击/轮询引发重排或滚动、浮动操作遮挡；修改仅生产页静态资源与前端验证。保留其他工具全部改动，使用隔离浏览器数据，不写真实素材。
- 已完成前轮参考图布局及本轮稳定性修复：橙色紧凑摘要列表、右侧正文/关联稿/洗稿裂变详情、搜索及新建/保存入口；保留原有选用/洗稿/裂变业务。桌面按可用视口固定工作区高度，长短标题预留同样空间，列表和正文各自滚动，窄屏上下分区。修复网格子项最小宽度导致列表横向滚动（修复前437px容器/583px内容，修复后404/404），底部选用栏改为正常布局不覆盖操作。
- 本地点击直接更新选中态与详情，不重新请求/重建列表，不自动scrollIntoView；后台刷新保留列表滚动，未变正文与标题不重建，相关元信息变化也尽量保留正文阅读位置。新建与正在编辑输入不会因轮询覆盖。关联稿读取保留页签内部计数节点，避免轮询更新时节点丢失。
- 验证：node --check production.js、前端4组Node共54项测试、git diff --check通过；.venv/bin/python -u .local/checks/check-copy-stability.py 浏览器隔离49条长短正文通过，点击前后列表scrollTop600/600、页面0/0，轮询后正文scrollTop250/250且body/title节点相同，长短稿及页签高度不变，编辑/新建输入跨轮询保留，列表触底滚轮不带动整页。1440/1100/800/390整页横向溢出均0，pageerror=[]、写API=[]；截图.local/checks/copy-stability-before.png与copy-stability-after.png。fixture不代表修改了真实素材。
- 静态版本20261119-copystable2，本机9010实际返回的production.js已与工作文件cmp一致；无需重启后端。关闭前轮临时9011预览服务，9010不受影响。README已同步新交互，无数据库迁移、生成调用、推送或部署。本轮无待完成实现；用户刷新页面即可使用。

## 当前任务：Windows完整升级包0.1.5（2026-11-20）
- 用户要求核查EXE升级打包并升级。核实本机dist最新0.1.4，公开HTTPS清单当前0.1.3。沿用packaging/windows/build.sh与NSIS，拟在全量检查后打0.1.5并校验产物/签名；保留当前工作区全部未提交改动，纳入实际新包。仅本仓库产物与交接/发布说明，不修改同级项目、不上传或部署、不运行本机迁移/重启。
- 已生成完整安装包dist/autoMoney-Setup-0.1.5.exe（782,604,585字节，约746MiB）及已签名dist/latest.json、独立.sha256；dist/history保留0.1.4/0.1.5清单。SHA256=c2e0bcc4e29939df98c497039f9725e874ad3b58cc7f20db1ecd5335139a0295。Go Windows amd64交叉编译、NSIS打包、原签名密钥签名均成功，未打印或打包私钥。NSIS仅提示现有版本资源缺少LegalCopyright标准字段，不影响本次输出。
- make check全量通过（Go tests/vet/Windows vet、Python105、Node58）；.local/checks/verify-windows-release.go独立使用客户端公钥验证版本0.1.5、文件名、实际文件大小/SHA256与Ed25519签名全部通过。7zz t包内13,660文件通过；从EXE实际抽取production.js/production.css/index.html与当前源码逐字节一致。打包目录检查无本机config.json/.env/monitor.db/签名密钥及.enc登录文件，Windows EXE/Python均PE32+ x86-64。
- 日志.local/logs/windows-0.1.5-check.log、windows-0.1.5-build.log、windows-0.1.5-archive.log、windows-0.1.5-contents.log；docs/整包升级发布操作.md补充本仓库直接构建命令与0.1.5说明。未修改同级扬帆者仓库、未上传/部署，公开升级清单仍为核对时0.1.3，Windows自动检查不会因此看到本地0.1.5。没有Windows执行环境，未宣称已完成实机安装/升级；可将新EXE交给Windows用户运行。未重启9010或执行本机迁移，本轮本地升级包制作已完成。

## 当前任务：开拍仅接流水线成片并按IP选取（2026-11-21）
- 用户明确图1来源只能取生产流水线生成结果，不能混入监控下载或直接上传；开拍按IP分类取片。拟改kaipai来源service/上传route/前端IP选择、相关回归与文档。保留其他改动，不删除旧原片/上传/字幕成片，不调用收费生成；以来源白名单约束预览及免费/开拍提交。
- 已实现：kaipai.Sources移除直接上传和监控下载枚举，只取生产jobs中job.json可解析、state=success、ID/IP匹配、output.mp4非空且无.deleted标记的成片；DB核验归属IP存在，读IP失败明确报错，不把历史任务冒充未绑定可用源。SourceFile及免费/收费字幕提交继续复用统一来源白名单，因此旧upload:/video:键被拒。关闭视频上传按钮/处理器及后端上传实现；旧POST上传路由明确400指导先走生产流水线，不删除旧文件。
- 前端保留真实IP分组、取消来源类型重复分类；切换IP时重建仅该IP的select，预览/风格/模板按钮/其他成片历史同步更新。刷新后若所选IP源已移除保持空选择，不自动跨IP；空列表不残留旧预览。监控下载与直接上传即使被旧缓存返回也在前端过滤。静态版本20261121-pipeline1。
- 回归先红后绿：TestSourcesOnlyCompletedPipelineWithExistingIP原逻辑返回7条混合记录，修后仅2条有效成片；新增非流水线键免费/收费任务均拒且不生成任务、上传路由未读文件即拒；更新原删除成片fixture为真实成功metadata。make check全量通过（Go tests/vet/Windows vet、Python105、Node59），make build通过，最终kaipai.js语法及git diff --check通过。日志.local/logs/kaipai-pipeline-check.log、kaipai-pipeline-build.log。
- 浏览器隔离脚本.local/checks/check-kaipai-pipeline.py验证5条混合输入仅3条流水线成片、两IP各2/1条，切换IP同步预览与不同常用风格、刷新保持分类、某IP清空不回退另一IP、全空清理预览；pageerror=[]、写API=[]。真实只读浏览器.local/checks/check-kaipai-live.py确认当前全部5条、IP4三条，无上传按钮/监控下载混入、pageerror=[]、写API=[]，截图.local/checks/kaipai-pipeline-live.png。
- 开始验收时9010没有监听进程，已使用新构建启动本机服务PID61843，healthz正常，日志.local/logs/kaipai-pipeline-service.log。真实来源API仅思阔说素书3条、徐晶说2条，均production且归属IP明确；没有迁移、素材删除、字幕/收费生成、上传发布或其他项目修改。README/architecture同步新规则。本机本轮已生效；之前dist/autoMoney-Setup-0.1.5.exe保留原包，未重新打Windows包，本次修改不在旧0.1.5中。

## 当前任务：图片库IP归属隔离（2026-11-21）
- 用户要求未分类独立一类，不混入顶部已选IP。用户已明确回复指“没有归属 IP 的，单独一类”；按归属IP修正：默认当前IP，未归属单列，上传默认IP0，不自动继承顶部IP。拟改production.js/index.html、前端验证与文档，保留其他工作，已有category空但明确绑定的图片不批量解除归属。
- 已实现：图片库独立归属筛选，默认current解析为当前IP精确查询，未归属IP单独选项，不沿用文案库“全部素材”。切换顶部IP恢复当前IP范围并清空批量勾选；全选全部搜索结果复用同一scopeParams。上传默认IP0，用户需明确选择归属，成功后切到实际上传归属；用途category与归属IP在卡片上分别标注，不更改历史绑定数据。静态版本20261121-image-scope1，README同步。
- 验证：production.js语法、4组Node共59项、git diff --check通过。只读真实浏览器.local/checks/check-image-scope.py确认IP4仅14张、未归属独立35张、切IP3仅2张；切文案库再返回仍保持图片当前IP范围，上传归属始终默认0；API请求分别scope=ip&ip_id=4、scope=unbound、scope=ip&ip_id=3，无写请求、pageerror=[]。截图image-scope-current.png已目视，image-scope-unbound.png留存。本机静态资源已生效，刷新即可；无数据库迁移、数据改写、服务重启、推送或部署，旧0.1.5 EXE未重新打包。

## 能力核查：三平台关键词搜视频并添加监控（2026-11-23）
- 用户先要求核查，关键词可为人名或“入境”“游泳”等主题。本轮仅审查本仓库接入/上游源码与历史验收记录，不实现页面、不调用真实搜索或写入账号。
- 三平台当前都未提供完整“站内关键词搜视频→选择发布者→加入监控”入口；已有视频发现搜索是本地已收录内容筛选。三平台已有按明确作者身份添加监控链路。
- 小红书：scripts/xhs_collector.py run_resolve已打开关键词搜索页，提取searchUsers/searchFeeds中的发布者，但仅按昵称精确/包含匹配返回单个博主，不返回内容列表，不能冒充主题搜索。vendor/media-crawler/media_platform/xhs/client.py get_note_by_keyword支持关键词/分页/排序及SearchNoteType.VIDEO=1，内容作者可从user字段提取；当前生产适配器未接通，尚需登录态下真实验证与作者身份保留。上游store会脱敏作者，不可直接用脱敏入库值添加监控。
- 抖音：vendor/media-crawler/media_platform/douyin/client.py search_info_by_keyword及core搜索编排已有关键词/分页/排序/发布时间参数及aweme作者结构；scripts/douyin_collector.py仅doctor/login/collect，不暴露search，产品未接。未做本轮实时搜索验证。
- 视频号：当前wechat.Search为searchAccount，只搜作者；getFinderObject按明确作者取作品。reference/易起量视频数据接口/接口说明.md U7与微信上游.openapi.json记载searchFinderObject历史只取到空feedInfos，明确不得当作全站关键词搜索已可用；仍需另行核验能力，不能承诺三平台同步支持。
- 建议先对小红书、抖音各做少量真实关键词搜索验收，再实现UI；视频号保持明确的作者搜索入口，内容关键词搜索待有效数据验证。此次无业务代码改动、数据变更、迁移、构建、推送或部署。

## 当前任务：视频号关键词搜视频真实验收及接入（2026-11-23）
- 用户授权先实测“俞敏洪”视频搜索，再接入搜索与按发布者添加监控。先通过现有本仓库加密会话做少量只读上游请求，禁止打印Cookie/密钥，不复制其他项目登录态；确认有效返回结构后拟改wechat搜索service/web、前端独立搜索模块/index、针对性回归与说明。保留所有既有改动，不将空结果/样例当实时成功，不自动添加真实账号。
- 真实验收：使用本仓库.local/wechat-session.enc解密后仅在内存设置Cookie，关键词“俞敏洪”、targetUsername空、limit5、offset0，请求searchFinderObject。微信返回error.name=RpcError、error.rpcResult.returnCode=-334，身份profile请求也未通过；没有有效搜索视频，不能认定搜索能力可用。9010本地connection仍显示configured=true，verified_at=2026-11-16，属于保存状态而非此次有效身份核验。未读取其他项目会话、未打印Cookie、未添加账号/写业务数据。
- 已向用户异步请求在右上角重新扫码并回复“已登录”，等待有效会话后续测。新增service/wechat/search_probe_test.go，显式AUTOMONEY_PROBE_KEYWORD=1才访问网络，身份失败/空结果均测试失败；最多身份核验+5条搜索，成功原响应仅保存.local/checks私有0600文件以确认字段，默认测试跳过，不把stub当真实成功。
- 修复当前发现的失效分类缺口：checkResponse识别error.rpcResult.returnCode中的-330/-333/-334并返回ErrExpired，防止该真实响应仅显示泛化业务错误；整数/字符串及非失效错误脱敏有回归。现有登录/采集调用继续沿用revision保护，不清理新会话。本次未重启服务，该分类修复仍在源码，待搜索功能完成后统一构建。本轮尚未实现搜索页面与监控按钮，后续必须先取得有效搜索数据，不依据假定结构承诺完成。
- 验证：gofmt、go test ./service/wechat ./web、go vet ./service/wechat及git diff --check通过。首次真实探针业务失败-334；后续诊断仅确认错误形态，返回PASS只代表诊断脚本运行，绝不代表搜索成功，已将最终探针改为失效或空数据必须失败。无需数据库迁移、未打EXE、未推送/部署。下一步用户重新扫码后运行显式探针，非空后核验作者身份/分页再实现service/web/UI；若仍空应继续报告接口能力限制。
- 用户反馈“本来就是连接的”后再次核对：9010运行PID13883的cwd确为本仓库HzTechGoBackService，config.json未覆盖wechat_session_file，默认与探针同为.local/wechat-session.enc。进一步直接请求运行服务的/wechat/authors/search（俞敏洪/第一页）亦返回code400泛化微信业务错误；不是仅探针或新搜索接口失败。connection接口的configured=true只从本地文件读取，未代表当前上游有效性；文件与verified_at停留11月16日。本轮未断开/删除会话或发起新二维码，仍待用户重新核验/扫码。

## 提交并推送当前工作区（2026-12-01）
- 用户明确授权提交并PUSH代码。本轮将积累的应用源码、测试、打包脚本、协作与接口说明纳入提交；本机配置、密钥、会话、数据库、dist/build包保持忽略，另忽略超级编导分析时下载/生成的web/_extract/shots/audio/.workbuddy快照。保留分析脚本与Markdown说明，未删除本地资料。
- 提交前make check全量通过（Go tests/vet/Windows vet、Python测试、Node63项），日志.local/logs/pre-push-20261201.log；git diff --check通过，待提交文本完成凭据模式检查无命中。视频号关键词搜索仍受会话核验失败阻碍，本次不得将其描述为已接入；详见11月23日记录。推送不等于部署/发布EXE。

## 本地 AI 独立菜单（2026-12-03）
- 用户确定独立左侧菜单。已在9011接入「本地 AI 工作台」：真实服务/节点检测、内嵌ComfyUI、配音/口播/Wan2.2/换衣工作流下载。详细交接 `.scratch/active/local-ai/HANDOFF.md`，操作说明 `docs/local-ai.md`。
- 复用 D:/AI/ComfyUI 与已有模型环境，不修改外部项目源码/配置；启动脚本 scripts/windows_comfyui.ps1 将日志、输入、输出、临时及用户目录指定为本仓库 .local/local-ai。8188已启动并验证CosyVoice/EchoMimic/Wan节点；9011工作区已更新重启。检测9010仍有进程监听，本轮未操作它。
- 验证：新增服务单测、service/localai及web的vet、构建、JS语法与前端63项通过；check_local_ai_browser.py确认真实菜单/状态/模板/iframe canvas及模拟离线状态，未提交模型推理或业务写入。web全量存在既有Windows权限测试失败TestConnectionPersistenceAndRedaction（要求0600），未改无关用例。
- 边界：这是原生工作流测试入口，未完成本轮声音/视频生成质量验收，也未实现素材自动入库或生产流程本地引擎。无数据库迁移、未提交/推送、未发布安装版EXE。
