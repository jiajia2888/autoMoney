package wechatsearch

import (
	"context"
	"errors"
	"net/url"
	"path/filepath"
	"strings"
	"testing"

	"automoney/dao"
	"automoney/service/cart"
)

func TestSearchCartPersistsWithoutBridgeAndRestoresState(t *testing.T) {
	ctx := context.Background()
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "cart.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	f := &fakeBridge{fn: func(context.Context, string, url.Values) (Object, error) {
		t.Error("adding selection must not call bridge")
		return nil, errors.New("offline")
	}}
	s := service(t, f)
	r, nonce, err := normalize(object(sample))
	if err != nil {
		t.Fatal(err)
	}
	s.tasks["task"] = &stored{Task: Task{ID: "task", Results: []Result{r}}, Nonces: map[string]string{r.ObjectID: nonce}}
	done := []uint64{}
	cs := &cart.Service{DB: db, Downloaded: func(context.Context) ([]uint64, error) { return done, nil }}
	s.SetCartImporter(CartImporter{DB: db, LocalDir: t.TempDir(), Add: cs.Add, Downloaded: cs.Downloaded})
	if _, err := s.AddToCart(ctx, "task", []string{r.ObjectID, "999999999999"}, 0); err == nil {
		t.Fatal("unknown object accepted")
	}
	var n int64
	db.Model(&dao.Video{}).Count(&n)
	if n != 0 {
		t.Fatal("invalid batch partially persisted")
	}
	states, err := s.AddToCart(ctx, "task", []string{r.ObjectID, r.ObjectID}, 0)
	if err != nil || !states[r.ObjectID].Selected {
		t.Fatalf("%+v %v", states, err)
	}
	id := states[r.ObjectID].VideoID
	if _, err = s.AddToCart(ctx, "task", []string{r.ObjectID}, 0); err != nil {
		t.Fatal(err)
	}
	pending, err := cs.Pending(ctx)
	if err != nil || len(pending) != 1 || pending[0].Platform != "wx" {
		t.Fatalf("%+v %v", pending, err)
	}
	var v dao.Video
	db.First(&v, id)
	u, _ := url.Parse(v.URL)
	if u.Query().Get("author") != r.AuthorID || v.Nonce != nonce {
		t.Fatal("private download identity lost")
	}
	if _, err = s.AddToCart(ctx, "task", []string{r.ObjectID}, 999); err == nil {
		t.Fatal("invalid IP accepted")
	}
	restored, err := s.CartStates(ctx, "task")
	if err != nil || !restored[r.ObjectID].Selected {
		t.Fatal(restored, err)
	}
	if err = cs.Remove(ctx, []uint64{id}); err != nil {
		t.Fatal(err)
	}
	restored, _ = s.CartStates(ctx, "task")
	if restored[r.ObjectID].Selected {
		t.Fatal("removed selection retained")
	}
	done = []uint64{id}
	restored, _ = s.CartStates(ctx, "task")
	if !restored[r.ObjectID].Downloaded || restored[r.ObjectID].Selected {
		t.Fatal(restored)
	}
}

func TestSearchCartDownloadRejectsChangedAuthor(t *testing.T) {
	f := &fakeBridge{fn: func(_ context.Context, p string, q url.Values) (Object, error) {
		if p == "/api/channels/status" {
			return object(ready), nil
		}
		if q.Get("nonce_id") != "private-nonce" {
			t.Error("nonce lost")
		}
		return object(`{"object":` + sample + `}`), nil
	}}
	s := service(t, f)
	dir := t.TempDir()
	s.SetCartImporter(CartImporter{LocalDir: dir})
	v := dao.Video{PlatformID: "18446744073709551610", Source: "wx_search_import", Nonce: "private-nonce", URL: "local://wx-search/18446744073709551610?author=changed%40finder"}
	err := s.DownloadCartVideo(context.Background(), v, filepath.Join(dir, v.PlatformID+".mp4"))
	if err == nil || err.Error() != "作品或作者身份与搜索结果不一致" {
		t.Fatalf("%v", err)
	}
	if err = s.DownloadCartVideo(context.Background(), v, filepath.Join(t.TempDir(), v.PlatformID+".mp4")); err == nil {
		t.Fatal("foreign path accepted")
	}
}

type cartDownloadBridge struct {
	*fakeBridge
	media, key, path string
}

func (f *cartDownloadBridge) DownloadPlay(_ context.Context, media, key, path string) (int64, error) {
	f.media, f.key, f.path = media, key, path
	return 128, nil
}

func TestSearchCartDownloadUsesVerifiedBridgeIdentity(t *testing.T) {
	f := &fakeBridge{fn: func(_ context.Context, p string, q url.Values) (Object, error) {
		if p == "/api/channels/status" {
			return object(ready), nil
		}
		if p != "/api/channels/feed/profile" || q.Get("object_id") != "18446744073709551610" || q.Get("nonce_id") != "private-nonce" {
			t.Fatal("unexpected identity", p, q)
		}
		mediaSample := strings.Replace(sample, `"description":"测试作品"`, `"description":"测试作品","media":[{"url":"https://finder.video.qq.com/test","urlToken":"?token=test","decodeKey":"12345"}]`, 1)
		return object(`{"object":` + mediaSample + `}`), nil
	}}
	s := service(t, f)
	bridge := &cartDownloadBridge{fakeBridge: f}
	s.bridge = bridge
	dir := t.TempDir()
	s.SetCartImporter(CartImporter{LocalDir: dir})
	v := dao.Video{PlatformID: "18446744073709551610", Source: "wx_search_import", Nonce: "private-nonce", URL: "local://wx-search/18446744073709551610?author=test%40finder"}
	path := filepath.Join(dir, v.PlatformID+".mp4")
	if err := s.DownloadCartVideo(context.Background(), v, path); err != nil {
		t.Fatal(err)
	}
	if bridge.media != "https://finder.video.qq.com/test?token=test" || bridge.key != "12345" || bridge.path != path {
		t.Fatal(bridge)
	}
}
