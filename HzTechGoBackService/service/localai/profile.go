package localai

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"unicode/utf8"
)

var profileMu sync.Mutex

func ValidateProfile(p *IPProfile) error {
	if p.Voice.Speed == 0 {
		p.Voice.Speed = 1
	}
	if p.Voice.Mode == "" {
		p.Voice.Mode = "cross_lingual"
	}
	if p.Presenter.Steps == 0 {
		p.Presenter.Steps = 5
	}
	if p.Presenter.Prompt == "" {
		p.Presenter.Prompt = "A woman speaking naturally to the camera, subtle lip movements, minimal head movement, steady camera and background."
	}
	if p.Voice.Speed < 0.75 || p.Voice.Speed > 1.3 || p.Voice.Seed < 0 || p.Voice.Seed > 2147483647 || p.Presenter.Seed < 0 || p.Presenter.Seed > 2147483647 || (p.Presenter.Steps != 5 && p.Presenter.Steps != 10) || utf8.RuneCountInString(p.Presenter.Prompt) > 1000 {
		return errors.New("请检查语速、随机种子和人物参数")
	}
	if p.Voice.Mode != "cross_lingual" && p.Voice.Mode != "zero_shot" && p.Voice.Mode != "instruct2" {
		return errors.New("声音模式无效")
	}
	if utf8.RuneCountInString(p.Voice.Instruction) > 300 || (p.Presenter.Stability != "" && p.Presenter.Stability != "reanchor8") {
		return errors.New("请检查声音语气和人物稳定模式")
	}
	if p.Voice.Mode == "zero_shot" && strings.TrimSpace(p.Voice.ReferenceText) == "" {
		return errors.New("原文克隆需要参考录音的准确台词")
	}
	if utf8.RuneCountInString(p.Voice.ReferenceText) > 1000 {
		return errors.New("参考原文过长")
	}
	return nil
}

// Save only editable settings. Identity paths always come from the server.
func SaveProfile(root string, p IPProfile) error {
	if utf8.RuneCountInString(strings.TrimSpace(p.Name)) < 1 || utf8.RuneCountInString(p.Name) > 60 {
		return errors.New("IP名称需为1至60字")
	}
	if err := ValidateProfile(&p); err != nil {
		return err
	}
	profileMu.Lock()
	defer profileMu.Unlock()
	data, err := json.MarshalIndent(p, "", "  ")
	if err != nil {
		return err
	}
	path := filepath.Join(root, "ip-profiles", "food-presenter-01", "settings.json")
	if err = os.WriteFile(path+".tmp", data, 0600); err != nil {
		return err
	}
	return os.Rename(path+".tmp", path)
}
