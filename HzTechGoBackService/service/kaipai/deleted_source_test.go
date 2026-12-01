package kaipai

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

func TestDeletedProductionResultExcludedFromSources(t *testing.T) {
	root := t.TempDir()
	s := &Service{Root: filepath.Join(root, "kaipai"), ProdRoot: filepath.Join(root, "production", "images")}
	dir := filepath.Join(root, "production", "jobs", "1", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
	os.MkdirAll(dir, 0700)
	os.WriteFile(filepath.Join(dir, "output.mp4"), []byte("test media"), 0600)
	os.WriteFile(filepath.Join(dir, "job.json"), []byte(`{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","ip_id":1,"state":"success"}`), 0600)
	before, err := s.Sources(context.Background())
	if err != nil || len(before) != 1 {
		t.Fatal(before, err)
	}
	os.WriteFile(filepath.Join(dir, ".deleted"), []byte("deleted"), 0600)
	after, err := s.Sources(context.Background())
	if err != nil || len(after) != 0 {
		t.Fatal("deleted result is selectable", after, err)
	}
}
