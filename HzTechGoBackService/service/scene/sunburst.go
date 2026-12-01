package scene

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"net/textproto"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

const sunburstModel = "xmlink/gpt-image-2.6-sunburst"
const sunburstUpstreamModel = "gpt-image-2.6-sunburst"
const sunburstSize = "1024x1536"

var sunburstImageLink = regexp.MustCompile(`!\[[^\]]*\]\((https?://[^\s)]+)\)`)

func (s *Service) sunburstConfigured() bool {
	c, _ := s.loadPortraitConfig()
	return strings.TrimSpace(c.RelayBaseURL) != "" && strings.TrimSpace(c.RelayAPIKey) != ""
}

// The relay uses a different model ID and wire protocol from the scheduler.
// The reference goes in image_url as our own public /image/host link (never inline
// base64, which the relay would store and bill as third-party storage).
func (s *Service) sunburstCall(ctx context.Context, method, path string, payload any, out any) error {
	c, _ := s.loadPortraitConfig()
	if !s.sunburstConfigured() {
		return errors.New("尚未配置 XMLink 直连地址和 Key")
	}
	var body io.Reader
	if payload != nil {
		raw, err := json.Marshal(payload)
		if err != nil {
			return err
		}
		body = bytes.NewReader(raw)
	}
	req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(c.RelayBaseURL, "/")+path, body)
	if err != nil {
		return errors.New("无法建立 XMLink 直连请求")
	}
	req.Header.Set("Authorization", "Bearer "+c.RelayAPIKey)
	req.Header.Set("Content-Type", "application/json")
	res, err := s.Client.Do(req)
	if err != nil {
		return errors.New("XMLink 直连中断或超时，请核查结果后再操作；不会自动重试")
	}
	defer res.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(res.Body, 8<<20))
	if err != nil {
		return errors.New("XMLink 直连响应读取失败，请核查结果；不会自动重试")
	}
	var failure struct {
		Error json.RawMessage `json:"error"`
	}
	_ = json.Unmarshal(raw, &failure)
	if res.StatusCode != http.StatusOK || len(failure.Error) > 0 && string(failure.Error) != "null" {
		message := strings.ReplaceAll(string(raw), c.RelayAPIKey, "[已隐藏]")
		return fmt.Errorf("XMLink 直连 HTTP %d：%s", res.StatusCode, truncateMsg(message, 500))
	}
	if json.Unmarshal(raw, out) != nil {
		return errors.New("XMLink 直连响应格式错误，请核查结果；不会自动重试")
	}
	return nil
}

func (s *Service) ImageCapabilities(ctx context.Context, model string) (map[string]any, error) {
	if model != sunburstModel {
		return s.Capabilities(ctx)
	}
	var out struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if err := s.sunburstCall(ctx, "GET", "/models", nil, &out); err != nil {
		return nil, err
	}
	for _, m := range out.Data {
		if m.ID == sunburstUpstreamModel {
			return map[string]any{"ref_media_ids": true, "reference_transport": "image_url", "model_id": sunburstModel}, nil
		}
	}
	return nil, errors.New("当前 XMLink Key 的模型目录没有 gpt-image-2.6-sunburst，请核对分组和模型授权")
}

// hostReference uploads a local reference to the platform's free public image
// host once and reuses the link (recorded next to the file) on later calls.
func (s *Service) hostReference(ctx context.Context, key, reference string) (string, error) {
	raw, err := os.ReadFile(reference)
	if err != nil {
		return "", err
	}
	record := reference + ".host.json"
	var cached struct {
		SHA string `json:"sha256"`
		URL string `json:"url"`
	}
	sum := sha256Hex(raw)
	if b, e := os.ReadFile(record); e == nil && json.Unmarshal(b, &cached) == nil && cached.SHA == sum && publicHostedURL(cached.URL) {
		return cached.URL, nil
	}
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	h := textproto.MIMEHeader{}
	h.Set("Content-Disposition", `form-data; name="file"; filename="reference.jpg"`)
	h.Set("Content-Type", "image/jpeg")
	f, err := w.CreatePart(h)
	if err == nil {
		_, err = f.Write(raw)
	}
	if err == nil {
		err = w.Close()
	}
	if err != nil {
		return "", err
	}
	var out struct {
		URL string `json:"url"`
	}
	if err = s.call(ctx, "POST", "/image/host", key, &body, w.FormDataContentType(), &out); err != nil {
		if strings.Contains(err.Error(), "HTTP 403") {
			return "", errors.New("平台外部 Key 缺少「外链图片托管」能力，参考图无法传到自有公网；未提交生图、未扣费。请在平台「系统设定 → 外部接入」为该 Key 勾选后重试")
		}
		return "", fmt.Errorf("参考图上传自有公网失败，未提交生图、未扣费：%w", err)
	}
	if !publicHostedURL(out.URL) {
		return "", errors.New("平台外链托管未返回有效的 https 链接；未提交生图、未扣费")
	}
	cached.SHA, cached.URL = sum, out.URL
	_ = atomicJSON(record, cached)
	return out.URL, nil
}

func publicHostedURL(raw string) bool {
	u, err := url.Parse(raw)
	return err == nil && u.Scheme == "https" && u.Host != "" && u.User == nil
}

func (s *Service) sunburstImage(ctx context.Context, key, reference, prompt string) ([]byte, error) {
	link, err := s.hostReference(ctx, key, reference)
	if err != nil {
		return nil, err
	}
	var out struct {
		ID      string `json:"id"`
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	// Without size the relay returns a 1254x1254 square; 1024x1536 is the vertical output (verified 2026-11-24).
	payload := map[string]any{"model": sunburstUpstreamModel, "stream": false, "size": sunburstSize, "messages": []any{
		map[string]any{"role": "user", "content": []any{
			map[string]any{"type": "text", "text": prompt},
			map[string]any{"type": "image_url", "image_url": map[string]any{"url": link}},
		}},
	}}
	if err = s.sunburstCall(ctx, "POST", "/chat/completions", payload, &out); err != nil {
		return nil, err
	}
	if len(out.Choices) != 1 {
		return nil, errors.New("XMLink 未返回单张图片结果，请核查任务；不会自动重试")
	}
	// Keep the returned object reference before downloading, so a media failure
	// can be inspected without paying for another image request.
	content := out.Choices[0].Message.Content
	cfg, _ := s.loadPortraitConfig()
	if cfg.RelayAPIKey != "" {
		content = strings.ReplaceAll(content, cfg.RelayAPIKey, "[已隐藏]")
	}
	receipt := map[string]string{"response_id": out.ID, "content": truncateMsg(content, 4000)}
	if err = atomicJSON(filepath.Join(filepath.Dir(reference), filepath.Base(reference)+".sunburst-response.json"), receipt); err != nil {
		return nil, errors.New("XMLink已返回结果，但本机响应记录保存失败；请核查任务，不要重复生图")
	}
	links := sunburstImageLink.FindAllStringSubmatch(out.Choices[0].Message.Content, -1)
	if len(links) != 1 {
		return nil, errors.New("XMLink 未返回单张图片链接，请核查任务；不会自动重试")
	}
	if err = checkMediaURL(links[0][1]); err != nil {
		return nil, err
	}
	// The media downloader never forwards relay credentials.
	return s.FetchImage(ctx, links[0][1])
}
