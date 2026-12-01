package production

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type SessionGuardStatus struct {
	Enabled         bool       `json:"enabled"`
	IntervalMinutes int        `json:"interval_minutes"`
	Status          string     `json:"status"` // unknown (including incomplete checks) | online | kicked_4017 | offline | unconfigured
	Message         string     `json:"message"`
	TeamNo          string     `json:"team_no,omitempty"`
	LastCheckedAt   *time.Time `json:"last_checked_at,omitempty"`
	NextCheckAt     *time.Time `json:"next_check_at,omitempty"`
}

var (
	guardMu     sync.Mutex
	guardStates = map[*Service]*SessionGuardStatus{}
)

func (s *Service) guardConfigPath() string {
	return filepath.Join(filepath.Dir(s.Root), "session_guard.json")
}

func (s *Service) ensureGuardStateLocked() *SessionGuardStatus {
	if st, ok := guardStates[s]; ok {
		return st
	}
	st := &SessionGuardStatus{
		Enabled:         true, // 默认打开
		IntervalMinutes: 20,
		Status:          "unknown",
		Message:         "等待首次检测超级编导在线状态",
	}
	if raw, err := os.ReadFile(s.guardConfigPath()); err == nil {
		var saved struct {
			Enabled         *bool `json:"enabled"`
			IntervalMinutes int   `json:"interval_minutes"`
		}
		if json.Unmarshal(raw, &saved) == nil {
			if saved.Enabled != nil {
				st.Enabled = *saved.Enabled
			}
			if saved.IntervalMinutes >= 5 && saved.IntervalMinutes <= 120 {
				st.IntervalMinutes = saved.IntervalMinutes
			}
		}
	}
	guardStates[s] = st
	return st
}

func (s *Service) saveGuardConfig(st *SessionGuardStatus) {
	_ = os.MkdirAll(filepath.Dir(s.guardConfigPath()), 0755)
	raw, _ := json.MarshalIndent(map[string]any{
		"enabled":          st.Enabled,
		"interval_minutes": st.IntervalMinutes,
	}, "", "  ")
	_ = os.WriteFile(s.guardConfigPath(), raw, 0600)
}

func (s *Service) SessionGuard() SessionGuardStatus {
	guardMu.Lock()
	defer guardMu.Unlock()
	st := s.ensureGuardStateLocked()
	cp := *st
	return cp
}

func (s *Service) SetKeepalive(enabled bool) SessionGuardStatus {
	guardMu.Lock()
	defer guardMu.Unlock()
	st := s.ensureGuardStateLocked()
	st.Enabled = enabled
	if enabled {
		next := time.Now().Add(time.Duration(st.IntervalMinutes) * time.Minute)
		st.NextCheckAt = &next
	} else {
		st.NextCheckAt = nil
	}
	s.saveGuardConfig(st)
	cp := *st
	return cp
}

func (s *Service) findActiveTeamNo() (string, string) {
	if s.DB == nil {
		return "", ""
	}
	var rows []struct {
		Name   string
		TeamNo string
	}
	_ = s.DB.Table("production_ips").Select("name, team_no").Where("TRIM(team_no) <> ''").Order("id ASC").Limit(1).Scan(&rows).Error
	if len(rows) == 0 {
		return "", ""
	}
	return strings.TrimSpace(rows[0].TeamNo), strings.TrimSpace(rows[0].Name)
}

func (s *Service) CheckSessionNow(ctx context.Context) SessionGuardStatus {
	teamNo, ipName := s.findActiveTeamNo()
	now := time.Now()
	if teamNo == "" {
		guardMu.Lock()
		defer guardMu.Unlock()
		st := s.ensureGuardStateLocked()
		st.Status = "unconfigured"
		st.TeamNo = ""
		st.Message = "尚未绑定超级编导团队号（可在「声音管理」配置）"
		st.LastCheckedAt = &now
		cp := *st
		return cp
	}

	var cat Catalog
	var err error
	if s.ReadCatalog != nil {
		cat, err = s.ReadCatalog(ctx, teamNo, ipName)
	} else {
		task, cancel := context.WithTimeout(ctx, 24*time.Second)
		cmd := exec.CommandContext(task, s.Python, s.Script, "--team-no", teamNo, "--ip", ipName, "--session-only")
		var out bytes.Buffer
		cmd.Stdout = &out
		cmd.Stderr = io.Discard
		runErr := cmd.Run()
		if task.Err() != nil {
			err = task.Err()
		} else if out.Len() > 0 && out.Len() <= 2*1024*1024 {
			err = json.Unmarshal(out.Bytes(), &cat)
		} else {
			err = io.ErrUnexpectedEOF
		}
		if err == nil && runErr != nil && cat.Error == "" {
			err = runErr
		}
		cancel()
	}

	guardMu.Lock()
	defer guardMu.Unlock()
	st := s.ensureGuardStateLocked()
	st.TeamNo = teamNo
	st.LastCheckedAt = &now
	if st.Enabled {
		next := now.Add(time.Duration(st.IntervalMinutes) * time.Minute)
		st.NextCheckAt = &next
	} else {
		st.NextCheckAt = nil
	}

	if err == nil && cat.Authenticated && cat.Error == "" && cat.TeamNo.String() == teamNo && cat.TeamID != 0 {
		st.Status = "online"
		st.Message = "超级编导在线 · 团队 " + teamNo
	} else {
		errText := cat.Error
		if errText == "" && err != nil {
			errText = err.Error()
		}
		if strings.Contains(errText, "4017") || strings.Contains(errText, "别处登录") {
			st.Status = "kicked_4017"
			st.Message = "超级编导已在别处登录被挤掉 (4017)，请重新扫码并暂停批量提交"
		} else if strings.Contains(errText, "4011") || strings.Contains(errText, "4012") || strings.Contains(errText, "未找到属于目标团队的有效本机会话") || strings.Contains(errText, "未找到本机超级编导的指定会话目录") {
			st.Status = "offline"
			st.Message = "未检测到目标团队的有效本机会话，请检查超级编导当前登录账号"
		} else {
			st.Status = "unknown"
			st.Message = "超级编导检测未完成，请稍后重试；这不代表客户端已退出登录"
		}
	}
	cp := *st
	return cp
}

func (s *Service) StartKeepalive(ctx context.Context) {
	go func() {
		// Initial check 5s after startup
		select {
		case <-ctx.Done():
			return
		case <-time.After(5 * time.Second):
		}
		if s.SessionGuard().Enabled {
			s.CheckSessionNow(ctx)
		}
		ticker := time.NewTicker(1 * time.Minute)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				st := s.SessionGuard()
				if !st.Enabled || st.Status == "kicked_4017" {
					continue
				}
				if st.LastCheckedAt == nil || time.Since(*st.LastCheckedAt) >= time.Duration(st.IntervalMinutes)*time.Minute {
					s.CheckSessionNow(ctx)
				}
			}
		}
	}()
}
