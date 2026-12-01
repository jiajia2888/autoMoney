package workbuddy

import (
	"os"
	"path/filepath"
	"testing"
)

func TestEnvOverrideWinsAndMissingFilesSkipped(t *testing.T) {
	dir := t.TempDir()
	node, entry := filepath.Join(dir, "node"), filepath.Join(dir, "cli.mjs")
	os.WriteFile(node, nil, 0700)
	os.WriteFile(entry, nil, 0600)
	t.Setenv("WORKBUDDY_NODE", filepath.Join(dir, "missing"))
	t.Setenv("WB_EXPERT_NODE", node)
	t.Setenv("WORKBUDDY_CLI_ENTRY", entry)
	n, e := Find()
	if n != node || e != entry {
		t.Fatal(n, e)
	}
	if first([]string{"", dir, entry}) != entry {
		t.Fatal("directory accepted as a file")
	}
}

func TestOwnFullCLIPreferredOverLite(t *testing.T) {
	t.Setenv("WORKBUDDY_CLI_ENTRY", "")
	t.Setenv("WB_EXPERT_CLI_ENTRY", "")
	repo := t.TempDir()
	svc := filepath.Join(repo, "svc")
	full := filepath.Join(repo, ".local", "runtime", "workbuddy", fullEntry)
	os.MkdirAll(filepath.Dir(full), 0700)
	os.MkdirAll(svc, 0700)
	os.WriteFile(full, nil, 0700)
	wd, _ := os.Getwd()
	defer os.Chdir(wd)
	os.Chdir(svc)
	_, e := Find()
	got, _ := filepath.EvalSymlinks(e)
	want, _ := filepath.EvalSymlinks(full)
	if got != want {
		t.Fatal(e)
	}
}
