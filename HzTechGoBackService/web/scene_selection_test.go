package web

import (
	"automoney/service/scene"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSceneSelectionDeleteRoute(t *testing.T) {
	s := &scene.Service{Root: t.TempDir()}
	id := strings.Repeat("a", 32)
	job := scene.Job{ID: id, IPID: 4, Status: "partial", Items: []scene.Item{{Index: 3, Status: "error"}}}
	raw, _ := json.Marshal(job)
	if err := os.WriteFile(filepath.Join(s.Root, id+".json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	r := NewRouter(nil, t.TempDir())
	RegisterSceneRoutes(r, s)
	for _, tc := range []struct {
		path, origin string
		want         int
	}{
		{"/4/scenes/" + id + "/selection/3", "https://evil.example", 403},
		{"/5/scenes/" + id + "/selection/3", "", 400},
		{"/4/scenes/" + id + "/selection/0", "", 400},
		{"/4/scenes/" + id + "/selection/3", "", 200},
	} {
		w := httptest.NewRecorder()
		req := httptest.NewRequest("DELETE", "http://127.0.0.1:9010/api/v1/production/ips"+tc.path, nil)
		if tc.origin != "" {
			req.Header.Set("Origin", tc.origin)
		}
		r.ServeHTTP(w, req)
		if w.Code != tc.want {
			t.Fatal(w.Code, w.Body.String())
		}
	}
	j, err := s.Get(4, id)
	if err != nil || !j.Items[0].SelectionDeleted {
		t.Fatal("delete not persisted", err)
	}
}
