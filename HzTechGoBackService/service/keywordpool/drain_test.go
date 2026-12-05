package keywordpool

import (
	"context"
	"path/filepath"
	"testing"

	"automoney/dao"
)

func TestDrainPendingIngestsSegments(t *testing.T) {
	dir := t.TempDir()
	db, err := dao.OpenLocal("", filepath.Join(dir, "t.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	sqlDB, err := db.DB()
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = sqlDB.Close() })
	ips := &fakeIP{}
	ip, _ := ips.CreateIP("关键词-美食")
	acc := dao.BenchmarkAccount{Platform: "local", PlatformAccountID: "wx_search_import", HomepageURL: "local://x", DisplayName: "导入", IntervalMinutes: 60, MaxItems: 20}
	if err := db.Create(&acc).Error; err != nil {
		t.Fatal(err)
	}
	v := dao.Video{AccountID: acc.ID, PlatformID: "12345678", URL: "local://x", Title: "探店", Source: "wx_search_import"}
	if err := db.Create(&v).Error; err != nil {
		t.Fatal(err)
	}
	tr := dao.VideoTranscript{VideoID: v.ID, AccountID: acc.ID, Status: "success", Text: "开场。真正的美食要看火候。结束。"}
	if err := db.Create(&tr).Error; err != nil {
		t.Fatal(err)
	}

	s := New(filepath.Join(dir, "pools.json"), db, ips)
	row, err := s.Create(CreateInput{Keyword: "美食", IPID: ip.ID})
	if err != nil {
		t.Fatal(err)
	}
	w := &memCopies{}
	s.Configure(Deps{Copies: w})
	if err := s.addPending(PendingIngest{SubscriptionID: row.ID, VideoID: v.ID, Keyword: "美食", IPID: ip.ID}); err != nil {
		t.Fatal(err)
	}
	if err := s.drainPending(context.Background()); err != nil {
		t.Fatal(err)
	}
	got, _ := s.Get(row.ID)
	if got.Segments < 1 {
		t.Fatalf("segments=%d copies=%d", got.Segments, len(w.rows))
	}
	s.store.mu.Lock()
	d, _ := s.store.load()
	s.store.mu.Unlock()
	if len(d.Pending) != 0 {
		t.Fatalf("pending left: %+v", d.Pending)
	}
}
