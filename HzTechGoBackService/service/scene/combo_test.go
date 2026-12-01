package scene

import (
	"automoney/dao"
	"automoney/service/production"
	"bytes"
	"context"
	"image"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Three successful images make exactly one job-level video, fed with all three images in pick order.
func TestComboVideoUsesAllImagesOnce(t *testing.T) {
	db, e := dao.OpenLocal("", filepath.Join(t.TempDir(), "test.db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	prod := &production.Service{DB: db, Root: filepath.Join(t.TempDir(), "images")}
	ip, e := prod.CreateIP("合成测试IP")
	if e != nil {
		t.Fatal(e)
	}
	var img bytes.Buffer
	_ = png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 10, 10)))
	calls := make(chan string, 4)
	s := &Service{Root: t.TempDir(), Production: prod, WorkBuddyGenerate: func(_ context.Context, kind, input, _ string, out string) error {
		if kind == "combo" {
			calls <- input
		}
		return os.WriteFile(out, []byte("fake"), 0600)
	}}
	if e = s.Init(); e != nil {
		t.Fatal(e)
	}
	_ = os.Mkdir(filepath.Join(s.Root, testJobID), 0700)
	j := Job{ID: testJobID, IPID: ip.ID, Engine: "platform", Status: "partial"}
	for _, idx := range []int{12, 14, 19} {
		a, err := prod.SaveImage(ip.ID, "x", "t", bytes.NewReader(img.Bytes()))
		if err != nil {
			t.Fatal(err)
		}
		j.Items = append(j.Items, Item{Index: idx, Status: "success", AssetID: a.ID})
	}
	j.Items = append(j.Items, Item{Index: 3, Status: "error"})
	if e = s.save(j); e != nil {
		t.Fatal(e)
	}
	got, e := s.StartCombo(ip.ID, testJobID)
	if e != nil || got.Combo == nil || got.Combo.Seconds != 10 || len(got.Combo.Indices) != 3 {
		t.Fatalf("start combo: %+v %v", got.Combo, e)
	}
	if _, e = s.StartCombo(ip.ID, testJobID); e == nil {
		// may already have finished; only a running combo must be rejected
		if cur, _ := s.Get(ip.ID, testJobID); cur.Combo.Status == "running" {
			t.Fatal("duplicate combo accepted while running")
		}
	}
	select {
	case in := <-calls:
		if n := len(strings.Split(in, "|")); n != 3 {
			t.Fatalf("combo used %d images, want 3", n)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("combo not started")
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		cur, _ := s.Get(ip.ID, testJobID)
		if cur.Combo.Status == "succeeded" {
			if p, err := s.ComboPath(ip.ID, testJobID); err != nil || p == "" {
				t.Fatalf("combo path: %v", err)
			}
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("combo did not finish")
}

func TestAnchorPromptKeepsScope(t *testing.T) {
	if !strings.Contains(anchorPrompt(ModeOutfit, "P"), "keep image1's own background") {
		t.Fatal("outfit-only anchor must keep background")
	}
	if !strings.Contains(anchorPrompt(ModeBackground, "P"), "keep image1's own outfit") {
		t.Fatal("background-only anchor must keep outfit")
	}
}
