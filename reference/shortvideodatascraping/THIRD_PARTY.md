# 第三方来源

## 小红书浏览器适配参考

- 上游：[xpzouying/xiaohongshu-mcp](https://github.com/xpzouying/xiaohongshu-mcp)
- 2026-11-10 核对提交：`3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9`
- 根许可证：[Apache-2.0](https://github.com/xpzouying/xiaohongshu-mcp/blob/3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9/LICENSE)
- 参考范围：`xiaohongshu/search.go`、`user_profile.go`、`feed_detail.go`、`login.go`、`types.go`、`comment_feed.go` 的浏览器交互入口、页面状态字段、评论数据结构及评论/回复操作入口。发布请求字段另经本机真实网页拦截核对；随后用户授权的真实发送被平台以 `-9042` 拒绝，提示需要绑定手机号，没有发布成功。
- 本工程自行实现 Python/Playwright 适配层；未打包上游 Go 服务、签名代码或可执行文件。研究快照保存在忽略目录 `.cache/xhs-upstream`。
- 可选运行依赖 `playwright==1.64.1`，在 `requirements-xhs.txt` 锁定；浏览器二进制由 Playwright 单独安装，或显式使用本机 Chrome/Edge。
- 私信适配独立核对了真实网页 `/chat` 的会话、历史及发送组件（2026-11-10，`index.22e3e207`、`IM.bcead334`）。工程仅调用登录页面已经加载的官方 SDK，不打包网页资源、序列化协议、签名或加密实现。研究资源仅保存在忽略目录 `.cache/xhs-chat-assets`；测试使用自行编写的本地页面。
- 真实平台访问与接口测试的边界见 [小红书模块开发与验收](docs/小红书模块开发与验收.md)。

## wx_channel

- 上游：https://github.com/nobiyou/wx_channel
- 适配发布版本：v5.7.14
- 核对源码版本：182ef7bb40c607a1a8ebd13149747ad996dd6130
- 许可证：[上游根目录 MIT LICENSE](https://github.com/nobiyou/wx_channel/blob/182ef7bb40c607a1a8ebd13149747ad996dd6130/LICENSE)
- 使用方式：通过 HTTP API 集成；本工程不复制微信协议、签名或解密实现，不包含上游可执行程序。
- 已核对接口：节点状态、作品搜索、博主查询及作品列表、作品详情、一级评论及回复、解密播放流。下载使用 `/api/video/play`，并非不存在的 `/api/download`。
- Windows 发布文件 SHA256：`39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d`。

根目录许可证不表示上游所有依赖已经完成许可证审查，若打包分发上游二进制，应继续核对其依赖和声明。

## B 站适配参考

`app/bilibili/` 的端点、参数和 WBI 公共签名算法参考 [Evil0ctal/Douyin_TikTok_Download_API](https://github.com/Evil0ctal/Douyin_TikTok_Download_API/tree/3c045e11aecd58ab076562f1246931b9dd5d909b/src/dtk/platforms/bilibili)，固定提交 `3c045e11aecd58ab076562f1246931b9dd5d909b`，根许可证 Apache-2.0。对应 [WBI 源码](https://github.com/Evil0ctal/Douyin_TikTok_Download_API/blob/3c045e11aecd58ab076562f1246931b9dd5d909b/src/dtk/signing/native/wbi.py) 的混排表、编码约定及其公开测试向量在本工程的精简客户端中适配；账号池、分页持久化、任务租约、管理 API 与界面由本工程实现。保留原始 [LICENSE](docs/third-party/bilibili-reference/LICENSE) 和 [NOTICE](docs/third-party/bilibili-reference/NOTICE)，未打包上游完整服务或执行文件。

二维码本地渲染使用 `qrcode==8.2`（BSD 许可），锁定在 `requirements-bilibili.txt`。本版使用 SVG 输出，无需 Pillow。真实验证边界见 [B站模块开发与验收](docs/B站模块开发与验收.md)。

## 通用 Python 依赖

抖音模块使用 `requirements-douyin.txt` 锁定 Playwright，驱动用户本机浏览器并监听官网正常响应。未引入第三方抖音爬虫、签名算法或官方站点资源副本。账号与调度结构沿用本工程现有平台模块；接口探测依据和验收边界见 `docs/抖音模块开发与验收.md`。

运行时使用 FastAPI、Uvicorn、HTTPX、SQLAlchemy、cryptography 和 psycopg；测试使用 pytest、pytest-asyncio 和 Playwright。版本锁定在 requirements 文件中。上述包的许可证声明以各自发行包的 LICENSE / NOTICE 为准，本工程不将上游许可证改写为自身许可证。

## 易起量网页扫码验证

按用户要求核对本机 `yiqiliang` 项目的加热平台与视频号助手登录流程、只读搜索及作品/评论列表请求。`app/web_login_probe.py` 是独立验证实现，不依赖或修改易起量的 Django、Redis、Celery 及生产环境，不读取原项目现存账号 Cookie。

可选工具依赖 `qrcode==8.2`、`pypng==0.20220715.0`，在本地生成二维码，锁定在 `requirements-probe.txt`。验证结果与复用范围见 `docs/易起量登录态复用核对.md`。

## 微信官方前端协议核对

`scripts/probe_client_protocol.py` 可下载固定文件名的官方公开前端资源到忽略目录 `.cache/client-protocol`，记录原始 SHA256 并核对接口映射。`scripts/check_client_envelope.cjs` 在本机读取该文件的类代码，以模拟原生回调验证其控制流，不分发官方前端文件，不包含微信原生协议或签名实现。来源、版本、实测边界见 `docs/视频号客户端脱离可行性研究.md`；该资源不继承上游 `wx_channel` 的 MIT 许可证。

`scripts/build_protocol_observer.py` 仅在本机生成 `wx_channel` 的临时诊断副本，使用与固定源码完全匹配的内嵌 `api_client.js`，保持资源长度并校验资源外字节一致，不修改官方原文件或微信程序。诊断副本及其上游代码仍遵循 `wx_channel` MIT 许可证；本工程不提交该二进制。新增观察代码位于 `scripts/client_protocol_observer.js`，复现与结果见上述研究文档。

`scripts/build_comment_bridge.py` 在相同固定版本上生成长期运行的评论桥接副本，只扩展内嵌 API JS，保留上游原生部分及官方原文件。扩展代码为 `bridge/client_comments.js`，调用运行时微信官方 SDK，不打包微信 SDK、认证材料或微信原生协议实现。评论服务使用单独锁定的 `websockets` 依赖，见 `requirements-comment-bridge.txt`；该包保留其自身许可证。生成的上游派生程序仍应保留 wx_channel MIT 声明。

## 快手浏览器适配

本模块复用本项目已有的任务、账号与界面结构，自行实现 Playwright 网页响应观察。仅核对 [MediaCrawler 快手客户端](https://github.com/NanmiCoder/MediaCrawler/blob/main/media_platform/kuaishou/client.py) 和 [登录适配](https://github.com/NanmiCoder/MediaCrawler/blob/main/media_platform/kuaishou/login.py) 中的公开接口名称与数据字段；未集成该项目或复制其采集源码。该上游根许可证为 [NON-COMMERCIAL LEARNING LICENSE](https://github.com/NanmiCoder/MediaCrawler/blob/main/LICENSE)，不视为本工程的可分发依赖。可选运行依赖 `playwright==1.64.1` 在 `requirements-kuaishou.txt` 锁定；真实访问和验证边界见 [快手模块开发与验收](docs/快手模块开发与验收.md)。
