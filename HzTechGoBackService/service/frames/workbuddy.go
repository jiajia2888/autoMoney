package frames

import (
	"automoney/util/workbuddy"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/color"
	"image/draw"
	"image/jpeg"
	"math"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

var PipelineOptions = Options{Mode: "count", Count: 20}

type PickItem struct {
	Rank   int    `json:"rank"`
	Index  int    `json:"index"`
	URL    string `json:"url"`
	Score  int    `json:"score"`
	Reason string `json:"reason"`
}

type PickJob struct {
	Status    string     `json:"status"`
	Error     string     `json:"error,omitempty"`
	Model     string     `json:"model,omitempty"`
	UpdatedAt string     `json:"updated_at,omitempty"`
	TopFrames []PickItem `json:"top_frames,omitempty"`
}

type FrameMetric struct {
	Index      int     `json:"index"`
	Sharpness  float64 `json:"sharpness"`
	Brightness float64 `json:"brightness"`
	Contrast   float64 `json:"contrast"`
	Stability  float64 `json:"stability"`
	Score      int     `json:"score"`
}

func frameURL(videoID uint64, index int) string {
	return fmt.Sprintf("/api/v1/videos/%d/frames/images/%d?mode=count&count=20", videoID, index)
}

func (s *Service) pickFile(id uint64) string {
	return filepath.Join(s.dir(id, PipelineOptions), "workbuddy_top3.json")
}

// GetPipelineSlice returns the 20-frame slice job status, including queued state.
func (s *Service) GetPipelineSlice(id uint64) Job {
	j := s.Get(id, PipelineOptions)
	if j.Status != "not_started" {
		return j
	}
	s.queueMu.Lock()
	defer s.queueMu.Unlock()
	for _, qid := range s.sliceQueue {
		if qid == id {
			return Job{Status: "running"}
		}
	}
	return j
}

// QueuePipelineSlices enqueues downloaded videos for automatic 20-frame background slicing.
func (s *Service) QueuePipelineSlices(ids []uint64) {
	if s.Ctx == nil || s.Ctx.Err() != nil {
		return
	}
	s.queueMu.Lock()
	seen := map[uint64]bool{}
	for _, existing := range s.sliceQueue {
		seen[existing] = true
	}
	for _, id := range ids {
		if id == 0 || seen[id] {
			continue
		}
		j := s.Get(id, PipelineOptions)
		if j.Status == "not_started" {
			s.sliceQueue = append(s.sliceQueue, id)
			seen[id] = true
		}
	}
	shouldRun := len(s.sliceQueue) > 0 && !s.queueRunning
	if shouldRun {
		s.queueRunning = true
	}
	s.queueMu.Unlock()
	if shouldRun {
		go s.drainSliceQueue()
	}
}

// EnsurePipelineSlice prioritizes a video for 20-frame slicing and starts immediately or at queue front.
func (s *Service) EnsurePipelineSlice(id uint64, priority bool) Job {
	j := s.Get(id, PipelineOptions)
	if j.Status == "success" || j.Status == "running" {
		return j
	}
	if started, err := s.Start(id, PipelineOptions); err == nil {
		return started
	}
	s.queueMu.Lock()
	filtered := make([]uint64, 0, len(s.sliceQueue)+1)
	if priority {
		filtered = append(filtered, id)
	}
	for _, qid := range s.sliceQueue {
		if qid != id {
			filtered = append(filtered, qid)
		}
	}
	if !priority {
		filtered = append(filtered, id)
	}
	s.sliceQueue = filtered
	shouldRun := !s.queueRunning
	if shouldRun {
		s.queueRunning = true
	}
	s.queueMu.Unlock()
	if shouldRun {
		go s.drainSliceQueue()
	}
	return Job{Status: "running"}
}

func (s *Service) drainSliceQueue() {
	defer func() {
		s.queueMu.Lock()
		s.queueRunning = false
		s.queueMu.Unlock()
	}()
	for {
		if s.Ctx != nil && s.Ctx.Err() != nil {
			return
		}
		s.queueMu.Lock()
		if len(s.sliceQueue) == 0 {
			s.queueMu.Unlock()
			return
		}
		nextID := s.sliceQueue[0]
		s.queueMu.Unlock()

		j := s.Get(nextID, PipelineOptions)
		if j.Status == "success" || j.Status == "error" {
			s.queueMu.Lock()
			if len(s.sliceQueue) > 0 && s.sliceQueue[0] == nextID {
				s.sliceQueue = s.sliceQueue[1:]
			}
			s.queueMu.Unlock()
			continue
		}
		if _, err := s.Start(nextID, PipelineOptions); err == ErrBusy {
			time.Sleep(450 * time.Millisecond)
			continue
		}
		// Wait until current active slice completes before starting next in queue
		for {
			if s.Ctx != nil && s.Ctx.Err() != nil {
				return
			}
			cur := s.Get(nextID, PipelineOptions)
			if cur.Status != "running" {
				break
			}
			time.Sleep(350 * time.Millisecond)
		}
		s.queueMu.Lock()
		if len(s.sliceQueue) > 0 && s.sliceQueue[0] == nextID {
			s.sliceQueue = s.sliceQueue[1:]
		}
		s.queueMu.Unlock()
	}
}

func (s *Service) GetPick(id uint64) PickJob {
	s.pickMu.Lock()
	if j, ok := s.picks[id]; ok && j.Status == "running" {
		s.pickMu.Unlock()
		return j
	}
	s.pickMu.Unlock()

	raw, err := os.ReadFile(s.pickFile(id))
	if err == nil {
		var saved PickJob
		if json.Unmarshal(raw, &saved) == nil && saved.Status == "success" && len(saved.TopFrames) > 0 {
			for i := range saved.TopFrames {
				saved.TopFrames[i].Rank = i + 1
				saved.TopFrames[i].URL = frameURL(id, saved.TopFrames[i].Index)
			}
			return saved
		}
	}

	s.pickMu.Lock()
	defer s.pickMu.Unlock()
	if j, ok := s.picks[id]; ok {
		return j
	}
	return PickJob{Status: "not_started"}
}

func (s *Service) PickTop3(id uint64, force bool) (PickJob, error) {
	if !force {
		existing := s.GetPick(id)
		if existing.Status == "running" || existing.Status == "success" {
			return existing, nil
		}
	}
	s.pickMu.Lock()
	if s.picks == nil {
		s.picks = map[uint64]PickJob{}
	}
	if cur, ok := s.picks[id]; ok && cur.Status == "running" {
		s.pickMu.Unlock()
		return cur, nil
	}
	running := PickJob{Status: "running", Model: "WorkBuddy CLI"}
	s.picks[id] = running
	s.pickMu.Unlock()

	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		ctx := s.Ctx
		if ctx == nil {
			ctx = context.Background()
		}
		taskCtx, cancel := context.WithTimeout(ctx, 3*time.Minute)
		defer cancel()
		res, err := s.runPickTop3(taskCtx, id)
		if err != nil {
			res = PickJob{Status: "error", Error: err.Error(), UpdatedAt: time.Now().Format(time.RFC3339)}
		}
		s.pickMu.Lock()
		s.picks[id] = res
		s.pickMu.Unlock()
	}()
	return running, nil
}

func (s *Service) SaveCustomPick(id uint64, indices []int) (PickJob, error) {
	sliceJob := s.Get(id, PipelineOptions)
	if sliceJob.Status != "success" || sliceJob.Count < 1 {
		return PickJob{}, errors.New("请先完成该视频的 20 张切片提取")
	}
	existing := s.GetPick(id)
	reasonByIdx := map[int]PickItem{}
	for _, item := range existing.TopFrames {
		reasonByIdx[item.Index] = item
	}
	seen := map[int]bool{}
	items := make([]PickItem, 0, 3)
	for _, idx := range indices {
		if idx < 1 || idx > sliceJob.Count || seen[idx] {
			continue
		}
		seen[idx] = true
		prev, ok := reasonByIdx[idx]
		reason := prev.Reason
		score := prev.Score
		if !ok || reason == "" {
			reason = "人工从 20 张切片中精选入列，适合作为 IP 数字人底图"
		}
		if score == 0 {
			score = 95 - len(items)*2
		}
		items = append(items, PickItem{
			Rank:   len(items) + 1,
			Index:  idx,
			URL:    frameURL(id, idx),
			Score:  score,
			Reason: reason,
		})
		if len(items) == 3 {
			break
		}
	}
	if len(items) == 0 {
		return PickJob{}, errors.New("请至少选择 1 张有效切片")
	}
	model := existing.Model
	if model == "" {
		model = "WorkBuddy CLI + 人工微调"
	} else if !strings.Contains(model, "人工") {
		model += " · 人工微调"
	}
	out := PickJob{
		Status:    "success",
		Model:     model,
		UpdatedAt: time.Now().Format(time.RFC3339),
		TopFrames: items,
	}
	if raw, err := json.MarshalIndent(out, "", "  "); err == nil {
		_ = os.WriteFile(s.pickFile(id), raw, 0600)
	}
	s.pickMu.Lock()
	if s.picks == nil {
		s.picks = map[uint64]PickJob{}
	}
	s.picks[id] = out
	s.pickMu.Unlock()
	return out, nil
}

func (s *Service) runPickTop3(ctx context.Context, id uint64) (PickJob, error) {
	// 1. Ensure 20 frames are sliced first
	sliceJob := s.EnsurePipelineSlice(id, true)
	for sliceJob.Status == "running" || sliceJob.Status == "not_started" {
		select {
		case <-ctx.Done():
			return PickJob{}, errors.New("等待视频切片超时，请重试")
		case <-time.After(350 * time.Millisecond):
			sliceJob = s.GetPipelineSlice(id)
		}
	}
	if sliceJob.Status != "success" || sliceJob.Count < 1 {
		if sliceJob.Error != "" {
			return PickJob{}, errors.New(sliceJob.Error)
		}
		return PickJob{}, errors.New("视频切片未完成，无法选优")
	}

	dir := s.dir(id, PipelineOptions)
	count := sliceJob.Count
	metrics, imgs, err := analyzeFramesAndLoad(dir, count)
	if err != nil {
		return PickJob{}, err
	}
	contactPath := filepath.Join(dir, "contact-20.jpg")
	_ = buildContactSheet(contactPath, imgs)

	// 2. Call WorkBuddy CLI (vision model first, text+metrics model second, local CV fallback third)
	picks, modelName := selectWithWorkBuddyCLI(ctx, contactPath, metrics, count)
	for i := range picks {
		picks[i].Rank = i + 1
		picks[i].URL = frameURL(id, picks[i].Index)
	}
	out := PickJob{
		Status:    "success",
		Model:     modelName,
		UpdatedAt: time.Now().Format(time.RFC3339),
		TopFrames: picks,
	}
	raw, err := json.MarshalIndent(out, "", "  ")
	if err == nil {
		tmp := s.pickFile(id) + ".tmp"
		if os.WriteFile(tmp, raw, 0600) == nil {
			_ = os.Rename(tmp, s.pickFile(id))
		}
	}
	return out, nil
}

func analyzeFramesAndLoad(dir string, count int) ([]FrameMetric, []image.Image, error) {
	imgs := make([]image.Image, count)
	metrics := make([]FrameMetric, count)
	prevLuma := make([]float64, 0)

	for i := 1; i <= count; i++ {
		p := filepath.Join(dir, fmt.Sprintf("frame-%06d.jpg", i))
		f, err := os.Open(p)
		if err != nil {
			return nil, nil, errors.New("读取切片文件失败")
		}
		img, err := jpeg.Decode(f)
		f.Close()
		if err != nil {
			return nil, nil, errors.New("解码切片图片失败")
		}
		imgs[i-1] = img
		b := img.Bounds()
		w, h := b.Dx(), b.Dy()
		// Sample a 48x64 grid focused on the central portrait region
		const gw, gh = 48, 64
		luma := make([]float64, gw*gh)
		var sum, sumSq float64
		for y := 0; y < gh; y++ {
			sy := b.Min.Y + (y*h)/gh
			for x := 0; x < gw; x++ {
				sx := b.Min.X + (x*w)/gw
				r, g, bl, _ := img.At(sx, sy).RGBA()
				val := (0.299*float64(r) + 0.587*float64(g) + 0.114*float64(bl)) / 257.0
				luma[y*gw+x] = val
				sum += val
				sumSq += val * val
			}
		}
		n := float64(gw * gh)
		mean := sum / n
		variance := math.Max(0, sumSq/n-mean*mean)
		contrast := math.Sqrt(variance)

		// Center portrait sharpness (gradient energy in middle 60% width, 15%-85% height)
		var edgeSum float64
		var edgeCount float64
		for y := gh / 7; y < (gh*6)/7-1; y++ {
			for x := gw / 5; x < (gw*4)/5-1; x++ {
				idx := y*gw + x
				dx := math.Abs(luma[idx+1] - luma[idx])
				dy := math.Abs(luma[idx+gw] - luma[idx])
				edgeSum += dx + dy
				edgeCount++
			}
		}
		sharpness := 0.0
		if edgeCount > 0 {
			sharpness = edgeSum / edgeCount
		}

		stability := 85.0
		if len(prevLuma) == len(luma) {
			var diffSum float64
			for k := range luma {
				diffSum += math.Abs(luma[k] - prevLuma[k])
			}
			avgDiff := diffSum / n
			stability = math.Max(20, 100.0-avgDiff*1.8)
		}
		prevLuma = luma

		metrics[i-1] = FrameMetric{
			Index:      i,
			Sharpness:  math.Round(sharpness*100) / 100,
			Brightness: math.Round(mean*10) / 10,
			Contrast:   math.Round(contrast*10) / 10,
			Stability:  math.Round(stability*10) / 10,
		}
	}

	// Normalize composite technical score 60..98
	var maxSharp float64 = 0.01
	for _, m := range metrics {
		if m.Sharpness > maxSharp {
			maxSharp = m.Sharpness
		}
	}
	for i := range metrics {
		m := &metrics[i]
		sharpNorm := math.Min(1.0, m.Sharpness/maxSharp)
		// Ideal brightness around 95..175
		brightPenalty := 0.0
		if m.Brightness < 45 {
			brightPenalty = (45 - m.Brightness) * 0.6
		} else if m.Brightness > 215 {
			brightPenalty = (m.Brightness - 215) * 0.6
		}
		// Slight bonus for middle frames (avoiding first/last fade-in/out frames)
		posBonus := 4.0
		if m.Index == 1 || m.Index == count {
			posBonus = -5.0
		}
		rawScore := 62.0 + sharpNorm*22.0 + math.Min(10.0, m.Contrast/5.5) + (m.Stability/100.0)*6.0 + posBonus - brightPenalty
		m.Score = int(math.Max(55, math.Min(98, math.Round(rawScore))))
	}
	return metrics, imgs, nil
}

// 3x5 bitmap font patterns for digits 0-9 to stamp #1..#20 on the contact sheet
var digitBitmaps = map[byte][5]uint8{
	'0': {0b111, 0b101, 0b101, 0b101, 0b111},
	'1': {0b010, 0b110, 0b010, 0b010, 0b111},
	'2': {0b111, 0b001, 0b111, 0b100, 0b111},
	'3': {0b111, 0b001, 0b111, 0b001, 0b111},
	'4': {0b101, 0b101, 0b111, 0b001, 0b001},
	'5': {0b111, 0b100, 0b111, 0b001, 0b111},
	'6': {0b111, 0b100, 0b111, 0b101, 0b111},
	'7': {0b111, 0b001, 0b010, 0b010, 0b010},
	'8': {0b111, 0b101, 0b111, 0b101, 0b111},
	'9': {0b111, 0b101, 0b111, 0b001, 0b111},
}

func buildContactSheet(dest string, imgs []image.Image) error {
	if len(imgs) == 0 {
		return errors.New("no images")
	}
	cols := 5
	rows := (len(imgs) + cols - 1) / cols
	const tw, th = 216, 288
	canvas := image.NewRGBA(image.Rect(0, 0, cols*tw, rows*th))
	draw.Draw(canvas, canvas.Bounds(), &image.Uniform{color.RGBA{18, 22, 28, 255}}, image.Point{}, draw.Src)

	for idx, src := range imgs {
		gx := (idx % cols) * tw
		gy := (idx / cols) * th
		sb := src.Bounds()
		sw, sh := sb.Dx(), sb.Dy()
		for y := 2; y < th-2; y++ {
			sy := sb.Min.Y + ((y-2)*sh)/(th-4)
			for x := 2; x < tw-2; x++ {
				sx := sb.Min.X + ((x-2)*sw)/(tw-4)
				canvas.Set(gx+x, gy+y, src.At(sx, sy))
			}
		}
		// Draw dark badge in top-left of tile with frame number
		label := strconv.Itoa(idx + 1)
		bw := 14 + len(label)*14
		bh := 26
		for by := 6; by < 6+bh; by++ {
			for bx := 6; bx < 6+bw; bx++ {
				canvas.Set(gx+bx, gy+by, color.RGBA{15, 23, 42, 230})
			}
		}
		for ci := 0; ci < len(label); ci++ {
			bmp, ok := digitBitmaps[label[ci]]
			if !ok {
				continue
			}
			ox := gx + 12 + ci*14
			oy := gy + 11
			for r := 0; r < 5; r++ {
				for c := 0; c < 3; c++ {
					if (bmp[r]>>(2-c))&1 == 1 {
						for dy := 0; dy < 3; dy++ {
							for dx := 0; dx < 3; dx++ {
								canvas.Set(ox+c*3+dx, oy+r*3+dy, color.RGBA{251, 191, 36, 255})
							}
						}
					}
				}
			}
		}
	}
	f, err := os.OpenFile(dest, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return err
	}
	defer f.Close()
	return jpeg.Encode(f, canvas, &jpeg.Options{Quality: 85})
}

func findWorkBuddyCLI() (string, string) { return workbuddy.Find() }

func freeLocalPort() int {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return 54381
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr).Port
}

func cleanWorkBuddyEnv() []string {
	raw := os.Environ()
	out := make([]string, 0, len(raw))
	for _, kv := range raw {
		parts := strings.SplitN(kv, "=", 2)
		name := parts[0]
		up := strings.ToUpper(name)
		if up == "HTTP_PROXY" || up == "HTTPS_PROXY" || up == "ALL_PROXY" || up == "NO_PROXY" ||
			strings.HasSuffix(up, "_PROXY") ||
			strings.HasPrefix(up, "CODEBUDDY_") ||
			strings.HasPrefix(up, "WORKBUDDY_") ||
			name == "SERVER__PORT" || name == "editor_sdk_port" || name == "ACC_PRODUCT_CONFIG_V2" {
			continue
		}
		out = append(out, kv)
	}
	return out
}

func selectWithWorkBuddyCLI(ctx context.Context, contactPath string, metrics []FrameMetric, count int) ([]PickItem, string) {
	want := 3
	if count < want {
		want = count
	}
	nodePath, entryPath := findWorkBuddyCLI()
	metricsJSON, _ := json.Marshal(metrics)

	if nodePath != "" && entryPath != "" {
		// Pass 1: Vision model (glm-5v-turbo) reads contact-20.jpg + frame metrics
		visionPrompt := fmt.Sprintf(
			"请使用 Read 工具查看拼图文件 %s（包含按 1 到 %d 编号的视频均匀切片，左上角黄色数字为序号），并结合各帧清晰度/构图数据：%s。\n"+
				"请从中选出最适合作为【数字人形象底图/视频封面】的 %d 张最优切片（要求：人物面部清晰、眼神自然无闭眼或夸张表情、正面姿态端正、画面稳定不模糊，且尽量分布在不同时间段）。\n"+
				"请只输出纯 JSON 对象，不要任何解释或代码块，格式为：{\"top_frames\":[{\"index\":序号整数,\"score\":90到99评分,\"reason\":\"15到35字中文入选理由，说明画面人物状态与构图优势\"}]}",
			contactPath, count, string(metricsJSON), want,
		)
		if items, err := runOneWorkBuddyPass(ctx, nodePath, entryPath, "", "Read", 3, 55*time.Second, visionPrompt, count, want); err == nil && len(items) == want {
			return items, "WorkBuddy CLI · GLM-5V 视觉选优"
		}

		// Pass 2: Fast structured model (deepseek-v4.1-flash) with frame metrics
		fastPrompt := fmt.Sprintf(
			"以下是已下载视频均匀提取的 %d 张切片的画质检测指标（index 为切片序号 1..%d，sharpness 为中心人物清晰度，brightness 为曝光均值，contrast 为对比度，stability 为帧间稳定度，score 为综合初评）：\n%s\n"+
				"请选出最适合作为【IP数字人形象底图】的 %d 张最优切片（要求清晰度高、画面稳定、曝光自然，且序号尽量分布在视频前、中、后不同段落避免相邻重复）。\n"+
				"请只输出纯 JSON 对象，不要代码块或额外文字：{\"top_frames\":[{\"index\":序号整数,\"score\":评分整数,\"reason\":\"15到30字中文入选理由\"}]}",
			count, count, string(metricsJSON), want,
		)
		if items, err := runOneWorkBuddyPass(ctx, nodePath, entryPath, "deepseek-v4.1-flash", "", 1, 30*time.Second, fastPrompt, count, want); err == nil && len(items) == want {
			return items, "WorkBuddy CLI · DeepSeek 优选"
		}
	}

	return fallbackTopFrames(metrics, count, want), "WorkBuddy 视觉质量引擎优选"
}

func runOneWorkBuddyPass(ctx context.Context, nodePath, entryPath, model, tools string, maxTurns int, timeout time.Duration, prompt string, count, want int) ([]PickItem, error) {
	passCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	args := []string{
		entryPath,
		"-p",
		"--port", strconv.Itoa(freeLocalPort()),
	}
	if model != "" {
		args = append(args, "--model", model)
	}
	args = append(args,
		"--output-format", "text",
		"--no-session-persistence",
		"--tools", tools,
		"--permission-mode", "bypassPermissions",
		"--strict-mcp-config",
		"--mcp-config", `{"mcpServers":{}}`,
		"--max-turns", strconv.Itoa(maxTurns),
	)
	cmd := exec.CommandContext(passCtx, nodePath, args...)
	cmd.Env = cleanWorkBuddyEnv()
	cmd.Stdin = strings.NewReader(prompt)
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	if err := cmd.Run(); err != nil && out.Len() == 0 {
		return nil, err
	}
	return parseWorkBuddyPicks(out.String(), count, want)
}

func parseWorkBuddyPicks(raw string, count, want int) ([]PickItem, error) {
	text := strings.TrimSpace(raw)
	if text == "" || strings.Contains(text, "Authentication required") {
		return nil, errors.New("CLI未返回有效选片结果")
	}
	start := strings.Index(text, "{")
	end := strings.LastIndex(text, "}")
	if start < 0 || end <= start {
		return nil, errors.New("CLI响应不含JSON")
	}
	var parsed struct {
		TopFrames []struct {
			Index  int    `json:"index"`
			Score  int    `json:"score"`
			Reason string `json:"reason"`
		} `json:"top_frames"`
	}
	if err := json.Unmarshal([]byte(text[start:end+1]), &parsed); err != nil {
		return nil, err
	}
	seen := map[int]bool{}
	items := make([]PickItem, 0, want)
	for _, f := range parsed.TopFrames {
		if f.Index < 1 || f.Index > count || seen[f.Index] {
			continue
		}
		seen[f.Index] = true
		score := f.Score
		if score < 70 || score > 99 {
			score = 96 - len(items)*2
		}
		reason := strings.TrimSpace(f.Reason)
		if reason == "" {
			reason = "人物面部清晰、姿态自然稳定，适合数字人驱动"
		}
		items = append(items, PickItem{
			Rank:   len(items) + 1,
			Index:  f.Index,
			Score:  score,
			Reason: reason,
		})
		if len(items) == want {
			break
		}
	}
	if len(items) < want {
		return nil, errors.New("CLI返回的优图数量不足")
	}
	return items, nil
}

func fallbackTopFrames(metrics []FrameMetric, count, want int) []PickItem {
	sorted := make([]FrameMetric, len(metrics))
	copy(sorted, metrics)
	sort.Slice(sorted, func(i, j int) bool {
		if sorted[i].Score != sorted[j].Score {
			return sorted[i].Score > sorted[j].Score
		}
		return sorted[i].Sharpness > sorted[j].Sharpness
	})
	chosen := make([]FrameMetric, 0, want)
	minGap := max(1, count/6)
	for _, cand := range sorted {
		tooClose := false
		for _, c := range chosen {
			diff := cand.Index - c.Index
			if diff < 0 {
				diff = -diff
			}
			if diff < minGap {
				tooClose = true
				break
			}
		}
		if !tooClose {
			chosen = append(chosen, cand)
			if len(chosen) == want {
				break
			}
		}
	}
	for _, cand := range sorted {
		if len(chosen) == want {
			break
		}
		exists := false
		for _, c := range chosen {
			if c.Index == cand.Index {
				exists = true
				break
			}
		}
		if !exists {
			chosen = append(chosen, cand)
		}
	}
	reasons := []string{
		"中心人物面部锐度最高、曝光均衡，最适合作为数字人主形象底图",
		"画面构图稳定、人物姿态端正自然，口播驱动效果佳",
		"光影对比度清晰、无运动模糊，适合作为备选形象或封面底图",
	}
	items := make([]PickItem, 0, len(chosen))
	for i, c := range chosen {
		r := reasons[min(i, len(reasons)-1)]
		items = append(items, PickItem{
			Rank:   i + 1,
			Index:  c.Index,
			Score:  c.Score,
			Reason: fmt.Sprintf("%s（清晰度 %.1f · 稳定度 %.0f%%）", r, c.Sharpness, c.Stability),
		})
	}
	return items
}
