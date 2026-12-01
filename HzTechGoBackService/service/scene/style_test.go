package scene

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestNormalizeStyleDefaultsAndValidation(t *testing.T) {
	m, s, err := normalizeStyle("", "")
	if err != nil || m != ModeBoth || s != "auto" {
		t.Fatalf("defaults: %s %s %v", m, s, err)
	}
	if _, _, err = normalizeStyle("hat", "auto"); err == nil {
		t.Fatal("invalid mode accepted")
	}
	if _, _, err = normalizeStyle(ModeOutfit, "nope"); err == nil {
		t.Fatal("invalid style accepted")
	}
}

func TestEditBriefRespectsScope(t *testing.T) {
	outfit := editBrief(ModeOutfit, "speech", "")
	if !strings.Contains(outfit, "背景：严格保持原图背景") || strings.Contains(outfit, "背景方向") {
		t.Fatalf("outfit-only brief changes background: %s", outfit)
	}
	bg := editBrief(ModeBackground, "grounded", "加一盆绿植")
	if !strings.Contains(bg, "服装：严格保持原图服装") || !strings.Contains(bg, "线下沙龙会场") || !strings.Contains(bg, "严禁出现居家客厅") || !strings.Contains(bg, "加一盆绿植") {
		t.Fatalf("background-only brief wrong: %s", bg)
	}
	en := fallbackPromptEN(ModeOutfit, "auto", "")
	if !strings.Contains(en, "keep the original background") {
		t.Fatalf("fallback prompt ignores scope: %s", en)
	}
}

func TestPreferencesPersistUntilChanged(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if p := s.Preferences(); p.Mode != ModeBoth || p.Style != "auto" || p.Engine != "workbuddy" {
		t.Fatalf("built-in defaults wrong: %+v", p)
	}
	if _, err := s.SetPreferences(Preferences{Mode: ModeOutfit, Style: "speech", Prompt: " 深色西装 "}); err != nil {
		t.Fatal(err)
	}
	p := s.Preferences()
	if p.Mode != ModeOutfit || p.Style != "speech" || p.Prompt != "深色西装" || p.Engine != "workbuddy" {
		t.Fatalf("saved prefs not returned: %+v", p)
	}
	if _, err := s.SetPreferences(Preferences{Mode: "x"}); err == nil {
		t.Fatal("invalid prefs saved")
	}
}

func TestParseAnalysis(t *testing.T) {
	a, err := parseAnalysis("说明\n{\"analysis\":\"女性，白色T恤\",\"outfit\":\"米色针织\",\"background\":\"书房\",\"prompt_en\":\"Keep the exact same person, change outfit to a beige knit top and background to a cozy study.\"}")
	if err != nil || a.Outfit != "米色针织" {
		t.Fatalf("parse failed: %+v %v", a, err)
	}
	if _, err = parseAnalysis(`{"prompt_en":"short"}`); err == nil {
		t.Fatal("too-short prompt accepted")
	}
}

// Stream-json from the real CLI escapes the tool result JSON inside a string.
func TestGeneratedPathFromToolResult(t *testing.T) {
	dir := t.TempDir()
	img := filepath.Join(dir, "Keep_the_exact_2026.png")
	if err := os.WriteFile(img, []byte("png"), 0600); err != nil {
		t.Fatal(err)
	}
	line := `{"type":"user","message":{"content":[{"type":"tool_result","content":[{"type":"text","text":"{\"type\":\"image_gen_tool_result\",\"status\":\"completed\",\"images\":[{\"localPath\":\"` + img + `\"}]}"}]}]}}`
	if got := generatedPath(line, dir, snapshotDirFiles(dir), ".png"); got != img {
		t.Fatalf("got %q want %q", got, img)
	}
	res := streamResultText(line + "\n" + `{"type":"result","result":"ImageGen 失败：额度不足"}`)
	if res != "ImageGen 失败：额度不足" {
		t.Fatalf("result text %q", res)
	}
}

func TestPlatformJobLocksOneLook(t *testing.T) {
	calls := 0
	s := &Service{Root: t.TempDir(), Analyze: func(_ context.Context, ref, mode, style, _ string) (Look, string, error) {
		calls++
		return Look{Outfit: "深灰色修身西装套装，内搭白色衬衫", Background: "演讲舞台"}, "女性主讲人", nil
	}}
	s.Ctx = context.Background()
	j := Job{ID: testJobID, Mode: ModeOutfit, Style: "speech", Items: []Item{{Index: 6}, {Index: 17}, {Index: 5}}}
	look, note := s.platformLook(j)
	if calls != 1 || note != "女性主讲人" {
		t.Fatalf("analysis must run once per job: calls=%d note=%q", calls, note)
	}
	p := platformPrompt(ModeOutfit, "speech", "", look)
	if !strings.Contains(p, "服装唯一指定为：深灰色修身西装套装") || strings.Contains(p, "背景唯一指定为") {
		t.Fatalf("outfit-only prompt must lock outfit and not background: %s", p)
	}
	// Without vision, a fixed single-choice look is still used.
	s.Analyze = nil
	look, _ = s.platformLook(j)
	if look != defaultLook("speech") || strings.Contains(look.Outfit, "或") {
		t.Fatalf("fallback look not fixed: %+v", look)
	}
	for k, l := range defaultLooks {
		if strings.Contains(l.Outfit, "或") || strings.Contains(l.Background, "或") {
			t.Fatalf("default look %s offers alternatives", k)
		}
	}
}

func TestMultiPreferencesAndLegacyCompatibility(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	p, err := s.SetPreferences(Preferences{Engines: []string{"platform", "workbuddy"}, Styles: []string{"study", "speech", "business"}, Mode: ModeBoth})
	if err != nil || len(p.Engines) != 2 || len(p.Styles) != 3 || p.Engine != "platform" || p.Style != "study" {
		t.Fatal(p, err)
	}
	reloaded := (&Service{Root: s.Root}).Preferences()
	if len(reloaded.Engines) != 2 || len(reloaded.Styles) != 3 {
		t.Fatal(reloaded)
	}
	legacy, err := s.SetPreferences(Preferences{Engine: "workbuddy", Style: "grounded"})
	if err != nil || len(legacy.Engines) != 1 || legacy.Styles[0] != "grounded" {
		t.Fatal(legacy, err)
	}
	for _, bad := range []Preferences{{Engines: []string{}}, {Styles: []string{}}, {Engines: []string{"bogus"}}, {Styles: []string{"bogus"}}} {
		if _, err := s.SetPreferences(bad); err == nil {
			t.Fatal("invalid selection accepted", bad)
		}
	}
	if s.Preferences().Style != "grounded" {
		t.Fatal("invalid save changed defaults")
	}
}
