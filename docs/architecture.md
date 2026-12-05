# 本地多账号监控架构

## 视频号关键词搜索

`service/wechatsearch`直接请求本机固定HTTP桥接127.0.0.1:2026，读取当前数据库同目录下`wx-bridge/token`，禁用环境代理和重定向；不复用投手会话。`web/wechat_search.go`注册`/api/v1/wechat/search/status`、任务列表/新建/读取/删除及`next`、`cancel`、`detail`接口，继承本机Host/origin限制。前端`wechat-search.js`作为视频号专属视图接入原导航。

搜索任务独立保存于数据库同目录的`wechat-search/tasks.json`，使用临时文件/同步/替换保存，无数据库模型变更或迁移；搜索结果不会自动进入监控作品表。每次串行执行一个搜索或详情请求，本轮1至5页，单任务最多10页/500条/每轮4分钟；成功页逐页保存，取消丢弃迟到页，失败保留此前页，重复游标或全重复页停止。重启不自动续跑遗留任务。作品ID以字符串公开，内部游标及nonce不返回前端，不保存原始响应和签名媒体地址。详情检查作品/作者身份后更新计数，缺失计数保留null。

选择作者复用原`POST /api/v1/accounts?platform=wx`与现有验证、去重、监控调度，批次最多20位，逐位显示部分失败，不自动添加所有搜索命中的作者。桥接与投手作品标识、分享/下载路径仍需真实核验，搜索结果不直接进入元宝下载、本地播放或内容处理。

`superdir_generate.py` 在 `audio_ready` 阶段将 `open_cap_task` 配音 `object.duration` 毫秒除以1000，转换为 `video/compose` 所需秒数，并验证有限正数；写入 `compose_duration_seconds` 后持久化 `compose_submitting`，再提交合成。提交前重新核验形象团队和就绪状态；未知写入仍停止自动重复提交。不要将旧接口说明里根据1002响应推断的毫秒单位用于合成接口。

`superdir_media.py` 仅用于无凭据的成片下载，限制初始及重定向 URL 为可信超级编导/阿里云 HTTPS 域名。默认连接失败且系统 DNS 返回198.18.0.0/15虚拟地址时，对该域名用 TCP DNS 查真实公网地址再连接；默认解析器223.5.5.5，可用 `AUTOMONEY_SUPERDIR_DNS_SERVER` 指定解析器IP。连接地址切换仍保留原 Host、SNI 与证书校验，不改系统设置，也不向 DNS 发送媒体路径或凭据；失败保留video_ready以便重试下载。

生产页通过 `ProductionCopyMemory` 在浏览器 localStorage 按 IP 保存所选文案 ID、顺序、正文快照和 dirty 标记；生成仍走后端归属校验，生成任务状态不清除选择。`ProductionSession.change` 同步备份未保存草稿，输入停止 700ms 后保存到原 draft API，失败保留备份，成功删除；恢复保留原 revision，其他窗口更新后仍由服务端版本冲突保护，不强行覆盖。显式「重新读取」丢弃备份。此记忆仅限当前浏览器；无数据库迁移。

照片生成的远端分组由 `scripts/superdir_groups.py` 解析：在当前团队身份核验通过后按 IP 名精确查询，缺失才创建。`production/jobs/group-creation` 按团队 ID 与名称的 SHA256 保存跨进程锁和提交凭据，远端写入前 fsync；响应丢失时后续只做列表回查，避免两个任务重复建组。多个同名分组拒绝自动选择；已提交但始终查不到（包括人工删除分组）的情况需核对远端后人工处理，不自动清除凭据。生成任务继续使用原任务 ID 和原照片快照，视频底片路径仍沿用原分组规则。

参考 KnowledgeSearch：Gin + GORM、configs/dao/web/base/util 分层，补充 service 业务层；原生 HTML/JS 前端。Go 模块为 automoney。

## 数据流

HxTechPages → web → service/monitor → SQLite（本地默认）或 MySQL。
service/monitor → service/benchmark/PythonCrawler → scripts/douyin_collector.py → 上游 DouYinClient。

采集器复用 vendor/media-crawler/media_platform/douyin/client.py 的分页接口与签名逻辑。通过包路径加载避免导入整个 core/store 采集流水线；没有改动上游文件。Python 工作目录固定到上游源码根目录，签名 JS 才能被正确找到。

## 数据与调度

- BenchmarkAccount：主页、显示名称、检查间隔、点赞门槛、每次扫描上限、提醒开关、基线和检查状态。
- Video：按 account_id + platform_id 唯一；保存原始整数点赞及互动指标、首次/最近看到的时间。历史页面样本使用 likes_exact=false 和单独来源标记。
- Notification：新视频、首次过门槛及内部基线标记；event_key 唯一约束实现重复检查去重。baseline 不作为提醒展示。
- 自动下载以 Notification 实际插入成功为触发条件，重复 event_key 与 baseline 不触发；采集事务提交后由监控内的单通道顺序执行，下载槽忙时等待而非丢弃。批次结束把成功/失败摘要写回 CrawlRun，真实下载失败不冒充成功。
- CrawlRun：任务状态、扫描数量、收录数量、提醒数量、是否完整及停止原因。
- ProductionCopy：正文、来源视频与归属 IP；`source_copy_id` 保存洗稿/裂变稿所用的原文案 ID，分类字段区分 `AI洗稿`、`文案裂变` 等类型。洗稿/裂变入库接口以路径中的当前 IP 写入归属，前端不再要求二次绑定；历史未绑定裂变稿在用户选用时静默归入当前 IP。关系只记录真实入库稿，不从标题或正文相似度推断。

服务存活时每 15 秒检查到期账号，按 next_check_at 顺序串行执行；每次检查结束后按该账号分钟间隔安排下次检查。多个账号共享一个专用浏览器 profile，任务全局串行，避免登录态锁冲突。并发手动请求返回 409，可等待当前任务结束后重试。服务重启把遗留 queued/running 任务标记为 interrupted，后续重新检查到期账号。

macOS 可选通过 `make service-install` 安装当前用户 LaunchAgent（com.automoney.local），RunAtLoad / KeepAlive 自动启动和重启；make run 仍可用于前台开发，两者不同时启动。浏览器网页关闭不影响 Go 进程内定时任务；Go 服务或电脑关闭则停止检查。没有对关闭期间的每个时间点补采承诺。

## 提醒口径

首次成功采集建立本次扫描范围的基线，不把历史视频作为新视频推送；高于门槛的历史作品建立内部已知标记，不在下次刷新时集中报爆款。
后续首次发现且发布时间不早于基线时间的视频发送上新提醒；首次记录到高于点赞门槛且未发过该门槛提醒的作品发送达标提醒。同一视频/事件/门槛只提醒一次。修改门槛后可能产生新门槛事件；初次扫描范围以外的老视频，未来首次扫描到时可能产生首次达标提醒。

判定采用原始整数 likes > threshold，10000 不入选而 10001 入选。小红书同样只使用 likes 判断；favorites 单独保存和展示，不参与门槛判断，也不与点赞相加。采集适配器排除已识别图文内容，缺少有效原始点赞数则失败，不当作零。样本导入不触发提醒、不建立实时基线、不自动启用账号。

## 范围与失败处理

每次按抖音主页接口顺序扫描，保留置顶作品并去重；最多 1–500 条视频、最多 35 页、每页间隔 3 秒。达到上限标记 partial，扫描范围外的旧视频点赞不会更新。不会因为一条作品点赞低就停止扫描。
取消或超时不会把不完整响应写入视频和提醒；正常完成的有限范围扫描可写入但标明 complete=false。接口无作品列表、空结果、业务失败、重复游标、缺失点赞等均明确记录错误，不将“0 条”冒充成功。账号/视频/提醒更新在同一事务中完成。

## 登录与本地边界

只监听 127.0.0.1 或 ::1；校验 Host，拒绝跨源写入。本地版没有用户鉴权，不能直接对公网暴露。
Python 通过本机官方 Chrome 使用 .local/douyin-profile，登录任务打开可见窗口，普通检查 headless 静默运行；首次需用户登录，之后持久化。不会读取默认 Chrome 配置或导出其 cookie。登录等待上限 10 分钟；任务总超时 12 分钟，可从检查记录停止任务。

### 手动 Cookie 配置

GET /api/v1/collector/connection 只返回 mode/configured/updated_at；PUT 保存 Cookie + 同一浏览器 User-Agent，或 mode=browser 清除手动配置。两条路由注册在同一受本机 Host/origin/body-size 中间件保护的 Router 上。凭据原子替换到默认 .local/douyin-credentials.json、权限 0600；不回显、不写请求日志、不放入命令行参数或数据库。网页只保留本次填写的输入，关闭后清空，不从后端取回密钥。

Python 收到的是配置文件路径。文件不存在时走原扫码 profile；配置损坏时明确报错，不悄悄回退。有效格式的手动配置使用原 DouYinClient，CookieSigningContext 仅将 Cookie 中的 msToken 提供给原客户端的 localStorage 读取位置，签名仍使用上游 Node.js 实现，作品响应仍来自真实接口；无需启动浏览器。扫码与手动模式共用分页/校验/数量限制。手动凭据不承诺永不过期或必定通过访问校验；实际检查成功才建立基线。未接入第三方数据服务 API Token。

## 配置与迁移

默认值 → AUTOMONEY_CONFIG JSON → AUTOMONEY_ADDR / AUTOMONEY_MYSQL_DSN / AUTOMONEY_PAGES_DIR / AUTOMONEY_SQLITE_PATH / AUTOMONEY_PYTHON / AUTOMONEY_COLLECTOR_SCRIPT / AUTOMONEY_PROFILE_DIR / AUTOMONEY_CREDENTIALS_FILE。
相对路径均按进程工作目录；Makefile 先进入后端目录。默认 SQLite ../.local/monitor.db；配置 MySQL DSN 后使用 MySQL。
make migrate 显式执行 GORM 模型迁移；普通启动只检查所需表存在，不执行迁移。当前为本地首版，没有生产版本化 SQL 回滚方案。

## 后续服务器版本

需先验证服务器浏览器/登录态可持续使用，再补后台守护、鉴权、提醒渠道和迁移管理。当前不包含微信/钉钉推送；视频下载仅用于用户选定作品的本地口播提取。上游非商业学习许可证保留在原目录；商业接入需确认其授权要求。

## 过万发现日期与本地口播提取

Video.first_over_10k_at 只在首次精确采集到 likes > 10000 时写入，此后点赞回落或再次上涨不改原记录；此前缺少精确低位记录时 already_over_10k=true，表示实际过万时刻未知。历史样本无日期，显式迁移不为旧数据补造日期。GET /api/v1/videos 支持 over_10k、sort=over_date、over_date_from / over_date_to，日期按 Asia/Shanghai 转成 UTC 半开区间；过万记录保留当前点赞回落的历史命中，未知日期排最后。

web/transcript → service/transcript → scripts/extract_copy.py → scripts/download_douyin.py → 专家DouYinClient详情及媒体候选 → FFmpeg音轨转换 → 本机whisper.cpp。VideoTranscript 保存任务状态、发布文案、口播正文与 SRT；每台本地服务串行执行一个提取任务。GET/POST /api/v1/videos/:id/transcript 读取或发起，POST .../cancel 停止，GET .../download?format=txt|srt 下载成功结果。仅接受已收录的固定抖音视频 URL，不提供任意 URL 或本地路径 HTTP 入口。脚本的 --input 仅供本机开发验证。

下载凭据复用手动credentials_file，传给专家签名客户端，不把凭据放入命令行或回显上游错误；没有手动配置时，通过 headless 官方 Chrome 读取同一个专用 profile 的 Cookie 与 User-Agent，不访问默认 Chrome profile，不将 Cookie 存入数据库。读取后关闭浏览器，再执行下载；profile 占用时报可重试错误，不自动要求扫码。临时媒体随任务清理，正文保留在 SQLite；单条 150MB / 30 分钟，超过限制明确报错。任务总时限 35 分钟，取消终止子进程组；重启遗留任务标记 interrupted。成功结果复用，不以标题替代未识别的口播。单条真实抖音视频下载现已通过，见2026-11-10接入记录。

## 2026-11-09 故障复验

截图 Failed to fetch 可通过文案 API / healthz 连接失败复现，原因是 9010 服务未运行；新增断连中文提示与重新读取按钮。另有独立下载失败：专用 profile 可读到 session Cookie，但 yt-dlp 的未签名详情接口仍被拒绝；在同一 profile 打开真实视频，页面标题为“验证码中间页”，不能把持有 session 当成平台认证通过。当时真实下载/口播提取未验收，2026-11-10已改专家下载链路。后台无可见认证窗口不代表绕过平台验证。


## 视频号登录与平台入口（2026-11-09）

前端每次加载默认 wx，TAB 切 dy 展示原有工作台。视频号工作区独立展示登录和待接入进度，不将抖音账号、样本或统计显示成视频号数据。切换不更改后台抖音调度开关。已接入视频号作者搜索、作品采集和平台路由调度（见下节）。

web/wechat → service/wechat → channels.weixin.qq.com/promote/api/web。POST /api/v1/wechat/login 生成本地 PNG 二维码和随机任务 ID；POST .../login/poll 在请求体携带 ID，每 2 秒查询一次微信状态，完整原样传回 challenge data。状态 0 等待、5+acctStatus=1 手机待确认、1+acctStatus=1 取得 Cookie 后核验 selfAccountInfo.username、4 或本地 5 分钟超时为过期；其他状态不当成功。只有 Cookie 和有效身份都存在才原子保存会话。只保留单个当前任务，刷新替代旧任务，关闭弹窗 POST .../login/cancel 清理；重启前未完成任务不恢复。

GET /api/v1/wechat/connection 返回是否本地保存、身份白名单和最后核验时间，不代表当前会话一定有效；POST .../connection/verify 实时身份核验，明确失效码 -330/-333/-334 或 HTTP 401/403 清除已保存会话，普通网络/未知业务失败保留并明确报错；DELETE .../connection 删除本地会话并取消待登录任务。全部使用既有本机 Host/origin/body-size 保护，响应 no-store；任务 ID 走请求体，不把扫码 token 或 Cookie 放入日志 URL。二维码是微信 token 构成的官方手机登录 URL 的 PNG，禁止第三方二维码服务。

会话独立存储为 AES-256-GCM，路径 wechat_session_file（默认 ../.local/wechat-session.enc），随机密钥同路径加 .key，两者 0600，临时文件原子替换；Cookie 不进数据库或 GET 响应。不能抵御已取得当前操作系统用户权限的访问者。不会读取抖音或参考项目的会话。HTTP 仅访问固定微信官网、禁止重定向、限制响应大小、检查 HTTP/顶层 error/errCode/嵌套 baseResp 和必要身份字段；接受 201。

配置增加 AUTOMONEY_WECHAT_SESSION_FILE、AUTOMONEY_WECHAT_DNS_SERVER / wechat_dns_server。后端默认读取工作目录 config.json（若存在），AUTOMONEY_CONFIG 优先。专用 DNS 可选，必须 IP:53，启用后微信 HTTP transport 使用指定解析器直连并保留 TLS 证书核验；默认为空，使用系统网络。本机系统 DNS 返回 198.18 段虚拟地址且 TLS 失败，独立 DNS 实测返回官方地址且 HTTPS 可达，故仅本机忽略的 config.json 启用 223.5.5.5:53。未修改系统网络、hosts 或其他项目。


### 微信 Cookie 超长有效期兼容修复（2026-11-09）

真实已确认登录响应 HTTP 201、status=1/acctStatus=1，并下发 promotewebsessionid（Path=/、Secure、Max-Age=253402300000、Expires 年份 10056）。Go 标准 cookiejar 用 time.Duration(MaxAge)*time.Second 计算期限时溢出，导致新 Cookie 立刻被判过期；原测试短期 Cookie 没覆盖此响应差异。现在用 sessionJar 包装标准 CookieJar，仅将超过 400 天的正 MaxAge 收窄到 400 天后交给标准实现，不修改调用方 Cookie，不改变删除、域名、路径、Secure 或 TLS 规则。400 天为本地上限，不是平台会话有效期承诺。

用户此次已扫码确认的响应经修正后的 CookieJar 读取后，真实微信 profile 核验通过、会话加密落盘；临时响应头和恢复测试已清理，未输出原始凭据。回归覆盖完整确认登录链路与同样超长有效期，以及 Secure/路径/域名隔离和 MaxAge<0 删除。


手动 Cookie 校验兼容 Chromium 原始请求中的无名 Cookie（无等号的 token 片段）：保留原始 HTTP 头，只从有名称的字段提取登录与签名参数；无名片段不能代替 sessionid。重复命名字段、非法名称及换行仍拒绝。


## 视频号对标监控（2026-11-09）

POST /wechat/authors/search 使用已加密保存的独立投手会话，以表单调用 searchAccount；返回身份/昵称/头像/简介白名单。POST /accounts?platform=wx 使用所选 finder_id 建档，固定 threshold=10000，后续 PATCH 保持此门槛。GET accounts/videos/overview/notifications/runs 和 notifications/read 支持 platform 参数；账号子查询隔离平台数据，无参数保留旧客户端兼容行为。

benchmark.PlatformCrawler 将 wx 请求交给 service/wechat.Crawler，dy 交给原 PythonCrawler；共用一个 Monitor 串行队列。微信固定官网表单 getFinderObject，请求时间为 Unix 秒，游标原样传递。favCount 映射内部统一门槛字段 Video.likes（大拇指），新增 nullable hearts 保存 likeCount，favorites 不作微信收藏数。nonce 只用于按需 getObjectShortLink；POST /wechat/videos/:id/share 只接受已存视频号作品，结果仅为官方分享页。缺计数/作者不符/空页/游标异常不写入业务数据。

账号增加 history_cursor/history_end/history_complete，经显式 migrate 执行；启动只校验字段。首次历史扫描固定 endTs，分批有界采集（最多500条/100页、每页5条、页间1秒），未完时保存游标，启用账号30秒后自动续扫。历史批次全部使用基线去重，不产生旧视频上新或达标提醒；baseline_at 只在首次成功批次建立且后续不移动。完成历史后定时任务从最新作品开始检查，仍有单轮上限。

Video.first_over_10k_at 继续采用观测日期，AlreadyOver10k 区分首次已高位和有低位观察的跨越；后台保存低位作品支持跨越判断，前端 wx 默认 min_likes=10000。cohort=historical/new 按发布时刻与账号 baseline_at 比较，published_from/to 按北京时间日期过滤；over_date_from/to 为首次发现过万日期，二者含义独立。视频号口播转写已与本地下载串接；元宝单条视频下载代码及入口见后文，真实下载验收见handoff。

### 视频号高位计数与分享入口

原始 favCount/likeCount=100002 时前端保守显示10万+，注明接口高位值、非精确数量；未取得微信正式特殊值定义。数据库原整数及严格过万判定保持不变。分享 API 返回官方短链接、本地PNG二维码和可选 direct_url；展开请求不带登录Cookie，仅接受官方 channels.weixin.qq.com/finder-preview/pages/sph 重定向，不自动跟随其他域名。弹窗支持扫码、复制、电脑打开；浏览器代理错误与接口获取成功分别呈现，不承诺分享页播放。

视频列表GET /videos增加all=true，保留全部筛选与排序、取消默认24条分页，返回all/page_size；仅查询本地已收录记录。前端底部显示全部/分页显示切换，平台切换恢复分页，采用请求序号避免旧查询覆盖新结果。

## 抖音专家媒体下载接入（2026-11-10）

scripts/download_douyin.py复用现有本项目Cookie/专用profile及保留的签名客户端，核对详情作品ID、排除图集，按上游media.py提取候选。只接受固定抖音视频URL和HTTPS抖音媒体域名，每次跳转检查域名，CDN不携带Cookie；最多3个候选、150MB、30分钟及180秒超时。临时文件核对响应类型/长度并经ffprobe验视频流后原子发布，不覆盖已有文件。提供单条CLI；extract_copy替换此前yt-dlp下载步骤，后续FFmpeg/Whisper保持。真实一条MP4下载及完整解码通过，页面批量下载未接入，本地Range播放已接入，不能把单条下载验收当批量功能完成。

## 抖音网页视频下载（2026-11-10）

web/download → service/download → scripts/download_douyin.py，复用专家链路和项目凭据。GET/POST /api/v1/videos/:id/media 读取/发起，GET .../media/file 下载已完成MP4附件（支持HTTP Range）。只接受已收录的抖音数字ID和固定官网视频URL；单进程单任务，重复请求复用，其他作品忙时409，后台4分钟超时并随服务停止。状态保存在内存；重启后通过ffprobe重新识别本机已完成文件，不自动恢复中断任务。文件位于SQLite目录旁downloads/douyin，常规为.local/downloads/douyin；不覆盖现有文件。前端轮询状态、失败可重试，关闭弹窗继续，成功显示保存MP4；尚无批量下载；已支持页面内播放器。

## 元宝视频号媒体适配（2026-11-10）

service/yuanbao封装独立登录、分享解析和媒体保存；Go启动项目scripts/yuanbao_login.py，在配套Playwright Chromium的无头新context中加载官方微信登录页，不读取默认profile。GET /yuanbao/login/qr仅在活动登录期间提供官方iframe的PNG（no-store），结束后清理。starting表示页面加载，waiting及qr_ready仅在PNG就绪后返回，前端直接展示二维码。只有取得非匿名hy_user/hy_token才原子保存0600凭据，GET /yuanbao/connection返回configured/state/saved_at，POST /yuanbao/login启动或复用等待，POST /yuanbao/login/cancel取消。configured仅表示本机凭据存在，接口有效性以解析结果为准，错误和会话状态分开。

下载仍使用/videos/:id/media状态和附件路由。service/download按已收录账号平台分派：dy保留原脚本；wx要求非空exportId/nonce，调用项目wechat.Share，再通过yuanbao.Download解析。元宝POST使用独立元宝Cookie；微信预览与CDN无Cookie/Authorization，所有跳转显式受限。预览地址须官方HTTPS、路径/参数有效；跨服务opaque exportId实测会重发，不能直接用字符串相等判错作品；以项目投手从已收录exportId/nonce即时取得分享链接，再强制核对元宝author/desc及预览description/createtime与本地作者昵称、完整文案、精确发布秒一致，任一缺失或不符均拒绝；仅mediaType=4普通视频。媒体限定腾讯域名HTTPS，150MB/30分钟，临时文件检查长度/类型、ffprobe视频流/时长及ffmpeg完整解码后硬链接原子发布，不覆盖。wx使用downloads/wechat/<本地数据库ID>-<exportId的SHA256>.mp4，避免将含斜杠的exportId拼路径。复用现有单任务与4分钟超时；重启只重新核对已存在文件，不恢复未完成任务。未新增数据库字段，无迁移。

网络复用配置wechat_dns_server的独立解析策略；登录浏览器通过临时127.0.0.1 CONNECT通道使用同一DNS，仅允许腾讯域名443端口，登录结束关闭。通道透传TLS，不解密、不装证书、不改系统代理，保留TLS验证；元宝/微信接口错误不回显签名地址或token。本轮仅依据公开协议独立编写适配代码，未将上游程序作为运行依赖。真实下载验收状态记录在handoff。

## 视频发现紧凑列表（2026-11-10）

前端renderVideos保留原筛选、分页/显示全部、日期分组和事件委托，改为每作品一行的CSS Grid；桌面行高60px，小屏分行适配。缩略图失败使用小占位，不再生成大海报；精确/历史样本、高位10万+口径保留，完整标题与统计提示通过title提供。视频号新增本地发布文案弹窗，来自当前记录title，明确与视频口播分开；不新增接口或采集。抖音口播、双平台下载及分享仍调用原流程。

## 下载复用、首帧与转写

transcript.Service.Prepare调用download.Ensure：启动或等待同一视频下载，成功后只把验证过的项目文件路径传给PythonExtractor.ExtractFile（--input）；下载失败则任务失败，不用标题冒充口播。转写取消不取消共享下载，完成结果持久化复用。无新增表或迁移。

GET /api/v1/media?ids=批量返回最多500个已收录视频状态；缓存成功状态每次核对文件存在性、常规文件及大小。GET /videos/:id/media/play提供inline MP4和HTTP Range；/poster用FFmpeg首帧生成缓存JPEG。路径由数据库视频身份生成，不接受用户文件路径。前端已下载页签沿用当前平台/筛选后取交集，封面及播放按钮打开本地播放器。

认证/监控异常在当前平台显示持续提示，已知认证错误使连接按钮失去绿色；网络异常保留实际原因，不能证明认证已过期。没有外部通知或主动实时失效推送。

## 作者批量操作与登录状态更新（2026-11-10）

前端把多个昵称拆分去重（最多20个、单项80字），依次调用现有作者搜索API，每组5条，可独立翻页至最多50页/失败重试；作者按username去重，多选、全选均排除已添加账号。勾选后依次POST已有accounts?platform=wx，统一间隔/固定过万门槛/500条上限并启用自动监控；由现有Go调度串行建档，不并行发起check。部分失败保留失败项选择与原因，再试不重发已成功项；关闭弹窗停止后续派发，已经发出的请求会完成。无后端/迁移变化。

微信poll成功原先只刷新身份而不关弹窗，旧账号错误又能覆盖更晚的核验。现在成功即关闭、停止轮询、清理当前平台操作错误并刷新连接和异常面板；last_checked_at早于connection.verified_at的历史认证错误不覆盖新状态，网络错误保留真实原因。

## 逐帧切片（2026-11-10）

web/frames → service/frames → download.Ensure → FFmpeg。GET/POST /videos/:id/frames查状态/启动，POST /cancel取消，GET /images/:frame取图，GET /archive下载ZIP；仅已收录视频，沿用Host/origin限制。单进程串行切片，独立取消不取消共享下载。FFmpeg -fps_mode passthrough保留VFR原帧、不补帧，-xerror使解码错误失败；50001帧哨兵和1GiB图片预算检测超限，不静默截断。临时目录内完成图片、ZIP和manifest后重命名发布，服务重启复用manifest；强杀时临时目录清理和历史产物回收尚未接入。前端用弹窗epoch隔离过期请求，每页48张，避免一次渲染数千图片。

## 切片抽样更新（2026-11-10）

替代此前逐帧默认行为：GET/POST frames及images/archive均通过mode/count/interval参数选择同一缓存，缺省count=30，数量范围1–300，interval范围0.1–3600秒。数量模式ffprobe计数后按源帧序列均匀选取（含首尾），不足则取全部实际帧；间隔模式select基于上一选中帧时间，保留原帧、不插值。缓存路径包含视频ID和规范化参数，旧逐帧目录保留但不复用为抽样结果。最多1000张、1GiB图片，上限为失败哨兵，不静默截断。

## 下载分类分页与提醒日期（2026-11-11）

主程序通过NewRouterWithDownloads注入现有download.Service，保留原NewRouter兼容测试/无下载服务场景。GET /videos支持download_status=downloaded|not_downloaded；DownloadedIDs仅检查本机已收录作品的固定媒体路径，Get复用校验缓存；在SQL计数和LIMIT/OFFSET前应用ID条件，并与平台、账号、关键词、日期条件相交。下载服务未接入时请求分类明确503；分类查询不发远端请求，也不下载媒体。首次查询会对已有文件执行ffprobe，后续复用内存状态，文件消失后退出已下载分类。

GET /notifications新增date_from/date_to，以北京时间created_at解析成UTC半开区间；非法日期或倒序返回400，在原有平台/非baseline/未读条件以及最近100条上限之前过滤。前端保存已应用日期条件，定时刷新保持条件，并用请求序号防止旧响应覆盖新筛选；提醒平台可明确选择 all/wx/dy/xhs，重置回到全部平台，“全部已读”使用同一明确范围。视频分类切换回到第一页并关闭显示全部，顶部/底部分页同步。无数据库迁移。

## IP生产工作区第一期（2026-11-11）

production.js/production-state.js → web/production → service/production → ProductionIP/Copy/Asset/Draft。仅显式Migrate建立四张表；普通启动检查表存在。素材库是全局入口，ProductionCopy/ProductionAsset 的 `ip_id=0` 表示未绑定，非零值表示生产归属；草稿仍严格以 IP 为边界，实际选择素材和生成时核对归属、类型与可用性，revision做乐观并发保护。全局 library API 支持全部、未绑定、已绑定和具体 IP 筛选及显式改绑；文案按归属+来源视频唯一去重，手动文案source_video_id为NULL允许多篇；保留原始口播与来源，编辑不覆盖原始内容。来源查询仅成功且非空的VideoTranscript，发布描述不当口播。列表先按归属及分类/来源筛选再计数，文案、图片、声音及可导入口播统一每页100项，并在响应中返回page_size。声音跨 IP 改绑还会核对真实 team_id，避免把不同超级编导团队的音色混用。

`DELETE /api/v1/production/ips/:id` 使用单事务删除 IP 与草稿，并将 ProductionCopy、ProductionAsset、BenchmarkAccount、CartEntry 的归属统一改为 `ip_id=0`；不可变任务目录不删除。若未绑定库已有相同 source_video_id，先清除待转移文案的来源关联，以保留双方编辑内容并满足唯一索引。production service 在事务前检查数字人任务，main 注入 scene `DeleteGuard` 检查场景任务、单图视频、组合视频、Seedance 和动作视频；queued/submitting/running/pending/unknown 均视为不可安全删除。保护失败或事务失败不产生部分迁移。该能力复用既有字段和未绑定语义，无数据库迁移。

本地图片只收完整PNG/JPEG，12MB/4000万像素上限，随机文件名、0600、忽略目录production/images；读取拒绝符号链接。只有精确上传路由允许13MB multipart请求，其他接口沿用1MB；仍受全局loopback Host/origin约束。

Sync通过固定Python脚本读取用户明确授权的超级编导应用会话，凭据仅在子进程内存；真实核验团队号和业务team_id后，在单事务中更新音色/形象、保存核验时间。声音返回已核验团队的完整目录，名称包含IP只保留为诊断信息；不同IP各自显式绑定和选用，不能用命名约定代替授权边界。重复同步保留本地素材ID与分类，远端消失的项目标不可用；失败不修改既有资源，不把旧同步时间当当前鉴权成功。预览只接受HTTPS URL。主制作区声音步骤提供当前IP专属的关联面板，试听后将所选声音立即写入该IP草稿，并以 `production:last-voice:<ip>` 在本机记忆最近一次选择；草稿声音失效或为空时优先恢复该 IP 最近仍可用的声音并持久化，绝不跨 IP 复用；面板不展示其他IP资产，服务端仍按team_id拒绝跨团队改绑。前端操作串行、切IP前保存，保存失败保持原IP与编辑；页签/监控定时刷新不改制作草稿。字幕/画幅仅配置，尚无云合成或字幕任务。

声音关联面板在没有目标声音时可创建克隆任务：POST multipart上传受501MiB请求上限与500MiB业务上限保护，任务按IP存在`.local/production/voice-clones/<ip>/<job>/`。客户端在上传前持久化32位请求标识，服务端以该标识幂等返回原任务，响应丢失后重试也不会重复创建收费克隆。`superdir_voice_clone.py`用ffprobe核验音轨与至少10秒时长，ffmpeg截取音轨前10–15秒并规范为16kHz单声道MP3（不做人声/背景音乐分离），再以临时内存凭据上传并用模型二中文（voice_model=37）创建声音；后台结束后删除大体积源文件和训练临时文件。创建写请求前状态原子落为submitting；网络结果不明、服务中断、训练超时或已有remote_id后的查询异常均不会自动重复提交。状态文件为0600，不含token、临时AK/SK、签名或远端原始错误文本；成功后前端重新同步团队目录，远端列表短暂延迟时会有限重试并保留任务，按远端声音ID绑定并选用当前IP。页面在上传前明确提示声音授权和预计10点算力，本轮开发验证未真实提交收费克隆。

### 加热平台网络与历史续扫稳定性（2026-11-11）

本机专用DNS的UDP查询实测6次中5次失败，HTTP trace停在DNS阶段；TCP DNS对照6次成功。微信transport改为共享连接池、每客户端独立CookieJar；专用DNS优先TCP、有限UDP回退，保持域名TLS验证，不改系统网络。只读白名单网络/502/503/504最多3次重试并重建请求体，未知写入、业务认证失败、429不重试。一般总预算12秒；作品分页30秒总预算/10秒单次。NetworkError提供安全阶段与retryable，前端同二维码暂时失败退避续查至有效期，真正业务错误需人工处理。

Verify与采集先在锁内快照会话和authRevision，锁外发请求；返回时对比revision，旧请求不能清除或恢复新会话。背景网络不阻塞Status。首次历史建档Request.Backfill按最多10个完整页或约40秒正常checkpoint，保存NextCursor及原RangeEnd，Complete=false；自动开启时30秒后续扫，非历史检查仍使用原数量/页数限制。失败响应不冒充成功。前端认证判断排除“这/网络异常不代表登录失效”的否定语句，保留网络告警。

## 数字人生成链路（2026-11-11）

`POST /api/v1/production/ips/:id/jobs` 从已保存草稿建立不可变快照，按 IP 保留一个未完成任务；`GET .../jobs` 返回状态；`GET .../jobs/:job/file` 只提供已通过媒体验收的文件，并支持 Range 与 `?download=1`。

production service 的单个后台 worker 调用 `scripts/superdir_generate.py`。适配器沿用明确授权的超级编导会话读取器，独立白名单访问完整 TTS（open_cap_task，类型1006）、数字人 compose 与状态查询；原只读鉴权工具仍不允许生成。任务 JSON 在发送写请求前落盘为 submitting，保存远端编号后只轮询，提交不明不自动重发。认证 token 仅留内存，不进入快照或命令行。

实测 TTS 的 language 为 `zh` 字符串、source_type=1 为克隆音色、正常 speed=50；结果 `object.duration` 为毫秒，音频由 object.oid 获取。compose 同样传毫秒时长。成功视频下载后用 ffprobe 确认视频/音轨，并用 ffmpeg 完整解码，验收通过才标 success。任务/文件独立持久化在 `.local/production/jobs`，无需改现有 SQLite schema。字幕烧录、横屏重排、批量生产仍未实现。

选图时任务快照将原图复制为独立 `source.png`，不再使用草稿中保留的旧 avatar_id。`superdir_photo.py` 完整缩放补边至1080×1920，以临时TOS凭据上传，再通过 `model/create_photo`（ftype=3）建模。`model/info?type=5` 核对团队、状态及审核通过后，才使用返回的照片模型ID进入TTS与compose。照片提交前同样持久化 `photo_submitting`；不明结果不得重复付费提交。TOS临时凭据不落盘。此路径无数据库变更。

### 图片优先工作台与多文案批次（2026-11-12）

production.js主流程只显示上传/选图、声音、文案与生成按钮；图片必选，竖屏固定，保留已有语速和IP草稿。文案库左栏卡片直接展示完整正文及平台/来源/分类/文案 ID，不重复显示或编辑 IP 归属；选中项紫色高亮，右侧保持独立洗稿/裂变工作台。文案跨页多选最多20篇，相同图片/声音对每篇文案形成独立任务；回到主制作区后，单选正文回显在普通文案框，多选则按篇渲染独立只读文案框，不拼接正文，清空多选后恢复草稿正文。生成链路的单篇长度上限统一为5000 Unicode字符，前端计数、图片数字人批次及视频底片合成都复用同一限制；素材库仍允许保存最多20000字原文。历史成片为小卡片，在素材库页隐藏。

POST /production/ips/:id/batches接收batch_id（32位随机hex）、revision、copy_ids（空则当前草稿）。service.GenerateBatch校验图片与文案IP隔离、重复/上限、revision、在途任务；复用原generateDraft制作独立不可变图像/文案/声音快照。批次manifest原子发布前Jobs忽略带BatchID任务，防止崩溃遗留半批被收费执行；普通失败回滚新任务。worker发现任务与批次发布共享锁，发布后由原后台驱动。相同输入+批次ID返回原任务，ID相同输入不同拒绝冲突。主页面未知响应重试复用相同ID；不自动重复提交新的收费任务。本轮离线验证批次与页面多选，未执行新的收费合成；无数据库迁移。

下载状态标签独立于内容mode筛选，默认not_downloaded，切换重置page/showAll并沿用服务端download_status筛选；旧请求仍由videoRequest丢弃。前端选品展示、点击与全选均排除media.success，渲染选品栏时清理完成ID，已下载页隐藏选品栏。

## 待下载购物车（2026-11-13）

`dao.CartEntry` 以 video_id 为主键，持久化片源独立 ip_id。`service/cart` 负责加入、移出、IP 校验与事务，读取时结合下载服务已成功 ID 隐藏完成片源，保留关联供后续流程使用。加入默认继承 BenchmarkAccount.ip_id；重复加入不覆盖已有选择。限制每次写入 200 条、待下载总量 1000 条，前端每页 24 条。删除来源账号时先清关联购物车记录。

`web/cart.go` 提供 GET/POST/DELETE `/api/v1/cart`、PATCH `/api/v1/cart/ip` 和 PATCH `/api/v1/accounts/:id/ip`。账号 IP 专用接口只更新 ip_id，避免改动监控规则与 next_check_at；使用本机来源校验和现有成功/错误信封。迁移通过显式 make migrate 纳入 cart_entries，不在启动时自动迁移。

`cart.js` 管理独立购物车页面、按平台/IP显示、分页、片源IP选择和账号IP弹窗；与原 batchDownloadBtn 下载流程对接。列表与选择保存在服务端，批量调度仍由浏览器页面执行。

### 购物车下载分类调整（2026-11-13）

发现页默认请求 download_status=not_downloaded；全部视频旁的已下载页签改用 download_status=downloaded，保留IP/账号/搜索/日期/显式点赞筛选及排序，取消已下载分类的隐式视频号过万门槛。空状态提示调整筛选，复用已有播放、保存、切片和文案操作。cart.js 的“已下载”页复用 /videos?download_status=downloaded&page=N，24条服务端分页，不限制点赞门槛，不要求视频曾加入购物车。封面/播放/提取/保存复用现有媒体服务。cart_ip_id 专用条件优先使用 cart_entries.ip_id（含显式0），无购物车记录则继承来源账号IP，筛选在计数和分页前执行。待下载选品继续使用 /cart，不改变持久化模型，无新迁移。

账号范围返回必须匹配请求 account_id，否则拒绝展示。refresh 在等待 Cart.sync 后再次校验平台，避免切换平台后旧异步流程重画当前页面；账号作品页标题明确账号及未下载范围。

## 场景裂变调用端（2026-11-14，平台已发布1.0.506）

`scene.js → web/scene.go → service/scene` 使用平台外部 X-API-Key。Key存 `.local/scene/connection.json`（0600，不回显、不进Git），三张优图快照、状态及原始来源编号持久化于 `.local/scene`。现有 `/media/image` 上传取得 `data.id` 后，`ref_media_ids` 进入所选 XMLink 图片模型（默认 GPT Image 2，保留 Seedream）；GPT Image 2 请求尺寸为1024×1024，Seedream仍为1440×2560；所有返回均要求 reference_count=1。生成图完整验证后保存当前IP图片池，人工审核后以生成素材ID作为 Seedance 2.0 首帧。

收费前查询平台 `/image/capabilities`，必须明确支持ref_media_ids；结果核验reference_count。不能凭模型supports_ref_image推断路由已支持参考图。平台源码已在用户授权的openClawtoolmanage中补通，已发布1.0.506，线上握手验证通过，前端已开放生成入口；真实生成质量尚未验收。视频提交采用稳定幂等键；图片无平台幂等接口，任何失败停止后续图片、重启不自动重提不明任务。相对媒体URL解析为平台公开地址；下载不带Key且拒绝内网目的地址。图片与任务按IP隔离。

切片列表封面统一使用 `/videos/:id/media/poster`，直接取已校验本机视频第一帧，不再访问不存在的download/preview。

### XMLink Sunburst 直连生图（2026-11-18）

场景平台引擎增加精确模型 `xmlink/gpt-image-2.6-sunburst`，上游 ID 为 `gpt-image-2.6-sunburst`。使用现有 `portrait_config.json` 的 `relay_base_url` / `relay_api_key`（及对应既有环境变量），不依赖 Ark 配置，向 `/chat/completions` 传 text + 含真实参考图像素的 image_url；与 scheduler 的 `gpt-image-2`、ref_media_ids 协议分开。`/scene/capabilities?model=...` 核验该 Key 的直连模型目录，`reference_transport=image_url` 表示本地已真实验证的参考图协议，不代表上游实时生成权限或余额核验；其他模型仍使用原 scheduler 能力保护。

单张 Markdown 图片链接经既有 HTTPS/公网限制的无凭据下载器读取，SaveImage校验并入当前IP图片池，视频阶段继续复用已有Seedance路径。失败、结果未知、无图片或多图片均停止后续批次且不自动重试。2026-11-18 已一次真实图生图，返回PNG，供应方响应金额0.05；不将模型目录可见冒充生成成功。WorkBuddy认证保持独立。

## 视频口播文案裂变（2026-11-14）

### 顶部 WorkBuddy CLI 连接核验（2026-11-18）

`service/workbuddyconnection`提供进程内最近检测状态。GET `/api/v1/workbuddy/connection`只检查安装文件与读取缓存；POST `.../verify`才执行一次20秒上限的隔离临时目录、无工具/无MCP/不保存会话的glm-5v-turbo最小文本探测。并发点击共享检测，取消时终止子进程树。使用与scene相同的CLI定位及CleanEnv；不读取、复制或解密客户端凭据，不改启动配置。

仅严格收到OK才标记connected（界面为「上次检测可用」），exit0/CLI存在/桌面登录均不当认证成功；Authentication required映射auth_error，超时和其他异常单独标记error且不据此断言登录失效。接口仅返回固定脱敏说明及检测时间，不暴露原始输出。结果不跨服务重启持久化；顶部60秒GET只读状态，详情按钮手动核验，需提示该文本调用按账户规则计量；不将文字通道检测冒充生图/视频验收。
`web/copyvariant → service/copyvariant → transcript.Enqueue/Get → WorkBuddy CLI`。`/production/ips/:id/copy-variants/:video` GET读状态、POST启动，`/copies/:index` POST将指定结果存入既有IP文案池，重复正常请求复用已保存CopyID。无数据库迁移，状态和原文快照写`.local/copy-variants/<IP>-<video>.json`。同一服务串行生成，38分钟含提取总时限、CLI6分钟限制；重启显示interrupted，不自动重新发起。输入必须为成功转写正文，不以标题替代。CLI工具及MCP关闭，独立临时目录，校验框架及恰好三篇不重复有效正文。界面绑定当前IP/视频，过期异步响应不覆盖新选择。指定专家暂无可确认调用标识，按用户允许直接CLI生成。

### 场景图合成视频双入口（2026-11-14）

场景任务保留既有 `combo`（WorkBuddy CLI 首尾帧衔接），新增独立 `seedance_combo`。`POST /production/ips/:id/scenes/:job/seedance-combo` 将成功图片按原顺序逐张上传，以 XMLink Seedance 2.0 首帧生成每段5秒，再用 FFmpeg 拼接为无声 MP4；该渠道只声明首帧能力，不承诺首尾帧过渡，3张预计15秒。平台素材编号、每段任务编号、attempt 和稳定幂等键持久化，未知响应恢复复用原请求，失败停止后续收费提交，不自动切换引擎。重启将运行态改为失败待手动恢复，已知任务只轮询；平台明确拒绝的任务恢复不会重新创建收费单。

单张场景图的视频生成与生图引擎解耦：卡片可显式选择 WorkBuddy 或 Seedance 2.0。WorkBuddy 复用该条结果的本机 `AssetID` 图片并统一请求10秒视频；Seedance 复用单图 `seedance-single` 路径。WorkBuddy 在任务 JSON 记录 `video_progress` / `video_stage`，Seedance 沿用 `seedance_combo.stage`；前端仅把这些真实阶段映射成粗粒度进度，不宣称平台提供精确百分比。两种引擎各自的成片状态独立展示和重试，无数据库迁移。

成片独立保存在 `seedance_combo.mp4`，下载与完整解码通过后才成功；GET 同路径 `/file` 核对 IP、状态与文件，支持下载和 Range。媒体下载不发送平台 Key，沿用公开 HTTPS 与解析地址校验，视频上限200MB，图片上限12MB。任务扩展使用原 JSON 存储，无数据库迁移。

### IP场景视频库与页面内配置（2026-11-14）

scene/library.go 按场景、引擎及文件SHA生成稳定视频ID，复制到 `.local/scene/library/<ip>/<clip>/video.mp4`。元信息保存来源、时长、时间、显式saved标志。成功时归档；重生成前确认旧版归档成功，否则拒绝覆盖。`POST /production/ips/:id/scene-videos/import` 幂等恢复旧成片，GET列表包含待入库/已入库，POST `/:clip/save` 标记入库。文件和懒生成封面按IP校验。重复导入不重复计数，不清除入库标志，无数据库迁移。

库素材 `/:clip/production-jobs` 保存source_clip_id并使用独立库视频副本。口播视频选择器按当前IP全库展示。scene.js与scene-production.js改为section，挂载在切片配置/文案下方，展开收起，无modal遮罩；父页重绘时重挂原面板，未变轮询不重建播放器。图片批次用details折叠，完整视频用带封面的卡片展示。下方早期“窗口/同一原片”说明由本节更新。

### 场景视频关联文案生成口播（2026-11-14）

`scene-production.js` 从场景成片和裂变文案两侧进入：选择同一原片的成功视频、当前IP文案/裂变结果与音色，`POST /production/ips/:id/scenes/:job/production-jobs` 经 scene.GenerateTalk 核对IP与成片状态，再由 production.GenerateFromVideo 建立稳定请求ID的不可变任务。未入池的裂变文案先走既有 SaveCopy；服务端核对预览正文与当前文案池一致，快照保存 copy_id、source_scene_id、source_engine、source_video_id、音色和独立视频副本哈希。重试返回原快照，修改草稿/原视频不会替换已提交内容，无数据库迁移。

Python 生成器在视频源任务中先核验当前团队与音色，再进入 superdir_video。按当前公开前端的极速模型约定上传 MP4、调用 create_fast（ftype=3、fast_type=3、training_video_oid），查询分类参数type=2与返回模型子类型分别校验：create_fast(fast_type=3)真实返回type=3，兼容旧版type=2；核对模型ID、团队、状态与审核通过后复用既有全稿TTS与compose流程。返回模型ID后，在首次查询前将任务持久化为video_model_waiting，避免查询异常把已受理任务留在submitting。输入短于30秒时循环补足，规范化至1080×1920/25fps并加静音轨；界面明确说明循环与审核不确定性。按 IP、真实团队ID、视频SHA缓存模型，以文件锁串行建模；提交前持久化submitting，提交不明不会因其他文案而重复建模。状态与成片在关联窗口和生产流水线均可查看。真实视频建模/成片效果必须单独验收，静态接口分析、本地转码和模拟测试不代表云端成功。


### 生产页三入口与独立二创工作区（2026-11-17）

左侧应用导航保持原样。production.js仍使用原ProductionSession维护IP和图片数字人草稿；make/direct/slices分别为图片数字人、视频数字人与二创生产入口，copies/images/resources是全局素材库入口，返回时恢复原入口。direct 与图片制作共用素材、声音、文案卡片，素材选择使用独立的 prodPhotoSet:v<IP> 本机键；只接受并展示当前 IP 的本地上传视频，上传携带 auto_slice=0，不调度切片。已有上传视频通过弹窗选择，不渲染片源侧栏、购物车入口或全部 IP 筛选；slices 仍保留完整已下载/购物车片源列表。二创步骤状态与所选视频、素材页分别维护：1来源切片、2优选帧、3场景/视频底片、4文案裂变、5数字人合成；所选片源ID按 IP 写入本机 localStorage，再次进入优先恢复，失效时回退当前列表第一条。步骤切换只隐藏既有面板，保留输入与播放器DOM，隐藏的视频暂停播放；后台SceneWorkflow挂载不切换步骤，用户主动打开场景/合成时定位第3/5步。

第3步调用现有SceneWorkflow与场景视频库；第4步CopyVariant独立提取和入池；第5步SceneProduction复用当前IP全库底片与文案选择，最终文案只在合成任务中建立快照关联。已有底片训练音频不等于绑定最终口播文案。概览根据当前显示IP组汇总total_count/sliced_count/picked_count，优选帧数量来自当前片源真实top_frames；空列表显示0。loadSlices忽略切IP或离开切片页后的过期响应，未改变的详情不重建。前端未增加收费API调用，现有生图/视频提交仍由用户操作触发。

### 口播成片历史与删除（2026-11-15夜）

scene-production.js对当前IP场景口播任务按created_at倒序，将最新成功结果单独展示，其他终态结果置于details历史区；运行中任务独立显示，轮询保持展开与未变播放器。DELETE /production/ips/:id/jobs/:job由production.DeleteSceneJob在锁内检查IP、ID、SourceSceneID、非批次和success/failed终态，再写任务目录.deleted标记。Jobs在截取50条前排除删除记录；GenerationFile拒绝已删结果访问，GenerateFromVideo保留同ID去重并明确拒绝已删任务重试。kaipai.Sources跳过.deleted目录，防止字幕输入出现失效选项。软删除保留完整任务与文件用于追溯，不删源素材、模型缓存、数据库内容或云端资源，无数据库迁移。

### 生图多风格与双引擎组合（2026-11-16）

scene-batch.js将底图/改动/提示词/服装参考图与engines×styles展开为独立scene.Input，只有platform组合附带平台图片/视频模型。前端Promise.allSettled提交既有Start接口，保留每项受理状态和稳定ID；未全受理计划存sessionStorage，重复点击/刷新后的相同输入仅补未确认项，已全受理后释放计划。Start校验同ID的engine及outfit_ref，后端沿用独立任务文件和后台生成。组合总数最多2引擎×当前风格数，每项1至3底图；不把多种风格混入同一图片提示词。Preferences增加engines/styles数组，缺省兼容engine/style，校验非法/空集合并去重，写回首项单值兼容旧客户端；原单任务统一造型和视频链路不变。

### 下载口播自动进入文案库（2026-11-16）

production.CopyIntake复用download.DownloadedIDs的本机文件校验与transcript.Enqueue，每10秒扫描所有已下载片源（包括有效生产 IP 与 `ip_id=0` 未绑定素材），每轮最多入队1条未开始转写；ErrBusy等待下一轮，success原文直接AddCopy，error/interrupted需手动重试，不用发布标题补正文。归属 SQL 优先CartEntry（含显式0），缺记录才取BenchmarkAccount.ip_id；处理时复核当前归属。AddCopy借既有(ip_id,source_video_id)唯一索引与OnConflict去重，不覆盖已编辑正文。自动流程不搬迁历史导入记录；本次仅启用既有 `ip_id=0` 语义，无新增数据表/迁移。

GET /production/library/copy-intake按归属返回下载/已入库/等待/处理中/失败与最近错误；全局 copies/assets 列表提供归属筛选和 binding 更新。当前 IP 的 sources 导入仍使用相同归属 SQL 过滤后计数/分页。前端5秒刷新文案库，检查IP/页签/请求序号避免旧响应串页，未变列表不重建，勾选与筛选保留。关闭页面不影响后台入库，服务关闭等待后台退出。

### 合成后下载恢复（2026-11-18）

superdir_media只对官方`mno-[0-9]+.superdir.cn`允许HTTPS9020，其他既有可信域保持443/默认端口；每跳校验、原域名SNI/证书校验和无凭据媒体下载不变。video_ready阶段持久保存download_attempts/download_retry_at/download_paused，最多自动尝试5次，失败后间隔15/30/60/120秒；预算在请求前写盘，重启不清零。错误不回退到配音/合成，下载和完整解码通过后才success。

`POST /production/ips/:id/jobs/:job/retry-download`只允许当前IP未删video_ready任务，幂等创建任务目录retry-download标记，不改job.json。Python持有原job.lock后消费标记并重置下载预算，Go调度跳过尚未到期/暂停的下载任务，但有手动标记时继续。前端展示平台已合成、下载重试或暂停状态及按钮；loadJobs成功后5秒续查，失败按10/20/40/60秒退避，finally续查并用请求序号/IP校验阻止旧请求回写或恢复旧轮询。

### 数字人视频制作页布局（2026-11-16）

production.js保留既有ProductionSession、上传/生成事件及素材ID，将prodMake重排为三步编辑+右侧实时配置。updateMakeSummary从当前草稿/音色与批量文案集合派生配置摘要，不保存额外配置副本。prodResults包含原prodJobs，按全部/最近24小时/success做客户端过滤；计数来自既有当前IP任务列表（后端仍最多50条），未改变后台任务或引入虚假发布能力。筛选只隐藏卡片、暂停隐藏视频，未变数据轮询保留DOM，showTab统一隐藏结果区。CSS限定production工作区，窄屏堆叠，不改二创挂载点。

### Sunburst 图片返回兼容（2026-11-18）

XMLink Sunburst 可返回 HTTPS 或已确认的 `http://23.82.124.227:7666/media/controllers/controller-a-v2/images/evt-*` 图片对象。仅该节点/路径允许 HTTP，禁跳转、限制12MB、不发送接口密钥；macOS 本地系统 HTTP 代理启用时该节点复用系统回环代理。其他媒体仍使用 HTTPS、公开IP及逐跳校验。图片响应在任务目录留脱敏回执，下载失败不自动重新生图。

### 超级编导会话守护（2026-11-18）

自动守护仅通过`superdir_auth_check.py --session-only`核验当前会话及指定团队，不执行完整资源目录或鉴权反向测试；手动同步资源保留原完整核验。守护进程24秒上限，网络/进程异常显示检测未完成，不等同登录失效；明确4017仍单独提醒。


## 开拍成片来源与IP边界（2026-11-21）

kaipai.Sources仅扫描production/jobs/<ip>/<job>/output.mp4；同时要求job.json成功解析、state=success、ID/IP与目录一致、文件非空、无.deleted标记，且归属IP仍存在。直接上传和监控下载不再列为来源；旧文件保留。SourceFile、CreateLocalJob、CreateJob统一从该白名单取片，因此不能用旧video:/upload:键绕过页面发起字幕。旧POST /kaipai/sources/upload明确返回400并指导先走生产流水线，不读取/保存上传文件。

kaipai.js按真实IP分组成片，切换IP后隐藏select只包含该IP的源，预览、常用字幕风格和其他历史成片同步切换。选中IP的成片被移除时保持空选择，不回退其他IP。后台刷新后重绘依赖当前片源的风格与模板状态，不沿用已失效的选择。现有字幕生成任务与历史文件不删除，无数据库迁移。
