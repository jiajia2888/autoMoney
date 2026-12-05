package keywordpool

import (
	"context"
	"encoding/json"
	"net/url"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"automoney/service/wechatsearch"
)

type fakeBridge struct {
	status wechatsearch.Object
	search wechatsearch.Object
}

func (f *fakeBridge) Request(_ context.Context, path string, q url.Values) (wechatsearch.Object, error) {
	if path == "/api/channels/status" {
		return f.status, nil
	}
	if path == "/api/channels/feed/search" {
		return f.search, nil
	}
	return nil, nil
}
func (f *fakeBridge) DownloadPlay(context.Context, string, string, string) (int64, error) {
	return 0, nil
}

func TestRunSubscriptionImportsAboveThreshold(t *testing.T) {
	dir := t.TempDir()
	ips := &fakeIP{}
	s := New(filepath.Join(dir, "pools.json"), nil, ips)
	row, err := s.Create(CreateInput{Keyword: "美食", MinLikes: 10000, IntervalMinutes: 10})
	if err != nil {
		t.Fatal(err)
	}
	// force due
	_ = s.updateStatus(row.ID, "idle", "x", func(sub *Subscription) { sub.LastRunAt = nil })

	var imported []wechatsearch.DirectItem
	s.Configure(Deps{
		Bridge: &fakeBridge{
			status: wechatsearch.Object{"clients": json.Number("1"), "search_ready_clients": json.Number("1"), "profile_ready_clients": json.Number("1")},
			search: mustObject(`{"objectList":[
				{"id":1001,"objectNonceId":"n1","contact":{"username":"a@finder","nickname":"A"},"objectDesc":{"description":"低赞"},"likeCount":100},
				{"id":1002,"objectNonceId":"n2","contact":{"username":"b@finder","nickname":"B"},"objectDesc":{"description":"高赞美食"},"likeCount":15000}
			]}`),
		},
		ImportDirect: func(_ context.Context, items []wechatsearch.DirectItem, ipID uint64) (wechatsearch.ImportCartResult, error) {
			imported = append(imported, items...)
			if ipID != row.IPID {
				t.Fatalf("ip %d", ipID)
			}
			return wechatsearch.ImportCartResult{Imported: []uint64{42}}, nil
		},
		EnqueueTranscript: func(uint64) error { return nil },
		Copies:            &memCopies{},
		MaxImportPerRun:   1,
		Tick:              time.Hour,
	})

	if err := s.runSubscription(context.Background(), mustGet(s, row.ID)); err != nil {
		t.Fatal(err)
	}
	if len(imported) != 1 || imported[0].Result.ObjectID != "1002" {
		t.Fatalf("%+v", imported)
	}
	got, _ := s.Get(row.ID)
	if got.Imported < 1 || got.State != "idle" {
		t.Fatalf("%+v", got)
	}
	if !s.hasSeen(row.ID, "1002") || !s.hasSeen(row.ID, "1001") {
		t.Fatal("expected seen marks")
	}
}

func mustObject(raw string) wechatsearch.Object {
	dec := json.NewDecoder(strings.NewReader(raw))
	dec.UseNumber()
	var o wechatsearch.Object
	if err := dec.Decode(&o); err != nil {
		panic(err)
	}
	return o
}

func mustGet(s *Service, id string) Subscription {
	row, err := s.Get(id)
	if err != nil {
		panic(err)
	}
	return row
}
