@echo off
setlocal
chcp 65001 >nul
title Jiliu Browser Helper Setup
set "JILIU_SETUP_FILE=%~f0"
powershell.exe -NoLogo -NoProfile -STA -Command "$setupText=[IO.File]::ReadAllText($env:JILIU_SETUP_FILE,[Text.Encoding]::UTF8); & ([scriptblock]::Create(($setupText -split '# JILIU_POWERSHELL_START\r?\n',2)[1]))"
if errorlevel 1 pause
exit /b
# JILIU_POWERSHELL_START
__HELPER_SCRIPT__
