package production

import (
	"automoney/dao"
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func superdirFixture(t *testing.T) (*Service, uint64, map[string]uint64) {
	t.Helper()
	s, ip, _ := fixture(t)
	if e := s.DB.Model(&dao.ProductionIP{}).Where("id = ?", ip).Update("team_no", "10805876").Error; e != nil {
		t.Fatal(e)
	}
	ids := map[string]uint64{}
	for _, a := range []dao.ProductionAsset{
		{IPID: ip, Kind: "voice", RemoteID: 9, TeamID: 57321, Name: "声音", Available: true},
		{IPID: ip, Kind: "avatar", RemoteID: 301, TeamID: 57321, Name: "直播_1", Category: "video", URL: "https://api.superdir.cn/oss/object/cover_url/a1", PreviewURL: "https://api.superdir.cn/oss/object/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", Available: true},
		{IPID: ip, Kind: "avatar", RemoteID: 302, TeamID: 57321, Name: "旧同步", PreviewURL: "https://api.superdir.cn/oss/object/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", Available: true},
		{IPID: ip, Kind: "avatar", RemoteID: 303, TeamID: 57321, Name: "照片", Category: "photo", PreviewURL: "https://api.superdir.cn/oss/object/cccccccccccccccccccccccccccccccc", Available: true},
		{IPID: ip, Kind: "avatar", RemoteID: 304, TeamID: 57321, Name: "未知", PreviewURL: "https://api.superdir.cn/oss/object/dddddddddddddddddddddddddddddddd", Available: true},
		{IPID: ip, Kind: "avatar", RemoteID: 305, TeamID: 57321, Name: "已下线", Category: "video", Available: false},
	} {
		a := a
		if e := s.DB.Create(&a).Error; e != nil {
			t.Fatal(e)
		}
		ids[a.Name] = a.ID
	}
	s.ClassifyPreview = func(_ context.Context, u string) string {
		switch {
		case strings.HasSuffix(u, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"):
			return "video"
		case strings.HasSuffix(u, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"), strings.HasSuffix(u, "cccccccccccccccccccccccccccccccc"):
			t.Error("already-typed avatars must not be probed")
		}
		return "unknown"
	}
	return s, ip, ids
}

func TestSuperdirVideosListOnlyAvailableVideoAvatars(t *testing.T) {
	s, ip, ids := superdirFixture(t)
	v, e := s.SuperdirVideos(context.Background(), ip)
	if e != nil {
		t.Fatal(e)
	}
	if len(v.Items) != 2 || v.Items[0].AssetID != ids["旧同步"] || v.Items[0].KindSource != "preview" || v.Items[1].AssetID != ids["直播_1"] || v.Items[1].KindSource != "catalog" {
		t.Fatalf("%+v", v.Items)
	}
	if v.Photos != 1 || v.Unknown != 1 || v.TeamNo != "10805876" {
		t.Fatalf("%+v", v)
	}
	if u, e := s.SuperdirAvatarMedia(ids["直播_1"], false); e != nil || u != "https://api.superdir.cn/oss/object/cover_url/a1" {
		t.Fatal(u, e)
	}
}

func TestClassifyPreviewRejectsNonSuperdirURLsWithoutNetwork(t *testing.T) {
	for _, u := range []string{"http://api.superdir.cn/oss/object/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "https://evil.example/oss/object/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "https://api.superdir.cn/member/team/list", "https://api.superdir.cn/oss/object/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa?x=1"} {
		if k := classifyPreview(context.Background(), u); k != "unknown" {
			t.Fatal(u, k)
		}
	}
}

func TestAvatarBatchReusesSuperdirModelWithoutUploadOrTraining(t *testing.T) {
	s, ip, ids := superdirFixture(t)
	cp, e := s.AddCopy(ip, dao.ProductionCopy{Title: "标题", Body: "正文一", Category: "默认"})
	if e != nil {
		t.Fatal(e)
	}
	in := AvatarBatchInput{ID: strings.Repeat("a", 32), VoiceID: ids["声音"], Speed: 1, Items: []AvatarBatchItem{{AvatarID: ids["直播_1"], CopyID: cp.ID, Text: "正文一"}, {AvatarID: ids["旧同步"], CopyID: cp.ID, Text: "正文一"}}}
	jobs, e := s.GenerateAvatarBatch(ip, in)
	if e != nil || len(jobs) != 2 {
		t.Fatal(jobs, e)
	}
	j := jobs[0]
	if j.AvatarID != 301 || j.AvatarName != "直播_1" || j.VoiceID != 9 || j.ImageID != 0 || j.SourceVideoSHA != "" || j.State != "new" || j.Text != "正文一" || j.CopyID != cp.ID || j.BatchID != in.ID {
		t.Fatalf("%+v", j)
	}
	dir := filepath.Join(s.jobRoot(ip), j.ID)
	for _, f := range []string{"source-video.mp4", "source.png"} {
		if _, err := os.Stat(filepath.Join(dir, f)); !os.IsNotExist(err) {
			t.Fatal("reuse must not snapshot media for upload:", f)
		}
	}
	listed, e := s.Jobs(ip)
	if e != nil || len(listed) != 2 {
		t.Fatal(listed, e)
	}
	again, e := s.GenerateAvatarBatch(ip, in)
	if e != nil || len(again) != 2 || again[0].ID != j.ID {
		t.Fatal("retry must return the same jobs", again, e)
	}
	changed := in
	changed.Speed = 1.2
	if _, e = s.GenerateAvatarBatch(ip, changed); !errors.Is(e, ErrConflict) {
		t.Fatal(e)
	}
	raw, _ := os.ReadFile(filepath.Join(dir, "job.json"))
	var stored map[string]any
	_ = json.Unmarshal(raw, &stored)
	if stored["avatar_id"].(float64) != 301 {
		t.Fatal(stored)
	}
}

func TestAvatarBatchRejectsPhotoStaleAndForeignInputs(t *testing.T) {
	s, ip, ids := superdirFixture(t)
	cp, e := s.AddCopy(ip, dao.ProductionCopy{Title: "标题", Body: "正文", Category: "默认"})
	if e != nil {
		t.Fatal(e)
	}
	base := func(avatar uint64, text string) AvatarBatchInput {
		return AvatarBatchInput{ID: strings.Repeat("b", 32), VoiceID: ids["声音"], Speed: 1, Items: []AvatarBatchItem{{AvatarID: avatar, CopyID: cp.ID, Text: text}}}
	}
	for name, in := range map[string]AvatarBatchInput{
		"photo":    base(ids["照片"], "正文"),
		"offline":  base(ids["已下线"], "正文"),
		"untyped":  base(ids["未知"], "正文"),
		"stale":    base(ids["直播_1"], "旧正文"),
		"no voice": {ID: strings.Repeat("b", 32), Speed: 1, Items: []AvatarBatchItem{{AvatarID: ids["直播_1"], CopyID: cp.ID, Text: "正文"}}},
	} {
		var input InputError
		if _, e := s.GenerateAvatarBatch(ip, in); !errors.As(e, &input) {
			t.Fatal(name, e)
		}
	}
	if jobs, _ := s.Jobs(ip); len(jobs) != 0 {
		t.Fatal("rejected batches must not leave jobs", jobs)
	}
	if AvatarCategory(3) != "video" || AvatarCategory(2) != "video" || AvatarCategory(5) != "photo" || AvatarCategory(0) != "" {
		t.Fatal("avatar type mapping")
	}
}

func TestSyncStoresAvatarTypeAsCategory(t *testing.T) {
	s, a, _ := fixture(t)
	cat := Catalog{Authenticated: true, TeamNo: json.Number("123"), TeamID: 8, Avatars: []RemoteAsset{{ID: 5, Name: "视频", Status: 2, AuditStatus: 2, Type: 3}, {ID: 6, Name: "照片", Status: 2, AuditStatus: 2, Type: 5}, {ID: 7, Name: "未知", Status: 2, AuditStatus: 2}}}
	s.ReadCatalog = func(context.Context, string, string) (Catalog, error) { return cat, nil }
	if _, _, e := s.Sync(context.Background(), a, "123"); e != nil {
		t.Fatal(e)
	}
	got := map[uint64]string{}
	var rows []dao.ProductionAsset
	s.DB.Where("kind = ?", "avatar").Find(&rows)
	for _, r := range rows {
		got[r.RemoteID] = r.Category
	}
	if got[5] != "video" || got[6] != "photo" || got[7] != "" {
		t.Fatal(got)
	}
}
