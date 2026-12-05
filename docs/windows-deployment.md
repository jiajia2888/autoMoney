# Windows 本地部署

本工作区部署地址为 http://127.0.0.1:9011 ，9010 已有的桌面版服务保持运行。
数据库、日志和专用登录态分别保存在本仓库 `.local` 下，不复用其他安装的凭据。

在仓库根目录使用 PowerShell：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows_service.ps1 -Action Start
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows_service.ps1 -Action Status
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows_service.ps1 -Action Stop
```

当前用户登录 Windows 后自动启动由启动文件夹中的 `autoMoney-workspace.lnk` 提供：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows_service.ps1 -Action InstallAutostart
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows_service.ps1 -Action UninstallAutostart
```

这是当前用户的后台进程，未安装系统级 Windows Service；关闭网页不影响运行。
日志为 `.local/logs/service.out.log` 和 `service.err.log`。登录平台需在网页中自行扫码。

本机 Go 1.25.5 与 Zig 0.13.0 编译器位于忽略目录 `.local/tools`；Python 虚拟环境为 `.venv`。
重新构建时先停止本工作区服务，再执行：

```powershell
$env:CGO_ENABLED = '1'
$env:CC = "$PWD\.local\tools\zig-cc.cmd"
$env:GOPROXY = 'https://goproxy.cn,direct'
Push-Location HzTechGoBackService
& ../.local/tools/go/bin/go.exe build -o bin/autoMoney.exe .
# 仅在首次部署或更新需要表结构时显式迁移：
& ./bin/autoMoney.exe -migrate
Pop-Location
```

本机配置在忽略文件 `HzTechGoBackService/config.json`，Python 指向 `../.venv/Scripts/python.exe`。
元宝登录优先使用 Playwright Chromium；Windows 未安装该浏览器时使用本机官方 Chrome 的独立会话。
口播转写还需要另行安装 whisper-cli 和本地模型；服务启动不代表转写或平台采集已验证。
