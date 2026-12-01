package scene

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// Combo is one continuous video made from all successful images of a job
// (image A→B→C as chained first/last-frame segments), meant as a training clip
// for a video digital human.
type Combo struct {
	Status    string    `json:"status"` // running | succeeded | failed
	Error     string    `json:"error,omitempty"`
	URL       string    `json:"url,omitempty"`
	Indices   []int     `json:"indices"`
	Seconds   int       `json:"seconds"`
	Notes     []string  `json:"notes,omitempty"`
	StartedAt time.Time `json:"started_at"`
}

const comboMotionPrompt = "同一人物在同一场景中自然出镜：轻微点头、自然手势、呼吸感、眨眼与微表情，嘴唇自然闭合或轻微呼吸微动，无台词、无旁白、安静环境；从首帧姿态平滑自然过渡到尾帧姿态；镜头固定或极缓慢推进；严格保持人脸、发型、服装和背景一致，不新增人物、文字、字幕或水印，画面稳定不闪烁。"

const segmentSeconds = 5

// StartCombo queues one video for the job built from every successful image, in pick order.
func (s *Service) StartCombo(ip uint64, id string) (Job, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return Job{}, err
	}
	if j.Status == "running" {
		return Job{}, errors.New("图片仍在生成，请等全部完成后再合成视频")
	}
	if j.Combo != nil && j.Combo.Status == "running" {
		return Job{}, errors.New("这组图片的视频正在生成，请勿重复提交")
	}
	if j.SeedanceCombo != nil && j.SeedanceCombo.Status == "running" {
		return Job{}, errors.New("Seedance 视频正在生成，请等待完成")
	}
	if !s.WorkBuddyAvailable() {
		return Job{}, errors.New("未检测到本机 WorkBuddy CLI，无法生成视频")
	}
	if err = s.archiveVideoLocked(j, "workbuddy"); err != nil {
		return Job{}, errors.New("旧成片归档失败，未启动重新生成")
	}
	var indices []int
	var assets []uint64
	for _, it := range j.Items {
		if it.Status == "success" && it.AssetID != 0 {
			indices = append(indices, it.Index)
			assets = append(assets, it.AssetID)
		}
	}
	if len(indices) == 0 {
		return Job{}, errors.New("没有已成功的场景图，无法生成视频")
	}
	dir := filepath.Join(s.Root, j.ID)
	var srcs []string
	for k, a := range assets {
		p, e := s.Production.ImageFile(a)
		if e != nil {
			return Job{}, fmt.Errorf("第 %d 张场景图文件不可用：%v", indices[k], e)
		}
		b, e := os.ReadFile(p)
		if e != nil {
			return Job{}, e
		}
		dst := filepath.Join(dir, fmt.Sprintf("combo_src_%d%s", k, strings.ToLower(filepath.Ext(p))))
		if e = os.WriteFile(dst, b, 0600); e != nil {
			return Job{}, e
		}
		srcs = append(srcs, dst)
	}
	seconds := segmentSeconds
	if len(srcs) > 1 {
		seconds = segmentSeconds * (len(srcs) - 1)
	}
	j.Combo = &Combo{Status: "running", Indices: indices, Seconds: seconds, StartedAt: time.Now()}
	if err = s.save(j); err != nil {
		return Job{}, err
	}
	go s.runCombo(ip, j.ID, srcs)
	return j, nil
}

func (s *Service) finishCombo(ip uint64, id string, err error, notes []string) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, gerr := s.Get(ip, id)
	if gerr != nil || j.Combo == nil {
		return
	}
	j.Combo.Notes = notes
	if err != nil {
		j.Combo.Status = "failed"
		j.Combo.Error = truncateMsg(err.Error(), 300)
	} else {
		j.Combo.Status = "succeeded"
		j.Combo.Error = ""
		j.Combo.URL = fmt.Sprintf("/api/v1/production/ips/%d/scenes/%s/combo/file", ip, id)
		if e := s.archiveVideoLocked(j, "workbuddy"); e != nil {
			j.Combo.Notes = append(j.Combo.Notes, "成片已生成，但视频库归档失败，请重试导入历史视频")
		}
	}
	_ = s.save(j)
}

func (s *Service) runCombo(ip uint64, id string, srcs []string) {
	ctx, cancel := context.WithTimeout(s.Ctx, 20*time.Minute)
	defer cancel()
	dir, _ := filepath.Abs(filepath.Join(s.Root, id))
	out := filepath.Join(dir, "combo_clean.mp4")
	var notes []string
	if s.WorkBuddyGenerate != nil {
		s.finishCombo(ip, id, s.WorkBuddyGenerate(ctx, "combo", strings.Join(srcs, "|"), comboMotionPrompt, out), nil)
		return
	}
	var segs []string
	pairs := len(srcs) - 1
	if pairs < 1 {
		pairs = 1
	}
	for k := 0; k < pairs; k++ {
		first, _ := filepath.Abs(srcs[k])
		last := ""
		if k+1 < len(srcs) {
			last, _ = filepath.Abs(srcs[k+1])
		}
		seg, note, err := s.videoSegment(ctx, dir, first, last)
		if note != "" {
			notes = append(notes, fmt.Sprintf("第 %d 段：%s", k+1, note))
		}
		if err != nil {
			s.finishCombo(ip, id, fmt.Errorf("第 %d 段视频生成失败：%w", k+1, err), notes)
			return
		}
		segs = append(segs, seg)
	}
	raw := filepath.Join(dir, "combo_raw.mp4")
	if err := concatSegments(ctx, segs, raw); err != nil {
		s.finishCombo(ip, id, err, notes)
		return
	}
	s.finishCombo(ip, id, s.cleanWatermark(ctx, "video", raw, out), notes)
}

// videoSegment asks VideoGen for a first→last frame clip; if the model rejects a
// last frame (no file produced), it retries once with the first frame only.
func (s *Service) videoSegment(ctx context.Context, dir, first, last string) (string, string, error) {
	params := map[string]any{
		"image":        first,
		"output_dir":   dir,
		"aspect_ratio": "9:16",
		"seconds":      segmentSeconds,
		// No enable_audio: minimax-video-h3 rejects false; concatSegments drops audio.
		"prompt": comboMotionPrompt,
	}
	if last != "" {
		params["last_image"] = last
	}
	path, msg, err := s.callVideoGen(ctx, dir, params)
	if path != "" || err != nil {
		return path, "", err // a timeout may still have been billed: never auto-retry it
	}
	if last == "" {
		return "", "", errors.New(truncateMsg(msg, 180))
	}
	delete(params, "last_image")
	path, msg2, err := s.callVideoGen(ctx, dir, params)
	note := "模型未接受尾帧（" + truncateMsg(msg, 80) + "），已改为仅首帧生成，段间为硬切"
	if path == "" && err == nil {
		err = errors.New(truncateMsg(msg2, 180))
	}
	return path, note, err
}

func (s *Service) callVideoGen(ctx context.Context, dir string, params map[string]any) (string, string, error) {
	before := snapshotDirFiles(dir)
	segCtx, cancel := context.WithTimeout(ctx, 8*time.Minute)
	defer cancel()
	cliOut, err := runWorkBuddyCLI(segCtx, cliRun{Tools: "ToolSearch,DeferExecuteTool,VideoGen", MaxTurns: 6, Stream: true}, deferredToolPrompt("VideoGen", params))
	path := generatedPath(cliOut, dir, before, ".mp4", ".mov", ".webm")
	msg := streamResultText(cliOut)
	if path == "" && err == nil && msg == "" {
		msg = "VideoGen 未输出视频文件"
	}
	return path, msg, err
}

func probeSize(ctx context.Context, path string) (int, int) {
	out, err := exec.CommandContext(ctx, ffprobeBin(), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path).Output()
	if err != nil {
		return 720, 1280
	}
	parts := strings.Split(strings.TrimSpace(string(out)), "x")
	if len(parts) != 2 {
		return 720, 1280
	}
	w, e1 := strconv.Atoi(parts[0])
	h, e2 := strconv.Atoi(parts[1])
	if e1 != nil || e2 != nil || w <= 0 || h <= 0 {
		return 720, 1280
	}
	return w &^ 1, h &^ 1
}

func ffmpegBin() string {
	for _, c := range []string{"/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"} {
		if _, err := os.Stat(c); err == nil {
			return c
		}
	}
	return "ffmpeg"
}

func ffprobeBin() string {
	for _, c := range []string{"/opt/homebrew/bin/ffprobe", "/usr/local/bin/ffprobe"} {
		if _, err := os.Stat(c); err == nil {
			return c
		}
	}
	return "ffprobe"
}

// concatSegments re-encodes all clips to one size/fps and joins them into a single H.264 file.
func concatSegments(ctx context.Context, segs []string, out string) error {
	if len(segs) == 0 {
		return errors.New("没有可拼接的视频段")
	}
	w, h := probeSize(ctx, segs[0])
	args := []string{"-y", "-loglevel", "error"}
	var filter strings.Builder
	for k, p := range segs {
		args = append(args, "-i", p)
		fmt.Fprintf(&filter, "[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v%d];", k, w, h, w, h, k)
	}
	for k := range segs {
		fmt.Fprintf(&filter, "[v%d]", k)
	}
	fmt.Fprintf(&filter, "concat=n=%d:v=1:a=0[v]", len(segs))
	args = append(args, "-filter_complex", filter.String(), "-map", "[v]", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-movflags", "+faststart", out)
	cmd := exec.CommandContext(ctx, ffmpegBin(), args...)
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("拼接视频失败：%s", truncateMsg(stderr.String(), 160))
	}
	return nil
}

func (s *Service) ComboPath(ip uint64, id string) (string, error) {
	j, err := s.Get(ip, id)
	if err != nil {
		return "", err
	}
	if j.Combo == nil || j.Combo.Status != "succeeded" {
		return "", errors.New("合成视频尚未完成")
	}
	p := filepath.Join(s.Root, j.ID, "combo_clean.mp4")
	if _, err := os.Stat(p); err != nil {
		return "", errors.New("合成视频文件不存在")
	}
	return p, nil
}
