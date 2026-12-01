package web

import (
	"automoney/dao"
	"bytes"
	"fmt"
	"image"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestImageLibraryDeletionIsScopedAndClearsDraftReferences(t *testing.T) {
	r, s, ip, other := productionRouter(t)
	var raw bytes.Buffer
	if err := png.Encode(&raw, image.NewRGBA(image.Rect(0, 0, 2, 2))); err != nil {
		t.Fatal(err)
	}
	img, err := s.SaveImage(ip, "本机图", "人物", &raw)
	if err != nil {
		t.Fatal(err)
	}
	original, err := s.ImageFile(img.ID)
	if err != nil {
		t.Fatal(err)
	}
	kept := []dao.ProductionAsset{{IPID: other, Kind: "image"}, {Kind: "image"}, {IPID: ip, Kind: "voice"}}
	if err := s.DB.Create(&kept).Error; err != nil {
		t.Fatal(err)
	}
	draft, err := s.Draft(ip)
	if err != nil {
		t.Fatal(err)
	}
	draft.ImageID = img.ID
	draft.Text = "编辑内容应保留"
	saved, err := s.SaveDraft(ip, draft)
	if err != nil {
		t.Fatal(err)
	}
	// Existing submitted work owns a separate immutable image snapshot.
	snapshot := filepath.Join(filepath.Dir(s.Root), "jobs", fmt.Sprint(ip), strings.Repeat("a", 32), "source.png")
	if err := os.MkdirAll(filepath.Dir(snapshot), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(snapshot, []byte("submitted snapshot"), 0600); err != nil {
		t.Fatal(err)
	}
	body := fmt.Sprintf(`{"ip_id":%d,"ids":[%d]}`, ip, img.ID)
	data := productionRequest(t, r, "POST", "/library/images/delete", strings.NewReader(body), "application/json", "", 200)["data"].(map[string]any)
	if data["deleted"] != float64(1) {
		t.Fatal(data)
	}
	var count int64
	s.DB.Model(&dao.ProductionAsset{}).Count(&count)
	if count != int64(len(kept)) {
		t.Fatalf("other IP/unbound/voice records changed: %d", count)
	}
	current, err := s.Draft(ip)
	if err != nil || current.ImageID != 0 || current.Text != saved.Text || current.Revision != saved.Revision+1 {
		t.Fatalf("draft not safely cleared: %+v, %v", current, err)
	}
	productionRequest(t, r, "GET", fmt.Sprintf("/assets/%d/file", img.ID), nil, "", "", 404)
	stale := fmt.Sprintf(`{"revision":%d,"text":"旧页面","speed":1,"subtitle":"classic","ratio":"9:16"}`, saved.Revision)
	productionRequest(t, r, "PUT", fmt.Sprintf("/ips/%d/draft", ip), strings.NewReader(stale), "application/json", "", 409)
	for _, file := range []string{original, snapshot} {
		if _, err := os.Stat(file); err != nil {
			t.Fatalf("audit artifact removed: %s: %v", file, err)
		}
	}
}

func TestImageLibraryBulkDeleteRejectsMixedScopeAtomically(t *testing.T) {
	r, s, ip, other := productionRouter(t)
	assets := []dao.ProductionAsset{{IPID: ip, Kind: "image"}, {IPID: other, Kind: "image"}, {Kind: "image"}, {IPID: ip, Kind: "voice"}}
	if err := s.DB.Create(&assets).Error; err != nil {
		t.Fatal(err)
	}
	for _, body := range []string{
		fmt.Sprintf(`{"ip_id":%d,"ids":[%d,%d]}`, ip, assets[0].ID, assets[1].ID),
		fmt.Sprintf(`{"ip_id":0,"ids":[%d,%d]}`, assets[2].ID, assets[0].ID),
		fmt.Sprintf(`{"ip_id":%d,"ids":[%d,%d]}`, ip, assets[0].ID, assets[3].ID),
		fmt.Sprintf(`{"ip_id":%d,"ids":[%d,99999]}`, ip, assets[0].ID),
		fmt.Sprintf(`{"ip_id":%d,"ids":[%d,%d]}`, ip, assets[0].ID, assets[0].ID),
		fmt.Sprintf(`{"ip_id":%d,"ids":[]}`, ip),
		fmt.Sprintf(`{"ip_id":%d,"ids":[0]}`, ip),
		`{"ids":[1]}`,
	} {
		productionRequest(t, r, "POST", "/library/images/delete", strings.NewReader(body), "application/json", "", 400)
		var count int64
		s.DB.Model(&dao.ProductionAsset{}).Count(&count)
		if count != int64(len(assets)) {
			t.Fatalf("partial deletion on rejected input %s: %d", body, count)
		}
	}
	body := fmt.Sprintf(`{"ip_id":0,"ids":[%d]}`, assets[2].ID)
	productionRequest(t, r, "POST", "/library/images/delete", strings.NewReader(body), "application/json", "https://evil.example", 403)
	productionRequest(t, r, "POST", "/library/images/delete", strings.NewReader(body), "application/json", "", 200)
	data := productionRequest(t, r, "GET", "/library/assets?kind=image&scope=unbound", nil, "", "", 200)["data"].(map[string]any)
	if data["total"] != float64(0) {
		t.Fatal(data)
	}
}

func TestImageLibraryOwnershipFiltersBeforePagination(t *testing.T) {
	r, s, ip, other := productionRouter(t)
	for _, owner := range []uint64{ip, other, 0} {
		assets := make([]dao.ProductionAsset, 101)
		for i := range assets {
			assets[i] = dao.ProductionAsset{IPID: owner, Kind: "image", Name: "本地图片", Available: true}
		}
		if err := s.DB.Create(&assets).Error; err != nil {
			t.Fatal(err)
		}
		path := fmt.Sprintf("/library/assets?kind=image&scope=ip&ip_id=%d&page=2", owner)
		if owner == 0 {
			path = "/library/assets?kind=image&scope=unbound&page=2"
		}
		data := productionRequest(t, r, "GET", path, nil, "", "", 200)["data"].(map[string]any)
		rows := data["items"].([]any)
		if data["total"] != float64(101) || len(rows) != 1 || rows[0].(map[string]any)["ip_id"] != float64(owner) {
			t.Fatal(data)
		}
	}
}
