package download

import (
	"automoney/dao"
	"context"
	"errors"
	"path/filepath"
	"testing"
)

func TestSearchCartDispatchAndRetry(t *testing.T) {
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "search.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	a := dao.BenchmarkAccount{Platform: "local", PlatformAccountID: "wx_search_import"}
	db.Create(&a)
	v := dao.Video{AccountID: a.ID, PlatformID: "18446744073709551610", Source: "wx_search_import", Nonce: "private", URL: "local://wx-search/18446744073709551610?author=test"}
	db.Create(&v)
	root := filepath.Join(t.TempDir(), "douyin")
	calls := 0
	s := &Service{DB: db, Root: root, Ctx: context.Background(), Run: func(context.Context, dao.Video) error { t.Error("search sent to Python"); return nil }, WechatRun: func(context.Context, dao.Video, string) error { t.Error("search sent to monitored WeChat"); return nil }, SearchRun: func(_ context.Context, got dao.Video, path string) error {
		calls++
		if got.ID != v.ID || path != filepath.Join(filepath.Dir(root), "local", v.PlatformID+".mp4") {
			t.Error("wrong search target")
		}
		return errors.New("bridge offline")
	}}
	for i := 0; i < 2; i++ {
		if _, err = s.Start(v.ID); err != nil {
			t.Fatal(err)
		}
		s.Wait()
		j, e := s.Get(v.ID)
		if e != nil || j.Status != "error" || j.Error != "bridge offline" {
			t.Fatal(j, e)
		}
	}
	if calls != 2 {
		t.Fatal("failed downloads cannot retry", calls)
	}
}
