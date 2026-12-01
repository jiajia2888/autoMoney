package scene

import (
	"os"
	"path/filepath"
	"testing"
)

func TestDeleteSelectionPersistentAndScoped(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	id := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	j := Job{ID: id, IPID: 4, Status: "failed", Items: []Item{{Index: 1, Status: "failed"}, {Index: 2, Status: "success", AssetID: 42}}}
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	asset := filepath.Join(s.Root, "original.jpg")
	if err := os.WriteFile(asset, []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := s.DeleteSelection(5, id, 1); err == nil {
		t.Fatal("cross-IP deletion allowed")
	}
	if err := s.DeleteSelection(4, id, 3); err == nil {
		t.Fatal("missing item deletion allowed")
	}
	for i := 0; i < 2; i++ {
		if err := s.DeleteSelection(4, id, 1); err != nil {
			t.Fatal(err)
		}
	}
	// A stale background job save must not restore a deleted selection.
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	restarted := &Service{Root: s.Root}
	got, err := restarted.Get(4, id)
	if err != nil {
		t.Fatal(err)
	}
	if !got.Items[0].SelectionDeleted || got.Items[1].SelectionDeleted || got.Items[1].AssetID != 42 {
		t.Fatalf("unexpected items: %+v", got.Items)
	}
	if b, err := os.ReadFile(asset); err != nil || string(b) != "keep" {
		t.Fatal("asset changed")
	}
	jobs, err := restarted.List(4)
	if err != nil || len(jobs) != 1 || !jobs[0].Items[0].SelectionDeleted {
		t.Fatal("list lost deletion")
	}
}

func TestDeleteSelectionBlocksActiveOrUncertain(t *testing.T) {
	for _, status := range []string{"queued", "submitting", "running", "pending", "unknown"} {
		for _, field := range []string{"job", "image", "video", "combo", "seedance", "motion"} {
			t.Run(status+"/"+field, func(t *testing.T) {
				s := &Service{Root: t.TempDir()}
				id := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
				j := Job{ID: id, IPID: 4, Status: "success", Items: []Item{{Index: 1, Status: "success"}}}
				switch field {
				case "job":
					j.Status = status
				case "image":
					j.Items[0].Status = status
				case "video":
					j.Items[0].VideoStatus = status
				case "combo":
					j.Combo = &Combo{Status: status}
				case "seedance":
					j.SeedanceCombo = &SeedanceCombo{}
					j.SeedanceCombo.Status = status
				case "motion":
					j.Motion = &Motion{}
					j.Motion.Status = status
				}
				if err := s.save(j); err != nil {
					t.Fatal(err)
				}
				if err := s.DeleteSelection(4, id, 1); err == nil {
					t.Fatal("unsafe deletion allowed")
				}
			})
		}
	}
}
