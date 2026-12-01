package kaipai

import (
	"automoney/dao"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func pipelineSourceFixture(t *testing.T, s *Service, ip uint64, id, state string, metadataIP uint64) {
	t.Helper()
	dir := filepath.Join(filepath.Dir(s.ProdRoot), "jobs", fmt.Sprint(ip), id)
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "output.mp4"), []byte("test media"), 0600); err != nil {
		t.Fatal(err)
	}
	b, _ := json.Marshal(map[string]any{"id": id, "ip_id": metadataIP, "state": state, "title": "流水线成片"})
	if err := os.WriteFile(filepath.Join(dir, "job.json"), b, 0600); err != nil {
		t.Fatal(err)
	}
}
func TestSourcesOnlyCompletedPipelineWithExistingIP(t *testing.T) {
	root := t.TempDir()
	db, e := dao.OpenLocal("", filepath.Join(root, "db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	for _, ip := range []dao.ProductionIP{{ID: 1, Name: "IP甲"}, {ID: 2, Name: "IP乙"}} {
		if e = db.Create(&ip).Error; e != nil {
			t.Fatal(e)
		}
	}
	s := &Service{DB: db, Root: filepath.Join(root, "kaipai"), ProdRoot: filepath.Join(root, "production", "images")}
	pipelineSourceFixture(t, s, 1, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "success", 1)
	pipelineSourceFixture(t, s, 2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "success", 2)
	pipelineSourceFixture(t, s, 1, "cccccccccccccccccccccccccccccccc", "running", 1)
	pipelineSourceFixture(t, s, 1, "dddddddddddddddddddddddddddddddd", "failed", 1)
	pipelineSourceFixture(t, s, 1, "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", "success", 2)
	pipelineSourceFixture(t, s, 999, "ffffffffffffffffffffffffffffffff", "success", 999)
	if e = os.MkdirAll(s.uploadsDir(), 0700); e != nil {
		t.Fatal(e)
	}
	os.WriteFile(filepath.Join(s.uploadsDir(), "old-upload.mp4"), []byte("old upload"), 0600)
	rows, e := s.Sources(t.Context())
	if e != nil {
		t.Fatal(e)
	}
	if len(rows) != 2 {
		t.Fatalf("only two completed pipeline videos should be selectable, got %+v", rows)
	}
	for _, r := range rows {
		if r.Kind != "production" || r.IPID == 0 || r.IPName == "" {
			t.Fatalf("missing production/IP identity: %+v", r)
		}
	}
	for _, key := range []string{"upload:old-upload.mp4", "video:1", "prod:1/cccccccccccccccccccccccccccccccc", "prod:1/eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", "prod:999/ffffffffffffffffffffffffffffffff"} {
		if _, e := s.SourceFile(t.Context(), key); e == nil {
			t.Fatalf("non-pipeline source served: %s", key)
		}
	}
}

func TestNonPipelineKeysCannotCreateSubtitleJobs(t *testing.T) {
	root := t.TempDir()
	s := &Service{Root: root}
	os.MkdirAll(s.uploadsDir(), 0700)
	os.WriteFile(filepath.Join(s.uploadsDir(), "old.mp4"), []byte("test media"), 0600)
	for _, key := range []string{"upload:old.mp4", "video:1"} {
		if _, err := s.CreateJob(t.Context(), key, "test-task", nil, nil); err == nil {
			t.Fatalf("paid task accepted %s", key)
		}
		if _, err := s.CreateLocalJob(t.Context(), key, "jianjie_huangbai", "", nil); err == nil {
			t.Fatalf("local task accepted %s", key)
		}
	}
	if len(s.ListJobs()) != 0 {
		t.Fatal("invalid input created jobs")
	}
}
