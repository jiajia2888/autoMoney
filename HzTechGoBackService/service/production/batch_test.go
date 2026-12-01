package production

import (
	"automoney/dao"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestPhotoBatchAtomicIdempotentAndIPScoped(t *testing.T) {
	s, ip, other := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	os.MkdirAll(s.Root, 0700)
	os.WriteFile(filepath.Join(s.Root, "batch.png"), []byte("snapshot"), 0600)
	image := dao.ProductionAsset{IPID: ip, Kind: "image", Filename: "batch.png", Available: true}
	s.DB.Create(&image)
	d, err := s.SaveDraft(ip, dao.ProductionDraft{Text: "当前文案", VoiceID: voice.ID, ImageID: image.ID, Speed: 1, Ratio: "9:16", Subtitle: "clean"})
	if err != nil {
		t.Fatal(err)
	}
	cp := dao.ProductionCopy{IPID: ip, Title: "第一篇", Body: "第一篇完整文案"}
	s.DB.Create(&cp)
	bad := dao.ProductionCopy{IPID: ip, Title: "空文案"}
	s.DB.Create(&bad)
	foreign := dao.ProductionCopy{IPID: other, Body: "其他IP文案"}
	s.DB.Create(&foreign)
	in := BatchInput{ID: "12345678901234567890123456789012", Revision: d.Revision, CopyIDs: []uint64{cp.ID, bad.ID}}
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("invalid later copy accepted")
	}
	jobs, _ := s.Jobs(ip)
	if len(jobs) != 0 {
		t.Fatal("partial batch visible", jobs)
	}
	in.CopyIDs = []uint64{foreign.ID}
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("cross-IP copy accepted")
	}
	in.CopyIDs = []uint64{cp.ID, cp.ID}
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("duplicate accepted")
	}
	second := dao.ProductionCopy{IPID: ip, Title: "第二篇", Body: "第二篇完整文案"}
	s.DB.Create(&second)
	in.CopyIDs = []uint64{cp.ID, second.ID}
	jobs, err = s.GenerateBatch(ip, in)
	if err != nil || len(jobs) != 2 {
		t.Fatal(jobs, err)
	}
	again, err := s.GenerateBatch(ip, in)
	if err != nil || again[0].ID != jobs[0].ID {
		t.Fatal("retry created duplicate", err)
	}
	if jobs[0].Text != cp.Body || jobs[0].ImageID != image.ID || jobs[0].VoiceID != voice.RemoteID || jobs[0].AvatarID != 0 {
		t.Fatal("incorrect snapshot", jobs)
	}
	if jobs[1].Text != second.Body {
		t.Fatal("second script lost", jobs)
	}
	// Files left by a crash before manifest publication must never run.
	orphan := jobs[0]
	orphan.ID = "abcdefabcdefabcdefabcdefabcdefab"
	orphan.BatchID = "99999999999999999999999999999999"
	path, _ := s.jobPath(ip, orphan.ID)
	os.MkdirAll(filepath.Dir(path), 0700)
	raw, _ := json.Marshal(orphan)
	os.WriteFile(path, raw, 0600)
	visible, _ := s.Jobs(ip)
	if len(visible) != 2 {
		t.Fatal("uncommitted batch exposed", visible)
	}
	in.ID = "22222222222222222222222222222222"
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("another active batch accepted")
	}
}
func TestPhotoBatchRequiresPhoto(t *testing.T) {
	s, ip, _ := fixture(t)
	d, err := s.Draft(ip)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.GenerateBatch(ip, BatchInput{ID: "12345678901234567890123456789012", Revision: d.Revision}); err == nil {
		t.Fatal("photo-less batch accepted")
	}
}

func TestPhotoBatchPairsImagesWithCopies(t *testing.T) {
	s, ip, other := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	os.MkdirAll(s.Root, 0700)
	images := []dao.ProductionAsset{}
	for i, name := range []string{"a.png", "b.png"} {
		os.WriteFile(filepath.Join(s.Root, name), []byte{byte(i)}, 0600)
		a := dao.ProductionAsset{IPID: ip, Kind: "image", Filename: name, Available: true}
		s.DB.Create(&a)
		images = append(images, a)
	}
	os.WriteFile(filepath.Join(s.Root, "x.png"), []byte("x"), 0600)
	foreignImage := dao.ProductionAsset{IPID: other, Kind: "image", Filename: "x.png", Available: true}
	s.DB.Create(&foreignImage)
	// No draft image: pairs carry their own images.
	d, err := s.SaveDraft(ip, dao.ProductionDraft{Text: "当前文案", VoiceID: voice.ID, Speed: 1, Ratio: "9:16", Subtitle: "clean"})
	if err != nil {
		t.Fatal(err)
	}
	c1 := dao.ProductionCopy{IPID: ip, Title: "一", Body: "第一篇"}
	c2 := dao.ProductionCopy{IPID: ip, Title: "二", Body: "第二篇"}
	s.DB.Create(&c1)
	s.DB.Create(&c2)
	in := BatchInput{ID: "33333333333333333333333333333333", Revision: d.Revision, Pairs: []BatchPair{{images[0].ID, c1.ID}, {images[0].ID, c1.ID}}}
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("duplicate pair accepted")
	}
	in.Pairs = []BatchPair{{images[0].ID, c1.ID}, {foreignImage.ID, c2.ID}}
	if _, err = s.GenerateBatch(ip, in); err == nil {
		t.Fatal("foreign image accepted")
	}
	if jobs, _ := s.Jobs(ip); len(jobs) != 0 {
		t.Fatal("partial pair batch visible", jobs)
	}
	in.Pairs = []BatchPair{{images[0].ID, c1.ID}, {images[1].ID, c1.ID}, {images[1].ID, c2.ID}, {images[0].ID, 0}}
	jobs, err := s.GenerateBatch(ip, in)
	if err != nil || len(jobs) != 4 {
		t.Fatal(jobs, err)
	}
	want := []struct {
		image uint64
		text  string
	}{{images[0].ID, "第一篇"}, {images[1].ID, "第一篇"}, {images[1].ID, "第二篇"}, {images[0].ID, "当前文案"}}
	for i, w := range want {
		if jobs[i].ImageID != w.image || jobs[i].Text != w.text {
			t.Fatal("pair", i, jobs[i].ImageID, jobs[i].Text)
		}
		src, _ := os.ReadFile(filepath.Join(s.jobRoot(ip), jobs[i].ID, "source.png"))
		exp, _ := os.ReadFile(filepath.Join(s.Root, map[uint64]string{images[0].ID: "a.png", images[1].ID: "b.png"}[w.image]))
		if string(src) != string(exp) {
			t.Fatal("wrong snapshot image for pair", i)
		}
	}
	big := BatchInput{ID: "44444444444444444444444444444444", Revision: d.Revision}
	for i := 0; i <= MaxBatchPairs; i++ {
		big.Pairs = append(big.Pairs, BatchPair{images[0].ID, uint64(1000 + i)})
	}
	if _, err = s.GenerateBatch(ip, big); err == nil {
		t.Fatal("oversized batch accepted")
	}
}
