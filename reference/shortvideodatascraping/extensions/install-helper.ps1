# This source is embedded in the downloaded UTF-8 CMD; no execution-policy change is needed.
$ErrorActionPreference = 'Stop'
$downloadUrl = '__DOWNLOAD_URL__'
$workbenchUrl = '__WORKBENCH_URL__'
$requestedBrowser = '__BROWSER__'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
[Console]::OutputEncoding = [Text.Encoding]::UTF8

try {
    Write-Host '正在下载并解压登录插件，请稍候。完成后会显示中文安装引导。'
    $setupRoot = Join-Path $env:LOCALAPPDATA 'Jiliu\browser-helper'
    $setupDir = Join-Path $setupRoot ([guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $setupDir -Force | Out-Null
    $setupZip = Join-Path $setupDir 'helper.zip'
    Invoke-WebRequest -UseBasicParsing -Uri $downloadUrl -OutFile $setupZip -TimeoutSec 60
    Expand-Archive -LiteralPath $setupZip -DestinationPath $setupDir
    $extensionDir = Join-Path $setupDir 'jiliu-cookie-helper'
    if (-not (Test-Path -LiteralPath (Join-Path $extensionDir 'manifest.json'))) {
        throw '下载包缺少 manifest.json，请从工作台重新下载。'
    }

    $browserRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) | Where-Object { $_ }
    $browsers = @()
    foreach ($choice in @(
        @{Key='edge'; Name='Microsoft Edge'; Relative='Microsoft\Edge\Application\msedge.exe'; Page='edge://extensions/'},
        @{Key='chrome'; Name='Google Chrome'; Relative='Google\Chrome\Application\chrome.exe'; Page='chrome://extensions/'}
    )) {
        $paths = @($browserRoots | ForEach-Object { Join-Path $_ $choice.Relative })
        $exe = $paths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if ($exe) { $browsers += [pscustomobject]@{Key=$choice.Key; Name=$choice.Name; Exe=$exe; Page=$choice.Page} }
    }

    # A wizard owns one visible page at a time. Going back preserves the selected browser.
    if (-not $browsers.Count) {
        $browsers = @(
            [pscustomobject]@{Key='edge'; Name='Microsoft Edge'; Exe=$null; Page='edge://extensions/'},
            [pscustomobject]@{Key='chrome'; Name='Google Chrome'; Exe=$null; Page='chrome://extensions/'}
        )
    }
    $wizard = @{ Index = 0 }
    $ink = [Drawing.Color]::FromArgb(23, 59, 49)
    $muted = [Drawing.Color]::FromArgb(107, 126, 115)
    $accent = [Drawing.Color]::FromArgb(22, 121, 99)
    $line = [Drawing.Color]::FromArgb(221, 230, 219)
    $form = New-Object System.Windows.Forms.Form
    $form.Text = '集流 · 登录插件安装向导'
    $form.ClientSize = New-Object System.Drawing.Size(700, 540)
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.StartPosition = 'CenterScreen'
    $form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    $form.ForeColor = $ink
    $form.BackColor = [Drawing.Color]::FromArgb(245, 248, 244)

    function Add-WizardLabel($Parent, [string]$Text, [int]$Left, [int]$Top, [int]$Width, [int]$Height = 28) {
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Location = New-Object System.Drawing.Point($Left, $Top)
        $label.Size = New-Object System.Drawing.Size($Width, $Height)
        $Parent.Controls.Add($label)
        return $label
    }
    function Add-WizardButton($Parent, [string]$Text, [int]$Left, [int]$Top, [int]$Width, [bool]$Primary = $false) {
        $button = New-Object System.Windows.Forms.Button
        $button.Text = $Text
        $button.Location = New-Object System.Drawing.Point($Left, $Top)
        $button.Size = New-Object System.Drawing.Size($Width, 40)
        $button.FlatStyle = 'Flat'
        $button.FlatAppearance.BorderColor = $line
        $button.BackColor = [Drawing.Color]::White
        $button.Cursor = [Windows.Forms.Cursors]::Hand
        if ($Primary) {
            $button.BackColor = $accent
            $button.ForeColor = [Drawing.Color]::White
            $button.FlatAppearance.BorderSize = 0
        }
        $Parent.Controls.Add($button)
        return $button
    }
    $brand = Add-WizardLabel $form '集流  /  登录插件' 24 24 420 30
    $brand.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 13, [Drawing.FontStyle]::Bold)
    $browserBadge = Add-WizardLabel $form '' 24 59 460 24
    $browserBadge.ForeColor = $muted
    $stepCounter = Add-WizardLabel $form '' 530 30 146 28
    $stepCounter.TextAlign = 'MiddleRight'
    $stepCounter.ForeColor = $muted
    $track = New-Object System.Windows.Forms.Panel
    $track.Location = New-Object System.Drawing.Point(24, 90)
    $track.Size = New-Object System.Drawing.Size(652, 4)
    $track.BackColor = $line
    $form.Controls.Add($track)
    $progress = New-Object System.Windows.Forms.Panel
    $progress.BackColor = $accent
    $progress.Height = 4
    $track.Controls.Add($progress)

    $titles = @('先选择一个浏览器', '打开扩展管理页', '开启开发者模式', '加载插件文件夹', '回到工作台，确认连接')
    $descriptions = @(
        '以后在哪个浏览器使用工作台，就把插件安装到哪里。',
        '复制安装页地址，在浏览器的地址栏粘贴并打开。',
        '在刚才打开的扩展管理页，找到“开发者模式”并开启。',
        '点击“加载已解压的扩展程序”，选择已准备好的文件夹。',
        '打开工作台，点击左下角“登录插件”，检测是否已连接。'
    )
    $nextLabels = @('下一步', '已打开，下一步', '已开启，下一步', '已加载，下一步', '完成引导')
    $pages = @()
    for ($i = 0; $i -lt $titles.Count; $i++) {
        $page = New-Object System.Windows.Forms.Panel
        $page.Name = 'WizardPage' + $i
        $page.Location = New-Object System.Drawing.Point(24, 112)
        $page.Size = New-Object System.Drawing.Size(652, 296)
        $page.BackColor = [Drawing.Color]::White
        $page.Visible = $false
        $form.Controls.Add($page)
        $title = Add-WizardLabel $page $titles[$i] 24 23 604 35
        $title.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 17, [Drawing.FontStyle]::Bold)
        $description = Add-WizardLabel $page $descriptions[$i] 24 69 604 46
        $description.ForeColor = $muted
        $pages += $page
    }

    $browserSelect = New-Object System.Windows.Forms.ComboBox
    $browserSelect.Location = New-Object System.Drawing.Point(24, 132)
    $browserSelect.Size = New-Object System.Drawing.Size(360, 32)
    $browserSelect.DropDownStyle = 'DropDownList'
    foreach ($browser in $browsers) { $null = $browserSelect.Items.Add($browser.Name) }
    $pages[0].Controls.Add($browserSelect)
    $browserHint = Add-WizardLabel $pages[0] 'Edge 与 Chrome 需要分别安装。请选择常用的那一个。' 24 190 604 55
    $browserHint.ForeColor = $muted
    if (-not $browsers[0].Exe) { $browserHint.Text = '未找到浏览器程序。仍可继续，稍后按提示手动打开所选浏览器。' }

    $pageAddress = Add-WizardLabel $pages[1] '' 24 123 604 35
    $pageAddress.Font = New-Object System.Drawing.Font('Consolas', 16)
    $pageAddress.ForeColor = $accent
    $pageButton = Add-WizardButton $pages[1] '复制地址并打开浏览器' 24 172 300 $true
    $keys = Add-WizardLabel $pages[1] '在浏览器按  Ctrl+L  →  Ctrl+V  →  Enter' 24 231 604 36
    $keys.ForeColor = $muted

    $toggleExample = New-Object System.Windows.Forms.Panel
    $toggleExample.Location = New-Object System.Drawing.Point(24, 126)
    $toggleExample.Size = New-Object System.Drawing.Size(604, 67)
    $toggleExample.BackColor = [Drawing.Color]::FromArgb(235, 243, 233)
    $pages[2].Controls.Add($toggleExample)
    $null = Add-WizardLabel $toggleExample '开发者模式' 18 22 360 28
    $toggleOn = Add-WizardLabel $toggleExample '●  开启' 478 22 105 28
    $toggleOn.ForeColor = $accent
    $toggleOn.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10, [Drawing.FontStyle]::Bold)
    $toggleHint = Add-WizardLabel $pages[2] '这是开关的示意，请在浏览器扩展页操作。' 24 217 604 42
    $toggleHint.ForeColor = $muted

    $copyButton = Add-WizardButton $pages[3] '复制插件文件夹路径' 24 118 280 $true
    $folder = New-Object System.Windows.Forms.TextBox
    $folder.Text = $extensionDir
    $folder.ReadOnly = $true
    $folder.Multiline = $true
    $folder.ScrollBars = 'Vertical'
    $folder.Location = New-Object System.Drawing.Point(24, 170)
    $folder.Size = New-Object System.Drawing.Size(604, 55)
    $folder.BackColor = [Drawing.Color]::FromArgb(245, 248, 244)
    $pages[3].Controls.Add($folder)
    $folderHint = Add-WizardLabel $pages[3] '在文件夹窗口的地址栏粘贴路径，按 Enter，再点“选择文件夹”。' 24 238 604 40
    $folderHint.ForeColor = $muted

    $returnButton = Add-WizardButton $pages[4] '打开工作台，检测连接' 24 122 300 $true
    $finishHint = Add-WizardLabel $pages[4] '看到“登录插件已连接”即可开始使用。原来的工作台标签页需要刷新。' 24 183 604 50
    $finishHint.ForeColor = $muted
    $keepHint = Add-WizardLabel $pages[4] '请保留插件文件夹；关闭向导不会影响已加载的插件。' 24 247 604 32
    $keepHint.ForeColor = $muted

    $status = Add-WizardLabel $form '' 24 421 652 44
    $status.ForeColor = $muted
    $backButton = Add-WizardButton $form '上一步' 354 478 112
    $nextButton = Add-WizardButton $form '下一步' 478 478 198 $true
    $form.AcceptButton = $nextButton

    function Show-WizardPage {
        $form.SuspendLayout()
        foreach ($page in $pages) { $page.Visible = $false }
        $pages[$wizard.Index].Visible = $true
        $selected = $browsers[$browserSelect.SelectedIndex]
        $browserBadge.Text = '安装到 ' + $selected.Name
        $pageAddress.Text = $selected.Page
        $pageButton.Text = '复制地址并打开 ' + $selected.Name.Replace('Microsoft ', '').Replace('Google ', '')
        $stepCounter.Text = '第 ' + ($wizard.Index + 1) + ' 步 / 共 ' + $pages.Count + ' 步'
        $progress.Width = [int]($track.Width * ($wizard.Index + 1) / $pages.Count)
        $backButton.Visible = $wizard.Index -gt 0
        $nextButton.Text = $nextLabels[$wizard.Index]
        $status.Text = if ($wizard.Index -eq 0) { '文件已准备好。按提示完成当前一步即可。' } else { '' }
        $form.ResumeLayout()
        $focus = @($browserSelect, $pageButton, $nextButton, $copyButton, $returnButton)[$wizard.Index]
        $null = $focus.Focus()
    }
    $browserSelect.add_SelectedIndexChanged({ Show-WizardPage })
    $selectedIndex = 0
    for ($i = 0; $i -lt $browsers.Count; $i++) {
        if ($browsers[$i].Key -eq $requestedBrowser) { $selectedIndex = $i; break }
    }
    $browserSelect.SelectedIndex = $selectedIndex
    $backButton.add_Click({
        if ($wizard.Index -gt 0) { $wizard.Index--; Show-WizardPage }
    })
    $nextButton.add_Click({
        if ($wizard.Index -lt $pages.Count - 1) { $wizard.Index++; Show-WizardPage }
        else { $form.Close() }
    })
    $pageButton.add_Click({
        $selected = $browsers[$browserSelect.SelectedIndex]
        try { [Windows.Forms.Clipboard]::SetText($selected.Page) }
        catch { $status.Text = '复制失败，请在浏览器地址栏输入：' + $selected.Page; return }
        try {
            if ($selected.Exe) {
                # Other apps cannot reliably open internal browser URLs. The compact landing page
                # reminds the user to paste the copied address without showing the entire tutorial.
                Start-Process -FilePath $selected.Exe -ArgumentList @('--new-window', ($workbenchUrl + '/browser-extension/?browser=' + $selected.Key + '&step=load'))
            }
            $status.Text = '地址已复制。在 ' + $selected.Name + ' 中按 Ctrl+L、Ctrl+V、Enter。'
        } catch { $status.Text = '地址已复制，请手动打开 ' + $selected.Name + '，在地址栏粘贴。' }
    })
    $copyButton.add_Click({
        try {
            [Windows.Forms.Clipboard]::SetText($extensionDir)
            $status.Text = '路径已复制。粘贴到选择文件夹窗口的地址栏，再选择此文件夹。'
        } catch {
            $null = $folder.Focus()
            $folder.SelectAll()
            $status.Text = '路径已选中，请按 Ctrl+C 复制。'
        }
    })
    $returnButton.add_Click({
        $selected = $browsers[$browserSelect.SelectedIndex]
        try {
            if ($selected.Exe) {
                Start-Process -FilePath $selected.Exe -ArgumentList @('--new-window', ($workbenchUrl + '/xhs#accounts'))
                $status.Text = '请在工作台查看插件连接状态。尚未连接时，可返回上一步检查。'
            } else {
                [Windows.Forms.Clipboard]::SetText($workbenchUrl + '/xhs#accounts')
                $status.Text = '工作台地址已复制。请在 ' + $selected.Name + ' 地址栏粘贴打开。'
            }
        } catch { $status.Text = '请在 ' + $selected.Name + ' 打开工作台：' + $workbenchUrl }
    })
    $form.add_Shown({ Show-WizardPage })
    Write-Host '文件已就绪，请在安装向导中继续操作。'
    $null = $form.ShowDialog()
    $form.Dispose()
} catch {
    $message = '准备插件失败：' + $_.Exception.Message + "`r`n请从工作台重试，或下载 ZIP 手动解压安装。"
    Write-Host $message
    $null = [Windows.Forms.MessageBox]::Show($message, '集流 · 安装引导', 'OK', 'Error')
    exit 1
}
