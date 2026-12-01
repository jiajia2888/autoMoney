package scene

import (
	"automoney/dao"
	"automoney/service/frames"
	"automoney/service/production"
	"bytes"
	"context"
	"image"
	"image/png"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestMotionPlanFitsModelLengths(t *testing.T) {
	cases := []struct {
		d    float64
		seg  int
		want []float64
	}{
		{15.6, 10, []float64{10, 5}},       // 0.6 s tail dropped
		{15.6, 5, []float64{5, 5, 5}},      // fallback plan
		{33, 10, []float64{10, 10, 10, 3}}, // 3 s tail kept
		{4, 10, []float64{4}},              // short clip is one piece
		{500, 10, make([]float64, 12)},     // capped at 120 s
	}
	for _, c := range cases {
		got := motionPlan(c.d, c.seg)
		if c.d == 500 {
			if len(got) != 12 {
				t.Fatalf("cap: %v", got)
			}
			continue
		}
		if !reflect.DeepEqual(got, c.want) {
			t.Fatalf("plan(%v,%d)=%v want %v", c.d, c.seg, got, c.want)
		}
	}
}

// Motion transfer uses the job's original video plus one chosen look, lands in the
// library as engine "motion", and resumes instead of restarting after a failure.
func TestMotionUsesOriginalVideoAndChosenLook(t *testing.T) {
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
	ip, e := prod.CreateIP("动作迁移IP")
	if e != nil {
		t.Fatal(e)
	}
	var img bytes.Buffer
	_ = png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 10, 10)))
	src := filepath.Join(t.TempDir(), "orig.mp4")
	_ = os.WriteFile(src, []byte("orig"), 0600)
	calls := make(chan string, 2)
	s := &Service{Root: t.TempDir(), Production: prod,
		Frames: &frames.Service{Prepare: func(_ context.Context, id uint64) (string, error) {
			if id != 77 {
				t.Errorf("wrong source video %d", id)
			}
			return src, nil
		}},
		WorkBuddyGenerate: func(_ context.Context, kind, input, _ string, out string) error {
			if kind == "motion" {
				calls <- input
			}
			return os.WriteFile(out, []byte("fake-motion"), 0600)
		}}
	if e = s.Init(); e != nil {
		t.Fatal(e)
	}
	_ = os.Mkdir(filepath.Join(s.Root, testJobID), 0700)
	j := Job{ID: testJobID, IPID: ip.ID, VideoID: 77, Status: "success"}
	var lookFile string
	for _, idx := range []int{6, 17} {
		a, err := prod.SaveImage(ip.ID, "x", "t", bytes.NewReader(img.Bytes()))
		if err != nil {
			t.Fatal(err)
		}
		if idx == 17 {
			lookFile, _ = prod.ImageFile(a.ID)
		}
		j.Items = append(j.Items, Item{Index: idx, Status: "success", AssetID: a.ID})
	}
	if e = s.save(j); e != nil {
		t.Fatal(e)
	}
	if _, e = s.StartMotion(ip.ID, testJobID, 99); e == nil {
		t.Fatal("unknown look accepted")
	}
	got, e := s.StartMotion(ip.ID, testJobID, 17)
	if e != nil || got.Motion == nil || got.Motion.LookIndex != 17 || got.Motion.Status != "running" {
		t.Fatalf("start: %+v %v", got.Motion, e)
	}
	select {
	case in := <-calls:
		if in != src+"|"+lookFile {
			t.Fatalf("motion input %q", in)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("motion not started")
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if cur, _ := s.Get(ip.ID, testJobID); cur.Motion.Status == "succeeded" {
			if _, err := s.MotionPath(ip.ID, testJobID); err != nil {
				t.Fatal(err)
			}
			lib, err := s.Library(ip.ID)
			if err != nil || len(lib) != 1 || lib[0].Engine != "motion" {
				t.Fatalf("library: %+v %v", lib, err)
			}
			// A failed run with the same look keeps its attempt (finished pieces are reused).
			cur.Motion.Status, cur.Motion.Done = "failed", 1
			attempt := cur.Motion.Attempt
			_ = s.save(cur)
			again, err := s.StartMotion(ip.ID, testJobID, 17)
			if err != nil || again.Motion.Attempt != attempt {
				t.Fatalf("resume must reuse attempt: %v %v", again.Motion, err)
			}
			if !strings.HasSuffix(lib[0].URL, "/file") {
				t.Fatalf("library url %q", lib[0].URL)
			}
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("motion did not finish")
}
