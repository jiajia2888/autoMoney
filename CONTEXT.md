# autoMoney

本文件是**领域名词表**，不是规格、不是菜单。
术语未敲定前不要往这里堆句子。新词一经拍板，立刻补一条。

| 词 | 含义 |
| --- | --- |
| 桥接 | 本机 `wx_channel`（SunnyNet）进程，默认 API `127.0.0.1:2026`，供视频号页面搜索/详情/play |
| 关键词搜索 | 桌面微信视频号内容关键词检索（不是投手网页的作者搜索） |
| independent_bridge_import | 搜索结果下载边界：用桥接详情媒体 + `/api/video/play` 独立落盘，禁止把 numeric object id 假映射成投手 exportId |
| wx_search_import | 搜索独立导入用的本机账号：`platform=local`，`platform_account_id=wx_search_import` |
| 元宝下载 | 监控账号作品经分享链走腾讯元宝解析下载；与搜索独立导入分流，不合并 |
| 关键词内容池 | 按关键词订阅积累的相关视频口播「金句段」集合；落地为绑定的生产 IP 文案库 |
| 金句段 | 口播转写按段切分后、含目标关键词的那一段（非整篇；短句精炼另议） |
| like 阈值 | 关键词池筛片用 `like_count`，默认 10000，可配置 |
