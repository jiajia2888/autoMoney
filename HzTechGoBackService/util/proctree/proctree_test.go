//go:build !windows

package proctree

import (
	"context"
	"os/exec"
	"testing"
	"time"
)

func TestCancelStopsChildTree(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	// The shell's background child would outlive a plain Process.Kill.
	cmd := exec.CommandContext(ctx, "sh", "-c", "sleep 30 & echo $!; wait")
	Group(cmd)
	out, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Start(); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 32)
	n, _ := out.Read(buf)
	child := string(buf[:n])
	cancel()
	_ = cmd.Wait()
	time.Sleep(200 * time.Millisecond)
	if exec.Command("kill", "-0", child[:len(child)-1]).Run() == nil {
		t.Fatal("child survived cancellation")
	}
}
