package scene

import (
	"automoney/dao"
	"automoney/service/frames"
	"automoney/service/production"
	"context"
	"net/http"
	"path/filepath"
	"strings"
	"testing"
)

func TestStartGPTImage2ReachesReferenceSelection(t *testing.T) {
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/image/capabilities" {
			t.Errorf("unexpected request: %s", r.URL.Path)
		}
		reply(w, map[string]any{"ref_media_ids": true})
	})
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	s.Production = &production.Service{DB: db, Root: filepath.Join(t.TempDir(), "images")}
	ip, err := s.Production.CreateIP("模型测试")
	if err != nil {
		t.Fatal(err)
	}
	s.Frames = &frames.Service{Root: t.TempDir()}
	_, err = s.Start(context.Background(), ip.ID, Input{ID: testJobID, VideoID: 1, Engine: "platform", Indices: []int{3}, Mode: ModeBoth, Style: "auto", ImageModel: "xmlink/gpt-image-2", VideoModel: seedanceModel})
	if err == nil || !strings.Contains(err.Error(), "至少选择1张优图") {
		t.Fatalf("GPT Image 2 rejected before reference selection: %v", err)
	}
}
