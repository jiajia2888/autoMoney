package scene

import (
	"context"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// The real failure: deepseek wrote "<｜DSML｜function_calls>…" as text, ImageGen never ran.
const dsmlLeak = `{"type":"assistant","message":{"content":[{"type":"text","text":"<｜DSML｜function_calls><｜DSML｜invoke name=\"ImageGen\"><｜DSML｜parameter name=\"image1\" string=\"true\">C:\\Users\\EDY\\4.jpg"}]}}
{"type":"result","subtype":"success","result":"<｜DSML｜function_calls><｜DSML｜invoke name=\"ImageGen\">"}`

const realCall = `{"type":"assistant","message":{"content":[{"type":"tool_use","id":"c1","name":"ImageGen","input":{"prompt":"x"}}]}}
{"type":"result","subtype":"success","result":"done"}`

func TestToolWasCalled(t *testing.T) {
	if toolWasCalled(dsmlLeak, "ImageGen") {
		t.Fatal("DSML text must not count as a tool call")
	}
	if !toolWasCalled(realCall, "ImageGen") {
		t.Fatal("real tool_use not detected")
	}
	if toolWasCalled(realCall, "VideoGen") {
		t.Fatal("wrong tool name matched")
	}
}

func TestSlashPathsKeepsPrompt(t *testing.T) {
	abs, _ := filepath.Abs("x.jpg")
	got := slashPaths(map[string]any{"image1": abs, "prompt": abs, "seconds": 10})
	if got["image1"] != filepath.ToSlash(abs) || got["prompt"] != abs || got["seconds"] != 10 {
		t.Fatalf("unexpected %#v", got)
	}
}

// fakeCLI acts as node: leaks DSML for deepseek, makes a real call for any other model.
func fakeCLI(t *testing.T, leakAll bool) string {
	if runtime.GOOS == "windows" {
		t.Skip("shell fake")
	}
	dir := t.TempDir()
	log := filepath.Join(dir, "models.log")
	leakCond := `[ "$model" = "deepseek-v4.1-flash" ]`
	if leakAll {
		leakCond = "true"
	}
	script := "#!/bin/sh\nmodel=default\nwhile [ $# -gt 0 ]; do [ \"$1\" = --model ] && model=$2; shift; done\n" +
		"echo \"$model\" >> " + log + "\ncat >/dev/null\n" +
		"if " + leakCond + "; then cat <<'EOF'\n" + dsmlLeak + "\nEOF\nelse cat <<'EOF'\n" + realCall + "\nEOF\nfi\n"
	node := filepath.Join(dir, "node")
	entry := filepath.Join(dir, "entry.mjs")
	if err := os.WriteFile(node, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	_ = os.WriteFile(entry, nil, 0o644)
	t.Setenv("WORKBUDDY_NODE", node)
	t.Setenv("WORKBUDDY_CLI_ENTRY", entry)
	return log
}

func TestRunToolCLIRetriesOnlyWhenToolNeverRan(t *testing.T) {
	log := fakeCLI(t, false)
	out, err := runToolCLI(context.Background(), cliRun{Tools: "NoDefer(ImageGen)", MaxTurns: 2, Stream: true}, "ImageGen", map[string]any{"prompt": "p"})
	if err != nil || !toolWasCalled(out, "ImageGen") {
		t.Fatalf("expected fallback success, err=%v out=%s", err, out)
	}
	models, _ := os.ReadFile(log)
	if got := strings.Fields(string(models)); len(got) != 2 || got[0] != "deepseek-v4.1-flash" || got[1] != "glm-5.3-flash" {
		t.Fatalf("models tried: %v", got)
	}
}

func TestRunToolCLIClearErrorWhenAllModelsLeak(t *testing.T) {
	log := fakeCLI(t, true)
	_, err := runToolCLI(context.Background(), cliRun{Tools: "NoDefer(ImageGen)", MaxTurns: 2, Stream: true}, "ImageGen", map[string]any{"prompt": "p"})
	if err == nil || strings.Contains(err.Error(), "DSML") || !strings.Contains(err.Error(), "未消耗") {
		t.Fatalf("unexpected err: %v", err)
	}
	models, _ := os.ReadFile(log)
	if n := len(strings.Fields(string(models))); n != len(toolDispatchModels) {
		t.Fatalf("tried %d models", n)
	}
}

func TestGenToolEnvEnablesRequestedTools(t *testing.T) {
	if got := strings.Join(genToolEnv("NoDefer(ImageGen)"), ","); got != "CODEBUDDY_IMAGE_GEN_ENABLED=1" {
		t.Fatal(got)
	}
	if got := strings.Join(genToolEnv("ToolSearch,DeferExecuteTool,VideoGen"), ","); got != "CODEBUDDY_VIDEO_GEN_ENABLED=1" {
		t.Fatal(got)
	}
	if len(genToolEnv("NoDefer(ViewImage)")) != 0 {
		t.Fatal("unexpected env for ViewImage")
	}
}
