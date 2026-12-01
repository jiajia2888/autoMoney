package scene

import (
	"automoney/dao"
	"automoney/service/frames"
	"automoney/service/production"
	"bytes"
	"context"
	"encoding/json"
	"image"
	"image/png"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func configureSunburst(t *testing.T, s *Service) {
	t.Helper()
	if err := atomicJSON(filepath.Join(s.Root, "portrait_config.json"), PortraitConfig{RelayBaseURL: s.Base, RelayAPIKey: "relay-test-key"}); err != nil {
		t.Fatal(err)
	}
}

func TestSunburstStartUsesRelayCapabilities(t *testing.T) {
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/models" || r.Header.Get("Authorization") != "Bearer relay-test-key" {
			t.Errorf("wrong capabilities request: %s", r.URL.Path)
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]string{"id": sunburstUpstreamModel}}})
	})
	configureSunburst(t, s)
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	s.Production = &production.Service{DB: db, Root: t.TempDir()}
	ip, err := s.Production.CreateIP("Sunburst测试")
	if err != nil {
		t.Fatal(err)
	}
	s.Frames = &frames.Service{Root: t.TempDir()}
	_, err = s.Start(context.Background(), ip.ID, Input{ID: testJobID, VideoID: 1, Engine: "platform", Indices: []int{3}, Mode: ModeBoth, Style: "auto", ImageModel: sunburstModel, VideoModel: seedanceModel})
	if err == nil || !strings.Contains(err.Error(), "至少选择1张优图") {
		t.Fatalf("rejected before reference selection: %v", err)
	}
}

func TestSunburstReferenceGenerationAndPersistence(t *testing.T) {
	calls, hosted := 0, 0
	reference := []byte("actual reference bytes")
	const link = "https://tw.example.com/toolpages/images/external/ws1/ref.jpg"
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/image/host" {
			hosted++
			f, h, err := r.FormFile("file")
			if err != nil || r.Header.Get("X-API-Key") != "scheduler-test-key" || r.Header.Get("Authorization") != "" || h.Header.Get("Content-Type") != "image/jpeg" {
				t.Errorf("wrong host upload: %v", err)
				return
			}
			got := make([]byte, 64)
			n, _ := f.Read(got)
			if string(got[:n]) != string(reference) {
				t.Errorf("uploaded wrong bytes")
			}
			reply(w, map[string]any{"url": link})
			return
		}
		calls++
		if r.URL.Path != "/chat/completions" || r.Method != "POST" || r.Header.Get("Authorization") != "Bearer relay-test-key" || r.Header.Get("X-API-Key") != "" {
			t.Errorf("wrong relay request: %s", r.URL.Path)
		}
		var in struct {
			Model    string `json:"model"`
			Size     string `json:"size"`
			Messages []struct {
				Content []struct {
					Type     string `json:"type"`
					Text     string `json:"text"`
					ImageURL struct {
						URL string `json:"url"`
					} `json:"image_url"`
				} `json:"content"`
			} `json:"messages"`
		}
		if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
			t.Fatal(err)
		}
		if in.Model != sunburstUpstreamModel || in.Size != "1024x1536" || len(in.Messages) != 1 || len(in.Messages[0].Content) != 2 {
			t.Fatalf("wrong request: %+v", in)
		}
		if got := in.Messages[0].Content[1].ImageURL.URL; got != link {
			t.Errorf("relay must receive our public link, not inline pixels: %.60s", got)
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]string{"content": "![image_1](https://example.com/generated.png)"}}}})
	})
	configureSunburst(t, s)
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	s.Production = &production.Service{DB: db, Root: t.TempDir()}
	ip, err := s.Production.CreateIP("测试")
	if err != nil {
		t.Fatal(err)
	}
	var img bytes.Buffer
	_ = png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 40, 60)))
	s.FetchImage = func(_ context.Context, url string) ([]byte, error) {
		if url != "https://example.com/generated.png" {
			t.Errorf("wrong media url: %s", url)
		}
		return img.Bytes(), nil
	}
	if err = os.Mkdir(filepath.Join(s.Root, testJobID), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(s.Root, testJobID, "3.jpg"), reference, 0600); err != nil {
		t.Fatal(err)
	}
	s.generate(Job{ID: testJobID, IPID: ip.ID, ImageModel: sunburstModel, Status: "running", Items: []Item{{Index: 3, Status: "queued"}}}, "scheduler-test-key")
	j, err := s.Get(ip.ID, testJobID)
	if err != nil || j.Status != "success" || j.Items[0].AssetID == 0 || !strings.HasPrefix(j.Items[0].ImageURL, "/api/v1/production/assets/") || calls != 1 || hosted != 1 {
		t.Fatalf("result=%+v, err=%v, calls=%d hosted=%d", j, err, calls, hosted)
	}
	// The same reference reuses its hosted link instead of uploading again.
	if got, err := s.hostReference(context.Background(), "scheduler-test-key", filepath.Join(s.Root, testJobID, "3.jpg")); err != nil || got != link || hosted != 1 {
		t.Fatalf("link=%s err=%v hosted=%d", got, err, hosted)
	}
}

func TestSunburstWithoutHostScopeSubmitsNothing(t *testing.T) {
	relay := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/image/host" {
			w.WriteHeader(403)
			_, _ = w.Write([]byte(`{"code":-403,"message":"no scope","required_scope":"image:host"}`))
			return
		}
		relay++
	})
	configureSunburst(t, s)
	_ = os.Mkdir(filepath.Join(s.Root, testJobID), 0700)
	_ = os.WriteFile(filepath.Join(s.Root, testJobID, "3.jpg"), []byte("ref"), 0600)
	s.generate(Job{ID: testJobID, IPID: 1, ImageModel: sunburstModel, Items: []Item{{Index: 3}, {Index: 4}}}, "scheduler-test-key")
	j, err := s.Get(1, testJobID)
	if err != nil || relay != 0 || j.Items[0].Status != "error" || !strings.Contains(j.Items[0].Error, "外链图片托管") || j.Items[1].Status != "not_submitted" {
		t.Fatalf("result=%+v err=%v relay=%d", j, err, relay)
	}
}

func TestSunburstFailureStopsPaidBatch(t *testing.T) {
	calls := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/image/host" {
			reply(w, map[string]any{"url": "https://tw.example.com/ref.jpg"})
			return
		}
		calls++
		w.WriteHeader(503)
		_, _ = w.Write([]byte(`{"error":{"message":"no channel relay-test-key"}}`))
	})
	configureSunburst(t, s)
	_ = os.Mkdir(filepath.Join(s.Root, testJobID), 0700)
	_ = os.WriteFile(filepath.Join(s.Root, testJobID, "3.jpg"), []byte("ref"), 0600)
	s.generate(Job{ID: testJobID, IPID: 1, ImageModel: sunburstModel, Items: []Item{{Index: 3}, {Index: 4}}}, "scheduler-test-key")
	j, err := s.Get(1, testJobID)
	if err != nil || calls != 1 || j.Items[0].Status != "error" || j.Items[1].Status != "not_submitted" || strings.Contains(j.Items[0].Error, "relay-test-key") {
		t.Fatalf("result=%+v err=%v calls=%d", j, err, calls)
	}
}

func TestSunburstRecognizesSupplierHTTPImage(t *testing.T) {
	content := "![image_1](http://23.82.124.227:7666/media/controllers/controller-a-v2/images/evt-IUXWCPASNCPX)"
	matches := sunburstImageLink.FindAllStringSubmatch(content, -1)
	if len(matches) != 1 {
		t.Fatal("supplier returned an image but parser discarded it")
	}
	if err := checkMediaURL(matches[0][1]); err != nil {
		t.Fatal(err)
	}
}
func TestMediaURLRejectsArbitraryHTTPAndDisguisedSupplier(t *testing.T) {
	for _, raw := range []string{"http://example.com/image.png", "http://127.0.0.1:7666/media/controllers/controller-a-v2/images/evt-ABC", "http://23.82.124.227:7666/private", "http://23.82.124.227:7667/media/controllers/controller-a-v2/images/evt-ABC", "http://23.82.124.227.evil.test:7666/media/controllers/controller-a-v2/images/evt-ABC", "http://user@23.82.124.227:7666/media/controllers/controller-a-v2/images/evt-ABC"} {
		if checkMediaURL(raw) == nil {
			t.Errorf("accepted unsafe media URL: %s", raw)
		}
	}
}

func TestLegacyMediaProxySettings(t *testing.T) {
	if parseLocalMediaProxy("HTTPEnable : 1\nHTTPProxy : 127.0.0.1\nHTTPPort : 1082") == nil {
		t.Fatal("missed enabled local system proxy")
	}
	for _, raw := range []string{"HTTPEnable : 0\nHTTPProxy : 127.0.0.1\nHTTPPort : 1082", "HTTPEnable : 1\nHTTPProxy : 192.168.1.1\nHTTPPort : 1082", "HTTPEnable : 1\nHTTPProxy : 127.0.0.1\nHTTPPort : 0"} {
		if parseLocalMediaProxy(raw) != nil {
			t.Fatal("unexpected proxy", raw)
		}
	}
}

func TestLegacyMediaDownloadDoesNotForwardAuthOrFollowRedirect(t *testing.T) {
	const media = "http://23.82.124.227:7666/media/controllers/controller-a-v2/images/evt-TEST"
	status := 200
	proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.String() != media || r.Header.Get("Authorization") != "" || r.Header.Get("X-API-Key") != "" {
			t.Errorf("invalid media request: %s", r.URL)
		}
		if status == 302 {
			w.Header().Set("Location", "http://127.0.0.1/private")
		}
		w.WriteHeader(status)
		_, _ = w.Write([]byte("image"))
	}))
	defer proxy.Close()
	u, _ := url.Parse(proxy.URL)
	b, e := fetchSunburstHTTPMedia(context.Background(), media, 10, u)
	if e != nil || string(b) != "image" {
		t.Fatalf("%q %v", b, e)
	}
	if _, e = fetchSunburstHTTPMedia(context.Background(), media, 2, u); e == nil {
		t.Fatal("oversize image accepted")
	}
	status = 302
	if _, e = fetchSunburstHTTPMedia(context.Background(), media, 10, u); e == nil {
		t.Fatal("redirect accepted")
	}
}
