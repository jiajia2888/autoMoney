package workbuddyconnection

import (
	"automoney/util/proctree"
	"automoney/util/workbuddy"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"log"
	"net"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

var ansiEscapeRe = regexp.MustCompile(`\x1b\[[0-9;]*[a-zA-Z]`)

type Status struct {
	Installed bool       `json:"installed"`
	State     string     `json:"state"`
	Message   string     `json:"message"`
	CheckedAt *time.Time `json:"checked_at,omitempty"`
}

type Service struct {
	mu     sync.Mutex
	status Status
	Find   func() (string, string)
	Probe  func(context.Context, string, string) (string, error)
	// File persists the last explicit check so a service restart (e.g. after an
	// app update) does not reset the chip to "未检测". Empty = memory only.
	File   string
	loaded bool
}

func (s *Service) load() {
	if s.loaded || s.File == "" {
		return
	}
	s.loaded = true
	var st Status
	if b, err := os.ReadFile(s.File); err == nil && json.Unmarshal(b, &st) == nil && st.State != "checking" && st.CheckedAt != nil {
		s.status = st
	}
}

func (s *Service) persist(st Status) {
	if s.File == "" {
		return
	}
	if b, err := json.Marshal(st); err == nil {
		_ = os.WriteFile(s.File, b, 0600)
	}
}

func (s *Service) find() (string, string) {
	if s.Find != nil {
		return s.Find()
	}
	return workbuddy.Find()
}

func (s *Service) Snapshot() Status {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	n, e := s.find()
	if n == "" || e == "" {
		return Status{State: "not_installed", Message: "未找到 WorkBuddy CLI 或运行环境"}
	}
	st := s.status
	st.Installed = true
	if st.State == "" {
		st.State = "unchecked"
		st.Message = "CLI 已安装，尚未核验认证与模型连接"
	}
	return st
}

// Verify runs only on an explicit user action. Concurrent clicks share one probe.
func (s *Service) Verify(ctx context.Context) Status {
	s.mu.Lock()
	s.load()
	if s.status.State == "checking" {
		st := s.status
		s.mu.Unlock()
		return st
	}
	n, e := s.find()
	if n == "" || e == "" {
		s.status = Status{State: "not_installed", Message: "未找到 WorkBuddy CLI 或运行环境"}
		st := s.status
		s.mu.Unlock()
		return st
	}
	s.status = Status{Installed: true, State: "checking", Message: "正在核验 CLI 认证与文本模型连接"}
	s.mu.Unlock()
	ctx, cancel := context.WithTimeout(ctx, 35*time.Second)
	defer cancel()
	probe := s.Probe
	if probe == nil {
		probe = runProbe
	}
	text, err := probe(ctx, n, e)
	now := time.Now()
	st := Status{Installed: true, CheckedAt: &now}
	switch {
	case strings.Contains(text, "Authentication required") || strings.Contains(text, "auth_required") || strings.Contains(text, "not logged in") || strings.Contains(text, "请先登录"):
		st.State = "auth_error"
		st.Message = "CLI 认证不可用，未取得可用登录态；本机内置精简版可能无法读取客户端认证，不能仅靠桌面已登录判断可用"
	case ctx.Err() != nil || errors.Is(err, context.DeadlineExceeded):
		st.State = "error"
		st.Message = "CLI 检测超时，暂未确认连接；不代表登录失效"
	case err != nil:
		st.State = "error"
		st.Message = "CLI 执行失败，尚未确认认证与模型连接"
	case isProbeOK(text):
		st.State = "connected"
		st.Message = "本次 CLI 文本请求核验通过；生图/视频能力仍以实际任务结果为准"
	default:
		log.Printf("workbuddy probe unexpected reply: len=%d", len(strings.TrimSpace(text)))
		st.State = "error"
		st.Message = "CLI 未返回有效检测结果；退出码为零不代表连接成功"
	}
	s.mu.Lock()
	s.status = st
	s.mu.Unlock()
	s.persist(st)
	return st
}

func isProbeOK(text string) bool {
	cleaned := ansiEscapeRe.ReplaceAllString(text, "")
	if strings.Contains(strings.ToUpper(cleaned), "AUTOMONEY_OK") {
		return true
	}
	var lastLine string
	for _, line := range strings.Split(cleaned, "\n") {
		if t := strings.TrimSpace(line); t != "" {
			lastLine = t
		}
	}
	lastLine = strings.TrimRight(lastLine, ".!。！ ")
	return strings.EqualFold(lastLine, "OK")
}

func runProbe(ctx context.Context, node, entry string) (string, error) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return "", err
	}
	port := l.Addr().(*net.TCPAddr).Port
	l.Close()
	dir, err := os.MkdirTemp("", "automoney-workbuddy-check-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(dir)
	cmd := exec.CommandContext(ctx, node, entry, "-p", "--port", strconv.Itoa(port), "--output-format", "text", "--no-session-persistence", "--tools", "", "--permission-mode", "bypassPermissions", "--strict-mcp-config", "--mcp-config", `{"mcpServers":{}}`, "--max-turns", "1")
	cmd.Dir = dir
	cmd.Env = workbuddy.CleanEnv()
	cmd.Stdin = strings.NewReader("仅回复 AUTOMONEY_OK，不要调用任何工具。")
	proctree.Group(cmd)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	err = cmd.Run()
	combined := stdout.String() + "\n" + stderr.String()
	if strings.Contains(combined, "Authentication required") || strings.Contains(combined, "auth_required") || strings.Contains(combined, "not logged in") || strings.Contains(combined, "请先登录") {
		return combined, err
	}
	if strings.TrimSpace(stdout.String()) != "" {
		return stdout.String(), err
	}
	return combined, err
}
