package kaipai

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestJobFileRestoresConventionalOutputPathAfterRestart(t *testing.T) {
	root := t.TempDir()
	jobID := "loc-restart-test"
	out := filepath.Join(root, "jobs", jobID, "output.mp4")
	if err := os.MkdirAll(filepath.Dir(out), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(out, []byte("video"), 0o600); err != nil {
		t.Fatal(err)
	}
	jobs, err := json.Marshal([]Job{{ID: jobID, Status: "success"}})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "jobs.json"), jobs, 0o600); err != nil {
		t.Fatal(err)
	}

	s := &Service{Root: root}
	got, err := s.JobFile(jobID)
	if err != nil {
		t.Fatalf("JobFile() after restart: %v", err)
	}
	if got != out {
		t.Fatalf("JobFile() = %q, want %q", got, out)
	}
}
