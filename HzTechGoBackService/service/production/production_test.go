package production

import (
	"automoney/dao"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"image"
	"image/png"
	"os"
	"path/filepath"
	"testing"
)

func fixture(t *testing.T) (*Service, uint64, uint64) {
	t.Helper()
	root := t.TempDir()
	db, e := dao.OpenLocal("", filepath.Join(root, "test.db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	t.Cleanup(func() { sql.Close() })
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	s := &Service{DB: db, Root: filepath.Join(root, "images")}
	a, e := s.CreateIP("达总")
	if e != nil {
		t.Fatal(e)
	}
	b, e := s.CreateIP("另一IP")
	if e != nil {
		t.Fatal(e)
	}
	return s, a.ID, b.ID
}
func TestDraftIsolationRevisionAndClearing(t *testing.T) {
	s, a, b := fixture(t)
	d, e := s.Draft(a)
	if e != nil || d.Speed != 1 || d.Ratio != "9:16" {
		t.Fatal(d, e)
	}
	asset := dao.ProductionAsset{IPID: b, Kind: "voice", Available: true}
	if e = s.DB.Create(&asset).Error; e != nil {
		t.Fatal(e)
	}
	d.VoiceID = asset.ID
	if _, e = s.SaveDraft(a, d); !errors.Is(e, ErrInvalid) {
		t.Fatal(e)
	}
	d.VoiceID = 0
	d.Text = "短文案"
	d, e = s.SaveDraft(a, d)
	if e != nil || d.Revision != 1 {
		t.Fatal(d, e)
	}
	if _, e = s.SaveDraft(a, dao.ProductionDraft{Speed: 1, Subtitle: "classic", Ratio: "9:16"}); !errors.Is(e, ErrConflict) {
		t.Fatal(e)
	}
	d.Text = ""
	d, e = s.SaveDraft(a, d)
	if e != nil || d.Revision != 2 {
		t.Fatal(d, e)
	}
	restarted := &Service{DB: s.DB, Root: s.Root}
	loaded, _ := restarted.Draft(a)
	if loaded.Text != "" || loaded.UpdatedAt.IsZero() {
		t.Fatal(loaded)
	}
	other, _ := s.Draft(b)
	if other.Revision != 0 || other.Text != "" {
		t.Fatal(other)
	}
}
func TestCopyProvenanceDedupAndIPScope(t *testing.T) {
	s, a, b := fixture(t)
	acct := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "test"}
	s.DB.Create(&acct)
	v := dao.Video{AccountID: acct.ID, PlatformID: "test", Title: "视频标题"}
	s.DB.Create(&v)
	tr := dao.VideoTranscript{VideoID: v.ID, Status: "success", Text: "真实口播", Caption: "不能冒充口播"}
	s.DB.Create(&tr)
	c, e := s.AddCopy(a, dao.ProductionCopy{SourceVideoID: &v.ID, Body: "伪造正文"})
	if e != nil || c.Body != "真实口播" || c.OriginalText != c.Body || c.Platform != "wx" {
		t.Fatal(c, e)
	}
	again, e := s.AddCopy(a, dao.ProductionCopy{SourceVideoID: &v.ID})
	if e != nil || c.ID != again.ID {
		t.Fatal(again, e)
	}
	if e = s.UpdateCopy(b, c.ID, "", "修改", "经营"); e == nil {
		t.Fatal("cross-IP update")
	}
	if e = s.UpdateCopy(a, c.ID, "编辑标题", "编辑口播", "经营"); e != nil {
		t.Fatal(e)
	}
	s.DB.First(&c, c.ID)
	if c.OriginalText != "真实口播" || c.Body != "编辑口播" {
		t.Fatal(c)
	}
	for i := 0; i < 2; i++ {
		if _, e = s.AddCopy(a, dao.ProductionCopy{Body: "手动文案"}); e != nil {
			t.Fatal(e)
		}
	}
	bad := uint64(999)
	if _, e = s.AddCopy(a, dao.ProductionCopy{SourceVideoID: &bad}); e == nil {
		t.Fatal("missing transcript accepted")
	}
}
func TestSyncAtomicAuthAndStableSelections(t *testing.T) {
	s, a, _ := fixture(t)
	cat := Catalog{Authenticated: true, TeamNo: json.Number("123"), TeamID: 8, Voices: []RemoteAsset{{ID: 9, Name: "达总", Status: 2, DemoURL: "https://cdn.example/a.mp3"}}, Avatars: []RemoteAsset{{ID: 5, Name: "形象", Status: 2, AuditStatus: 2, Avatar: "javascript:bad"}}}
	s.ReadCatalog = func(context.Context, string, string) (Catalog, error) { return cat, nil }
	if _, _, e := s.Sync(context.Background(), a, "123"); e != nil {
		t.Fatal(e)
	}
	var voice, avatar dao.ProductionAsset
	s.DB.Where("kind = ?", "voice").First(&voice)
	s.DB.Where("kind = ?", "avatar").First(&avatar)
	if avatar.URL != "" || !voice.Available {
		t.Fatal(voice, avatar)
	}
	cat.Authenticated = false
	if _, _, e := s.Sync(context.Background(), a, "123"); e == nil {
		t.Fatal("false auth")
	}
	s.DB.First(&voice, voice.ID)
	if !voice.Available {
		t.Fatal("auth failure mutated resources")
	}
	cat.Authenticated = true
	cat.TeamNo = "456"
	if _, _, e := s.Sync(context.Background(), a, "123"); e == nil {
		t.Fatal("wrong team")
	}
	cat.TeamNo = "123"
	cat.Voices[0].Name = "更新音色"
	cat.Avatars = nil
	if _, _, e := s.Sync(context.Background(), a, "123"); e != nil {
		t.Fatal(e)
	}
	var updated dao.ProductionAsset
	s.DB.Where("kind = ?", "voice").First(&updated)
	s.DB.First(&avatar, avatar.ID)
	if updated.ID != voice.ID || updated.Name != "更新音色" || avatar.Available {
		t.Fatal(updated, avatar)
	}
	// Duplicate remote results are rejected before changing prior availability.
	cat.Voices = append(cat.Voices, cat.Voices[0])
	if _, _, e := s.Sync(context.Background(), a, "123"); e == nil {
		t.Fatal("duplicate remote IDs")
	}
	s.DB.First(&updated, voice.ID)
	if !updated.Available {
		t.Fatal("partial sync mutated resources")
	}
}

func TestCatalogUsesAllVerifiedTeamVoicesInsteadOfIPNameMatches(t *testing.T) {
	var cat Catalog
	if err := json.Unmarshal([]byte(`{"authenticated":true,"team_no":10805876,"team_id":57321,"voices":[{"id":21114,"name":"达总线下课一身白","status":2}]}`), &cat); err != nil {
		t.Fatal(err)
	}
	if len(cat.Voices) != 1 || cat.Voices[0].ID != 21114 {
		t.Fatalf("team-wide voices were dropped: %#v", cat.Voices)
	}
}
func TestImagesDecodeBoundsAndSymlink(t *testing.T) {
	s, a, _ := fixture(t)
	var buf bytes.Buffer
	if e := png.Encode(&buf, image.NewRGBA(image.Rect(0, 0, 2, 2))); e != nil {
		t.Fatal(e)
	}
	asset, e := s.SaveImage(a, "衣服", "办公室", bytes.NewReader(buf.Bytes()))
	if e != nil {
		t.Fatal(e)
	}
	path, e := s.ImageFile(asset.ID)
	if e != nil {
		t.Fatal(e)
	}
	info, _ := os.Stat(path)
	if info.Mode().Perm() != 0600 {
		t.Fatal(info.Mode())
	}
	for _, raw := range [][]byte{[]byte("invalid"), buf.Bytes()[:35], make([]byte, 12*1024*1024+1)} {
		if _, e = s.SaveImage(a, "", "", bytes.NewReader(raw)); e == nil {
			t.Fatal("invalid image accepted")
		}
	}
	os.Remove(path)
	os.Symlink(filepath.Join(s.Root, "outside"), path)
	if _, e = s.ImageFile(asset.ID); e == nil {
		t.Fatal("symlink accepted")
	}
}
