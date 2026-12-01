package web

import (
	"automoney/service/cart"
	"context"
	"github.com/gin-gonic/gin"
	"io"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestCartRoutesLocalMutationAndValidation(t *testing.T) {
	r, s, _, _ := productionRouter(t)
	RegisterCartRoutes(r, &cart.Service{DB: s.DB, Downloaded: func(context.Context) ([]uint64, error) { return nil, nil }})
	for _, tc := range []struct {
		method, path, body, origin string
		want                       int
	}{
		{"GET", "/api/v1/cart", "", "", 200},
		{"POST", "/api/v1/cart", `{"video_ids":[999]}`, "", 400},
		{"PATCH", "/api/v1/cart/ip", `{"video_ids":[999]}`, "", 400},
		{"POST", "/api/v1/cart", `{"video_ids":[999]}`, "https://evil.example", 403},
	} {
		w := cartRequest(r, tc.method, tc.path, strings.NewReader(tc.body), tc.origin)
		if w.Code != tc.want {
			t.Fatal(w.Code, w.Body.String())
		}
	}
}

func cartRequest(r *gin.Engine, method, path string, body io.Reader, origin string) *httptest.ResponseRecorder {
	q := httptest.NewRequest(method, path, body)
	q.Host = "127.0.0.1:9010"
	q.Header.Set("Content-Type", "application/json")
	if origin != "" {
		q.Header.Set("Origin", origin)
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, q)
	return w
}
