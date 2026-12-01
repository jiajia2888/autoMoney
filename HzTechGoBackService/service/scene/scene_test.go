package scene

import (
	"automoney/dao"
	"automoney/service/production"
	"bytes"
	"context"
	"encoding/json"
	"image"
	"image/png"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const testJobID = "0123456789abcdef0123456789abcdef"

func fixture(t *testing.T, h http.HandlerFunc) *Service {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	s := &Service{Root: t.TempDir(), Base: srv.URL}
	if e := s.Init(); e != nil {
		t.Fatal(e)
	}
	if e := s.SetKey("test-only-api-key"); e != nil {
		t.Fatal(e)
	}
	return s
}
func reply(w http.ResponseWriter, v any) {
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 0, "data": v})
}
func TestCapabilitiesFailClosed(t *testing.T) {
	calls := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.URL.Path != "/image/capabilities" {
			t.Errorf("unexpected paid request %s", r.URL.Path)
		}
		http.NotFound(w, r)
	})
	if _, e := s.Capabilities(context.Background()); e == nil {
		t.Fatal("missing endpoint must not enable reference images")
	}
	if calls != 1 {
		t.Fatal(calls)
	}
}
func TestUploadReferenceAndPersistResult(t *testing.T) {
	generated := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-API-Key") != "test-only-api-key" {
			t.Error("missing platform auth")
		}
		switch r.URL.Path {
		case "/media/image":
			f, _, e := r.FormFile("file")
			if e != nil {
				t.Error(e)
			} else {
				f.Close()
			}
			reply(w, map[string]any{"id": 41})
		case "/image/generate":
			var in struct {
				Refs   []int64 `json:"ref_media_ids"`
				Prompt string  `json:"prompt"`
				Model  string  `json:"model_id"`
				Width  int     `json:"width"`
				Height int     `json:"height"`
			}
			_ = json.NewDecoder(r.Body).Decode(&in)
			if len(in.Refs) != 1 || in.Refs[0] != 41 || !strings.Contains(in.Prompt, "保持") && !strings.Contains(in.Prompt, "保留") {
				t.Errorf("lost reference: %+v", in)
			}
			if in.Model != "xmlink/gpt-image-2" || in.Width != 1024 || in.Height != 1024 {
				t.Errorf("GPT Image 2 model or dimensions lost: %+v", in)
			}
			generated++
			reply(w, map[string]any{"url": "https://example.com/result.png", "media_id": 99, "reference_count": 1})
		default:
			t.Errorf("unexpected path %s", r.URL.Path)
		}
	})
	db, e := dao.OpenLocal("", filepath.Join(t.TempDir(), "test.db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	prod := &production.Service{DB: db, Root: filepath.Join(t.TempDir(), "images")}
	ip, e := prod.CreateIP("测试IP")
	if e != nil {
		t.Fatal(e)
	}
	s.Production = prod
	var img bytes.Buffer
	_ = png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 10, 10)))
	s.FetchImage = func(context.Context, string) ([]byte, error) { return img.Bytes(), nil }
	dir := filepath.Join(s.Root, testJobID)
	_ = os.Mkdir(dir, 0700)
	_ = os.WriteFile(filepath.Join(dir, "5.jpg"), img.Bytes(), 0600)
	j := Job{ID: testJobID, IPID: ip.ID, ImageModel: "xmlink/gpt-image-2", Status: "running", Prompt: "蓝色西装，办公室", Items: []Item{{Index: 5, Status: "queued"}}}
	s.generate(j, "test-only-api-key")
	got, e := s.Get(ip.ID, testJobID)
	if e != nil || got.Status != "success" || got.Items[0].AssetID == 0 || got.Items[0].MediaID != 99 || generated != 1 {
		t.Fatalf("%+v %v generated=%d", got, e, generated)
	}
	if _, e = s.Get(ip.ID+1, testJobID); e == nil {
		t.Fatal("IP isolation failed")
	}
}
func TestIgnoredReferenceStopsBatch(t *testing.T) {
	count := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/media/image" {
			reply(w, map[string]int{"id": 1})
			return
		}
		count++
		reply(w, map[string]any{"url": "https://example.com/image.png", "media_id": 2})
	})
	s.FetchImage = func(context.Context, string) ([]byte, error) {
		t.Fatal("unconfirmed reference result must not be stored")
		return nil, nil
	}
	_ = os.Mkdir(filepath.Join(s.Root, testJobID), 0700)
	_ = os.WriteFile(filepath.Join(s.Root, testJobID, "1.jpg"), []byte("test"), 0600)
	s.generate(Job{ID: testJobID, IPID: 1, Status: "running", Items: []Item{{Index: 1}, {Index: 2}, {Index: 3}}}, "test-only-api-key")
	j, e := s.Get(1, testJobID)
	if e != nil || j.Status != "partial" || count != 1 || j.Items[1].Status != "not_submitted" {
		t.Fatalf("%+v %v calls=%d", j, e, count)
	}
}
func TestVideoUnknownRetryUsesSameKey(t *testing.T) {
	var keys []string
	queries := 0
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/video/jobs/88" {
			queries++
			reply(w, map[string]string{"status": "succeeded", "video_url": "https://example.com/video.mp4"})
			return
		}
		var in map[string]any
		_ = json.NewDecoder(r.Body).Decode(&in)
		if in["first_frame_media_id"] != float64(42) {
			t.Error("lost first frame")
		}
		keys = append(keys, in["idempotency_key"].(string))
		if len(keys) == 1 {
			http.Error(w, "uncertain", 502)
			return
		}
		reply(w, map[string]int{"job_id": 88})
	})
	j := Job{ID: testJobID, IPID: 1, Status: "success", Items: []Item{{Index: 5, Status: "success", MediaID: 42}}}
	if e := s.save(j); e != nil {
		t.Fatal(e)
	}
	if _, e := s.Video(context.Background(), 1, testJobID, 5); e == nil {
		t.Fatal("must expose uncertain submission")
	}
	got, e := s.Video(context.Background(), 1, testJobID, 5)
	if e != nil || got.Items[0].VideoID != 88 || len(keys) != 2 || keys[0] != keys[1] {
		t.Fatal(got, e, keys)
	}
	_, _ = s.Video(context.Background(), 1, testJobID, 5)
	if len(keys) != 2 {
		t.Fatal("resubmitted accepted video")
	}
	_, _ = s.Refresh(context.Background(), 1, testJobID)
	_, _ = s.Refresh(context.Background(), 1, testJobID)
	if queries != 1 {
		t.Fatal("completed videos should not poll", queries)
	}
}
func TestWorkBuddyVideoUsesAnySuccessfulSceneImageAndReportsProgress(t *testing.T) {
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "test.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	prod := &production.Service{DB: db, Root: filepath.Join(t.TempDir(), "images")}
	ip, err := prod.CreateIP("测试IP")
	if err != nil {
		t.Fatal(err)
	}
	var imageBytes bytes.Buffer
	_ = png.Encode(&imageBytes, image.NewRGBA(image.Rect(0, 0, 10, 10)))
	asset, err := prod.SaveImage(ip.ID, "Seedream场景图", "测试", bytes.NewReader(imageBytes.Bytes()))
	if err != nil {
		t.Fatal(err)
	}
	wantInput, _ := prod.ImageFile(asset.ID)
	var gotInput string
	s := &Service{Root: t.TempDir(), Production: prod, WorkBuddyGenerate: func(_ context.Context, kind, input, _ string, output string) error {
		if kind != "video" {
			t.Fatalf("unexpected kind %q", kind)
		}
		gotInput = input
		return os.WriteFile(output, []byte("fake-video"), 0600)
	}}
	if err = s.Init(); err != nil {
		t.Fatal(err)
	}
	job := Job{ID: testJobID, IPID: ip.ID, Engine: "platform", Status: "success", Items: []Item{{Index: 3, Status: "success", AssetID: asset.ID}}}
	if err = s.save(job); err != nil {
		t.Fatal(err)
	}
	started, err := s.VideoWithEngine(context.Background(), ip.ID, testJobID, 3, "workbuddy")
	if err != nil || started.Items[0].VideoStatus != "running" || started.Items[0].VideoProgress <= 0 {
		t.Fatalf("start failed: %+v %v", started, err)
	}
	deadline := time.Now().Add(time.Second)
	for time.Now().Before(deadline) {
		started, err = s.Get(ip.ID, testJobID)
		if err == nil && started.Items[0].VideoStatus == "succeeded" {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if err != nil || started.Items[0].VideoStatus != "succeeded" || started.Items[0].VideoProgress != 100 || gotInput != wantInput {
		t.Fatalf("wrong result/input: %+v err=%v input=%q want=%q", started.Items[0], err, gotInput, wantInput)
	}
}
func TestRestartStopsWorkBuddyVideoForPlatformImageJob(t *testing.T) {
	root := t.TempDir()
	s := &Service{Root: root}
	if err := s.Init(); err != nil {
		t.Fatal(err)
	}
	job := Job{ID: testJobID, IPID: 1, Engine: "platform", Status: "success", Items: []Item{{Index: 3, Status: "success", VideoStatus: "running", VideoProgress: 80, VideoStage: "正在自动去水印"}}}
	if err := s.save(job); err != nil {
		t.Fatal(err)
	}
	restarted := &Service{Root: root}
	if err := restarted.Init(); err != nil {
		t.Fatal(err)
	}
	got, err := restarted.Get(1, testJobID)
	if err != nil || got.Items[0].VideoStatus != "failed" || got.Items[0].VideoStage != "WorkBuddy 10秒视频生成中断" || got.Items[0].VideoError == "" {
		t.Fatalf("restart did not stop WorkBuddy video: %+v %v", got.Items[0], err)
	}
}
func TestRestartDoesNotResubmitImages(t *testing.T) {
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) { t.Error("must not resubmit on restart") })
	j := Job{ID: testJobID, IPID: 1, Status: "running", Items: []Item{{Index: 1, Status: "submitting"}, {Index: 2, Status: "queued"}}}
	_ = s.save(j)
	if e := s.Init(); e != nil {
		t.Fatal(e)
	}
	got, e := s.Get(1, testJobID)
	if e != nil || got.Status != "interrupted" || got.Items[0].Status != "unknown" || got.Items[1].Status != "interrupted" {
		t.Fatal(got, e)
	}
	info, e := os.Stat(filepath.Join(s.Root, "connection.json"))
	if e != nil || info.Mode().Perm() != 0600 {
		t.Fatal("key file must be private", e)
	}
}
func TestDownloadRejectsLocalAddresses(t *testing.T) {
	for _, u := range []string{"http://example.com/x", "https://127.0.0.1/x", "https://[::1]/x", "https://user:secret@example.com/x"} {
		if _, e := DownloadImage(context.Background(), u); e == nil {
			t.Fatalf("accepted %s", u)
		}
	}
}

func TestRelativePlatformMediaURL(t *testing.T) {
	s := &Service{Base: BaseURL}
	if got := s.mediaURL("/public/media/output.png"); got != "https://tw.hzxaitoy.com/public/media/output.png" {
		t.Fatal(got)
	}
	if got := s.mediaURL("https://cdn.example.com/a.png"); got != "https://cdn.example.com/a.png" {
		t.Fatal(got)
	}
}

func TestSelectionRetryIdentity(t *testing.T) {
	items := []Item{{Index: 5}, {Index: 19}}
	for _, tc := range []struct {
		indices []int
		want    bool
	}{
		{[]int{5, 19}, true}, {[]int{19, 5}, true}, {[]int{5, 8}, false}, {[]int{5, 5}, false}, {[]int{}, false}, {nil, false},
	} {
		if got := sameSelection(items, tc.indices); got != tc.want {
			t.Errorf("selection %v: got %v want %v", tc.indices, got, tc.want)
		}
	}
	if !sameSelection([]Item{{Index: 5}, {Index: 8}, {Index: 19}}, nil) {
		t.Fatal("legacy three-image retry rejected")
	}
}

func TestWorkBuddySceneImageAndVideo(t *testing.T) {
	db, e := dao.OpenLocal("", filepath.Join(t.TempDir(), "test.db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	prod := &production.Service{DB: db, Root: filepath.Join(t.TempDir(), "images")}
	ip, e := prod.CreateIP("WB测试IP")
	if e != nil {
		t.Fatal(e)
	}
	var img bytes.Buffer
	_ = png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 10, 10)))

	s := &Service{
		Root:       t.TempDir(),
		Production: prod,
		WorkBuddyGenerate: func(_ context.Context, kind, inputPath, _ string, outputPath string) error {
			if _, statErr := os.Stat(inputPath); statErr != nil {
				return statErr
			}
			if kind == "image" {
				return os.WriteFile(outputPath, img.Bytes(), 0600)
			}
			return os.WriteFile(outputPath, []byte("fake-mp4-clean"), 0600)
		},
	}
	if e = s.Init(); e != nil {
		t.Fatal(e)
	}
	dir := filepath.Join(s.Root, testJobID)
	_ = os.Mkdir(dir, 0700)
	_ = os.WriteFile(filepath.Join(dir, "3.jpg"), img.Bytes(), 0600)

	j := Job{ID: testJobID, IPID: ip.ID, Engine: "workbuddy", Status: "running", Prompt: "米色西装", Items: []Item{{Index: 3, Status: "queued"}}}
	s.generateWorkBuddy(j)

	got, e := s.Get(ip.ID, testJobID)
	if e != nil || got.Status != "success" || got.Items[0].AssetID == 0 {
		t.Fatalf("workbuddy image failed: %+v %v", got, e)
	}

	s.runWorkBuddyVideo(ip.ID, testJobID, 3)
	got, e = s.Get(ip.ID, testJobID)
	if e != nil || got.Items[0].VideoStatus != "succeeded" || !strings.HasSuffix(got.Items[0].VideoURL, "/video/3/file") {
		t.Fatalf("workbuddy video failed: %+v %v", got, e)
	}
	vidPath, e := s.CleanVideoPath(ip.ID, testJobID, 3)
	if e != nil || vidPath == "" {
		t.Fatalf("CleanVideoPath failed: %v", e)
	}
}

func TestSceneRetryChecksEngineAndReference(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	j := Job{ID: testJobID, IPID: 1, VideoID: 7, Engine: "workbuddy", Mode: ModeBoth, Style: "speech", OutfitRef: "ref-a", Items: []Item{{Index: 6}}}
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	in := Input{ID: testJobID, VideoID: 7, Engine: "workbuddy", Mode: ModeBoth, Style: "speech", OutfitRef: "ref-a", Indices: []int{6}}
	if _, err := s.Start(context.Background(), 1, in); err != nil {
		t.Fatal("same request not reused", err)
	}
	in.Engine = "platform"
	if _, err := s.Start(context.Background(), 1, in); err == nil {
		t.Fatal("different engine reused same job")
	}
	in.Engine = "workbuddy"
	in.OutfitRef = "ref-b"
	if _, err := s.Start(context.Background(), 1, in); err == nil {
		t.Fatal("different outfit reference reused same job")
	}
}
