; autoMoney Windows installer (built on macOS with Homebrew makensis).
;   makensis -DVERSION=0.1.0 -DSTAGE=<staging dir> -DOUTFILE=<setup.exe> autoMoney.nsi
; Per-user install (no admin). Program files: %LOCALAPPDATA%\Programs\autoMoney.
; User data stays in %LOCALAPPDATA%\autoMoney and is never removed by install,
; upgrade or uninstall. Silent mode (/S) is used by the in-app updater.

Unicode true
SetCompressor lzma
SetCompressorDictSize 32

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"

!define APP "autoMoney"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\autoMoney"

Name "${APP} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP}\versions\${VERSION}"
RequestExecutionLevel user
ShowInstDetails show
BrandingText "${APP} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP} 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "ProductVersion" "${VERSION}"

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\autoMoney.exe"
!define MUI_FINISHPAGE_RUN_TEXT "立即打开 autoMoney"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  ; Every attempt gets a fresh directory, including repair/reinstall of one version.
  ; Never overwrite DLLs that a surviving old Python process may still have loaded.
  CreateDirectory "$LOCALAPPDATA\Programs\${APP}\versions"
  ClearErrors
  GetTempFileName $0 "$LOCALAPPDATA\Programs\${APP}\versions"
  IfErrors 0 +4
    MessageBox MB_ICONSTOP "无法创建程序目录，请检查磁盘空间和目录写入权限。"
    SetErrorLevel 2
    Abort
  Delete "$0"
  StrCpy $INSTDIR "$0-${VERSION}"
FunctionEnd

Function StopRunningApp
  ; The updater quits the app itself; this covers manual reinstall over a running copy.
  nsExec::Exec 'taskkill /IM autoMoney.exe'
  Sleep 2000
  nsExec::Exec 'taskkill /IM autoMoney.exe /F'
  Sleep 500
FunctionEnd

Section "autoMoney" SecMain
  SectionIn RO
  Call StopRunningApp
  SetOutPath "$INSTDIR"
  ; A failed extraction must never continue as a successful installation.
  SetOverwrite on
  ClearErrors
  File /r "${STAGE}\*.*"
  IfErrors 0 extract_ok
    MessageBox MB_ICONSTOP "程序文件写入失败，安装已停止。请检查磁盘空间及安全软件拦截记录后重试。"
    SetErrorLevel 2
    Abort
  extract_ok:

  DetailPrint "初始化/更新数据库结构…"
  nsExec::ExecToLog '"$INSTDIR\autoMoney.exe" -migrate'
  Pop $0
  ${If} $0 != 0
    IfSilent +2
    MessageBox MB_ICONSTOP "数据库结构更新失败（代码 $0），安装已停止。数据保留在 %LOCALAPPDATA%\autoMoney。"
    SetErrorLevel 3
    Abort
  ${EndIf}

  CreateShortCut "$SMPROGRAMS\autoMoney.lnk" "$INSTDIR\autoMoney.exe"
  CreateShortCut "$DESKTOP\autoMoney.lnk" "$INSTDIR\autoMoney.exe"

  WriteRegStr HKCU "Software\${APP}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\${APP}" "Version" "${VERSION}"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "${APP}"
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $1 $2 $3
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" "$1"

  ; Silent install = in-app upgrade: reopen the app when done.
  IfSilent 0 +2
  Exec '"$INSTDIR\autoMoney.exe"'
SectionEnd

Section "Uninstall"
  nsExec::Exec 'taskkill /IM autoMoney.exe /F'
  Sleep 500
  Delete "$SMPROGRAMS\autoMoney.lnk"
  Delete "$DESKTOP\autoMoney.lnk"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${UNINST_KEY}"
  DeleteRegKey HKCU "Software\${APP}"
  ; %LOCALAPPDATA%\autoMoney (database, logins, downloads) is intentionally kept.
SectionEnd
