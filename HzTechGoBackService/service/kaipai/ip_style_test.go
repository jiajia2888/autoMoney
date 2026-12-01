package kaipai

import "testing"

func TestIPStyleSaveValidateClear(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if _, err := s.SetIPStyle(1, &IPStyle{Kind: "local", TemplateID: "../x", Label: "x"}); err == nil {
		t.Fatal("bad template accepted")
	}
	if _, err := s.SetIPStyle(1, &IPStyle{Kind: "kaipai", TaskName: "SKM0011", Label: "台式综艺", Preview: "javascript:alert(1)"}); err == nil {
		t.Fatal("bad preview accepted")
	}
	p := map[string]any{"parameter": map[string]any{"material_id": "SEC0002", "enable_quick_cut": true}}
	if _, err := s.SetIPStyle(1, &IPStyle{Kind: "kaipai", TaskName: "SKM0011", Params: p, Label: "网感模板 · 台式综艺", Preview: "https://x/a.png"}); err != nil {
		t.Fatal(err)
	}
	if _, err := s.SetIPStyle(2, &IPStyle{Kind: "local", TemplateID: "jianjie_huangbai", Label: "简洁黄白", Params: p}); err != nil {
		t.Fatal(err)
	}
	all, _ := s.IPStyles()
	if all["1"].TaskName != "SKM0011" || all["2"].Params != nil || all["2"].TemplateID != "jianjie_huangbai" {
		t.Fatalf("all=%+v", all)
	}
	all, _ = s.SetIPStyle(1, nil)
	if _, ok := all["1"]; ok || len(all) != 1 {
		t.Fatalf("clear failed: %+v", all)
	}
}

func TestSourceFileOnlyServesListedKeys(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if _, err := s.SourceFile(t.Context(), "upload:../../etc/passwd"); err == nil {
		t.Fatal("unlisted key served")
	}
}

func TestLocalRenderSlotsCapConcurrency(t *testing.T) {
	s := &Service{}
	for i := 0; i < MaxLocalRenders; i++ {
		select {
		case s.localSlot() <- struct{}{}:
		default:
			t.Fatalf("slot %d unavailable", i)
		}
	}
	select {
	case s.localSlot() <- struct{}{}:
		t.Fatal("more renders than MaxLocalRenders allowed at once")
	default:
	}
}
