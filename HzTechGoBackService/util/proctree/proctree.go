// Package proctree starts helper processes (Python, ffmpeg…) so that cancelling
// the context stops the whole child tree, on both Unix and Windows.
package proctree

import "os/exec"

// Group makes cmd's cancellation terminate the process and all its children.
// On Windows it also keeps console helpers from opening a window.
func Group(cmd *exec.Cmd) {
	group(cmd)
	cmd.Cancel = func() error {
		if cmd.Process == nil {
			return nil
		}
		return killTree(cmd.Process.Pid)
	}
}
