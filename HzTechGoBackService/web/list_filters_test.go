package web

import (
	"automoney/dao"
	"automoney/service/download"
	"automoney/service/monitor"
	"context"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"github.com/gin-gonic/gin"
)

func filterGET(t *testing.T, r *gin.Engine, path string, status int) map[string]any {
	t.Helper()
	w := httptest.NewRecorder()
	q := httptest.NewRequest("GET", "/api/v1/"+path, nil)
	q.Host = "127.0.0.1:9010"
	r.ServeHTTP(w, q)
	if w.Code != status {
		t.Fatalf("%s: %d %s", path, w.Code, w.Body.String())
	}
	var body map[string]any
	if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	return body
}
func TestDownloadFilterBeforeCountAndPagination(t *testing.T) {
	if _, err := exec.LookPath("ffmpeg"); err != nil {
		t.Skip("ffmpeg")
	}
	if _, err := exec.LookPath("ffprobe"); err != nil {
		t.Skip("ffprobe")
	}
	root := t.TempDir()
	db, err := dao.OpenLocal("", filepath.Join(root, "list.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	a := dao.BenchmarkAccount{Platform: "dy", PlatformAccountID: "a"}
	db.Create(&a)
	b := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "b"}
	db.Create(&b)
	media := filepath.Join(root, "downloads", "douyin")
	os.MkdirAll(media, 0700)
	fixture := filepath.Join(root, "fixture.mp4")
	if out, err := exec.Command("ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=16x16:d=0.1", "-c:v", "libx264", "-pix_fmt", "yuv420p", fixture).CombinedOutput(); err != nil {
		t.Fatalf("fixture %s %v", out, err)
	}
	for i := 0; i < 52; i++ {
		pid := fmt.Sprint(7639685139231984939 + int64(i))
		v := dao.Video{AccountID: a.ID, PlatformID: pid, URL: "https://www.douyin.com/video/" + pid, Likes: 20000, LikesExact: true}
		if err = db.Create(&v).Error; err != nil {
			t.Fatal(err)
		}
		if i < 27 {
			if err = os.Link(fixture, filepath.Join(media, pid+".mp4")); err != nil {
				t.Fatal(err)
			}
		}
		if i == 27 {
			os.WriteFile(filepath.Join(media, pid+".mp4"), []byte("invalid"), 0600)
		}
	}
	db.Create(&dao.Video{AccountID: b.ID, PlatformID: "wx-id", Likes: 20000})
	svc := &download.Service{DB: db, Root: media, Ctx: context.Background()}
	r := NewRouterWithDownloads(db, t.TempDir(), svc, monitor.New(db, nil))
	data := filterGET(t, r, "videos?platform=dy&download_status=downloaded", 200)["data"].(map[string]any)
	if data["total"] != float64(27) || len(data["items"].([]any)) != 24 {
		t.Fatal(data)
	}
	data = filterGET(t, r, "videos?platform=dy&download_status=downloaded&page=2", 200)["data"].(map[string]any)
	if data["total"] != float64(27) || len(data["items"].([]any)) != 3 {
		t.Fatal(data)
	}
	data = filterGET(t, r, "videos?platform=dy&download_status=not_downloaded", 200)["data"].(map[string]any)
	if data["total"] != float64(25) || len(data["items"].([]any)) != 24 {
		t.Fatal(data)
	}
	data = filterGET(t, r, "videos?platform=wx&download_status=downloaded", 200)["data"].(map[string]any)
	if data["total"] != float64(0) {
		t.Fatal(data)
	}
	// Only search-origin local files belong in the video-channel downloaded cart.
	local := dao.BenchmarkAccount{Platform: "local", PlatformAccountID: "wx_search_import"}
	db.Create(&local)
	localDir := filepath.Join(root, "downloads", "local")
	os.MkdirAll(localDir, 0700)
	for _, source := range []string{"wx_search_import", "local_upload"} {
		v := dao.Video{AccountID: local.ID, PlatformID: "fixture_" + source, Source: source}
		db.Create(&v)
		if err = os.Link(fixture, filepath.Join(localDir, v.PlatformID+".mp4")); err != nil {
			t.Fatal(err)
		}
	}
	data = filterGET(t, r, "videos?platform=wx&download_status=downloaded", 200)["data"].(map[string]any)
	if data["total"] != float64(1) {
		t.Fatal(data)
	}
	rows := data["items"].([]any)
	if rows[0].(map[string]any)["source"] != "wx_search_import" {
		t.Fatal(rows)
	}
	data = filterGET(t, r, "videos?platform=dy&download_status=downloaded&q=no-match", 200)["data"].(map[string]any)
	if data["total"] != float64(0) {
		t.Fatal(data)
	}
	// Direct downloads inherit account IP; an explicit cart assignment, including zero, wins.
	db.Model(&a).Update("ip_id", 42)
	var first dao.Video
	db.Where("account_id = ?", a.ID).Order("id").First(&first)
	db.Create(&dao.CartEntry{VideoID: first.ID, IPID: 0})
	data = filterGET(t, r, "videos?platform=dy&download_status=downloaded&cart_ip_id=42", 200)["data"].(map[string]any)
	if data["total"] != float64(26) {
		t.Fatal(data)
	}
	data = filterGET(t, r, "videos?platform=dy&download_status=downloaded&cart_ip_id=0", 200)["data"].(map[string]any)
	if data["total"] != float64(1) {
		t.Fatal(data)
	}
	filterGET(t, r, "videos?cart_ip_id=invalid", 400)
	os.Remove(filepath.Join(media, "7639685139231984939.mp4"))
	data = filterGET(t, r, "videos?platform=dy&download_status=downloaded", 200)["data"].(map[string]any)
	if data["total"] != float64(26) {
		t.Fatal(data)
	}
	filterGET(t, r, "videos?download_status=invalid", 400)
}
func TestNotificationDateUsesShanghaiBeforeLimit(t *testing.T) {
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "alerts.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	a := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "wx"}
	db.Create(&a)
	b := dao.BenchmarkAccount{Platform: "dy", PlatformAccountID: "dy"}
	db.Create(&b)
	start := time.Date(2026, 11, 10, 16, 0, 0, 0, time.UTC)
	for i, at := range []time.Time{start.Add(-time.Second), start, start.Add(24*time.Hour - time.Second), start.Add(24 * time.Hour)} {
		db.Create(&dao.Notification{AccountID: a.ID, EventKey: fmt.Sprint(i), Kind: "new", Title: fmt.Sprint(i), CreatedAt: at})
	}
	db.Create(&dao.Notification{AccountID: b.ID, EventKey: "dy", Kind: "new", CreatedAt: start})
	db.Create(&dao.Notification{AccountID: a.ID, EventKey: "baseline", Kind: "baseline", CreatedAt: start})
	for i := 0; i < 105; i++ {
		db.Create(&dao.Notification{AccountID: a.ID, EventKey: fmt.Sprint("later", i), Kind: "new", CreatedAt: start.Add(48 * time.Hour)})
	}
	r := NewRouter(db, t.TempDir(), monitor.New(db, nil))
	rows := filterGET(t, r, "notifications?platform=wx&date_from=2026-11-11&date_to=2026-11-11", 200)["data"].([]any)
	if len(rows) != 2 {
		t.Fatal(rows)
	}
	filterGET(t, r, "notifications?date_from=2026-11-12&date_to=2026-11-11", 400)
	filterGET(t, r, "notifications?date_to=2026-02-30", 400)
	rows = filterGET(t, r, "notifications?platform=dy&date_from=2026-11-11", 200)["data"].([]any)
	if len(rows) != 1 {
		t.Fatal(rows)
	}
}

func TestVideosAndNotificationsIPFilter(t *testing.T) {
	db, err := dao.OpenLocal("", filepath.Join(t.TempDir(), "ip_filter.db"))
	if err != nil {
		t.Fatal(err)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if err = dao.Migrate(db); err != nil {
		t.Fatal(err)
	}
	ip1 := dao.ProductionIP{Name: "IP1"}
	db.Create(&ip1)
	ip2 := dao.ProductionIP{Name: "IP2"}
	db.Create(&ip2)

	a1 := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "a1", IPID: ip1.ID}
	db.Create(&a1)
	a2 := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "a2", IPID: ip2.ID}
	db.Create(&a2)

	v1 := dao.Video{AccountID: a1.ID, PlatformID: "p1", Title: "v1"}
	db.Create(&v1)
	v2 := dao.Video{AccountID: a2.ID, PlatformID: "p2", Title: "v2"}
	db.Create(&v2)

	n1 := dao.Notification{AccountID: a1.ID, VideoID: v1.ID, Kind: "new", Title: "n1", EventKey: "e1"}
	db.Create(&n1)
	n2 := dao.Notification{AccountID: a2.ID, VideoID: v2.ID, Kind: "new", Title: "n2", EventKey: "e2"}
	db.Create(&n2)

	r := NewRouter(db, t.TempDir(), monitor.New(db, nil))

	// Test video IP filter
	res1 := filterGET(t, r, fmt.Sprintf("videos?platform=wx&ip_id=%d", ip1.ID), 200)["data"].(map[string]any)
	if res1["total"] != float64(1) {
		t.Fatalf("expected 1 video for ip1, got %v", res1)
	}
	items1 := res1["items"].([]any)
	if items1[0].(map[string]any)["title"] != "v1" {
		t.Fatalf("expected v1, got %v", items1[0])
	}

	// Test notification IP filter
	notifs := filterGET(t, r, fmt.Sprintf("notifications?platform=wx&ip_id=%d", ip1.ID), 200)["data"].([]any)
	if len(notifs) != 1 {
		t.Fatalf("expected 1 notification for ip1, got %d", len(notifs))
	}
	if notifs[0].(map[string]any)["title"] != "n1" {
		t.Fatalf("expected n1, got %v", notifs[0])
	}
}
