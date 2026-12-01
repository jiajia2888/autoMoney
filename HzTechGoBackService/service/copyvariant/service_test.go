package copyvariant

import (
	"automoney/dao"
	"automoney/service/production"
	"context"
	"encoding/json"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"os"
	"testing"
)

func TestParseRejectsInvalidVariants(t *testing.T) {
	for _, raw := range []string{`{}`, `{"framework":"开头论点结尾","variants":[]}`, `Authentication required`, `{"framework":"结构","variants":[{"title":"一","body":"相同文案正文至少十个字"},{"title":"二","body":"相同文案正文至少十个字"},{"title":"三","body":"相同文案正文至少十个字"}]}`} {
		if _, _, e := Parse(raw); e == nil {
			t.Fatal("accepted invalid output")
		}
	}
	b, _ := json.Marshal(map[string]any{"framework": "钩子→论点→行动", "variants": []Variant{{Title: "一", Body: "第一篇完整的口播内容至少十个字", CopyID: 99}, {Title: "二", Body: "第二篇完整的口播内容至少十个字"}, {Title: "三", Body: "第三篇完整的口播内容至少十个字"}}})
	_, v, e := Parse("```json\n" + string(b) + "\n```")
	if e != nil || len(v) != 3 || v[0].CopyID != 0 {
		t.Fatalf("parse failed: %v", e)
	}
}
func TestRestartAndIPIsolation(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if e := s.save(Job{IPID: 1, VideoID: 7, Status: "generating"}); e != nil {
		t.Fatal(e)
	}
	j, e := s.Get(1, 7)
	if e != nil || j.Status != "interrupted" {
		t.Fatal(j, e)
	}
	j, e = s.Get(2, 7)
	if e != nil || j.Status != "not_started" {
		t.Fatal(j, e)
	}
}
func TestLiveCLI(t *testing.T) {
	if os.Getenv("AUTOMONEY_COPY_LIVE") != "1" {
		t.Skip("explicit live validation only")
	}
	raw, e := RunCLI(context.Background(), "做生意，先把客户的问题解决，再谈自己的产品。客户信任你，不是因为你说了多少，而是因为你真的帮到了他。把一件小事做好，把每一次承诺兑现，口碑就会慢慢积累起来。")
	if e != nil {
		t.Fatal(e)
	}
	_, v, e := Parse(raw)
	if e != nil {
		t.Fatal(e)
	}
	t.Logf("CLI真实返回%d篇文案", len(v))
}

func TestSaveCopyIsolatedAndRepeatSafe(t *testing.T) {
	db, e := gorm.Open(sqlite.Open(":memory:"), &gorm.Config{})
	if e != nil {
		t.Fatal(e)
	}
	if e = db.AutoMigrate(&dao.ProductionIP{}, &dao.ProductionCopy{}, &dao.BenchmarkAccount{}, &dao.Video{}, &dao.VideoTranscript{}); e != nil {
		t.Fatal(e)
	}
	db.Create(&dao.ProductionIP{ID: 1, Name: "测试IP"})
	db.Create(&dao.ProductionIP{ID: 2, Name: "另一个IP"})
	account := dao.BenchmarkAccount{Platform: "dy", PlatformAccountID: "source", DisplayName: "来源账号"}
	db.Create(&account)
	video := dao.Video{ID: 7, AccountID: account.ID, PlatformID: "source-video", Title: "原文标题"}
	db.Create(&video)
	db.Create(&dao.VideoTranscript{VideoID: video.ID, Status: "success", Text: "这是从视频提取并保存的原始口播文案正文。"})
	s := &Service{Root: t.TempDir(), Production: &production.Service{DB: db}}
	s.save(Job{IPID: 1, VideoID: 7, Status: "success", Source: "原文", Variants: []Variant{{Title: "裂变", Body: "裂变正文不是原始口播正文"}}})
	if _, e = s.SaveCopy(2, 7, 0); e == nil {
		t.Fatal("cross-IP save accepted")
	}
	a, e := s.SaveCopy(1, 7, 0)
	if e != nil {
		t.Fatal(e)
	}
	b, e := s.SaveCopy(1, 7, 0)
	if e != nil || a.Variants[0].CopyID != b.Variants[0].CopyID {
		t.Fatal("duplicate copy created", e)
	}
	var count int64
	db.Model(&dao.ProductionCopy{}).Count(&count)
	if count != 2 {
		t.Fatal(count)
	}
	var saved dao.ProductionCopy
	db.First(&saved, a.Variants[0].CopyID)
	if saved.Body != "裂变正文不是原始口播正文" || saved.IPID != 1 || saved.SourceCopyID == 0 {
		t.Fatal("wrong saved content")
	}
	var source dao.ProductionCopy
	if e = db.First(&source, saved.SourceCopyID).Error; e != nil || source.SourceVideoID == nil || *source.SourceVideoID != video.ID {
		t.Fatalf("wrong source copy: %+v err=%v", source, e)
	}
}

func TestParseCountAndStartBounds(t *testing.T) {
	raw := `{"framework":"f","variants":[{"title":"a","body":"第一篇完整口播正文内容"},{"title":"b","body":"第二篇完整口播正文内容"}]}`
	if _, v, e := ParseCount(raw, 2); e != nil || len(v) != 2 {
		t.Fatalf("v=%v e=%v", v, e)
	}
	if _, _, e := ParseCount(raw, 3); e == nil {
		t.Fatal("wrong count accepted")
	}
	s := &Service{}
	if _, e := s.StartVariants(1, 1, "", MaxCount+1); e == nil {
		t.Fatal("over max accepted")
	}
}

func TestWorkbenchRunAndSaveCopy(t *testing.T) {
	db, e := gorm.Open(sqlite.Open(":memory:"), &gorm.Config{})
	if e != nil {
		t.Fatal(e)
	}
	if e = db.AutoMigrate(&dao.ProductionIP{}, &dao.ProductionCopy{}); e != nil {
		t.Fatal(e)
	}
	db.Create(&dao.ProductionIP{ID: 1, Name: "达总"})
	original := dao.ProductionCopy{IPID: 1, Title: "原稿", Body: "做生意先把客户的问题解决再谈自己的产品，把每一次承诺兑现。", OriginalText: "做生意先把客户的问题解决再谈自己的产品，把每一次承诺兑现。"}
	if e = db.Create(&original).Error; e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	s := &Service{
		Root:       t.TempDir(),
		Ctx:        ctx,
		Production: &production.Service{DB: db},
		GenerateWorkbench: func(_ context.Context, in WorkbenchInput) (string, error) {
			if in.Mode != "wash" || len(in.Directions) != 2 || in.Count != 2 {
				t.Fatalf("unexpected input: %+v", in)
			}
			b, _ := json.Marshal(map[string]any{
				"framework": "洗稿优化思路",
				"variants": []Variant{
					{Title: "洗稿版 A（更顺口播）", Body: "这是第一篇洗稿后更顺口的完整口播内容"},
					{Title: "洗稿版 B（精简版）", Body: "这是第二篇洗稿后更精简的完整口播内容"},
				},
			})
			return string(b), nil
		},
	}
	_, e = s.StartWorkbench(1, WorkbenchInput{
		CopyID:     original.ID,
		Title:      "原稿",
		Text:       "做生意先把客户的问题解决再谈自己的产品，把每一次承诺兑现。",
		Mode:       "wash",
		Directions: []string{"保留原意", "更顺口播"},
		Count:      2,
	})
	if e != nil {
		t.Fatal(e)
	}
	s.Wait()
	j, e := s.GetWorkbench(1)
	if e != nil || j.Status != "success" || len(j.Variants) != 2 {
		t.Fatalf("got %+v err=%v", j, e)
	}
	saved, e := s.SaveWorkbenchCopy(1, 0, "")
	if e != nil || saved.Variants[0].CopyID == 0 {
		t.Fatalf("save failed: %+v err=%v", saved, e)
	}
	var cp dao.ProductionCopy
	if e := db.First(&cp, saved.Variants[0].CopyID).Error; e != nil {
		t.Fatal(e)
	}
	if cp.Category != "AI洗稿" || cp.IPID != 1 || cp.SourceCopyID != original.ID {
		t.Fatalf("unexpected saved copy: %+v", cp)
	}
}

func TestWorkbenchRejectsMismatchedSourceCopy(t *testing.T) {
	db, e := gorm.Open(sqlite.Open(":memory:"), &gorm.Config{})
	if e != nil {
		t.Fatal(e)
	}
	if e = db.AutoMigrate(&dao.ProductionIP{}, &dao.ProductionCopy{}); e != nil {
		t.Fatal(e)
	}
	db.Create(&dao.ProductionIP{ID: 1, Name: "达总"})
	original := dao.ProductionCopy{IPID: 1, Title: "原稿", Body: "这是数据库里真实保存的原始文案正文内容。"}
	db.Create(&original)
	s := &Service{Root: t.TempDir(), Ctx: context.Background(), Production: &production.Service{DB: db}}
	_, e = s.StartWorkbench(1, WorkbenchInput{CopyID: original.ID, Text: "这是被客户端替换过的另一份文案正文内容。", Mode: "variant", Count: 1})
	if e == nil {
		t.Fatal("mismatched source copy accepted")
	}
}
