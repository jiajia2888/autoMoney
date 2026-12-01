package scene

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// PortraitConfig holds credentials for Volcengine Ark Portrait Asset Whitelisting
// (CreateAsset / GetAsset -> asset://asset-...) and the paired Seedance 2.0 relay.
type PortraitConfig struct {
	ArkEndpoint  string `json:"ark_endpoint"`
	ArkRegion    string `json:"ark_region"`
	ArkProject   string `json:"ark_project"`
	ArkGroupID   string `json:"ark_group_id"`
	ArkGroupName string `json:"ark_group_name"`
	VolcAK       string `json:"volc_ak"`
	VolcSK       string `json:"volc_sk"`
	RelayBaseURL string `json:"relay_base_url"`
	RelayAPIKey  string `json:"relay_api_key"`
}

func (c PortraitConfig) Ready() bool {
	return strings.TrimSpace(c.ArkEndpoint) != "" &&
		strings.TrimSpace(c.VolcAK) != "" &&
		strings.TrimSpace(c.VolcSK) != "" &&
		strings.TrimSpace(c.RelayBaseURL) != "" &&
		strings.TrimSpace(c.RelayAPIKey) != ""
}

func (c PortraitConfig) fingerprint() string {
	h := sha256.Sum256([]byte(strings.TrimSpace(c.VolcAK) + "|" +
		strings.TrimSpace(c.ArkProject) + "|" +
		strings.TrimSpace(c.ArkGroupID) + "|" +
		strings.TrimRight(strings.TrimSpace(c.RelayBaseURL), "/") + "|" +
		strings.TrimSpace(c.RelayAPIKey)))
	return hex.EncodeToString(h[:])
}

func (s *Service) loadPortraitConfig() (PortraitConfig, bool) {
	var cfg PortraitConfig
	if s.Root != "" {
		if b, err := os.ReadFile(filepath.Join(s.Root, "portrait_config.json")); err == nil {
			_ = json.Unmarshal(b, &cfg)
		}
	}
	envOverride := func(dst *string, key string) {
		if v := strings.TrimSpace(os.Getenv(key)); v != "" {
			*dst = v
		}
	}
	envOverride(&cfg.ArkEndpoint, "ARK_ASSET_OPENAPI_ENDPOINT")
	envOverride(&cfg.ArkRegion, "ARK_ASSET_REGION")
	envOverride(&cfg.ArkProject, "ARK_ASSET_PROJECT")
	envOverride(&cfg.ArkGroupID, "ARK_ASSET_GROUP_ID")
	envOverride(&cfg.ArkGroupName, "ARK_ASSET_GROUP_NAME")
	envOverride(&cfg.VolcAK, "VOLCENGINE_ACCESS_KEY")
	envOverride(&cfg.VolcSK, "VOLCENGINE_SECRET_KEY")
	envOverride(&cfg.RelayBaseURL, "SEEDANCE_RELAY_BASE_URL")
	envOverride(&cfg.RelayAPIKey, "SEEDANCE_RELAY_API_KEY")

	if cfg.ArkRegion == "" {
		cfg.ArkRegion = "cn-beijing"
	}
	if cfg.ArkProject == "" {
		cfg.ArkProject = "default"
	}
	if cfg.ArkGroupName == "" {
		cfg.ArkGroupName = "super-director-aigc-subjects"
	}
	return cfg, cfg.Ready()
}

func (s *Service) portraitReady() bool {
	_, ok := s.loadPortraitConfig()
	return ok
}

type portraitCacheEntry struct {
	MediaID     int64  `json:"media_id,omitempty"`
	SourceURL   string `json:"source_url"`
	ProviderID  string `json:"provider_id"`
	AssetURI    string `json:"asset_uri"`
	Status      string `json:"status"`
	Fingerprint string `json:"fingerprint"`
	UpdatedAt   int64  `json:"updated_at"`
}

func (s *Service) loadPortraitCache() map[string]portraitCacheEntry {
	out := map[string]portraitCacheEntry{}
	if s.Root == "" {
		return out
	}
	b, err := os.ReadFile(filepath.Join(s.Root, "portraits.json"))
	if err != nil {
		return out
	}
	_ = json.Unmarshal(b, &out)
	return out
}

func (s *Service) savePortraitCache(cache map[string]portraitCacheEntry) {
	if s.Root == "" {
		return
	}
	_ = atomicJSON(filepath.Join(s.Root, "portraits.json"), cache)
}

func sha256Hex(b []byte) string {
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:])
}

func hmacSHA256(k []byte, s string) []byte {
	h := hmac.New(sha256.New, k)
	h.Write([]byte(s))
	return h.Sum(nil)
}

// arkCall invokes Volcengine Ark Asset OpenAPI (Version=2024-01-01) with HMAC-SHA256 signature.
func (s *Service) arkCall(ctx context.Context, cfg PortraitConfig, action string, body any, out any) error {
	b, err := json.Marshal(body)
	if err != nil {
		return err
	}
	u, err := url.Parse(strings.TrimSpace(cfg.ArkEndpoint))
	if err != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Host == "" {
		return errors.New("人像加白接口配置无效")
	}
	u.Path = "/"
	q := url.Values{"Action": {action}, "Version": {"2024-01-01"}}
	u.RawQuery = q.Encode()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, u.String(), bytes.NewReader(b))
	if err != nil {
		return err
	}
	now := time.Now().UTC().Format("20060102T150405Z")
	date := now[:8]
	hashed := sha256Hex(b)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Date", now)
	req.Header.Set("X-Content-Sha256", hashed)
	names := "content-type;host;x-content-sha256;x-date"
	canonical := "POST\n/\n" + u.RawQuery + "\ncontent-type:application/json\nhost:" + u.Host + "\nx-content-sha256:" + hashed + "\nx-date:" + now + "\n\n" + names + "\n" + hashed
	scope := date + "/" + cfg.ArkRegion + "/ark/request"
	signingKey := hmacSHA256(hmacSHA256(hmacSHA256(hmacSHA256([]byte(cfg.VolcSK), date), cfg.ArkRegion), "ark"), "request")
	sig := hex.EncodeToString(hmacSHA256(signingKey, "HMAC-SHA256\n"+now+"\n"+scope+"\n"+sha256Hex([]byte(canonical))))
	req.Header.Set("Authorization", "HMAC-SHA256 Credential="+cfg.VolcAK+"/"+scope+", SignedHeaders="+names+", Signature="+sig)

	hc := s.Client
	if hc == nil {
		hc = &http.Client{Timeout: 45 * time.Second}
	}
	resp, err := hc.Do(req)
	if err != nil {
		return errors.New("人像加白服务连接失败")
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return errors.New("人像加白响应读取失败")
	}
	var envelope struct {
		Result           json.RawMessage
		ResponseMetadata struct {
			Error *struct {
				Code    string
				Message string
			}
		}
	}
	if json.Unmarshal(raw, &envelope) != nil {
		return errors.New("人像加白响应格式无效")
	}
	if e := envelope.ResponseMetadata.Error; e != nil {
		msg := e.Message
		for _, secret := range []string{cfg.VolcAK, cfg.VolcSK, cfg.RelayAPIKey} {
			if secret != "" {
				msg = strings.ReplaceAll(msg, secret, "[已隐藏]")
			}
		}
		return fmt.Errorf("人像加白失败 %s: %.250s", e.Code, msg)
	}
	if resp.StatusCode >= 400 {
		return fmt.Errorf("人像加白 HTTP %d", resp.StatusCode)
	}
	if out != nil {
		return json.Unmarshal(envelope.Result, out)
	}
	return nil
}

func (s *Service) ensureArkGroupID(ctx context.Context, cfg *PortraitConfig) (string, error) {
	if strings.TrimSpace(cfg.ArkGroupID) != "" {
		return strings.TrimSpace(cfg.ArkGroupID), nil
	}
	var res struct {
		Id      string
		GroupId string
	}
	err := s.arkCall(ctx, *cfg, "CreateAssetGroup", map[string]string{
		"Name":        cfg.ArkGroupName + "-" + strconv.FormatInt(time.Now().Unix(), 10),
		"Description": "autoMoney portrait whitelist group",
		"GroupType":   "AIGC",
		"ProjectName": cfg.ArkProject,
	}, &res)
	if err != nil {
		return "", err
	}
	gid := strings.TrimSpace(res.Id)
	if gid == "" {
		gid = strings.TrimSpace(res.GroupId)
	}
	if gid == "" {
		return "", errors.New("创建人像资产组未返回 GroupId")
	}
	cfg.ArkGroupID = gid
	if s.Root != "" {
		_ = atomicJSON(filepath.Join(s.Root, "portrait_config.json"), cfg)
	}
	return gid, nil
}

// WhitelistPortrait registers a public HTTPS image URL with Volcengine Ark CreateAsset
// and polls GetAsset until Status == "Active", returning "asset://<AssetId>".
func (s *Service) WhitelistPortrait(ctx context.Context, mediaID int64, publicURL string) (string, error) {
	cfg, ok := s.loadPortraitConfig()
	if !ok {
		return "", errors.New("人像加白认证尚未配置")
	}
	publicURL = strings.TrimSpace(publicURL)
	if !strings.HasPrefix(publicURL, "https://") {
		return "", errors.New("人像加白需要公网 HTTPS 图片地址")
	}
	fp := cfg.fingerprint()
	cacheKey := publicURL
	if mediaID > 0 {
		cacheKey = fmt.Sprintf("media:%d", mediaID)
	}

	s.mu.Lock()
	cache := s.loadPortraitCache()
	cached, hasCached := cache[cacheKey]
	if !hasCached && cacheKey != publicURL {
		cached, hasCached = cache[publicURL]
	}
	s.mu.Unlock()

	if hasCached && cached.ProviderID != "" && cached.Fingerprint == fp {
		var check struct {
			Status string
		}
		if err := s.arkCall(ctx, cfg, "GetAsset", map[string]string{
			"Id":          cached.ProviderID,
			"ProjectName": cfg.ArkProject,
		}, &check); err == nil && strings.EqualFold(check.Status, "Active") {
			return "asset://" + cached.ProviderID, nil
		}
	}

	groupID, err := s.ensureArkGroupID(ctx, &cfg)
	if err != nil {
		return "", err
	}
	name := fmt.Sprintf("portrait-%d.jpg", time.Now().Unix())
	if mediaID > 0 {
		name = fmt.Sprintf("portrait-%d.jpg", mediaID)
	}
	var created struct {
		Id      string
		AssetId string
	}
	if err := s.arkCall(ctx, cfg, "CreateAsset", map[string]string{
		"GroupId":     groupID,
		"URL":         publicURL,
		"AssetType":   "Image",
		"Name":        name,
		"ProjectName": cfg.ArkProject,
	}, &created); err != nil {
		return "", err
	}
	assetID := strings.TrimSpace(created.Id)
	if assetID == "" {
		assetID = strings.TrimSpace(created.AssetId)
	}
	if assetID == "" {
		return "", errors.New("人像加白未返回资产编号")
	}

	// Poll GetAsset until Active (typically 2-5 seconds)
	for attempt := 0; attempt < 45; attempt++ {
		var statusRes struct {
			Status string
		}
		if err := s.arkCall(ctx, cfg, "GetAsset", map[string]string{
			"Id":          assetID,
			"ProjectName": cfg.ArkProject,
		}, &statusRes); err == nil {
			switch strings.ToLower(strings.TrimSpace(statusRes.Status)) {
			case "active":
				entry := portraitCacheEntry{
					MediaID:     mediaID,
					SourceURL:   publicURL,
					ProviderID:  assetID,
					AssetURI:    "asset://" + assetID,
					Status:      "active",
					Fingerprint: fp,
					UpdatedAt:   time.Now().Unix(),
				}
				s.mu.Lock()
				cache := s.loadPortraitCache()
				cache[cacheKey] = entry
				cache[publicURL] = entry
				s.savePortraitCache(cache)
				s.mu.Unlock()
				return entry.AssetURI, nil
			case "failed", "rejected", "deleted", "expired":
				return "", fmt.Errorf("人像加白审核未通过（%s）", statusRes.Status)
			}
		}
		select {
		case <-ctx.Done():
			return "", ctx.Err()
		case <-time.After(2 * time.Second):
		}
	}
	return "", errors.New("人像加白审核等待超时，请稍后重试")
}

func relayAPIRoot(base string) string {
	b := strings.TrimRight(strings.TrimSpace(base), "/")
	if b == "" {
		return ""
	}
	if strings.HasSuffix(b, "/v1") || strings.Contains(b, "/v1/") {
		return b
	}
	return b + "/v1"
}

func extractRelayTaskID(body []byte) string {
	var m map[string]any
	if json.Unmarshal(body, &m) != nil {
		return ""
	}
	pick := func(src map[string]any) string {
		for _, k := range []string{"providerTaskId", "id", "task_id", "taskId"} {
			if s, ok := src[k].(string); ok && strings.TrimSpace(s) != "" {
				return strings.TrimSpace(s)
			}
		}
		return ""
	}
	if v := pick(m); v != "" {
		return v
	}
	for _, k := range []string{"data", "result"} {
		if sub, ok := m[k].(map[string]any); ok {
			if v := pick(sub); v != "" {
				return v
			}
		}
	}
	return ""
}

func extractRelayPollState(body []byte) (status, videoURL, failReason string) {
	var m map[string]any
	if json.Unmarshal(body, &m) != nil {
		return "", "", ""
	}
	str := func(src map[string]any, keys ...string) string {
		for _, k := range keys {
			if v, ok := src[k].(string); ok && strings.TrimSpace(v) != "" {
				return strings.TrimSpace(v)
			}
		}
		return ""
	}
	dataMap, _ := m["data"].(map[string]any)
	innerData, _ := dataMap["data"].(map[string]any)
	contentMap, _ := innerData["content"].(map[string]any)

	status = str(dataMap, "status", "state")
	if status == "" {
		status = str(innerData, "status", "state")
	}
	if status == "" {
		status = str(m, "status", "state")
	}

	videoURL = str(contentMap, "video_url", "url")
	if videoURL == "" {
		videoURL = str(innerData, "video_url", "result_url", "url")
	}
	if videoURL == "" {
		videoURL = str(dataMap, "result_url", "video_url", "url")
	}
	if videoURL == "" {
		videoURL = str(m, "video_url", "result_url", "url")
	}

	failReason = str(dataMap, "fail_reason", "error")
	if failReason == "" {
		failReason = str(innerData, "fail_reason", "error")
	}
	if failReason == "" {
		failReason = str(m, "fail_reason", "error", "message")
	}
	return status, videoURL, failReason
}

func (s *Service) submitSeedanceRelay(ctx context.Context, assetURI, prompt, idempotencyKey string, durationSec int, audio ...bool) (string, error) {
	cfg, ok := s.loadPortraitConfig()
	if !ok {
		return "", errors.New("Seedance 中转站尚未配置")
	}
	if !strings.HasPrefix(assetURI, "asset://asset-") {
		return "", errors.New("缺少有效的人像加白资产引用 asset://")
	}
	if durationSec < 4 {
		durationSec = 5
	}
	if durationSec > 15 {
		durationSec = 15
	}
	model := strings.TrimPrefix(seedanceModel, "xmlink/")
	generateAudio := true
	if len(audio) > 0 {
		generateAudio = audio[0]
	}
	metadata := map[string]any{
		"duration":       durationSec,
		"ratio":          "9:16",
		"resolution":     "720p",
		"generate_audio": generateAudio,
		"watermark":      false,
		"content": []map[string]any{
			{
				"type":      "image_url",
				"role":      "reference_image",
				"image_url": map[string]string{"url": assetURI},
			},
		},
	}
	metaJSON, err := json.Marshal(metadata)
	if err != nil {
		return "", err
	}
	fields := map[string]string{
		"model":           model,
		"prompt":          prompt,
		"duration":        strconv.Itoa(durationSec),
		"metadata":        string(metaJSON),
		"client_token":    idempotencyKey,
		"idempotency_key": idempotencyKey,
	}
	var buf bytes.Buffer
	mw := multipart.NewWriter(&buf)
	for _, k := range []string{"model", "prompt", "duration", "metadata", "client_token", "idempotency_key"} {
		if v, exists := fields[k]; exists {
			if err := mw.WriteField(k, v); err != nil {
				return "", err
			}
		}
	}
	if err := mw.Close(); err != nil {
		return "", err
	}
	createURL := relayAPIRoot(cfg.RelayBaseURL) + "/videos"
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, createURL, &buf)
	if err != nil {
		return "", err
	}
	req.Header.Set("Content-Type", mw.FormDataContentType())
	req.Header.Set("Authorization", "Bearer "+strings.TrimSpace(cfg.RelayAPIKey))

	hc := s.Client
	if hc == nil {
		hc = &http.Client{Timeout: 90 * time.Second}
	}
	resp, err := hc.Do(req)
	if err != nil {
		return "", fmt.Errorf("Seedance 中转站请求中断或超时：%w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if resp.StatusCode >= 400 {
		msg := strings.ReplaceAll(string(body), cfg.RelayAPIKey, "[已隐藏]")
		return "", fmt.Errorf("中转站创建任务失败: http=%d resp=%s", resp.StatusCode, truncateMsg(msg, 280))
	}
	taskID := extractRelayTaskID(body)
	if taskID == "" {
		return "", fmt.Errorf("中转站未返回任务编号: %s", truncateMsg(string(body), 200))
	}
	return taskID, nil
}

func (s *Service) pollSeedanceRelayOnce(ctx context.Context, taskID string) (status, videoURL, failReason string, err error) {
	cfg, ok := s.loadPortraitConfig()
	if !ok {
		return "", "", "", errors.New("Seedance 中转站尚未配置")
	}
	statusURL := relayAPIRoot(cfg.RelayBaseURL) + "/video/generations/" + url.PathEscape(strings.TrimSpace(taskID))
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, statusURL, nil)
	if err != nil {
		return "", "", "", err
	}
	req.Header.Set("Authorization", "Bearer "+strings.TrimSpace(cfg.RelayAPIKey))
	hc := s.Client
	if hc == nil {
		hc = &http.Client{Timeout: 45 * time.Second}
	}
	resp, err := hc.Do(req)
	if err != nil {
		return "", "", "", err
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if resp.StatusCode >= 400 {
		msg := strings.ReplaceAll(string(body), cfg.RelayAPIKey, "[已隐藏]")
		return "", "", "", fmt.Errorf("中转站轮询 HTTP %d: %s", resp.StatusCode, truncateMsg(msg, 200))
	}
	st, vurl, fail := extractRelayPollState(body)
	return st, vurl, fail, nil
}
