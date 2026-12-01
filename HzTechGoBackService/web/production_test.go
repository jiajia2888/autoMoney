package web

import (
	"automoney/dao"
	"automoney/service/production"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/png"
	"io"
	"mime/multipart"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
)

func productionRouter(t *testing.T) (*gin.Engine, *production.Service, uint64, uint64) {
	t.Helper()
	root := t.TempDir()
	db, e := dao.OpenLocal("", filepath.Join(root, "db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	s := &production.Service{DB: db, Root: filepath.Join(root, "images")}
	a, _ := s.CreateIP("达总")
	b, _ := s.CreateIP("其他IP")
	r := NewRouter(db, root)
	RegisterProductionRoutes(r, s)
	return r, s, a.ID, b.ID
}
func productionRequest(t *testing.T, r *gin.Engine, method, path string, raw io.Reader, ctype, origin string, status int) map[string]any {
	t.Helper()
	q := httptest.NewRequest(method, "/api/v1/production"+path, raw)
	q.Host = "127.0.0.1:9010"
	if ctype != "" {
		q.Header.Set("Content-Type", ctype)
	}
	if origin != "" {
		q.Header.Set("Origin", origin)
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, q)
	if w.Code != status {
		t.Fatalf("%s %s: %d %s", method, path, w.Code, w.Body.String())
	}
	var result map[string]any
	if e := json.Unmarshal(w.Body.Bytes(), &result); e != nil {
		t.Fatal(e)
	}
	return result
}
func TestProductionPoolPaginationAndIsolation(t *testing.T) {
	r, s, a, b := productionRouter(t)
	for i := 0; i < 105; i++ {
		if _, e := s.AddCopy(a, dao.ProductionCopy{Title: fmt.Sprint(i), Body: "正文", Category: "认知"}); e != nil {
			t.Fatal(e)
		}
	}
	s.AddCopy(b, dao.ProductionCopy{Body: "不属于达总", Category: "认知"})
	path := fmt.Sprintf("/ips/%d/copies?category=认知&page=2", a)
	data := productionRequest(t, r, "GET", path, nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(105) || data["page_size"] != float64(100) || len(data["items"].([]any)) != 5 {
		t.Fatal(data)
	}
	productionRequest(t, r, "GET", "/ips/999/workspace", nil, "", "", 404)
	productionRequest(t, r, "POST", "/ips", strings.NewReader(`{"name":"不应创建"}`), "application/json", "https://evil.example", 403)
	productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/copies?page=-1", a), nil, "", "", 400)
}

func TestVoiceLibraryShowsUpToOneHundredItemsPerPage(t *testing.T) {
	r, s, a, _ := productionRouter(t)
	for i := 0; i < 54; i++ {
		if err := s.DB.Create(&dao.ProductionAsset{IPID: a, Kind: "voice", Name: fmt.Sprintf("声音-%02d", i), Available: true}).Error; err != nil {
			t.Fatal(err)
		}
	}
	data := productionRequest(t, r, "GET", "/library/assets?kind=voice&scope=all&page=1", nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(54) || data["page_size"] != float64(100) || len(data["items"].([]any)) != 54 {
		t.Fatal(data)
	}
}

func TestGlobalMaterialLibraryFiltersAndBindsUnboundCopies(t *testing.T) {
	r, s, a, b := productionRouter(t)
	unbound, err := s.AddCopy(0, dao.ProductionCopy{Title: "未绑定口播", Body: "下载后保留的真实口播"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.AddCopy(a, dao.ProductionCopy{Title: "已绑定口播", Body: "归属达总"}); err != nil {
		t.Fatal(err)
	}
	data := productionRequest(t, r, "GET", "/library/copies?scope=unbound", nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(1) || data["items"].([]any)[0].(map[string]any)["ip_id"] != float64(0) {
		t.Fatal(data)
	}
	productionRequest(t, r, "PATCH", fmt.Sprintf("/library/copies/%d/binding", unbound.ID), strings.NewReader(fmt.Sprintf(`{"ip_id":%d}`, b)), "application/json", "", 200)
	data = productionRequest(t, r, "GET", fmt.Sprintf("/library/copies?scope=ip&ip_id=%d", b), nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(1) || data["items"].([]any)[0].(map[string]any)["id"] != float64(unbound.ID) {
		t.Fatal(data)
	}
	productionRequest(t, r, "GET", "/library/copies?scope=ip&ip_id=0", nil, "", "", 400)
}

func TestCopyLibraryReturnsSourceAndDerivedRelations(t *testing.T) {
	r, s, a, b := productionRouter(t)
	original, err := s.AddCopy(0, dao.ProductionCopy{Title: "原文", Body: "这是一篇用于裂变的原始完整文案。"})
	if err != nil {
		t.Fatal(err)
	}
	first, err := s.AddCopy(a, dao.ProductionCopy{Title: "裂变一", Body: "这是关联到达总 IP 的第一篇裂变稿。", Category: "文案裂变", SourceCopyID: original.ID})
	if err != nil {
		t.Fatal(err)
	}
	second, err := s.AddCopy(b, dao.ProductionCopy{Title: "洗稿二", Body: "这是关联到其他 IP 的第二篇洗稿稿。", Category: "AI洗稿", SourceCopyID: original.ID})
	if err != nil {
		t.Fatal(err)
	}
	data := productionRequest(t, r, "GET", "/library/copies?scope=unbound", nil, "", "", 200)["data"].(map[string]any)
	item := data["items"].([]any)[0].(map[string]any)
	if item["id"] != float64(original.ID) || item["derived_count"] != float64(2) {
		t.Fatal(item)
	}
	relations := productionRequest(t, r, "GET", fmt.Sprintf("/library/copies/%d/relations", original.ID), nil, "", "", 200)["data"].(map[string]any)
	derived := relations["derived"].([]any)
	if len(derived) != 2 {
		t.Fatal(relations)
	}
	ids := map[float64]bool{}
	for _, raw := range derived {
		row := raw.(map[string]any)
		ids[row["id"].(float64)] = true
		if row["source_copy_id"] != float64(original.ID) {
			t.Fatal(row)
		}
	}
	if !ids[float64(first.ID)] || !ids[float64(second.ID)] {
		t.Fatal(derived)
	}
	productionRequest(t, r, "GET", "/library/copies/999999/relations", nil, "", "", 404)
}

func TestLibraryCopyDeleteClearsDraftAndDerivedLinks(t *testing.T) {
	r, s, a, _ := productionRouter(t)
	original, err := s.AddCopy(a, dao.ProductionCopy{Title: "原文", Body: "这是一篇准备删除的原始完整文案。"})
	if err != nil {
		t.Fatal(err)
	}
	derived, err := s.AddCopy(a, dao.ProductionCopy{Title: "裂变", Body: "这是从原文裂变出来的一篇新稿子。", Category: "文案裂变", SourceCopyID: original.ID})
	if err != nil {
		t.Fatal(err)
	}
	draft, err := s.Draft(a)
	if err != nil {
		t.Fatal(err)
	}
	draft.CopyID = original.ID
	draft.Title = original.Title
	draft.Text = original.Body
	if _, err = s.SaveDraft(a, draft); err != nil {
		t.Fatal(err)
	}
	data := productionRequest(t, r, "DELETE", fmt.Sprintf("/library/copies/%d", original.ID), nil, "", "", 200)["data"].(map[string]any)
	if data["deleted"] != true || data["id"] != float64(original.ID) {
		t.Fatal(data)
	}
	productionRequest(t, r, "DELETE", fmt.Sprintf("/library/copies/%d", original.ID), nil, "", "", 404)
	productionRequest(t, r, "DELETE", "/library/copies/0", nil, "", "", 400)
	var gone dao.ProductionCopy
	if err = s.DB.First(&gone, original.ID).Error; !errors.Is(err, gorm.ErrRecordNotFound) {
		t.Fatal(err, gone)
	}
	if err = s.DB.First(&derived, derived.ID).Error; err != nil {
		t.Fatal(err)
	}
	if derived.SourceCopyID != 0 {
		t.Fatal(derived)
	}
	draft, err = s.Draft(a)
	if err != nil {
		t.Fatal(err)
	}
	if draft.CopyID != 0 {
		t.Fatal(draft)
	}
}

func TestGlobalImageLibraryAcceptsUnboundUploadAndBinding(t *testing.T) {
	r, _, a, _ := productionRouter(t)
	var img bytes.Buffer
	if err := png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 2, 2))); err != nil {
		t.Fatal(err)
	}
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	f, _ := w.CreateFormFile("file", "unbound.png")
	f.Write(img.Bytes())
	w.WriteField("name", "未绑定图片")
	w.Close()
	created := productionRequest(t, r, "POST", "/library/images", &body, w.FormDataContentType(), "", 200)["data"].(map[string]any)
	if created["ip_id"] != float64(0) {
		t.Fatal(created)
	}
	id := uint64(created["id"].(float64))
	productionRequest(t, r, "PATCH", fmt.Sprintf("/library/assets/%d/binding", id), strings.NewReader(fmt.Sprintf(`{"ip_id":%d}`, a)), "application/json", "", 200)
	data := productionRequest(t, r, "GET", fmt.Sprintf("/library/assets?kind=image&scope=ip&ip_id=%d", a), nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(1) {
		t.Fatal(data)
	}
}

func TestVoiceCloneUploadCreatesIPScopedBackgroundJob(t *testing.T) {
	r, s, ip, other := productionRouter(t)
	if err := s.DB.Exec("UPDATE production_ips SET team_no = ? WHERE id = ?", "10805876", ip).Error; err != nil {
		t.Fatal(err)
	}
	release := make(chan struct{})
	s.RunVoiceClone = func(context.Context, string, string, string, string, string) error {
		<-release
		return nil
	}
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	f, _ := w.CreateFormFile("file", "voice.mp3")
	f.Write([]byte("sample audio bytes"))
	w.WriteField("name", "徐晶说声音")
	w.WriteField("request_id", "0123456789abcdef0123456789abcdef")
	w.Close()
	created := productionRequest(t, r, "POST", fmt.Sprintf("/ips/%d/voice-clones", ip), &body, w.FormDataContentType(), "", 200)["data"].(map[string]any)
	id := created["id"].(string)
	if created["state"] != "queued" {
		t.Fatal(created)
	}
	productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/voice-clones/%s", ip, id), nil, "", "", 200)
	productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/voice-clones/%s", other, id), nil, "", "", 404)
	close(release)
	s.WaitVoiceClones()
}
func TestProductionSourcesOnlySuccessfulTranscriptsAndAddedFlag(t *testing.T) {
	r, s, a, _ := productionRouter(t)
	acct := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "a", DisplayName: "对标A", IPID: a}
	s.DB.Create(&acct)
	for i, status := range []string{"success", "error", "success"} {
		v := dao.Video{AccountID: acct.ID, PlatformID: fmt.Sprint(i), Title: fmt.Sprint("标题", i)}
		s.DB.Create(&v)
		text := "真实口播"
		if i == 2 {
			text = ""
		}
		s.DB.Create(&dao.VideoTranscript{VideoID: v.ID, Status: status, Text: text, Caption: "发布文案"})
		if i == 0 {
			s.AddCopy(a, dao.ProductionCopy{SourceVideoID: &v.ID})
		}
	}
	data := productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/sources?platform=wx&account_id=%d", a, acct.ID), nil, "", "", 200)["data"].(map[string]any)
	rows := data["items"].([]any)
	if data["total"] != float64(1) || len(rows) != 1 || rows[0].(map[string]any)["added"] != true {
		t.Fatal(data)
	}
}
func TestProductionImageUploadHasDedicatedLimit(t *testing.T) {
	r, _, a, _ := productionRouter(t)
	var img bytes.Buffer
	png.Encode(&img, image.NewRGBA(image.Rect(0, 0, 2, 2)))
	raw := append(img.Bytes(), make([]byte, 1100000)...)
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	f, _ := w.CreateFormFile("file", "image.png")
	f.Write(raw)
	w.WriteField("name", "图片")
	w.Close()
	data := productionRequest(t, r, "POST", fmt.Sprintf("/ips/%d/images", a), &body, w.FormDataContentType(), "", 200)["data"].(map[string]any)
	if data["kind"] != "image" {
		t.Fatal(data)
	}
	// Other routes still have the original 1MB maximum.
	productionRequest(t, r, "POST", "/ips", strings.NewReader(`{"name":"`+strings.Repeat("x", 1100000)+`"}`), "application/json", "", 400)
}

func TestPhotoBatchRouteValidatesAndRejectsCrossOrigin(t *testing.T) {
	r, _, a, _ := productionRouter(t)
	path := fmt.Sprintf("/ips/%d/batches", a)
	productionRequest(t, r, "POST", path, strings.NewReader(`{"batch_id":"12345678901234567890123456789012","revision":0,"copy_ids":[]}`), "application/json", "https://evil.example", 403)
	result := productionRequest(t, r, "POST", path, strings.NewReader(`{"batch_id":"12345678901234567890123456789012","revision":0,"copy_ids":[]}`), "application/json", "", 400)
	if !strings.Contains(result["message"].(string), "图片") {
		t.Fatal(result)
	}
	productionRequest(t, r, "POST", path, strings.NewReader(`{`), "application/json", "", 400)
}

func TestCopySourcesAndAccountsRespectEffectiveIP(t *testing.T) {
	r, s, a, b := productionRouter(t)
	acct := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "scope", IPID: a}
	s.DB.Create(&acct)
	for i, ip := range []uint64{a, b, 0} {
		v := dao.Video{AccountID: acct.ID, PlatformID: fmt.Sprint(i), Title: "已提取"}
		s.DB.Create(&v)
		s.DB.Create(&dao.VideoTranscript{VideoID: v.ID, Status: "success", Text: "口播"})
		if ip != a {
			s.DB.Create(&dao.CartEntry{VideoID: v.ID, IPID: ip})
		}
	}
	for _, ip := range []uint64{a, b} {
		data := productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/sources", ip), nil, "", "", 200)["data"].(map[string]any)
		if data["total"] != float64(1) {
			t.Fatal("source leaked", data)
		}
		accounts := productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/copy-source-accounts", ip), nil, "", "", 200)["data"].([]any)
		if len(accounts) != 1 {
			t.Fatal(accounts)
		}
	}
	other, _ := s.CreateIP("没有片源")
	accounts := productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/copy-source-accounts", other.ID), nil, "", "", 200)["data"].([]any)
	if len(accounts) != 0 {
		t.Fatal("unrelated source accounts leaked", accounts)
	}
}

func TestProductionCopiesFilterByOrigin(t *testing.T) {
	r, s, a, _ := productionRouter(t)
	original, err := s.AddCopy(a, dao.ProductionCopy{Title: "原文", Body: "这是一篇当前 IP 的原始完整文案。", Category: "认知"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.AddCopy(a, dao.ProductionCopy{Title: "裂变", Body: "这是从原文裂变出来的一篇新稿子。", Category: "文案裂变", SourceCopyID: original.ID}); err != nil {
		t.Fatal(err)
	}
	if err = s.DB.Exec("UPDATE production_copies SET source_copy_id = NULL WHERE id = ?", original.ID).Error; err != nil {
		t.Fatal(err)
	}
	if _, err = s.AddCopy(a, dao.ProductionCopy{Title: "粘贴洗稿", Body: "这是直接粘贴后洗稿得到的一篇稿子。", Category: "AI洗稿"}); err != nil {
		t.Fatal(err)
	}
	titles := func(path string) []string {
		var out []string
		for _, it := range productionRequest(t, r, "GET", path, nil, "", "", 200)["data"].(map[string]any)["items"].([]any) {
			out = append(out, it.(map[string]any)["title"].(string))
		}
		return out
	}
	for _, base := range []string{fmt.Sprintf("/ips/%d/copies?", a), fmt.Sprintf("/library/copies?scope=ip&ip_id=%d&", a)} {
		if got := titles(base + "origin=original"); fmt.Sprint(got) != "[原文]" {
			t.Fatal(base, got)
		}
		if got := titles(base + "origin=variant"); fmt.Sprint(got) != "[粘贴洗稿 裂变]" {
			t.Fatal(base, got)
		}
		if got := titles(base + "origin=all"); len(got) != 3 {
			t.Fatal(base, got)
		}
		productionRequest(t, r, "GET", base+"origin=bad", nil, "", "", 400)
	}
}
