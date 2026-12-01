package kaipai

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// IPStyle is an IP's favourite subtitle template, offered first wherever subtitles are chosen.
// Params is sent as-is to 开拍 (already wrapped, e.g. {"parameter":{"material_id":"SEC0002"}}).
type IPStyle struct {
	Kind       string         `json:"kind"` // local | kaipai
	TemplateID string         `json:"template_id,omitempty"`
	TaskName   string         `json:"task_name,omitempty"`
	Params     map[string]any `json:"params,omitempty"`
	Label      string         `json:"label"`
	Preview    string         `json:"preview,omitempty"`
	UpdatedAt  time.Time      `json:"updated_at"`
}

func (s *Service) ipStylesFile() string { return filepath.Join(s.Root, "ip-styles.json") }

func (s *Service) IPStyles() (map[string]IPStyle, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.readIPStylesLocked()
}

func (s *Service) readIPStylesLocked() (map[string]IPStyle, error) {
	out := map[string]IPStyle{}
	raw, err := os.ReadFile(s.ipStylesFile())
	if os.IsNotExist(err) {
		return out, nil
	}
	if err != nil {
		return nil, err
	}
	if err = json.Unmarshal(raw, &out); err != nil {
		return nil, errors.New("IP 常用风格文件损坏")
	}
	return out, nil
}

// SetIPStyle saves (or with nil clears) the IP's favourite style.
func (s *Service) SetIPStyle(ip uint64, st *IPStyle) (map[string]IPStyle, error) {
	if ip == 0 {
		return nil, errors.New("IP 编号无效")
	}
	if st != nil {
		st.Label = strings.TrimSpace(st.Label)
		switch st.Kind {
		case "local":
			if !templateIDPattern.MatchString(st.TemplateID) {
				return nil, errors.New("免费模版无效")
			}
			st.TaskName, st.Params = "", nil
		case "kaipai":
			if st.TaskName = strings.TrimSpace(st.TaskName); st.TaskName == "" || len(st.TaskName) > 64 {
				return nil, errors.New("开拍模版无效")
			}
			st.TemplateID = ""
		default:
			return nil, errors.New("风格类型无效")
		}
		if st.Label == "" || len([]rune(st.Label)) > 80 || len(st.Preview) > 1000 {
			return nil, errors.New("风格名称无效")
		}
		if st.Preview != "" && !strings.HasPrefix(st.Preview, "/api/v1/") && !strings.HasPrefix(st.Preview, "https://") {
			return nil, errors.New("预览地址无效")
		}
		st.UpdatedAt = time.Now()
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	all, err := s.readIPStylesLocked()
	if err != nil {
		return nil, err
	}
	key := strconv.FormatUint(ip, 10)
	if st == nil {
		delete(all, key)
	} else {
		all[key] = *st
	}
	if err = os.MkdirAll(s.Root, 0755); err != nil {
		return nil, err
	}
	b, _ := json.MarshalIndent(all, "", "  ")
	tmp := s.ipStylesFile() + ".tmp"
	if err = os.WriteFile(tmp, b, 0600); err != nil {
		return nil, err
	}
	return all, os.Rename(tmp, s.ipStylesFile())
}
