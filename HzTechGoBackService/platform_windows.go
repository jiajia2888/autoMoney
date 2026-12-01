//go:build windows

package main

import (
	"os/exec"
	"syscall"
)

const detachedProcess = 0x00000008

// hideConsole hides the console window of the installed app. Child console
// tools (python, ffmpeg) share this hidden console, so none of them flash.
func hideConsole() {
	h, _, _ := syscall.NewLazyDLL("kernel32.dll").NewProc("GetConsoleWindow").Call()
	if h != 0 {
		syscall.NewLazyDLL("user32.dll").NewProc("ShowWindow").Call(h, 0)
	}
}

func openBrowser(url string) {
	_ = exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
}

// launchInstaller runs the NSIS installer silently, detached so it outlives us.
func launchInstaller(path string) error {
	cmd := exec.Command(path, "/S", "/UPDATE")
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: detachedProcess | syscall.CREATE_NEW_PROCESS_GROUP}
	return cmd.Start()
}
