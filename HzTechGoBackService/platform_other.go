//go:build !windows

package main

import (
	"errors"
	"os/exec"
)

func hideConsole() {}

func openBrowser(url string) { _ = exec.Command("open", url).Start() }

func launchInstaller(string) error { return errors.New("仅 Windows 安装版支持自动升级") }
