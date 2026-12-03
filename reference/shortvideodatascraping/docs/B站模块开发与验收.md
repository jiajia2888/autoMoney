# B 站模块开发与验收

开发日期：2026-11-10，Asia/Shanghai。

## 使用方法

双击根目录 `启动B站工作台.cmd`，或执行：

```powershell
.\start_bilibili.ps1
# 仅限单平台调试：.\start_bilibili.ps1 -Standalone -Port 8771
```

访问 [http://127.0.0.1:8765/bilibili](http://127.0.0.1:8765/bilibili)。默认启动或复用统一主服务，安装五个平台完整依赖；顶部可以切换平台。B 站采集和扫码本身不依赖微信、代理证书或浏览器。默认安装[本机登录插件](本机浏览器登录插件.md)，在账号池填写名称并点击“保存并获取 Cookie”，在客户自己的浏览器完成 B 站登录后自动加密保存。仍保留哔哩哔哩 App 扫码入口；支持 Cookie 请求头、浏览器 Cookie JSON 和 Playwright storage-state JSON 导入。

主服务 `app.main:create_app` 统一提供 `/bilibili`、`/api/bilibili` 与 B 站执行器。独立服务 `app.bilibili.server:create_app` 保留给 `-Standalone` 调试，仅调度 B 站。日常使用只需一个主服务。

默认复用 `data/channels.db` 和 `data/.secret.key`；所有新表均使用 `bili_` 前缀，视频文件位于 `data/bili-media/`。沿用 `CHANNELS_DATA_DIR`、`DATABASE_URL`、`CHANNELS_SECRET_KEY`、`CHANNELS_ADMIN_TOKEN`、`CHANNELS_ALLOWED_HOSTS`、`CHANNELS_INLINE_WORKER`。备份和迁移需同时保留数据库与密钥。配置令牌后，点击页面右上角“访问令牌”输入，令牌只保留在当前标签页的会话存储，并与其他平台共用；同一标签页切换平台无需重复输入。

## 功能与数据范围

- 关键词搜索：分页读取公开视频列表，依次保存详情、评论与回复。
- UP 主：支持数字 UID、`space.bilibili.com/<UID>` 和 `/upload/video` 主页。
- 指定视频：支持 BV、AV、完整视频链接、分享文本和 `b23.tv` 短链接。短链接每次跳转均校验官方域名。
- 视频信息：BV/AV、标题、简介、作者、发布时间、时长、封面、播放、点赞、投币、收藏、分享、弹幕数量、评论数和分 P 清单。未返回的计数保留为空；本版不采集弹幕正文或口播转写。
- 评论：一级评论和楼中楼逐页入库，保留评论 ID、根评论 ID、父评论 ID、用户、正文、图片、点赞与时间。每条视频的评论上限包含回复；设为 0 时仅采集视频元数据。
- 下载：按当前登录会话取得媒体地址，保存可播放的单文件 MP4。指定链接的 `p=` 决定分 P，其他入口保存第 1 P；不批量下载全部分 P。返回 DASH、多段、试看或不满足 MP4 校验时记录“部分完成”，保留视频信息及评论。单文件上限 2GB，保存大小与 SHA256，不保证所有视频/画质都提供单文件格式。多次保存不同分 P 时，内容库的下载入口指向最近一次保存的文件。
- 按任务、视频或文本筛选内容和导出 CSV；支持 UTF-8 BOM 与公式文本转义，单次上限 10 万条。长数字 ID 在 API 中为字符串，Excel 导入 CSV 时需选择文本列。

“完成”表示已处理当前会话可见范围或达到任务上限，不表示全站全量。视频/评论发布、点赞、关注等对外写操作不在本模块中。

## 队列与凭据

Cookie 以 Fernet 加密，API、CSV 和日志不返回 Cookie、扫码轮询密钥或媒体签名 URL。二维码有效期 180 秒，关闭弹窗会取消并释放账号。账号检测绑定平台 UID；重复会话/重复身份被拒绝，已有条目不能静默切换到不同用户。

任务首次执行后固定到该账号。账号租约、任务租约和条件更新阻止同一账号并发执行；过期响应不会覆盖后来进度。每一步在事务中同时保存数据、关联和检查点，重启可以续跑。请求间隔默认 5 秒（范围 3–60 秒）；当前执行器顺序处理任务，尚未做大规模吞吐压测。

暂停会保留正在返回的一页。普通网络错误退避重试，每个步骤最多 3 次，之后可手动重试。登录失效或风险限制会将账号标记为待登录/受限并等待人工重新登录、检测；不自动更换账号。评论请求先检查实际登录身份，防止游客少量热评被当成全量。游标重复、楼中楼空转、评论关闭和下载失败会明确标记边界或部分完成。终态部分完成任务可通过新建任务补采。

## API

所有修改请求需 `X-Requested-With: channels-console`；若配置管理令牌，另加 `Authorization: Bearer <令牌>`。独立服务也校验 Origin 并禁止跨站修改。

| 接口 | 用途 |
| --- | --- |
| `GET /api/bilibili/overview` | 汇总 |
| `GET/POST /api/bilibili/accounts` | 账号列表/创建 |
| `PATCH /api/bilibili/accounts/{id}` | 修改、启停、导入 Cookie |
| `POST /api/bilibili/accounts/{id}/check` | 检测登录态与 UID |
| `POST /api/bilibili/accounts/{id}/login` | 生成本地渲染的扫码图 |
| `GET /api/bilibili/logins/{id}` | 轮询扫码进度 |
| `POST /api/bilibili/logins/{id}/cancel` | 取消扫码 |
| `GET/POST /api/bilibili/tasks` | 查询/创建任务 |
| `GET /api/bilibili/tasks/{id}` | 任务与运行记录 |
| `POST /api/bilibili/tasks/{id}/{pause,resume,retry}` | 任务控制 |
| `GET /api/bilibili/content/{videos,comments}` | 数据，支持 `q/task_id/video_id/offset/limit` |
| `GET /api/bilibili/export/{videos,comments}` | CSV，使用相同筛选参数 |
| `GET /api/bilibili/videos/{BV}/file` | 已保存视频文件 |

创建示例：

```json
{"kind":"keyword","target":"科技","max_videos":20,"max_comments":100,"replies":true,"download":false}
```

## 已执行验证

2026-11-10，本机使用真实接口、游客会话只读验证：

| 项目 | 结果 |
| --- | --- |
| 指定 BV 视频详情 | 成功取得 BV、标题、简介与分 P |
| 关键词“科技”第一页 | 成功取得公开视频 BV 列表 |
| UID `2` 作品第一页 | 首次成功取得 20 条 BV；后续复测返回 `-352` 风险限制，稳定性待登录后验证 |
| 生成扫码二维码 | 成功取得登录 URL 与轮询密钥；证据文件只记录是否存在 |
| 真实账号扫码完成 | 尚待用户扫码 |
| 登录后的完整评论/楼中楼分页 | 尚待真实账号验收 |
| 真实视频文件保存 | 尚待真实账号验收 |

额外读取了示例视频的播放信息，平台返回单文件 MP4，声明大小约 98.6MB。只读探测使用 20MB 临时上限，在下载正文前停止，未验证该文件完整落盘；产品默认上限仍为 2GB。

可复现命令 `python scripts/bilibili_probe.py`，输出到忽略目录 `test-results/bilibili/live-probe.json`。该探测不创建账号，不保存扫码密钥，不修改平台内容。

隔离验证：`python -m pytest tests/test_bilibili.py -q`，32 项通过，覆盖凭据保护、UID 绑定、扫码成功与取消、限额、去重、暂停恢复、失效租约、互斥、风险等待、重试、下载路径边界、MP4 检查、评论关闭、重复游标、WBI 固定向量与编码。`python tests/bilibili_browser_smoke.py` 使用模拟平台与临时库，通过账号表单、二维码、任务创建、暂停恢复、记录、结果、CSV 与 390px 手机布局；已渲染检查截图，不等同于真实平台登录联调。此轮全项目测试 220 项通过，含其他并行模块；后续新增测试可能改变总数。

## 上游参考

以 [Evil0ctal/Douyin_TikTok_Download_API](https://github.com/Evil0ctal/Douyin_TikTok_Download_API/tree/3c045e11aecd58ab076562f1246931b9dd5d909b/src/dtk/platforms/bilibili) 提交 `3c045e11aecd58ab076562f1246931b9dd5d909b` 的 B 站端点、参数定义和 [WBI 算法/编码](https://github.com/Evil0ctal/Douyin_TikTok_Download_API/blob/3c045e11aecd58ab076562f1246931b9dd5d909b/src/dtk/signing/native/wbi.py) 为技术参考，自行实现本工程的 HTTP 客户端、任务层与界面。上游根许可证为 Apache-2.0；保留的 LICENSE/NOTICE 见 `docs/third-party/bilibili-reference/`。本工程没有依赖或打包整个上游服务。

本模块调用 B 站网页使用的接口，平台变更可能需要更新适配层。接口字段已做固定响应测试并进行上述真实只读验证，不据此承诺可采集所有稿件或评论。
