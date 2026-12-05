// Package workbuddy locates the locally installed WorkBuddy (CodeBuddy) CLI and
// the node runtime that runs it. WORKBUDDY_NODE / WORKBUDDY_CLI_ENTRY override.
package workbuddy

import (
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

const liteEntry = "cli/dist/codebuddy-lite-wb.mjs"

// fullEntry is the complete @tencent-ai/codebuddy-code npm package inside
// autoMoney's own runtime dir. The WorkBuddy app's built-in Lite entry cannot
// decrypt the desktop login ("Authentication required"), so the full package
// is preferred; Lite stays only as a last resort.
var fullEntry = filepath.Join("node_modules", "@tencent-ai", "codebuddy-code", "bin", "codebuddy")

// CleanEnv matches autoMoney's standalone scene calls; managed host settings
// must not leak into an unrelated CLI process.
func CleanEnv() []string {
	var out []string
	for _, kv := range os.Environ() {
		name, _, _ := strings.Cut(kv, "=")
		up := strings.ToUpper(name)
		if strings.HasSuffix(up, "_PROXY") || strings.HasPrefix(up, "CODEBUDDY_") || strings.HasPrefix(up, "WORKBUDDY_") || name == "SERVER__PORT" || name == "editor_sdk_port" || name == "ACC_PRODUCT_CONFIG_V2" {
			continue
		}
		out = append(out, kv)
	}
	return out
}

// Find returns the node binary and CLI entry; either is "" when not installed.
// autoMoney only uses the WorkBuddy app's own CLI (not other products' runtimes);
// node comes from autoMoney's bundled runtime when packaged, else the system.
func Find() (node, entry string) {
	nodes, entries := candidates()
	return first(nodes), first(entries)
}

func candidates() (nodes, entries []string) {
	home, _ := os.UserHomeDir()
	nodes = []string{os.Getenv("WORKBUDDY_NODE"), os.Getenv("WB_EXPERT_NODE")}
	entries = []string{os.Getenv("WORKBUDDY_CLI_ENTRY"), os.Getenv("WB_EXPERT_CLI_ENTRY")}
	if exe, err := os.Executable(); err == nil {
		dir := filepath.Dir(exe)
		bundled := filepath.Join(dir, "runtime", "node", "node")
		if runtime.GOOS == "windows" {
			bundled += ".exe"
		}
		nodes = append(nodes, bundled)
		// Packaged: <app>/runtime/workbuddy. Dev binary in HzTechGoBackService/bin.
		entries = append(entries, filepath.Join(dir, "runtime", "workbuddy", fullEntry), filepath.Join(dir, "..", "..", ".local", "runtime", "workbuddy", fullEntry))
	}
	// Dev (go run / make run from HzTechGoBackService): repo/.local/runtime/workbuddy.
	if wd, err := os.Getwd(); err == nil {
		entries = append(entries, filepath.Join(wd, "..", ".local", "runtime", "workbuddy", fullEntry))
	}
	if runtime.GOOS == "windows" {
		// Electron apps install per-user under %LOCALAPPDATA%\Programs by default,
		// per-machine under %ProgramFiles% / %ProgramW6432%. Some machines use a
		// non-C: "Program Files" (e.g. D:\Program Files\WorkBuddy).
		local, pf, pf64 := os.Getenv("LOCALAPPDATA"), os.Getenv("ProgramFiles"), os.Getenv("ProgramW6432")
		bases := []string{filepath.Join(local, "Programs", "WorkBuddy"), filepath.Join(pf, "WorkBuddy"), filepath.Join(pf64, "WorkBuddy")}
		for _, drive := range []string{`C:\`, `D:\`, `E:\`} {
			bases = append(bases, filepath.Join(drive, "Program Files", "WorkBuddy"), filepath.Join(drive, "Program Files (x86)", "WorkBuddy"))
		}
		seen := map[string]bool{}
		for _, base := range bases {
			if base == "" || seen[base] {
				continue
			}
			seen[base] = true
			entries = append(entries, filepath.Join(base, "resources", "app.asar.unpacked", filepath.FromSlash(liteEntry)))
			// WorkBuddy ships a Node binary under %USERPROFILE%\.workbuddy\binaries\node\versions\<ver>\node.exe
		}
		if home != "" {
			if vers, err := filepath.Glob(filepath.Join(home, ".workbuddy", "binaries", "node", "versions", "*", "node.exe")); err == nil {
				nodes = append(nodes, vers...)
			}
		}
	} else {
		nodes = append(nodes, filepath.Join(home, ".nvm/versions/node/v22.19.0/bin/node"))
		entries = append(entries, "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/"+liteEntry)
	}
	if p, err := exec.LookPath("node"); err == nil {
		nodes = append(nodes, p)
	}
	return nodes, entries
}

func first(paths []string) string {
	for _, p := range paths {
		if p == "" {
			continue
		}
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			return p
		}
	}
	return ""
}
