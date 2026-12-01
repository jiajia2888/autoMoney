package production

import (
	"automoney/dao"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestGenerationTextLimitIsFiveThousand(t *testing.T) {
	s, ip, _ := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	avatar := dao.ProductionAsset{IPID: ip, Kind: "avatar", RemoteID: 338662, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	s.DB.Create(&avatar)
	d, err := s.SaveDraft(ip, dao.ProductionDraft{Text: strings.Repeat("字", 5001), VoiceID: voice.ID, AvatarID: avatar.ID, Speed: 1, Ratio: "9:16", Subtitle: "clean"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.Generate(ip, d.Revision); err == nil {
		t.Fatal("5001-character script accepted")
	}
	d.Text = strings.Repeat("字", 5000)
	d, err = s.SaveDraft(ip, d)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.Generate(ip, d.Revision); err != nil {
		t.Fatal("5000-character script rejected", err)
	}
}

func TestGenerationSnapshotAndDuplicateProtection(t *testing.T) {
	s, ip, other := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	avatar := dao.ProductionAsset{IPID: ip, Kind: "avatar", RemoteID: 338662, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	s.DB.Create(&avatar)
	d, e := s.SaveDraft(ip, dao.ProductionDraft{Title: "test", Text: "完整文案", VoiceID: voice.ID, AvatarID: avatar.ID, Speed: 1, Ratio: "9:16", Subtitle: "clean"})
	if e != nil {
		t.Fatal(e)
	}
	if _, e = s.Generate(ip, 0); !errors.Is(e, ErrConflict) {
		t.Fatal("stale revision", e)
	}
	first, e := s.Generate(ip, d.Revision)
	if e != nil {
		t.Fatal(e)
	}
	second, e := s.Generate(ip, d.Revision)
	if e != nil || first.ID != second.ID {
		t.Fatal("duplicate job", e)
	}
	d.Text = "new text"
	s.SaveDraft(ip, d)
	stored, e := s.Job(ip, first.ID)
	if e != nil || stored.Text != "完整文案" || stored.VoiceID != 21114 {
		t.Fatal("mutable snapshot", stored, e)
	}
	if _, e = s.Job(other, first.ID); e == nil {
		t.Fatal("cross-IP job leaked")
	}
	if _, e = s.GenerationFile(ip, first.ID); e == nil {
		t.Fatal("unfinished video served")
	}
	if _, e = s.Job(ip, "../../private"); e == nil {
		t.Fatal("unsafe path accepted")
	}
}

func TestPhotoGenerationOverridesAvatarAndSnapshotsImage(t *testing.T) {
	s, ip, other := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	wrongAvatar := dao.ProductionAsset{IPID: other, Kind: "avatar", RemoteID: 777, TeamID: 99, Available: true}
	s.DB.Create(&wrongAvatar)
	if err := os.MkdirAll(s.Root, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(s.Root, "selected.png"), []byte("immutable photo snapshot"), 0600); err != nil {
		t.Fatal(err)
	}
	image := dao.ProductionAsset{IPID: ip, Kind: "image", Name: "selected", Filename: "selected.png", Available: true}
	s.DB.Create(&image)
	// A previous avatar selection may be stale: the selected photo must take priority.
	d := dao.ProductionDraft{IPID: ip, Revision: 1, Title: "photo", Text: "photo script", VoiceID: voice.ID, AvatarID: wrongAvatar.ID, ImageID: image.ID, Speed: 1, Ratio: "9:16", Subtitle: "clean"}
	s.DB.Create(&d)
	job, e := s.Generate(ip, 1)
	if e != nil {
		t.Fatal(e)
	}
	if job.ImageID != image.ID || job.AvatarID != 0 || job.IPName != "达总" {
		t.Fatal("photo overridden by avatar", job)
	}
	path, _ := s.jobPath(ip, job.ID)
	snapshot, e := os.ReadFile(filepath.Join(filepath.Dir(path), "source.png"))
	if e != nil || string(snapshot) != "immutable photo snapshot" {
		t.Fatal(e, string(snapshot))
	}
	os.WriteFile(filepath.Join(s.Root, "selected.png"), []byte("changed"), 0600)
	snapshot, _ = os.ReadFile(filepath.Join(filepath.Dir(path), "source.png"))
	if string(snapshot) != "immutable photo snapshot" {
		t.Fatal("snapshot mutated")
	}
}
