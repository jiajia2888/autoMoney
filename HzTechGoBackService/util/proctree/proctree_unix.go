//go:build !windows

package proctree

import (
	"os/exec"
	"syscall"
)

func group(cmd *exec.Cmd) { cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true} }

func killTree(pid int) error { return syscall.Kill(-pid, syscall.SIGTERM) }
