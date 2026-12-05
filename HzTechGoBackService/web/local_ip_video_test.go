package web

import (
	"automoney/service/localai"
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
)

func TestIPAnimationWithoutProductAndSavedProfile(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "ip-profiles", "food-presenter-01")
	os.MkdirAll(dir, 0700)
	portrait := filepath.Join(dir, "portrait.png")
	reference := filepath.Join(dir, "reference.wav")
	os.WriteFile(portrait, []byte("portrait"), 0600)
	os.WriteFile(reference, []byte("voice"), 0600)
	profile := map[string]any{"id": "food-presenter-01", "assets": map[string]any{"portrait": map[string]string{"path": portrait}, "voice": map[string]string{"path": reference}}}
	raw, _ := json.Marshal(profile)
	os.WriteFile(filepath.Join(dir, "profile.json"), raw, 0600)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	q := localai.NewVideoQueue(ctx, filepath.Join(root, "video-queue"), func(ctx context.Context, _ localai.VideoJob, _ string) error { <-ctx.Done(); return ctx.Err() })
	defer func() { cancel(); q.Wait() }()
	r := gin.New()
	RegisterLocalIPVideoRoutes(r, q, root)
	call := func(method, path string, body any) *httptest.ResponseRecorder {
		data, _ := json.Marshal(body)
		req := httptest.NewRequest(method, "/api/v1/local-ai"+path, bytes.NewReader(data))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		r.ServeHTTP(w, req)
		return w
	}
	if w := call("GET", "/video/options", nil); w.Code != 200 || !strings.Contains(w.Body.String(), "voice_auditions") {
		t.Fatal(w.Code, w.Body.String())
	}
	p := localai.IPProfile{Name: "测试IP", Portrait: "forbidden-client-path", Voice: localai.VoiceSettings{Mode: "instruct2", Seed: 43, Speed: 1.12, Instruction: "自然亲切"}, Presenter: localai.PresenterSettings{Seed: 43, Steps: 5, Stability: "reanchor8"}}
	if w := call("PUT", "/video/profile", p); w.Code != 200 {
		t.Fatal(w.Body.String())
	}
	w := call("GET", "/video/profile", nil)
	if strings.Contains(w.Body.String(), "forbidden-client-path") || !strings.Contains(w.Body.String(), "1.1") {
		t.Fatal(w.Body.String())
	}
	input := map[string]any{"profile_id": "food-presenter-01", "style": "animation", "use_saved_profile": true, "copies": []map[string]string{{"text": strings.Repeat("文案", 300)}}}
	w = call("POST", "/video/batches", input)
	if w.Code != http.StatusOK {
		t.Fatal(w.Code, w.Body.String())
	}
	var response struct {
		Data []localai.VideoJob `json:"data"`
	}
	json.Unmarshal(w.Body.Bytes(), &response)
	if len(response.Data) != 1 || response.Data[0].Profile.Voice.Seed != 43 || response.Data[0].Profile.Voice.Mode != "instruct2" || response.Data[0].Profile.Voice.Instruction != "自然亲切" || response.Data[0].Profile.Presenter.Stability != "reanchor8" || len(response.Data[0].Materials) != 0 {
		t.Fatal(w.Body.String())
	}
	p.Voice.Speed = 8
	if w := call("PUT", "/video/profile", p); w.Code != 400 {
		t.Fatal("invalid speed accepted", w.Body.String())
	}
	if w := call("POST", "/video/voice-preview", map[string]string{"text": strings.Repeat("a", 121)}); w.Code != 400 {
		t.Fatal("oversized preview accepted")
	}
	w = call("POST", "/video/voice-preview", map[string]string{"text": "试听一下声音"})
	if w.Code != 200 || !strings.Contains(w.Body.String(), "voice_test") {
		t.Fatal(w.Code, w.Body.String())
	}
}
