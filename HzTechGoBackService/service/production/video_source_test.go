package production

import (
	"automoney/dao"
	"os"
	"path/filepath"
	"testing"
)

func TestVideoSourceSnapshotAssociationAndRetry(t *testing.T) {
	s, ip, other := fixture(t)
	s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876")
	voice := dao.ProductionAsset{IPID: ip, Kind: "voice", RemoteID: 21114, TeamID: 57321, Available: true}
	s.DB.Create(&voice)
	cp, err := s.AddCopy(ip, dao.ProductionCopy{Title: "关联文案", Body: "必须完整读出这篇文案。"})
	if err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(t.TempDir(), "video.mp4")
	os.WriteFile(file, []byte("original scene video"), 0600)
	scene := "abcdef0123456789abcdef0123456789"
	in := VideoGenerationInput{ID: "0123456789abcdef0123456789abcdef", Engine: "workbuddy", CopyID: cp.ID, VoiceID: voice.ID, Speed: 1, Text: cp.Body}
	in.ClipID = "2223456789abcdef0123456789abcdef"
	j, err := s.GenerateFromVideo(ip, scene, 3027, file, in)
	if err != nil {
		t.Fatal(err)
	}
	if j.CopyID != cp.ID || j.Text != cp.Body || j.AvatarID != 0 || j.ImageID != 0 || j.VoiceID != 21114 || j.SourceSceneID != scene || len(j.SourceVideoSHA) != 64 {
		t.Fatalf("lost associations: %+v", j)
	}
	if j.SourceClipID != in.ClipID {
		t.Fatal("library clip association lost")
	}
	p, _ := s.jobPath(ip, j.ID)
	snapshot, err := os.ReadFile(filepath.Join(filepath.Dir(p), "source-video.mp4"))
	if err != nil || string(snapshot) != "original scene video" {
		t.Fatal("video snapshot lost", err)
	}
	os.WriteFile(file, []byte("regenerated source"), 0600)
	s.DB.Model(&dao.ProductionCopy{}).Where("id = ?", cp.ID).Update("body", "文案池修改不能覆盖任务")
	again, err := s.GenerateFromVideo(ip, scene, 3027, file, in)
	if err != nil || again.SourceVideoSHA != j.SourceVideoSHA || again.Text != cp.Body {
		t.Fatal("retry mutated original job", err)
	}
	in.Text = "different"
	if _, err = s.GenerateFromVideo(ip, scene, 3027, file, in); err == nil {
		t.Fatal("changed retry accepted")
	}
	in.ID = "1123456789abcdef0123456789abcdef"
	in.Text = cp.Body
	if _, err = s.GenerateFromVideo(other, scene, 3027, file, in); err == nil {
		t.Fatal("cross IP resources accepted")
	}
	if _, err = s.GenerateFromVideo(ip, scene, 3027, file, in); err == nil {
		t.Fatal("stale preview text accepted")
	}
	if _, err = s.GenerationFile(ip, j.ID); err == nil {
		t.Fatal("unrendered job reported successful")
	}
}
