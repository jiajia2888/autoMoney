// Package scene orchestrates reference-image generation and first-frame video jobs.
package scene

import (
	"automoney/service/frames"
	"automoney/service/production"
	"bytes"
	"context"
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
	"regexp"
	"strings"
	"sync"
	"time"
)

const BaseURL = "https://tw.hzxaitoy.com/api/scheduler"

var validID = regexp.MustCompile(`^[a-f0-9]{32}$`)

type Config struct {
	Key string `json:"key"`
}
type Item struct {
	SelectionDeleted bool   `json:"selection_deleted,omitempty"`
	Index            int    `json:"index"`
	Status           string `json:"status"`
	Error            string `json:"error,omitempty"`
	AssetID          uint64 `json:"asset_id,omitempty"`
	MediaID          int64  `json:"media_id,omitempty"`
	ImageURL         string `json:"image_url,omitempty"`
	PortraitAssetURI string `json:"portrait_asset_uri,omitempty"`
	VideoID          int64  `json:"video_id,omitempty"`
	VideoTaskID      string `json:"video_task_id,omitempty"`
	VideoStatus      string `json:"video_status,omitempty"`
	VideoURL         string `json:"video_url,omitempty"`
	VideoError       string `json:"video_error,omitempty"`
	VideoProgress    int    `json:"video_progress,omitempty"`
	VideoStage       string `json:"video_stage,omitempty"`
	Analysis         string `json:"analysis,omitempty"`
	Outfit           string `json:"outfit,omitempty"`
	Background       string `json:"background,omitempty"`
}
type Job struct {
	ID            string         `json:"id"`
	IPID          uint64         `json:"ip_id"`
	VideoID       uint64         `json:"video_id"`
	Engine        string         `json:"engine,omitempty"`
	Mode          string         `json:"mode,omitempty"`
	Style         string         `json:"style,omitempty"`
	Prompt        string         `json:"prompt"`
	OutfitRef     string         `json:"outfit_ref,omitempty"`
	ImageModel    string         `json:"image_model"`
	VideoModel    string         `json:"video_model"`
	Status        string         `json:"status"`
	CreatedAt     time.Time      `json:"created_at"`
	Items         []Item         `json:"items"`
	Combo         *Combo         `json:"combo,omitempty"`
	SeedanceCombo *SeedanceCombo `json:"seedance_combo,omitempty"`
	Motion        *Motion        `json:"motion,omitempty"`
}
type Input struct {
	Indices    []int  `json:"indices"`
	ID         string `json:"id"`
	VideoID    uint64 `json:"video_id"`
	Engine     string `json:"engine"`
	Mode       string `json:"mode"`
	Style      string `json:"style"`
	Prompt     string `json:"prompt"`
	OutfitRef  string `json:"outfit_ref,omitempty"`
	ImageModel string `json:"image_model"`
	VideoModel string `json:"video_model"`
}
type Service struct {
	Root              string
	Base              string
	Python            string
	CleanScript       string
	Frames            *frames.Service
	Production        *production.Service
	Ctx               context.Context
	mu                sync.Mutex
	videoMu           sync.Mutex
	Client            *http.Client
	FetchImage        func(context.Context, string) ([]byte, error)
	WorkBuddyGenerate func(ctx context.Context, kind, inputPath, prompt, outputPath string) error
	// Analyze (optional) understands the first reference once and returns one concrete look for the whole job.
	Analyze func(ctx context.Context, refPath, mode, style, extra string) (Look, string, error)
}

func (s *Service) Init() error {
	if s.Base == "" {
		s.Base = BaseURL
	}
	if s.Ctx == nil {
		s.Ctx = context.Background()
	}
	if s.FetchImage == nil {
		s.FetchImage = DownloadImage
	}
	if s.Client == nil {
		s.Client = &http.Client{Timeout: 180 * time.Second, CheckRedirect: func(r *http.Request, via []*http.Request) error { return http.ErrUseLastResponse }}
	}
	if err := os.MkdirAll(s.Root, 0700); err != nil {
		return err
	}
	jobs, _ := filepath.Glob(filepath.Join(s.Root, "*.json"))
	for _, p := range jobs {
		if !validID.MatchString(strings.TrimSuffix(filepath.Base(p), ".json")) {
			continue
		}
		var j Job
		b, e := os.ReadFile(p)
		if e != nil || json.Unmarshal(b, &j) != nil {
			continue
		}
		dirty := false
		if j.Status == "running" {
			j.Status = "interrupted"
			for i := range j.Items {
				if j.Items[i].Status == "submitting" {
					j.Items[i].Status = "unknown"
					j.Items[i].Error = "服务中断，提交结果未知，请先核对平台任务，勿重复生成"
				} else if j.Items[i].Status == "queued" {
					j.Items[i].Status = "interrupted"
				}
			}
			dirty = true
		}
		if j.Combo != nil && j.Combo.Status == "running" {
			j.Combo.Status = "failed"
			j.Combo.Error = "服务中断，请核对后重新生成视频"
			dirty = true
		}
		if j.Motion != nil && j.Motion.Status == "running" {
			j.Motion.Status = "failed"
			j.Motion.Error = "服务中断；已完成的分段已保留，点「继续」只生成剩余分段"
			dirty = true
		}
		if j.SeedanceCombo != nil && j.SeedanceCombo.Status == "running" {
			if !s.tryResumeSeedancePoll(j) {
				j.SeedanceCombo.Status = "failed"
				j.SeedanceCombo.Error = "服务中断，可恢复原任务；不会自动重新提交"
				dirty = true
			}
		}
		for i := range j.Items {
			if j.Items[i].VideoStatus == "running" {
				j.Items[i].VideoStatus = "failed"
				j.Items[i].VideoError = "服务中断，请重新点击生成无水印视频"
				j.Items[i].VideoStage = "WorkBuddy 10秒视频生成中断"
				dirty = true
			}
		}
		if dirty {
			if e = s.save(j); e != nil {
				return e
			}
		}
	}
	return nil
}
func atomicJSON(path string, v any) error {
	b, e := json.MarshalIndent(v, "", "  ")
	if e != nil {
		return e
	}
	f, e := os.CreateTemp(filepath.Dir(path), ".scene-*")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	if _, e = f.Write(b); e == nil {
		e = f.Sync()
	}
	ce := f.Close()
	if e == nil {
		e = ce
	}
	if e != nil {
		return e
	}
	return os.Rename(f.Name(), path)
}
func (s *Service) save(j Job) error { return atomicJSON(filepath.Join(s.Root, j.ID+".json"), j) }
func (s *Service) key() (string, error) {
	b, e := os.ReadFile(filepath.Join(s.Root, "connection.json"))
	if e != nil {
		return "", errors.New("请先在生成接口设置中保存平台外部 API Key")
	}
	var c Config
	if json.Unmarshal(b, &c) != nil || c.Key == "" {
		return "", errors.New("尚未配置平台外部 API Key")
	}
	return c.Key, nil
}
func (s *Service) Configured() bool { _, e := s.key(); return e == nil }
func (s *Service) SetKey(key string) error {
	key = strings.TrimSpace(key)
	if len(key) < 8 || len(key) > 512 || strings.ContainsAny(key, "\r\n") {
		return errors.New("请填写有效的平台外部 API Key")
	}
	return atomicJSON(filepath.Join(s.Root, "connection.json"), Config{key})
}
func (s *Service) call(ctx context.Context, method, path, key string, body io.Reader, ct string, out any) error {
	req, e := http.NewRequestWithContext(ctx, method, s.Base+path, body)
	if e != nil {
		return errors.New("无法建立平台请求")
	}
	req.Header.Set("X-API-Key", key)
	if ct != "" {
		req.Header.Set("Content-Type", ct)
	}
	res, e := s.Client.Do(req)
	if e != nil {
		return errors.New("平台请求中断或超时，提交结果可能未知")
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("平台 HTTP %d，请检查接口版本、外部 Key 及权限", res.StatusCode)
	}
	var env struct {
		Code    *int            `json:"code"`
		Message string          `json:"message"`
		Data    json.RawMessage `json:"data"`
	}
	if json.NewDecoder(io.LimitReader(res.Body, 4<<20)).Decode(&env) != nil || env.Code == nil {
		return errors.New("平台响应格式错误")
	}
	if *env.Code != 0 {
		return fmt.Errorf("平台拒绝请求：%s", strings.ReplaceAll(env.Message, key, "[已隐藏]"))
	}
	if out != nil {
		return json.Unmarshal(env.Data, out)
	}
	return nil
}
func (s *Service) jsonCall(ctx context.Context, method, path, key string, in, out any) error {
	var b io.Reader
	if in != nil {
		raw, e := json.Marshal(in)
		if e != nil {
			return e
		}
		b = bytes.NewReader(raw)
	}
	return s.call(ctx, method, path, key, b, "application/json", out)
}
func (s *Service) Capabilities(ctx context.Context) (map[string]any, error) {
	key, e := s.key()
	if e != nil {
		return nil, e
	}
	var out map[string]any
	e = s.jsonCall(ctx, "GET", "/image/capabilities", key, nil, &out)
	if e != nil {
		return nil, fmt.Errorf("平台参考图能力核验失败，暂不提交生图：%w", e)
	}
	return out, nil
}
func (s *Service) Models(ctx context.Context, kind string) (json.RawMessage, error) {
	if kind != "image" && kind != "video" {
		return nil, errors.New("无效模型类型")
	}
	key, e := s.key()
	if e != nil {
		return nil, e
	}
	var out json.RawMessage
	e = s.jsonCall(ctx, "GET", "/models?kind="+kind, key, nil, &out)
	if e == nil && kind == "image" && s.sunburstConfigured() {
		var catalog map[string]any
		if json.Unmarshal(out, &catalog) == nil {
			models, _ := catalog["models"].([]any)
			models = append(models, map[string]any{"id": sunburstModel, "kind": "image", "provider": "xmlink", "display_name": "XMLink · GPT Image 2.6 Sunburst", "enabled": true, "supports_ref_image": true})
			catalog["models"], catalog["count"] = models, len(models)
			out, e = json.Marshal(catalog)
		}
	}
	return out, e
}
func (s *Service) Get(ip uint64, id string) (Job, error) {
	var j Job
	if !validID.MatchString(id) {
		return j, errors.New("无效任务编号")
	}
	b, e := os.ReadFile(filepath.Join(s.Root, id+".json"))
	if e != nil {
		return j, e
	}
	if e = json.Unmarshal(b, &j); e != nil {
		return j, e
	}
	if j.IPID != ip {
		return Job{}, errors.New("任务不属于当前IP")
	}
	for i := range j.Items {
		_, err := os.Stat(s.selectionDeletePath(id, j.Items[i].Index))
		if err != nil && !os.IsNotExist(err) {
			return Job{}, err
		}
		j.Items[i].SelectionDeleted = err == nil
	}
	return j, nil
}
func (s *Service) List(ip uint64) ([]Job, error) {
	paths, e := filepath.Glob(filepath.Join(s.Root, "*.json"))
	if e != nil {
		return nil, e
	}
	out := []Job{}
	for _, p := range paths {
		id := strings.TrimSuffix(filepath.Base(p), ".json")
		if !validID.MatchString(id) {
			continue
		}
		if j, e := s.Get(ip, id); e == nil {
			out = append(out, j)
		}
	}
	return out, nil
}
func (s *Service) Start(ctx context.Context, ip uint64, in Input) (Job, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	in.Prompt = strings.TrimSpace(in.Prompt)
	if !validID.MatchString(in.ID) || in.VideoID == 0 || len([]rune(in.Prompt)) > 1000 {
		return Job{}, errors.New("请选择视频，补充要求不超过1000字")
	}
	mode, style, err := normalizeStyle(in.Mode, in.Style)
	if err != nil {
		return Job{}, err
	}
	in.Mode, in.Style = mode, style
	engine := strings.TrimSpace(in.Engine)
	if engine == "" {
		if in.ImageModel != "" || in.VideoModel != "" {
			engine = "platform"
		} else {
			engine = "workbuddy"
		}
	}
	if engine != "workbuddy" && engine != "platform" {
		return Job{}, errors.New("无效生成引擎，仅支持 workbuddy 或 platform")
	}
	if j, e := s.Get(ip, in.ID); e == nil {
		if j.Engine != engine || j.OutfitRef != strings.TrimSpace(in.OutfitRef) || !sameSelection(j.Items, in.Indices) || j.VideoID != in.VideoID || j.Prompt != in.Prompt || jobMode(j) != in.Mode || jobStyle(j) != in.Style {
			return Job{}, errors.New("任务编号已用于不同输入")
		}
		if engine == "platform" && (j.ImageModel != in.ImageModel || j.VideoModel != in.VideoModel) {
			return Job{}, errors.New("任务编号已用于不同输入")
		}
		return j, nil
	}
	if _, e := s.Production.IP(ip); e != nil {
		return Job{}, e
	}
	var key string
	if engine == "platform" {
		if !(strings.HasPrefix(in.ImageModel, "xmlink/") && strings.Contains(in.ImageModel, "seedream") || in.ImageModel == "xmlink/gpt-image-2" || in.ImageModel == sunburstModel) || !strings.HasPrefix(in.VideoModel, "xmlink/") || !strings.Contains(in.VideoModel, "seedance-2") {
			return Job{}, errors.New("请选择 XMLink GPT Image 2 或 Seedream 图片模型及 Seedance 2.0 视频模型")
		}
		caps, e := s.ImageCapabilities(ctx, in.ImageModel)
		if e != nil {
			return Job{}, e
		}
		if caps["ref_media_ids"] != true {
			return Job{}, errors.New("平台外部参考图未开放，不会降级为纯文字生图")
		}
		key, e = s.key()
		if e != nil {
			return Job{}, e
		}
	} else {
		if !s.WorkBuddyAvailable() {
			return Job{}, errors.New("未检测到本机 WorkBuddy CLI，请确认已安装或切换到自有模型")
		}
		in.ImageModel = "workbuddy/ImageGen"
		in.VideoModel = "workbuddy/VideoGen"
	}
	pick := s.Frames.GetPick(in.VideoID)
	if pick.Status != "success" || len(pick.TopFrames) == 0 {
		return Job{}, errors.New("请先在第2步至少选择1张优图")
	}
	selected := make(map[int]bool)
	if in.Indices != nil {
		if len(in.Indices) == 0 || len(in.Indices) > 3 {
			return Job{}, errors.New("请选择1至3张优图")
		}
		for _, index := range in.Indices {
			found := false
			for _, frame := range pick.TopFrames {
				if frame.Index == index {
					found = true
					break
				}
			}
			if !found || selected[index] {
				return Job{}, errors.New("勾选的图片不在当前优图中或重复，请刷新后重试")
			}
			selected[index] = true
		}
	}
	in.OutfitRef = strings.TrimSpace(in.OutfitRef)
	j := Job{ID: in.ID, IPID: ip, VideoID: in.VideoID, Engine: engine, Mode: in.Mode, Style: in.Style, Prompt: in.Prompt, OutfitRef: in.OutfitRef, ImageModel: in.ImageModel, VideoModel: in.VideoModel, Status: "running", CreatedAt: time.Now(), Items: []Item{}}
	dir := filepath.Join(s.Root, in.ID)
	if e := os.Mkdir(dir, 0700); e != nil {
		return Job{}, errors.New("任务目录已存在，请先检查原任务")
	}
	if in.OutfitRef != "" {
		refSrc, e := s.OutfitRefFile(in.OutfitRef)
		if e != nil {
			_ = os.RemoveAll(dir)
			return Job{}, e
		}
		refBytes, e := os.ReadFile(refSrc)
		if e != nil {
			_ = os.RemoveAll(dir)
			return Job{}, errors.New("读取服装参考图失败")
		}
		ext := filepath.Ext(refSrc)
		if ext == "" {
			ext = ".jpg"
		}
		if e = os.WriteFile(filepath.Join(dir, "outfit_ref"+ext), refBytes, 0600); e != nil {
			_ = os.RemoveAll(dir)
			return Job{}, e
		}
	}
	for _, p := range pick.TopFrames {
		if in.Indices != nil && !selected[p.Index] {
			continue
		}
		src, e := s.Frames.Image(in.VideoID, p.Index, frames.PipelineOptions)
		if e != nil {
			return Job{}, e
		}
		b, e := os.ReadFile(src)
		if e != nil {
			return Job{}, e
		}
		if e = os.WriteFile(filepath.Join(dir, fmt.Sprintf("%d.jpg", p.Index)), b, 0600); e != nil {
			return Job{}, e
		}
		j.Items = append(j.Items, Item{Index: p.Index, Status: "queued"})
	}
	if e := s.save(j); e != nil {
		return Job{}, e
	}
	if engine == "workbuddy" {
		go s.generateWorkBuddy(j)
	} else {
		go s.generate(j, key)
	}
	return j, nil
}
func (s *Service) uploadWithURL(ctx context.Context, key, path string) (int64, string, error) {
	raw, e := os.ReadFile(path)
	if e != nil {
		return 0, "", e
	}
	var b bytes.Buffer
	w := multipart.NewWriter(&b)
	f, e := w.CreateFormFile("file", "reference.jpg")
	if e != nil {
		return 0, "", e
	}
	if _, e = f.Write(raw); e != nil {
		return 0, "", e
	}
	if e = w.Close(); e != nil {
		return 0, "", e
	}
	var out struct {
		ID  int64  `json:"id"`
		URL string `json:"url"`
	}
	e = s.call(ctx, "POST", "/media/image", key, &b, w.FormDataContentType(), &out)
	if e == nil && out.ID <= 0 {
		e = errors.New("平台上传未返回素材编号")
	}
	pubURL := ""
	if out.URL != "" {
		pubURL = s.mediaURL(out.URL)
	}
	return out.ID, pubURL, e
}
func (s *Service) upload(ctx context.Context, key, path string) (int64, error) {
	id, _, e := s.uploadWithURL(ctx, key, path)
	return id, e
}

// platformLook decides one outfit/background for every image of a platform job.
func (s *Service) platformLook(j Job) (Look, string) {
	mode, style := jobMode(j), jobStyle(j)
	look := defaultLook(style)
	note := "统一造型（按所选风格固定）"
	if s.Analyze != nil && len(j.Items) > 0 {
		ctx, cancel := context.WithTimeout(s.Ctx, 2*time.Minute)
		defer cancel()
		l, analysis, err := s.Analyze(ctx, filepath.Join(s.Root, j.ID, fmt.Sprintf("%d.jpg", j.Items[0].Index)), mode, style, j.Prompt)
		if err == nil && (l.Outfit != "" || l.Background != "") {
			if l.Outfit != "" {
				look.Outfit = l.Outfit
			}
			if l.Background != "" {
				look.Background = l.Background
			}
			note = analysis
		} else if err != nil {
			note = "视觉理解未完成（" + truncateMsg(err.Error(), 60) + "），已用所选风格的固定统一造型"
		}
	}
	return look, note
}

func (s *Service) generate(j Job, key string) {
	look, note := s.platformLook(j)
	for i := range j.Items {
		j.Items[i].Analysis = truncateMsg(note, 300)
		if jobMode(j) != ModeBackground {
			j.Items[i].Outfit = truncateMsg(look.Outfit, 200)
		}
		if jobMode(j) != ModeOutfit {
			j.Items[i].Background = truncateMsg(look.Background, 200)
		}
	}
	for i := range j.Items {
		it := &j.Items[i]
		it.Status = "submitting"
		if s.save(j) != nil {
			return
		}
		ctx, cancel := context.WithTimeout(s.Ctx, 4*time.Minute)
		var e error
		var generated []byte
		var mid int64
		reference := filepath.Join(s.Root, j.ID, fmt.Sprintf("%d.jpg", it.Index))
		if j.ImageModel == sunburstModel {
			generated, e = s.sunburstImage(ctx, key, reference, platformPrompt(jobMode(j), jobStyle(j), j.Prompt, look))
		} else {
			mid, e = s.upload(ctx, key, reference)
		}
		var out struct {
			URL      string `json:"url"`
			MediaID  int64  `json:"media_id"`
			RefCount int    `json:"reference_count"`
		}
		if e == nil && j.ImageModel != sunburstModel {
			width, height := 1440, 2560
			if j.ImageModel == "xmlink/gpt-image-2" {
				width, height = 1024, 1024
			}
			e = s.jsonCall(ctx, "POST", "/image/generate", key, map[string]any{"model_id": j.ImageModel, "prompt": platformPrompt(jobMode(j), jobStyle(j), j.Prompt, look), "ref_media_ids": []int64{mid}, "width": width, "height": height}, &out)
		}
		if e == nil && j.ImageModel != sunburstModel && out.RefCount != 1 {
			e = errors.New("平台没有确认使用1张人物参考图，请核查平台任务；不会自动重试")
		}
		if e == nil {
			if j.ImageModel != sunburstModel {
				out.URL = s.mediaURL(out.URL)
				it.ImageURL = out.URL
				it.MediaID = out.MediaID
				generated, e = s.FetchImage(ctx, out.URL)
			}
			if e == nil {
				asset, saveErr := s.Production.SaveImage(j.IPID, fmt.Sprintf("换场景-%s-第%d张", j.ID[:8], it.Index), "AI换装换背景", bytes.NewReader(generated))
				e = saveErr
				it.AssetID = asset.ID
				if e == nil && j.ImageModel == sunburstModel {
					it.ImageURL = fmt.Sprintf("/api/v1/production/assets/%d/file", asset.ID)
				}
			}
		}
		cancel()
		if e != nil {
			it.Status = "error"
			it.Error = e.Error()
		} else {
			it.Status = "success"
		}
		if s.save(j) != nil {
			return
		}
		// A failed/ambiguous paid request requires review before any further spending.
		if e != nil {
			for k := i + 1; k < len(j.Items); k++ {
				j.Items[k].Status = "not_submitted"
			}
			break
		}
	}
	j.Status = "success"
	for _, it := range j.Items {
		if it.Status != "success" {
			j.Status = "partial"
		}
	}
	_ = s.save(j)
}
func (s *Service) Video(ctx context.Context, ip uint64, id string, index int) (Job, error) {
	return s.VideoWithEngine(ctx, ip, id, index, "")
}

func (s *Service) VideoWithEngine(ctx context.Context, ip uint64, id string, index int, selectedEngine string) (Job, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, e := s.Get(ip, id)
	if e != nil {
		return j, e
	}
	if j.Status == "running" {
		return j, errors.New("请等待图片批次结束后审核")
	}
	n := -1
	for i := range j.Items {
		if j.Items[i].Index == index {
			n = i
		}
	}
	if n < 0 {
		return j, errors.New("无效图片")
	}
	it := &j.Items[n]
	engine := j.Engine
	if selectedEngine != "" {
		engine = selectedEngine
	}
	// Jobs created before engine selection was persisted used the platform path.
	if engine == "" {
		engine = "platform"
	}
	if engine != "workbuddy" && engine != "platform" && engine != "seedance" {
		return j, errors.New("视频引擎只支持 WorkBuddy 或 Seedance 2.0")
	}
	if engine == "workbuddy" {
		if it.Status != "success" {
			return j, errors.New("图片尚未生成成功")
		}
		if it.VideoStatus == "running" || it.VideoStatus == "pending" || it.VideoStatus == "succeeded" {
			return j, nil
		}
		it.VideoStatus = "running"
		it.VideoError = ""
		it.VideoProgress = 5
		it.VideoStage = "等待 WorkBuddy VideoGen 生成10秒视频"
		if e = s.save(j); e != nil {
			return j, e
		}
		go s.runWorkBuddyVideo(ip, id, index)
		return j, nil
	}
	key, e := s.key()
	if e != nil {
		return j, e
	}
	if it.Status != "success" || it.MediaID <= 0 {
		return j, errors.New("图片尚未成功或缺少平台素材编号")
	}
	if it.VideoID > 0 || it.VideoTaskID != "" {
		return j, nil
	}
	it.VideoStatus = "submitting"
	if e = s.save(j); e != nil {
		return j, e
	}
	hash := sha256.Sum256([]byte(fmt.Sprintf("automoney:%d:%s:%d", ip, id, index)))
	prompt := "以首帧为准，保持人物面部、发型、服装和背景一致，人物自然看向镜头并轻微点头，镜头缓慢推进，动作自然，不新增人物和文字。"
	if s.portraitReady() && (j.VideoModel == "" || strings.Contains(j.VideoModel, "seedance-2")) {
		pubURL := strings.TrimSpace(it.ImageURL)
		if !strings.HasPrefix(pubURL, "https://") && it.AssetID > 0 && s.Production != nil {
			if p, perr := s.Production.ImageFile(it.AssetID); perr == nil {
				if mid, u, uerr := s.uploadWithURL(ctx, key, p); uerr == nil {
					it.MediaID = mid
					pubURL = u
				}
			}
		}
		if !strings.HasPrefix(it.PortraitAssetURI, "asset://asset-") {
			assetURI, werr := s.WhitelistPortrait(ctx, it.MediaID, pubURL)
			if werr != nil {
				it.VideoStatus = "failed"
				it.VideoError = "人像加白失败：" + werr.Error()
				_ = s.save(j)
				return j, werr
			}
			it.PortraitAssetURI = assetURI
		}
		spokenPrompt := buildSeedanceTalkingPrompt(0, 10)
		taskID, serr := s.submitSeedanceRelay(ctx, it.PortraitAssetURI, spokenPrompt, hex.EncodeToString(hash[:]), 10, true)
		if serr != nil {
			it.VideoStatus = "unknown"
			it.VideoError = "人像已加白，但提交结果未知；点击恢复提交复用原幂等编号：" + serr.Error()
		} else {
			it.VideoTaskID = taskID
			it.VideoStatus = "pending"
			it.VideoError = ""
		}
		if se := s.save(j); se != nil {
			return j, se
		}
		return j, serr
	}
	var out struct {
		ID int64 `json:"job_id"`
	}
	e = s.jsonCall(ctx, "POST", "/video/generate", key, map[string]any{"idempotency_key": hex.EncodeToString(hash[:]), "model_id": j.VideoModel, "first_frame_media_id": it.MediaID, "prompt": prompt, "duration_sec": 5, "ratio": "9:16", "resolution": "720p", "gen_audio": false, "context": "autoMoney/换场景裂变"}, &out)
	if e == nil && out.ID <= 0 {
		e = errors.New("平台未返回视频任务编号，提交结果未知")
	}
	if e != nil {
		it.VideoStatus = "unknown"
		it.VideoError = "提交结果未知；点击恢复提交复用原幂等编号，不创建新任务"
	} else {
		it.VideoID = out.ID
		it.VideoStatus = "pending"
		it.VideoError = ""
	}
	if se := s.save(j); se != nil {
		return j, se
	}
	return j, e
}
func (s *Service) Refresh(ctx context.Context, ip uint64, id string) (Job, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, e := s.Get(ip, id)
	if e != nil {
		return j, e
	}
	if j.Status == "running" || j.Engine == "workbuddy" {
		return j, nil
	}
	key, e := s.key()
	if e != nil {
		return j, nil
	}
	for i := range j.Items {
		it := &j.Items[i]
		if it.VideoStatus == "succeeded" || it.VideoStatus == "done" || it.VideoStatus == "failed" {
			continue
		}
		if it.VideoTaskID != "" && s.portraitReady() {
			st, vurl, failReason, perr := s.pollSeedanceRelayOnce(ctx, it.VideoTaskID)
			if perr != nil {
				return j, perr
			}
			low := strings.ToLower(strings.TrimSpace(st))
			switch {
			case low == "failed" || low == "failure" || low == "error" || low == "cancelled" || low == "canceled":
				it.VideoStatus = "failed"
				it.VideoError = failReason
			case low == "succeeded" || low == "success" || low == "done" || low == "completed" || vurl != "":
				it.VideoStatus = "succeeded"
				it.VideoError = ""
				if u, uerr := url.Parse(vurl); uerr == nil && u.Scheme == "https" && u.Host != "" {
					it.VideoURL = vurl
				}
			default:
				it.VideoStatus = "pending"
			}
			continue
		}
		if it.VideoID <= 0 {
			continue
		}
		var out struct {
			Status string `json:"status"`
			URL    string `json:"video_url"`
			Error  string `json:"error"`
		}
		if e = s.jsonCall(ctx, "GET", fmt.Sprintf("/video/jobs/%d", it.VideoID), key, nil, &out); e != nil {
			return j, e
		}
		it.VideoStatus = out.Status
		it.VideoError = out.Error
		out.URL = s.mediaURL(out.URL)
		if u, e := url.Parse(out.URL); e == nil && u.Scheme == "https" && u.Host != "" {
			it.VideoURL = out.URL
		}
	}
	return j, s.save(j)
}

// Platform media sinks may return an origin-relative path when no public base is configured.
func (s *Service) mediaURL(raw string) string {
	if strings.HasPrefix(raw, "/") && !strings.HasPrefix(raw, "//") {
		base, e := url.Parse(s.Base)
		ref, re := url.Parse(raw)
		if e == nil && re == nil {
			return base.ResolveReference(ref).String()
		}
	}
	return raw
}

// jobMode/jobStyle give old jobs (created before style options) their original meaning.
func jobMode(j Job) string {
	if j.Mode == "" {
		return ModeBoth
	}
	return j.Mode
}
func jobStyle(j Job) string {
	if j.Style == "" {
		return "auto"
	}
	return j.Style
}
func sameSelection(items []Item, indices []int) bool {
	if indices == nil {
		return len(items) == 3
	}
	if len(items) != len(indices) {
		return false
	}
	seen := make(map[int]bool)
	for _, index := range indices {
		if seen[index] {
			return false
		}
		seen[index] = true
	}
	for _, item := range items {
		if !seen[item.Index] {
			return false
		}
	}
	return true
}

func (s *Service) SaveOutfitRef(filename string, raw []byte) (string, error) {
	if len(raw) == 0 || len(raw) > 12*1024*1024 {
		return "", errors.New("参考图大小需在 12MB 以内")
	}
	ct := http.DetectContentType(raw)
	ext := ".jpg"
	switch ct {
	case "image/png":
		ext = ".png"
	case "image/jpeg":
		ext = ".jpg"
	case "image/webp":
		ext = ".webp"
	default:
		return "", errors.New("仅支持 JPG / PNG / WEBP 格式的衣服参考图")
	}
	sum := sha256.Sum256(raw)
	refID := hex.EncodeToString(sum[:16])
	refDir := filepath.Join(s.Root, "outfit_refs")
	if err := os.MkdirAll(refDir, 0700); err != nil {
		return "", err
	}
	dst := filepath.Join(refDir, refID+ext)
	if err := os.WriteFile(dst, raw, 0600); err != nil {
		return "", err
	}
	return refID, nil
}

func (s *Service) OutfitRefFile(refID string) (string, error) {
	refID = strings.TrimSpace(refID)
	if !validID.MatchString(refID) {
		return "", errors.New("无效的服装参考图编号")
	}
	refDir := filepath.Join(s.Root, "outfit_refs")
	for _, ext := range []string{".jpg", ".png", ".webp"} {
		p := filepath.Join(refDir, refID+ext)
		if st, err := os.Stat(p); err == nil && !st.IsDir() && st.Size() > 0 {
			return p, nil
		}
	}
	return "", errors.New("未找到服装参考图，请重新上传")
}
