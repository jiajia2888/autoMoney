package web

import (
	"automoney/dao"
	"automoney/service/frames"
	"automoney/service/production"
	"path/filepath"
	"testing"
)

func TestPipelineRowsOnlyShowAddedVideos(t *testing.T) {
	root := t.TempDir()
	db, err := dao.OpenLocal("", filepath.Join(root, "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err := dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	if err := db.Create(&dao.ProductionIP{ID: 7, Name: "clover"}).Error; err != nil {
		t.Fatal(err)
	}
	store := &production.PipelineVideos{Path: filepath.Join(root, "pipeline-videos.json")}
	fs := &frames.Service{Root: filepath.Join(root, "frames")}
	// Three downloaded videos whose account is bound to IP 7: none were added.
	rows := []sliceRow{{ID: 1, IPID: 7}, {ID: 2, IPID: 7}, {ID: 3, IPID: 7}}
	got, err := pipelineRows(db, fs, store, rows)
	if err != nil || len(got) != 0 {
		t.Fatalf("account binding alone must not add videos: %v %v", got, err)
	}
	if err := store.Add(7, 2); err != nil {
		t.Fatal(err)
	}
	if err := store.Add(7, 2); err != nil {
		t.Fatal(err)
	}
	if err := store.Add(7, 99); err != nil { // not downloaded: hidden
		t.Fatal(err)
	}
	got, _ = pipelineRows(db, fs, store, rows)
	if len(got) != 1 || got[0].ID != 2 || got[0].IPName != "clover" {
		t.Fatalf("only the added downloaded video should show: %+v", got)
	}
	if err := store.Remove(7, 2); err != nil {
		t.Fatal(err)
	}
	if got, _ = pipelineRows(db, fs, store, rows); len(got) != 0 {
		t.Fatalf("removed video still listed: %+v", got)
	}
}
