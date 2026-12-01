package web

import (
	"automoney/service/workbuddyconnection"
	"context"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestWorkBuddyConnectionRoutesAreCachedAndOriginProtected(t *testing.T) {
	calls := 0
	s := &workbuddyconnection.Service{Find: func() (string, string) { return "node", "entry" }, Probe: func(context.Context, string, string) (string, error) { calls++; return "Authentication required", nil }}
	r := NewRouter(nil, t.TempDir())
	RegisterWorkBuddyRoutes(r, s)
	for _, tc := range []struct {
		method, path, origin string
		code                 int
	}{
		{"GET", "/api/v1/workbuddy/connection", "", 200},
		{"POST", "/api/v1/workbuddy/connection/verify", "https://evil.example", 403},
		{"POST", "/api/v1/workbuddy/connection/verify", "http://127.0.0.1:9010", 200},
		{"GET", "/api/v1/workbuddy/connection", "", 200},
	} {
		w := httptest.NewRecorder()
		req := httptest.NewRequest(tc.method, "http://127.0.0.1:9010"+tc.path, nil)
		if tc.origin != "" {
			req.Header.Set("Origin", tc.origin)
		}
		r.ServeHTTP(w, req)
		if w.Code != tc.code {
			t.Fatal(w.Code, w.Body.String())
		}
		if tc.method == "GET" && calls == 0 && strings.Contains(w.Body.String(), "connected") {
			t.Fatal("installed presented as authenticated")
		}
	}
	if calls != 1 {
		t.Fatal("unexpected model calls", calls)
	}
}
