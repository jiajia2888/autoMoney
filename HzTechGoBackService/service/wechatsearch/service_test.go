package wechatsearch

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

type fakeBridge struct {
	mu    sync.Mutex
	calls []string
	fn    func(context.Context, string, url.Values) (Object, error)
}

func (f *fakeBridge) Request(ctx context.Context, path string, q url.Values) (Object, error) {
	f.mu.Lock()
	f.calls = append(f.calls, path)
	f.mu.Unlock()
	return f.fn(ctx, path, q)
}
func (f *fakeBridge) DownloadPlay(context.Context, string, string, string) (int64, error) {
	return 0, errors.New("测试桥接未提供下载")
}
func object(s string) Object {
	var m Object
	d := json.NewDecoder(strings.NewReader(s))
	d.UseNumber()
	if e := d.Decode(&m); e != nil {
		panic(e)
	}
	return m
}

const ready = `{"clients":1,"client_list":[{"fresh":true}],"search_ready_clients":1,"profile_ready_clients":1}`
const sample = `{"id":18446744073709551610,"objectNonceId":"private-nonce","contact":{"username":"test@finder","nickname":"测试作者"},"objectDesc":{"description":"测试作品"},"favCount":10001,"likeCount":42,"commentCount":2,"forwardCount":3}`

func service(t *testing.T, f *fakeBridge) *Service {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	s := New(ctx, filepath.Join(t.TempDir(), "tasks.json"), f)
	t.Cleanup(func() { cancel(); s.Wait() })
	return s
}
func settled(t *testing.T, s *Service, id string) Task {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		s.mu.Lock()
		busy := s.busy
		s.mu.Unlock()
		j, e := s.Get(id)
		if e == nil && busy == "" && j.State != "queued" && j.State != "running" {
			return j
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatal("task did not settle")
	return Task{}
}
func TestPagesDedupIDsDetailPersistenceAndPublicRedaction(t *testing.T) {
	testPagesDedupWithCursorKey(t, "lastBuffer")
}

func TestPagesDedupAcceptsLastBuffCursorAlias(t *testing.T) {
	testPagesDedupWithCursorKey(t, "lastBuff")
}

func testPagesDedupWithCursorKey(t *testing.T, cursorKey string) {
	t.Helper()
	f := &fakeBridge{fn: func(ctx context.Context, p string, q url.Values) (Object, error) {
		switch p {
		case "/api/channels/status":
			return object(ready), nil
		case "/api/channels/feed/search":
			if q.Get("next_marker") == "" {
				return object(`{"objectList":[` + sample + `],"` + cursorKey + `":"private-cursor"}`), nil
			}
			if q.Get("next_marker") != "private-cursor" {
				t.Error("cursor lost")
			}
			return object(`{"objectList":[` + sample + `,` + strings.Replace(sample, "18446744073709551610", "18446744073709551611", 1) + `],"` + cursorKey + `":"next-cursor"}`), nil
		default:
			if q.Get("object_id") != "18446744073709551610" || q.Get("nonce_id") != "private-nonce" {
				t.Error("detail identifiers lost")
			}
			return object(`{"object":` + sample + `}`), nil
		}
	}}
	s := service(t, f)
	j, e := s.Start("风景", 1)
	if e != nil {
		t.Fatal(e)
	}
	j = settled(t, s, j.ID)
	if j.State != "paused" || j.Pages != 1 {
		t.Fatalf("%+v", j)
	}
	if _, e = s.Next(j.ID); e != nil {
		t.Fatal(e)
	}
	j = settled(t, s, j.ID)
	if len(j.Results) != 2 || j.Duplicates != 1 || j.Pages != 2 {
		t.Fatalf("%+v", j)
	}
	r, e := s.Detail(context.Background(), j.ID, "18446744073709551610")
	if e != nil || !r.DetailVerified || r.FavCount == nil || *r.FavCount != 10001 {
		t.Fatalf("%+v %v", r, e)
	}
	j, _ = s.Get(j.ID)
	raw, _ := json.Marshal(j)
	if strings.Contains(string(raw), "private-") {
		t.Fatal("private bridge identifiers exposed")
	}
	restored := New(context.Background(), s.file, f)
	got, e := restored.Get(j.ID)
	if e != nil || len(got.Results) != 2 || !got.Results[0].DetailVerified {
		t.Fatalf("restore: %+v %v", got, e)
	}
}
func TestNoClientFailsWithoutSearching(t *testing.T) {
	f := &fakeBridge{fn: func(context.Context, string, url.Values) (Object, error) { return object(`{"clients":0}`), nil }}
	s := service(t, f)
	j, e := s.Start("风景", 2)
	if e != nil {
		t.Fatal(e)
	}
	j = settled(t, s, j.ID)
	if j.State != "error" || j.Pages != 0 || len(j.Results) != 0 || len(f.calls) != 1 {
		t.Fatalf("%+v calls=%v", j, f.calls)
	}
}
func TestCancellationDiscardsLatePageAndAllowsNewTask(t *testing.T) {
	entered, release := make(chan struct{}), make(chan struct{})
	f := &fakeBridge{fn: func(ctx context.Context, p string, q url.Values) (Object, error) {
		if strings.HasSuffix(p, "status") {
			return object(ready), nil
		}
		close(entered)
		<-release
		return object(`{"objectList":[` + sample + `]}`), nil
	}}
	s := service(t, f)
	j, e := s.Start("风景", 1)
	if e != nil {
		t.Fatal(e)
	}
	<-entered
	if _, e = s.Start("other", 1); e == nil {
		t.Fatal("concurrent task accepted")
	}
	if _, e = s.Cancel(j.ID); e != nil {
		t.Fatal(e)
	}
	close(release)
	j = settled(t, s, j.ID)
	if j.State != "cancelled" || len(j.Results) != 0 {
		t.Fatalf("%+v", j)
	}
	if e = s.Delete(j.ID); e != nil {
		t.Fatal(e)
	}
}
func TestBadPaginationAndIdentityNeverPersist(t *testing.T) {
	for _, mode := range []string{"cursor", "duplicates", "author"} {
		t.Run(mode, func(t *testing.T) {
			calls := 0
			f := &fakeBridge{fn: func(ctx context.Context, p string, q url.Values) (Object, error) {
				if strings.HasSuffix(p, "status") {
					return object(ready), nil
				}
				if strings.HasSuffix(p, "profile") {
					return object(`{"object":` + strings.Replace(sample, "test@finder", "wrong@finder", 1) + `}`), nil
				}
				calls++
				if calls == 1 {
					return object(`{"objectList":[` + sample + `],"lastBuffer":"repeat"}`), nil
				}
				cursor := "new"
				if mode == "cursor" {
					cursor = "repeat"
				}
				return object(`{"objectList":[` + sample + `],"lastBuffer":"` + cursor + `"}`), nil
			}}
			s := service(t, f)
			j, _ := s.Start("test", 1)
			j = settled(t, s, j.ID)
			if mode == "author" {
				if _, e := s.Detail(context.Background(), j.ID, j.Results[0].ObjectID); e == nil {
					t.Fatal("mismatched detail accepted")
				}
				j, _ = s.Get(j.ID)
				if j.Results[0].DetailVerified {
					t.Fatal("marked verified")
				}
			} else {
				if _, e := s.Next(j.ID); e != nil {
					t.Fatal(e)
				}
				j = settled(t, s, j.ID)
				if j.State != "error" || j.Pages != 1 || len(j.Results) != 1 {
					t.Fatalf("%+v", j)
				}
			}
		})
	}
}
func TestMissingCountsAndMalformedBusinessResponses(t *testing.T) {
	r, _, e := normalize(object(`{"id":"123","contact":{"username":"a@finder"}}`))
	if e != nil || r.FavCount != nil {
		t.Fatalf("%+v %v", r, e)
	}
	for _, raw := range []string{`{"data":{"errCode":1,"secret":"must-not-leak"}}`, `{"success":false}`, `{"baseResp":{"ret":-1}}`} {
		if _, e := unwrap(object(raw)); e == nil || strings.Contains(e.Error(), "must-not-leak") {
			t.Fatal("business failure not sanitized")
		}
	}
}
func TestCorruptStorageNotOverwritten(t *testing.T) {
	p := filepath.Join(t.TempDir(), "tasks.json")
	os.WriteFile(p, []byte("invalid"), 0600)
	s := New(context.Background(), p, nil)
	if _, e := s.Start("test", 1); e == nil {
		t.Fatal("corrupt storage accepted")
	}
	raw, _ := os.ReadFile(p)
	if string(raw) != "invalid" {
		t.Fatal("corrupt storage overwritten")
	}
}

type roundTrip func(*http.Request) (*http.Response, error)

func (f roundTrip) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func TestClientLocalTokenNoRedirectAndSanitizedErrors(t *testing.T) {
	p := filepath.Join(t.TempDir(), "token")
	os.WriteFile(p, []byte("private-token"), 0600)
	c := NewClient(p)
	c.HTTP.Transport = roundTrip(func(r *http.Request) (*http.Response, error) {
		if r.URL.Host != "127.0.0.1:2026" || r.Header.Get("X-Local-Auth") != "private-token" {
			t.Error("local auth not used")
		}
		return nil, errors.New("private-token in raw transport error")
	})
	_, e := c.Request(context.Background(), "/api/channels/status", nil)
	if e == nil || strings.Contains(e.Error(), "private-token") {
		t.Fatal("raw error leaked")
	}
	if c.HTTP.CheckRedirect(nil, nil) == nil {
		t.Fatal("redirects permitted")
	}
	c.HTTP.Transport = roundTrip(func(r *http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(`{"data":{"object":{"id":18446744073709551610}}}`)), Header: make(http.Header)}, nil
	})
	raw, e := c.Request(context.Background(), "/api/channels/status", nil)
	if e != nil || text(raw["object"].(map[string]any)["id"]) != "18446744073709551610" {
		t.Fatalf("%+v %v", raw, e)
	}
}
