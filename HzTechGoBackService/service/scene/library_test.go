package scene

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestLibraryPreservesVersionsAndExplicitSave(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	dir := filepath.Join(s.Root, testJobID)
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	p := filepath.Join(dir, "combo_clean.mp4")
	if err := os.WriteFile(p, []byte("version one"), 0600); err != nil {
		t.Fatal(err)
	}
	j := Job{ID: testJobID, IPID: 1, VideoID: 3027, Combo: &Combo{Status: "succeeded", Seconds: 10, StartedAt: time.Now()}}
	if err := s.archiveVideoLocked(j, "workbuddy"); err != nil {
		t.Fatal(err)
	}
	if err := s.archiveVideoLocked(j, "workbuddy"); err != nil {
		t.Fatal(err)
	}
	one, err := s.Library(1)
	if err != nil || len(one) != 1 || one[0].Saved {
		t.Fatalf("duplicate/import state: %+v %v", one, err)
	}
	firstID := one[0].ID
	if _, err = s.SaveLibraryVideo(1, firstID); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(p, []byte("version two"), 0600); err != nil {
		t.Fatal(err)
	}
	if err = s.archiveVideoLocked(j, "workbuddy"); err != nil {
		t.Fatal(err)
	}
	list, err := s.Library(1)
	if err != nil || len(list) != 2 {
		t.Fatal("regeneration overwrote history", list, err)
	}
	first, file, err := s.LibraryVideo(1, firstID)
	if err != nil || !first.Saved {
		t.Fatal("save flag lost", err)
	}
	b, err := os.ReadFile(file)
	if err != nil || string(b) != "version one" {
		t.Fatal("original version changed", err)
	}
	if _, _, err = s.LibraryVideo(2, firstID); err == nil {
		t.Fatal("cross-IP access allowed")
	}
	if _, err = s.SaveLibraryVideo(2, firstID); err == nil {
		t.Fatal("cross-IP save allowed")
	}
	if _, _, err = s.LibraryVideo(1, "../bad"); err == nil {
		t.Fatal("unsafe library path")
	}
	j.Combo.Status = "failed"
	if err = s.archiveVideoLocked(j, "workbuddy"); err != nil {
		t.Fatal(err)
	}
	list, _ = s.Library(1)
	if len(list) != 2 {
		t.Fatal("failed attempt counted as success")
	}
}
