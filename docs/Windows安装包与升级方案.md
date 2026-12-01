# Windows 安装包与在线升级方案（2026-11-16）

> 进度：第1期（代码跨平台改造）已完成，`make build-windows` 可生成 `autoMoney.exe`；页面暂不 embed，安装包内附 `pages/` 目录。详见 handoff。

目标：团队 Windows 电脑双击安装 `autoMoney-Setup-x.y.z.exe`，开机即用，有新版自动提示升级。不再部署服务器；每台电脑一份本地数据。

## 现状核对（本机实测）

| 项 | 结果 | 处理 |
|---|---|---|
| Go 后端交叉编译 Windows | 失败：4 个文件用了 Unix 进程组（`Setpgid`/`syscall.Kill`）：benchmark/python.go、transcript/python.go、download/download.go、yuanbao/login.go | 抽成 `procgroup_unix.go` / `procgroup_windows.go`（Windows 用 Job Object 结束整棵进程树） |
| SQLite 驱动 | `mattn/go-sqlite3` 需 CGO，Windows 交叉编译不可用 | 换纯 Go 驱动 `glebarez/sqlite`（GORM 兼容，同一个 db 文件格式），或在 Windows 构建机上开 CGO |
| 页面 | 运行时读 `../HxTechPages` | `go:embed` 打进 exe |
| 数据/配置路径 | 相对路径 `../.local`、`../.venv/bin/python` | 改为 `%LOCALAPPDATA%\autoMoney\`（数据）+ 安装目录（程序/运行时），config 可覆盖 |
| ffmpeg/ffprobe | 写死 `/opt/homebrew/bin`（bgm.go、scene/combo.go、workbuddy_clean_wm.py） | 统一一个 `tools.Bin("ffmpeg")`：先找安装目录自带，再 PATH |
| WorkBuddy CLI | 写死 `/Applications/WorkBuddy.app/...`（copyvariant/cli.go、frames/workbuddy.go、scene/workbuddy.go） | 增加 Windows 安装路径探测 + 设置页可手填；**需在 Windows 上确认实际路径** |
| 超级编导登录态 | 读 `~/Library/Application Support/超级编导/.../leveldb` | Windows 对应 `%APPDATA%\超级编导\...`；**需在 Windows 上确认** |
| 本地字幕字体 | 依赖 macOS 系统字体 | 安装包自带可商用字体（如思源黑体/思源宋体） |
| 抖音/小红书采集 | Playwright `channel="chrome"` | 要求电脑装 Chrome，或安装包自带 Chromium（+~150MB） |
| 开机自启 | macOS LaunchAgent（local_service.py） | Windows 用安装器写「启动」项/计划任务；托盘图标退出/重启 |

## 安装包组成

- `autoMoney.exe`：后端 + 内嵌页面 + 托盘；启动后自动打开 `http://127.0.0.1:9010`。
- `runtime\python\`：Windows 官方嵌入式 Python + 预装依赖（requirements 锁版本）。
- `runtime\bin\`：ffmpeg、ffprobe、whisper-cli（Windows 版）。
- `fonts\`、`scripts\`、`vendor\media-crawler`（含 LICENSE）。
- 安装器：Inno Setup，装到当前用户目录（不需管理员权限）。预计 400–600MB。

## 升级机制

1. 启动时及每 6 小时读取版本清单 `latest.json`（版本号、下载地址、SHA256、Ed25519 签名、更新说明）。
2. 有新版：页面顶部提示「新版本 x.y.z · 更新内容 · 立即升级」。用户点了才下载。
3. 下载后校验 SHA256 + 签名（公钥写死在程序里，防止被换包）。
4. 等没有运行中的生成/采集任务 → 备份 `monitor.db` → 静默运行新安装包 → 新版启动后**显式执行迁移**（保持项目「启动不 AutoMigrate」规则，迁移由升级步骤执行，失败回滚到备份并保留旧版）。
5. 发布：GitHub Actions `windows-latest` 构建 + 签名 + 上传 Release；版本清单放在团队可访问的地址。

## 必须先确认的事项

1. **一台可测试的 Windows 电脑**：本机是 Mac，只能交叉编译，无法验证 超级编导/WorkBuddy 路径、Playwright、托盘与安装器。
2. 团队 Windows 上是否已装 **超级编导、WorkBuddy** Windows 客户端，并各自登录。
3. **升级包放哪里**：GitHub 私有仓库 Release（每台需令牌，不推荐）/ 公开 Release / 阿里云 OSS 等自有地址。
4. **代码签名证书**：没有的话 Windows 安装时会弹 SmartScreen「未知发布者」，可点「仍要运行」。
5. **授权**：`vendor/media-crawler` 是非商业学习许可，分发给团队前需确认授权。
6. 数据是否需要多台电脑共享（当前方案每台独立；共享需另有服务器/MySQL）。

## 分期

1. 跨平台改造（Mac 上可完成并回归）：进程树、纯 Go SQLite、embed、数据目录、工具路径统一、字体自带。产出可交叉编译的 `autoMoney.exe`。
2. 打包与升级：Python/ffmpeg 运行时、Inno Setup、托盘、更新器 + 签名、CI 构建。
3. Windows 实机验收：超级编导/WorkBuddy 路径、采集登录、一条免费字幕成片、升级回滚演练。

## 0.1.1 安装写入修复（2026-11-16）

用户在 Windows 0.1.0 安装阶段遇到 `runtime/python/vcruntime140_1.dll` 无法打开写入。Mac 上校验打包文件与 Python 官方 ZIP 逐字节一致，3297 个文件不存在大小写路径冲突。无法仅凭截图确定文件占用、权限或安全软件原因。

NSIS 改为每次在 `%LOCALAPPDATA%\Programs\autoMoney\versions` 下分配独立目录（含版本号），重装同版本也不覆盖旧目录中的 DLL；不再从注册表复用旧 InstallDir。数据目录 `%LOCALAPPDATA%\autoMoney` 保持不变。仅成功解压且显式迁移成功后更新快捷方式及注册表；失败中止。旧版本目录暂保留，避免误删仍被进程使用的文件；后续需实现安全回收。Windows 实机安装结果尚待用户验证，构建成功不代表该故障已在实机消失。
# 当前发布方式（2026-11-17）

用户已决定每次完整安装包升级，统一脚本在同级扬帆者仓库 `ManageAppUpdates.sh`。请优先阅读 [整包升级发布操作](整包升级发布操作.md)。下文保留历史方案；实际安装器为 NSIS、页面附在 pages/，不是已完成的 Inno Setup / embed。公开升级地址需部署验证后才可使用。
