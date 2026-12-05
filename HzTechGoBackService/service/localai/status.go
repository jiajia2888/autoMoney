package localai

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"time"
)

const Endpoint = "http://127.0.0.1:8188"

type Status struct {
	URL       string          `json:"url"`
	Online    bool            `json:"online"`
	Message   string          `json:"message"`
	CheckedAt time.Time       `json:"checked_at"`
	Nodes     map[string]bool `json:"nodes"`
}

type Service struct{ Client *http.Client }

func New() *Service {
	return &Service{Client: &http.Client{
		Timeout:       4 * time.Second,
		Transport:     &http.Transport{Proxy: nil, MaxIdleConnsPerHost: 2},
		CheckRedirect: func(*http.Request, []*http.Request) error { return errors.New("unexpected redirect") },
	}}
}

func (s *Service) read(ctx context.Context, path string, out any) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, Endpoint+path, nil)
	if err != nil {
		return err
	}
	resp, err := s.Client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return errors.New("unexpected HTTP status")
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 16<<20)).Decode(out)
}

// Probe reports service readiness only. It never submits an inference job.
func (s *Service) Probe(ctx context.Context) Status {
	st := Status{URL: Endpoint, CheckedAt: time.Now(), Nodes: map[string]bool{}}
	var stats struct {
		System map[string]json.RawMessage `json:"system"`
	}
	if err := s.read(ctx, "/system_stats", &stats); err != nil || stats.System == nil {
		st.Message = "ComfyUI 未就绪，请先运行本地启动脚本，再检测连接。"
		return st
	}
	st.Online = true
	var nodes map[string]json.RawMessage
	if err := s.read(ctx, "/object_info", &nodes); err != nil || nodes == nil {
		st.Message = "ComfyUI 在线，但节点检测失败；请重试检测。"
		return st
	}
	for _, name := range []string{"LocalCosyVoice", "LocalEchoMimic", "Wan22ImageToVideoLatent", "UNETLoader"} {
		_, st.Nodes[name] = nodes[name]
	}
	st.Message = "ComfyUI 在线。节点可用不代表模型生成已验收；请先用短文案测试。"
	return st
}
