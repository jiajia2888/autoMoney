package production

import (
	"automoney/dao"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDeleteIPUnbindsLibrariesAndSourceLinks(t *testing.T) {
	s, ip, other := fixture(t)
	account := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "delete-ip-account", IPID: ip}
	if err := s.DB.Create(&account).Error; err != nil {
		t.Fatal(err)
	}
	video := dao.Video{AccountID: account.ID, PlatformID: "delete-ip-video"}
	if err := s.DB.Create(&video).Error; err != nil {
		t.Fatal(err)
	}
	if err := s.DB.Create(&dao.CartEntry{VideoID: video.ID, IPID: ip}).Error; err != nil {
		t.Fatal(err)
	}
	copy := dao.ProductionCopy{IPID: ip, SourceVideoID: &video.ID, Title: "保留文案", Body: "保留正文"}
	if err := s.DB.Create(&copy).Error; err != nil {
		t.Fatal(err)
	}
	// The same source may already exist in the unbound library. Deleting an IP
	// must preserve both edited copies instead of failing the unique index.
	unbound := dao.ProductionCopy{IPID: 0, SourceVideoID: &video.ID, Title: "已有未绑定版", Body: "另一份正文"}
	if err := s.DB.Create(&unbound).Error; err != nil {
		t.Fatal(err)
	}
	asset := dao.ProductionAsset{IPID: ip, Kind: "image", Name: "保留图片", Available: true}
	if err := s.DB.Create(&asset).Error; err != nil {
		t.Fatal(err)
	}
	if _, err := s.SaveDraft(ip, dao.ProductionDraft{Title: "会删除的草稿", Speed: 1, Subtitle: "classic", Ratio: "9:16"}); err != nil {
		t.Fatal(err)
	}

	result, err := s.DeleteIP(ip)
	if err != nil {
		t.Fatal(err)
	}
	if result.Name != "达总" || result.Copies != 1 || result.Assets != 1 || result.Accounts != 1 || result.CartEntries != 1 || result.Drafts != 1 {
		t.Fatal(result)
	}
	if _, err = s.IP(ip); err == nil {
		t.Fatal("deleted IP still exists")
	}
	for model, id := range map[any]uint64{&copy: copy.ID, &asset: asset.ID, &account: account.ID} {
		if err = s.DB.First(model, id).Error; err != nil {
			t.Fatal(err)
		}
	}
	if copy.IPID != 0 || copy.SourceVideoID != nil || asset.IPID != 0 || account.IPID != 0 {
		t.Fatal(copy, asset, account)
	}
	var cart dao.CartEntry
	if err = s.DB.First(&cart, video.ID).Error; err != nil || cart.IPID != 0 {
		t.Fatal(cart, err)
	}
	var drafts int64
	if err = s.DB.Model(&dao.ProductionDraft{}).Where("ip_id = ?", ip).Count(&drafts).Error; err != nil || drafts != 0 {
		t.Fatal(drafts, err)
	}
	if _, err = s.IP(other); err != nil {
		t.Fatal("other IP was changed", err)
	}
}

func TestDeleteIPRejectsGuardAndMissingIP(t *testing.T) {
	s, ip, _ := fixture(t)
	s.DeleteGuard = func(got uint64) error {
		if got != ip {
			t.Fatalf("guard got IP %d", got)
		}
		return invalid("仍有场景任务正在生成，暂不能删除")
	}
	if _, err := s.DeleteIP(ip); err == nil {
		t.Fatal("guarded IP was deleted")
	}
	if _, err := s.IP(ip); err != nil {
		t.Fatal("guard failure mutated IP", err)
	}
	s.DeleteGuard = nil
	if _, err := s.DeleteIP(999999); err == nil {
		t.Fatal("missing IP deletion succeeded")
	}
}

func TestDeleteIPRejectsActiveGeneration(t *testing.T) {
	s, ip, _ := fixture(t)
	jobID := strings.Repeat("a", 32)
	path, _ := s.jobPath(ip, jobID)
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(GenerationJob{ID: jobID, IPID: ip, State: "composing"})
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := s.DeleteIP(ip); err == nil {
		t.Fatal("IP with active generation was deleted")
	}
	if _, err := s.IP(ip); err != nil {
		t.Fatal("active generation guard mutated IP", err)
	}
}
