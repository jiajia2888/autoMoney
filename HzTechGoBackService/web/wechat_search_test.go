package web

import (
	"automoney/service/wechatsearch"
	"context"
	"encoding/json"
	"errors"
	"net/http/httptest"
	"net/url"
	"path/filepath"
	"strings"
	"testing"
)

type searchBridge struct{}

func (searchBridge) Request(context.Context, string, url.Values) (wechatsearch.Object, error) {
	return wechatsearch.Object{"clients": json.Number("0")}, nil
}

func (searchBridge) DownloadPlay(context.Context, string, string, string) (int64, error) {
	return 0, errors.New("bridge unavailable")
}

func TestWechatSearchTaskRoutesAndGuards(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	s := wechatsearch.New(ctx, filepath.Join(t.TempDir(), "tasks.json"), searchBridge{})
	defer func() { cancel(); s.Wait() }()
	r := NewRouter(nil, ".")
	RegisterWechatSearchRoutes(r, s)
	call := func(method, path, body, origin string) *httptest.ResponseRecorder {
		req := httptest.NewRequest(method, "http://127.0.0.1:9011/api/v1/wechat/search"+path, strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		if origin != "" {
			req.Header.Set("Origin", origin)
		}
		w := httptest.NewRecorder()
		r.ServeHTTP(w, req)
		return w
	}
	for _, path := range []string{"/tasks", "/tasks/none/next", "/tasks/none/cancel", "/tasks/none/detail", "/tasks/none/cart"} {
		w := call("POST", path, `{"keyword":"test","pages":1}`, "https://evil.example")
		if w.Code != 403 {
			t.Fatalf("cross origin accepted: %s %d", path, w.Code)
		}
	}
	if w := call("POST", "/tasks", `{"keyword":"","pages":1}`, ""); w.Code != 400 {
		t.Fatal(w.Code)
	}
	w := call("POST", "/tasks", `{"keyword":"test","pages":2}`, "")
	if w.Code != 200 {
		t.Fatal(w.Body.String())
	}
	var result struct {
		Data wechatsearch.Task `json:"data"`
	}
	if e := json.Unmarshal(w.Body.Bytes(), &result); e != nil {
		t.Fatal(e)
	}
	s.Wait()
	w = call("GET", "/tasks/"+result.Data.ID, "", "")
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"state":"error"`) || strings.Contains(w.Body.String(), "nonce") {
		t.Fatal(w.Body.String())
	}
	w = call("DELETE", "/tasks/"+result.Data.ID, "", "")
	if w.Code != 200 {
		t.Fatal(w.Body.String())
	}
	if w := call("GET", "/tasks/"+result.Data.ID, "", ""); w.Code != 404 {
		t.Fatal(w.Body.String())
	}
	if w := call("GET", "/status", "", ""); w.Code != 200 || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatal(w.Body.String())
	}
}
