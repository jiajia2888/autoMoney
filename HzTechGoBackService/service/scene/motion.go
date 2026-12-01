package scene

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// Motion re-dresses the ORIGINAL video: each piece of the source clip is the motion
// reference and one restyled still is the look, so gestures stay the speaker's own
// instead of being invented. Pieces are generated one by one and joined.
type Motion struct {
	Combo
	LookIndex      int    `json:"look_index"`
	SegmentSeconds int    `json:"segment_seconds"`
	Total          int    `json:"total"`
	Done           int    `json:"done"`
	Attempt        string `json:"attempt"`
}

const (
	motionMaxSeconds   = 120.0 // cap per run so one click cannot queue hours of paid generation
	motionLongSegment  = 10
	motionShortSegment = 5
	motionMinTail      = 2.0 // a shorter leftover piece is dropped
)

// motionChainPrompt is used for every piece after the first: its look reference is the
// previous piece's last frame, so framing and pose continue instead of restarting.
// (The model rejects a first frame together with a reference video, so the frame is
// passed as the look reference instead.)
const motionChainPrompt = "参考视频中人物的动作、手势节奏、身体姿态和重心移动完全照搬到新画面中，时间节奏与参考视频一致；人物外观、服装、背景、人物在画面中的位置大小和镜头构图严格与参考图完全一致，从参考图的画面状态开始，机位全程固定，不推拉、不平移、不变焦；保持人脸、发型、服装和背景全程一致，动作自然连贯，不新增人物、文字或字幕。"

const motionPrompt = "参考视频中人物的动作、手势节奏、身体姿态、重心移动和镜头机位完全照搬到新画面中，时间节奏与参考视频一致；人物外观、服装和背景严格使用参考图，保持人脸、发型、服装和背景全程一致；动作自然连贯，不新增人物、文字或字幕。"

// StartMotion queues (or resumes) the motion-transfer video for one look image of a job.
func (s *Service) StartMotion(ip uint64, id string, lookIndex int) (Job, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return j, err
	}
	if j.Status == "running" || (j.Combo != nil && j.Combo.Status == "running") || (j.SeedanceCombo != nil && j.SeedanceCombo.Status == "running") || (j.Motion != nil && j.Motion.Status == "running") {
		return j, errors.New("当前图片或视频正在生成，请勿重复提交")
	}
	if !s.WorkBuddyAvailable() {
		return j, errors.New("未检测到本机 WorkBuddy CLI，无法生成视频")
	}
	var look *Item
	for i := range j.Items {
		it := &j.Items[i]
		if it.Status == "success" && it.AssetID != 0 && (lookIndex == 0 || it.Index == lookIndex) {
			look = it
			break
		}
	}
	if look == nil {
		return j, errors.New("请选择一张已成功的场景图作为造型")
	}
	if _, err = s.Production.ImageFile(look.AssetID); err != nil {
		return j, fmt.Errorf("造型图文件不可用：%v", err)
	}
	// A failed run with the same look resumes its finished pieces; anything else starts fresh.
	m := j.Motion
	if m == nil || m.Status == "succeeded" || m.LookIndex != look.Index {
		if err = s.archiveVideoLocked(j, "motion"); err != nil {
			return j, errors.New("旧成片归档失败，未启动重新生成")
		}
		m = &Motion{LookIndex: look.Index, Attempt: strconv.FormatInt(time.Now().UnixNano(), 10)}
	}
	m.Status, m.Error, m.URL = "running", "", ""
	m.Indices = []int{look.Index}
	m.StartedAt = time.Now()
	j.Motion = m
	if err = s.save(j); err != nil {
		return j, err
	}
	go s.runMotion(ip, j.ID, look.AssetID, strings.TrimSpace(look.Outfit+"；"+look.Background))
	return j, nil
}

func (s *Service) updateMotion(ip uint64, id string, fn func(*Motion)) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil || j.Motion == nil {
		return
	}
	fn(j.Motion)
	_ = s.save(j)
}

func (s *Service) failMotion(ip uint64, id string, err error) {
	s.updateMotion(ip, id, func(m *Motion) {
		m.Status = "failed"
		m.Error = truncateMsg(err.Error(), 300)
	})
}

func (s *Service) motionFile(id string) string {
	return filepath.Join(s.Root, id, "motion.mp4")
}

// motionPlan splits a duration into pieces the video model accepts: full pieces of
// seg seconds, then 5-second pieces for the remainder; a short leftover is dropped.
func motionPlan(duration float64, seg int) []float64 {
	if duration > motionMaxSeconds {
		duration = motionMaxSeconds
	}
	var out []float64
	rest := duration
	for seg > motionShortSegment && rest >= float64(seg) {
		out = append(out, float64(seg))
		rest -= float64(seg)
	}
	for rest > 0.05 {
		l := math.Min(motionShortSegment, rest)
		if l < motionMinTail && len(out) > 0 {
			break
		}
		out = append(out, l)
		rest -= l
	}
	return out
}

func probeDuration(ctx context.Context, path string) (float64, error) {
	out, err := exec.CommandContext(ctx, ffprobeBin(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path).Output()
	if err != nil {
		return 0, errors.New("无法读取原视频时长")
	}
	d, err := strconv.ParseFloat(strings.TrimSpace(string(out)), 64)
	if err != nil || d <= 0 {
		return 0, errors.New("原视频时长无效")
	}
	return d, nil
}

func runFFmpeg(ctx context.Context, args ...string) error {
	cmd := exec.CommandContext(ctx, ffmpegBin(), append([]string{"-y", "-loglevel", "error"}, args...)...)
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return errors.New(truncateMsg(stderr.String(), 160))
	}
	return nil
}

func fileReady(p string) bool {
	st, err := os.Stat(p)
	return err == nil && !st.IsDir() && st.Size() > 0
}

func (s *Service) runMotion(ip uint64, id string, assetID uint64, lookText string) {
	ctx, cancel := context.WithTimeout(s.Ctx, 4*time.Hour)
	defer cancel()
	dir, _ := filepath.Abs(filepath.Join(s.Root, id))
	out := s.motionFile(id)
	j, err := s.Get(ip, id)
	if err != nil || j.Motion == nil {
		return
	}
	attempt, segLen := j.Motion.Attempt, j.Motion.SegmentSeconds
	lookSrc, err := s.Production.ImageFile(assetID)
	if err != nil {
		s.failMotion(ip, id, err)
		return
	}
	if s.Frames == nil || s.Frames.Prepare == nil {
		s.failMotion(ip, id, errors.New("无法定位原视频文件"))
		return
	}
	src, err := s.Frames.Prepare(ctx, j.VideoID)
	if err != nil {
		s.failMotion(ip, id, fmt.Errorf("原视频不可用：%v", err))
		return
	}
	if s.WorkBuddyGenerate != nil { // test hook: no ffmpeg, no CLI
		if err = s.WorkBuddyGenerate(ctx, "motion", src+"|"+lookSrc, motionPrompt, out); err != nil {
			s.failMotion(ip, id, err)
			return
		}
		s.finishMotion(ip, id, 1, 5)
		return
	}
	duration, err := probeDuration(ctx, src)
	if err != nil {
		s.failMotion(ip, id, err)
		return
	}
	if duration < 3 {
		s.failMotion(ip, id, errors.New("原视频不足 3 秒，无法做动作迁移"))
		return
	}
	// Reference material is uploaded inline, so keep both small (large files are rejected).
	look := filepath.Join(dir, "motion_look.jpg")
	if err = runFFmpeg(ctx, "-i", lookSrc, "-vf", "scale=768:-2", "-q:v", "3", "-frames:v", "1", look); err != nil {
		s.failMotion(ip, id, fmt.Errorf("造型图处理失败：%v", err))
		return
	}
	prompt := motionPrompt
	if lookText != "" && lookText != "；" {
		prompt += "造型说明：" + truncateMsg(lookText, 300)
	}
	if segLen == 0 {
		segLen = motionLongSegment
	}
	var notes []string
	for {
		plan := motionPlan(duration, segLen)
		s.updateMotion(ip, id, func(m *Motion) { m.SegmentSeconds, m.Total, m.Done = segLen, len(plan), 0 })
		segs, fallback, err := s.motionSegments(ctx, ip, id, dir, src, look, prompt, attempt, segLen, plan)
		if fallback {
			notes = append(notes, fmt.Sprintf("服务端未接受 %d 秒分段，已改为每段 %d 秒", segLen, motionShortSegment))
			segLen = motionShortSegment
			continue
		}
		if err != nil {
			s.updateMotion(ip, id, func(m *Motion) { m.Notes = notes })
			s.failMotion(ip, id, err)
			return
		}
		part := filepath.Join(dir, "motion.part.mp4")
		if err = concatSegments(ctx, segs, part); err == nil {
			err = os.Rename(part, out)
		}
		if err != nil {
			s.failMotion(ip, id, err)
			return
		}
		total := 0.0
		for _, l := range plan {
			total += l
		}
		if duration > motionMaxSeconds {
			notes = append(notes, fmt.Sprintf("原视频 %.0f 秒，本次只处理前 %.0f 秒", duration, motionMaxSeconds))
		}
		s.updateMotion(ip, id, func(m *Motion) { m.Notes = notes })
		s.finishMotion(ip, id, len(plan), int(math.Round(total)))
		return
	}
}

// motionSegments generates every missing piece. fallback=true means the very first
// piece was rejected before generating at the long length, so the caller retries shorter.
func (s *Service) motionSegments(ctx context.Context, ip uint64, id, dir, src, look, prompt, attempt string, segLen int, plan []float64) ([]string, bool, error) {
	var segs []string
	start := 0.0
	for k, l := range plan {
		seg := filepath.Join(dir, fmt.Sprintf("motion_%s_%d_%d.mp4", attempt, segLen, k))
		if !fileReady(seg) {
			ref := filepath.Join(dir, fmt.Sprintf("motion_ref_%d_%d.mp4", segLen, k))
			if err := runFFmpeg(ctx, "-ss", fmt.Sprintf("%.3f", start), "-t", fmt.Sprintf("%.3f", l), "-i", src, "-an",
				"-vf", "scale=720:-2", "-c:v", "libx264", "-b:v", "1200k", "-maxrate", "1500k", "-bufsize", "3000k", "-pix_fmt", "yuv420p", ref); err != nil {
				return nil, false, fmt.Errorf("第 %d 段参考片段切分失败：%v", k+1, err)
			}
			pieceLook, piecePrompt := look, prompt
			if k > 0 {
				last := filepath.Join(dir, fmt.Sprintf("motion_last_%d_%d.jpg", segLen, k-1))
				if err := runFFmpeg(ctx, "-sseof", "-0.08", "-i", segs[k-1], "-frames:v", "1", "-q:v", "2", last); err != nil || !fileReady(last) {
					return nil, false, fmt.Errorf("第 %d 段衔接帧提取失败", k+1)
				}
				pieceLook, piecePrompt = last, motionChainPrompt
			}
			params := map[string]any{"prompt": piecePrompt, "reference_videos": []string{ref}, "reference_images": []string{pieceLook}, "aspect_ratio": "9:16", "output_dir": dir}
			if l > motionShortSegment {
				params["seconds"] = int(math.Round(l)) // 5-second pieces use the model default
			}
			before := snapshotDirFiles(dir)
			segCtx, cancel := context.WithTimeout(ctx, 20*time.Minute)
			cliOut, err := runWorkBuddyCLI(segCtx, cliRun{Tools: "ToolSearch,DeferExecuteTool,VideoGen", MaxTurns: 6, Stream: true}, deferredToolPrompt("VideoGen", params))
			cancel()
			raw := generatedPath(cliOut, dir, before, ".mp4", ".mov", ".webm")
			if raw == "" {
				if err != nil {
					return nil, false, fmt.Errorf("第 %d 段生成中断（%v），可能已计费，请核对后再继续", k+1, err)
				}
				if k == 0 && segLen != motionShortSegment {
					return nil, true, nil
				}
				return nil, false, fmt.Errorf("第 %d 段生成失败：%s", k+1, truncateMsg(streamResultText(cliOut), 180))
			}
			// Keep each piece exactly as long as its reference and drop the forced audio track.
			part := seg + ".part.mp4"
			if err = runFFmpeg(ctx, "-i", raw, "-t", fmt.Sprintf("%.3f", l), "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", part); err == nil {
				err = os.Rename(part, seg)
			}
			if err != nil {
				return nil, false, fmt.Errorf("第 %d 段处理失败：%v", k+1, err)
			}
		}
		segs = append(segs, seg)
		done := k + 1
		s.updateMotion(ip, id, func(m *Motion) { m.Done = done })
		start += l
	}
	return segs, false, nil
}

func (s *Service) finishMotion(ip uint64, id string, total, seconds int) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil || j.Motion == nil {
		return
	}
	m := j.Motion
	m.Status, m.Error, m.Total, m.Done, m.Seconds = "succeeded", "", total, total, seconds
	m.URL = fmt.Sprintf("/api/v1/production/ips/%d/scenes/%s/motion/file", ip, id)
	// Archive before publishing "succeeded" so nobody sees a finished job that is missing
	// from the library (makes it selectable for 超级编导 like the other videos).
	_ = s.archiveVideoLocked(j, "motion")
	_ = s.save(j)
}

func (s *Service) MotionPath(ip uint64, id string) (string, error) {
	j, err := s.Get(ip, id)
	if err != nil {
		return "", err
	}
	if j.Motion == nil || j.Motion.Status != "succeeded" {
		return "", errors.New("动作迁移视频尚未完成")
	}
	p := s.motionFile(j.ID)
	if !fileReady(p) {
		return "", errors.New("动作迁移视频文件不存在")
	}
	return p, nil
}
