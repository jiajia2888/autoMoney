package scene

import (
	"bytes"
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const seedanceModel = "xmlink/doubao-seedance-2-0-260128"

// seedanceUniversalScript10s is the universal 10-second Mandarin training script used across all IPs:
//   - Covers open vowels (a/ang/ai/an), bilabial lip-closures (b/m), rounded vowels (o/u/uo) and spread vowels (i/ie/ian)
//     so Super Director learns accurate mouth shapes and lip closure;
//   - Deliberately avoids greetings ("大家好") or enumerations ("第一、第二") that trigger hand-waving or finger-counting;
//   - ~38 characters (~9s calm speech + ~1s natural closed-mouth ending in a 10s clip).
const seedanceUniversalScript10s = "真正有价值的经验，往往藏在日常的细节里。把每一件小事做扎实，时间自然会给出最好的答案。"

var seedanceUniversalScripts5s = []string{
	"真正有价值的经验，往往藏在日常的细节里。",
	"把每一件小事做扎实，时间自然会给出最好的答案。",
	"稳扎稳打做好当下，每一步都走得清楚而坚定。",
}

// seedanceTalkingPrompt strictly follows the digital human shooting SOP:
//  1. Fixed camera (no push/pull zoom), initial pose starts at frame 1;
//  2. Relaxed natural speaking demeanor, clear voice without background noise/music
//     so mouth-shape training is accurate;
//  3. Restrained, rhythmic small gestures; no strong pointing or face-covering gestures.
const seedanceTalkingPrompt = "固定机位不推拉镜头，同一人物在同一场景中面向镜头轻松自然站立或端坐，用清晰无杂音的标准普通话娓娓道来口播以下通用训练台词：“" + seedanceUniversalScript10s + "”（无背景音乐、人声清晰干净，说完最后一句自然闭嘴微顿），嘴型随所说台词自然准确开合，眼神自然看镜头，动作克制有节奏（仅轻微点头与极小幅度自然手势，不出现挥手打招呼或比划数字等强指示性动作，双手不遮挡面部与嘴部），保持人脸、发型、服装和背景完全稳定一致，无字幕无水印。"

// SeedanceCombo is independent of the WorkBuddy result. A retry uses the same
// attempt and segment idempotency keys, including after an ambiguous submission.
type SeedanceCombo struct {
	Combo
	JobIDs        []int64  `json:"job_ids"`
	MediaIDs      []int64  `json:"media_ids"`
	PublicURLs    []string `json:"public_urls,omitempty"`
	AssetURIs     []string `json:"asset_uris,omitempty"`
	TaskIDs       []string `json:"task_ids,omitempty"`
	Stage         string   `json:"stage,omitempty"`
	Script        string   `json:"script,omitempty"`
	Attempt       string   `json:"attempt"`
	NaturalMotion bool     `json:"natural_motion,omitempty"`
}

func universalScriptForSegment(segIndex, segSec int) string {
	if segSec >= 8 {
		return seedanceUniversalScript10s
	}
	if len(seedanceUniversalScripts5s) == 0 {
		return seedanceUniversalScript10s
	}
	return seedanceUniversalScripts5s[segIndex%len(seedanceUniversalScripts5s)]
}

func buildSeedanceTalkingPrompt(segIndex, segSec int) string {
	spoken := universalScriptForSegment(segIndex, segSec)
	return fmt.Sprintf("固定机位不推拉镜头，同一人物在同一场景中面向镜头轻松自然站立或端坐，用清晰无杂音的标准普通话娓娓道来口播以下通用训练台词：“%s”（无背景音乐、人声清晰干净，说完最后一句自然闭嘴微顿），嘴型随所说台词自然准确开合，眼神自然看镜头，动作克制有节奏（仅轻微点头与极小幅度自然手势，不出现挥手打招呼或比划数字等强指示性动作，双手不遮挡面部与嘴部），保持人脸、发型、服装和背景完全稳定一致，无字幕无水印。", spoken)
}

func ensureStringSliceLen(in []string, n int) []string {
	if len(in) == n {
		return in
	}
	out := make([]string, n)
	copy(out, in)
	return out
}

func (s *Service) tryResumeSeedancePoll(j Job) bool {
	if !s.portraitReady() || s.Production == nil || j.SeedanceCombo == nil || len(j.SeedanceCombo.TaskIDs) == 0 {
		return false
	}
	for _, tid := range j.SeedanceCombo.TaskIDs {
		if strings.TrimSpace(tid) == "" {
			return false
		}
	}
	key, err := s.key()
	if err != nil {
		return false
	}
	wantIdx := map[int]bool{}
	for _, idx := range j.SeedanceCombo.Indices {
		wantIdx[idx] = true
	}
	var paths []string
	for _, it := range j.Items {
		if len(wantIdx) > 0 && !wantIdx[it.Index] {
			continue
		}
		if it.Status != "success" || it.AssetID == 0 {
			continue
		}
		p, e := s.Production.ImageFile(it.AssetID)
		if e != nil {
			return false
		}
		paths = append(paths, p)
	}
	if len(paths) == 0 || len(paths) != len(j.SeedanceCombo.TaskIDs) {
		return false
	}
	work := *j.SeedanceCombo
	work.JobIDs = append([]int64(nil), j.SeedanceCombo.JobIDs...)
	work.MediaIDs = append([]int64(nil), j.SeedanceCombo.MediaIDs...)
	work.PublicURLs = append([]string(nil), j.SeedanceCombo.PublicURLs...)
	work.AssetURIs = append([]string(nil), j.SeedanceCombo.AssetURIs...)
	work.TaskIDs = append([]string(nil), j.SeedanceCombo.TaskIDs...)
	go s.runSeedanceCombo(j.IPID, j.ID, key, paths, work)
	return true
}

func (s *Service) StartSeedanceCombo(ip uint64, id string, selected ...int) (Job, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return j, err
	}
	if j.Status == "running" || (j.Combo != nil && j.Combo.Status == "running") || (j.SeedanceCombo != nil && j.SeedanceCombo.Status == "running") {
		return j, errors.New("当前图片或视频正在生成，请勿重复提交")
	}
	key, err := s.key()
	if err != nil {
		return j, err
	}
	if err = s.archiveVideoLocked(j, "seedance"); err != nil {
		return j, errors.New("旧成片归档失败，未启动重新生成")
	}
	var paths []string
	var indices []int
	var itemMediaIDs []int64
	var itemPublicURLs []string
	for _, it := range j.Items {
		if len(selected) > 0 && it.Index != selected[0] {
			continue
		}
		if it.Status != "success" || it.AssetID == 0 {
			continue
		}
		p, e := s.Production.ImageFile(it.AssetID)
		if e != nil {
			return j, e
		}
		paths = append(paths, p)
		indices = append(indices, it.Index)
		itemMediaIDs = append(itemMediaIDs, it.MediaID)
		pub := ""
		if strings.HasPrefix(strings.TrimSpace(it.ImageURL), "https://") {
			pub = strings.TrimSpace(it.ImageURL)
		}
		itemPublicURLs = append(itemPublicURLs, pub)
	}
	if len(paths) == 0 {
		return j, errors.New("没有已成功的场景图")
	}
	c := j.SeedanceCombo
	if c != nil && fmt.Sprint(c.Indices) != fmt.Sprint(indices) {
		if c.Status != "succeeded" {
			return j, errors.New("请先恢复或完成当前图片的视频任务，再选择其他图片")
		}
		c = nil
	}
	script := seedanceUniversalScript10s
	// If previous attempt failed before portrait whitelisting was used (e.g. PrivacyInformation),
	// or was generated in silent NaturalMotion mode, start a fresh attempt while keeping any known media IDs / public URLs.
	needFreshAttempt := c == nil || c.Status == "succeeded" || c.NaturalMotion ||
		(c.Status == "failed" && s.portraitReady() && len(c.AssetURIs) == 0) ||
		(c.Status == "failed" && (strings.Contains(c.Error, "PrivacyInformation") || strings.Contains(c.Error, "中转站创建任务失败")))
	if needFreshAttempt {
		segSec := 5
		if len(paths) == 1 {
			segSec = 10
		}
		c = &SeedanceCombo{
			Combo:      Combo{Indices: indices, Seconds: segSec * len(paths), StartedAt: time.Now()},
			JobIDs:     make([]int64, len(paths)),
			MediaIDs:   append([]int64(nil), itemMediaIDs...),
			PublicURLs: append([]string(nil), itemPublicURLs...),
			AssetURIs:  make([]string, len(paths)),
			TaskIDs:    make([]string, len(paths)),
			Script:     script,
			Attempt:    fmt.Sprint(time.Now().UnixNano()),
		}
	} else if c.Script == "" {
		c.Script = script
	}
	if len(c.JobIDs) != len(paths) {
		return j, errors.New("原任务图片数量不一致，请核查任务")
	}
	if len(c.MediaIDs) != len(paths) {
		return j, errors.New("原任务素材编号不完整，请核查任务")
	}
	c.PublicURLs = ensureStringSliceLen(c.PublicURLs, len(paths))
	c.AssetURIs = ensureStringSliceLen(c.AssetURIs, len(paths))
	c.TaskIDs = ensureStringSliceLen(c.TaskIDs, len(paths))
	for i := range paths {
		if c.MediaIDs[i] == 0 && itemMediaIDs[i] > 0 {
			c.MediaIDs[i] = itemMediaIDs[i]
		}
		if c.PublicURLs[i] == "" && itemPublicURLs[i] != "" {
			c.PublicURLs[i] = itemPublicURLs[i]
		}
	}
	c.Status = "running"
	c.Error = ""
	c.Stage = "准备进行人物加白认证…"
	j.SeedanceCombo = c
	if err = s.save(j); err != nil {
		return j, err
	}
	// Copy the slices: background progress must not race with the HTTP response.
	work := *c
	work.JobIDs = append([]int64(nil), c.JobIDs...)
	work.MediaIDs = append([]int64(nil), c.MediaIDs...)
	work.PublicURLs = append([]string(nil), c.PublicURLs...)
	work.AssetURIs = append([]string(nil), c.AssetURIs...)
	work.TaskIDs = append([]string(nil), c.TaskIDs...)
	go s.runSeedanceCombo(ip, id, key, paths, work)
	return j, nil
}

func (s *Service) saveSeedanceCombo(ip uint64, id string, c SeedanceCombo) error {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return err
	}
	j.SeedanceCombo = &c
	if c.Status == "succeeded" {
		if e := s.archiveVideoLocked(j, "seedance"); e != nil {
			j.SeedanceCombo.Notes = append(j.SeedanceCombo.Notes, "成片已生成，但视频库归档失败，请重试导入历史视频")
		}
	}
	return s.save(j)
}

func (s *Service) runSeedanceCombo(ip uint64, id, key string, paths []string, c SeedanceCombo) {
	ctx, cancel := context.WithTimeout(s.Ctx, 30*time.Minute)
	defer cancel()
	err := s.generateSeedanceSegments(ctx, ip, id, key, paths, &c)
	if err != nil {
		c.Status = "failed"
		c.Error = truncateMsg(err.Error(), 300)
	} else {
		c.Status = "succeeded"
		c.Stage = "已人像加白并生成完成"
		c.URL = fmt.Sprintf("/api/v1/production/ips/%d/scenes/%s/seedance-combo/file", ip, id)
	}
	_ = s.saveSeedanceCombo(ip, id, c)
}

func (s *Service) generateSeedanceSegments(ctx context.Context, ip uint64, id, key string, paths []string, c *SeedanceCombo) error {
	dir := filepath.Join(s.Root, id)
	c.PublicURLs = ensureStringSliceLen(c.PublicURLs, len(paths))
	c.AssetURIs = ensureStringSliceLen(c.AssetURIs, len(paths))
	c.TaskIDs = ensureStringSliceLen(c.TaskIDs, len(paths))
	usePortraitRelay := s.portraitReady()

	var segments []string
	for k, p := range paths {
		if usePortraitRelay {
			if c.TaskIDs[k] == "" {
				if c.PublicURLs[k] == "" || !strings.HasPrefix(c.PublicURLs[k], "https://") {
					c.Stage = fmt.Sprintf("正在上传第%d/%d张人物首帧图…", k+1, len(paths))
					_ = s.saveSeedanceCombo(ip, id, *c)
					mid, pubURL, err := s.uploadWithURL(ctx, key, p)
					if err != nil {
						return err
					}
					c.MediaIDs[k] = mid
					c.PublicURLs[k] = pubURL
					if err = s.saveSeedanceCombo(ip, id, *c); err != nil {
						return err
					}
				}
				if !strings.HasPrefix(c.AssetURIs[k], "asset://asset-") {
					c.Stage = fmt.Sprintf("正在为第%d/%d张人物图申请火山 Ark 加白认证…", k+1, len(paths))
					_ = s.saveSeedanceCombo(ip, id, *c)
					assetURI, err := s.WhitelistPortrait(ctx, c.MediaIDs[k], c.PublicURLs[k])
					if err != nil {
						return fmt.Errorf("第%d段人像加白失败：%w", k+1, err)
					}
					c.AssetURIs[k] = assetURI
					if err = s.saveSeedanceCombo(ip, id, *c); err != nil {
						return err
					}
				}
				c.Stage = fmt.Sprintf("第%d/%d张人像已加白（%s），正在提交 Seedance 2.0…", k+1, len(paths), strings.TrimPrefix(c.AssetURIs[k], "asset://"))
				_ = s.saveSeedanceCombo(ip, id, *c)
				segSec := 5
				if len(paths) == 1 {
					segSec = 10
				}
				if c.Seconds > 0 && len(paths) > 0 {
					if d := c.Seconds / len(paths); d >= 4 && d <= 15 {
						segSec = d
					}
				}
				hash := sha256.Sum256([]byte(fmt.Sprintf("automoney:seedance:%d:%s:%s:%d", ip, id, c.Attempt, k)))
				if c.Script == "" {
					c.Script = seedanceUniversalScript10s
				}
				prompt := buildSeedanceTalkingPrompt(k, segSec)
				taskID, err := s.submitSeedanceRelay(ctx, c.AssetURIs[k], prompt, fmt.Sprintf("%x", hash), segSec, true)
				if err != nil {
					return fmt.Errorf("第%d段：%w；恢复时复用原幂等编号", k+1, err)
				}
				c.TaskIDs[k] = taskID
				if err = s.saveSeedanceCombo(ip, id, *c); err != nil {
					return err
				}
			}
			c.Stage = fmt.Sprintf("第%d/%d段已加白，Seedance 2.0 渲染中（%s）…", k+1, len(paths), c.TaskIDs[k])
			_ = s.saveSeedanceCombo(ip, id, *c)
			var rawURL string
			for rawURL == "" {
				st, vurl, failReason, err := s.pollSeedanceRelayOnce(ctx, c.TaskIDs[k])
				if err != nil {
					return err
				}
				low := strings.ToLower(strings.TrimSpace(st))
				switch {
				case low == "failed" || low == "failure" || low == "error" || low == "cancelled" || low == "canceled":
					msg := strings.TrimSpace(failReason)
					if msg == "" {
						msg = st
					}
					return fmt.Errorf("第%d段：%s", k+1, msg)
				case low == "succeeded" || low == "success" || low == "done" || low == "completed" || vurl != "":
					if vurl == "" {
						return errors.New("视频任务完成但缺少下载链接")
					}
					rawURL = vurl
				default:
					select {
					case <-ctx.Done():
						return ctx.Err()
					case <-time.After(5 * time.Second):
					}
				}
			}
			b, err := downloadMedia(ctx, rawURL, 200<<20)
			if err != nil {
				return err
			}
			seg := filepath.Join(dir, fmt.Sprintf("seedance_%d.mp4", k))
			if err = os.WriteFile(seg, b, 0600); err != nil {
				return err
			}
			segments = append(segments, seg)
			continue
		}

		if c.JobIDs[k] == 0 {
			if c.MediaIDs[k] == 0 {
				mid, err := s.upload(ctx, key, p)
				if err != nil {
					return err
				}
				c.MediaIDs[k] = mid
				if err = s.saveSeedanceCombo(ip, id, *c); err != nil {
					return err
				}
			}
			hash := sha256.Sum256([]byte(fmt.Sprintf("automoney:seedance:%d:%s:%s:%d", ip, id, c.Attempt, k)))
			prompt, duration := comboMotionPrompt, 5
			var out struct {
				ID int64 `json:"job_id"`
			}
			err := s.jsonCall(ctx, "POST", "/video/generate", key, map[string]any{
				"idempotency_key": fmt.Sprintf("%x", hash), "model_id": seedanceModel, "first_frame_media_id": c.MediaIDs[k],
				"prompt": prompt, "duration_sec": duration, "ratio": "9:16", "resolution": "720p", "gen_audio": false, "context": "autoMoney/Seedance合成视频",
			}, &out)
			if err != nil {
				return fmt.Errorf("第%d段：%w；恢复时复用原幂等编号", k+1, err)
			}
			if out.ID <= 0 {
				return errors.New("未返回视频任务编号，结果未知；恢复时复用原幂等编号")
			}
			c.JobIDs[k] = out.ID
			if err = s.saveSeedanceCombo(ip, id, *c); err != nil {
				return err
			}
		}
		var rawURL string
		for rawURL == "" {
			var out struct {
				Status string `json:"status"`
				URL    string `json:"video_url"`
				Error  string `json:"error"`
			}
			if err := s.jsonCall(ctx, "GET", fmt.Sprintf("/video/jobs/%d", c.JobIDs[k]), key, nil, &out); err != nil {
				return err
			}
			switch out.Status {
			case "failed", "cancelled", "canceled", "error":
				return fmt.Errorf("第%d段：%s", k+1, out.Error)
			case "succeeded", "done", "success":
				if out.URL == "" {
					return errors.New("视频任务完成但缺少下载链接")
				}
				rawURL = s.mediaURL(out.URL)
			default:
				select {
				case <-ctx.Done():
					return ctx.Err()
				case <-time.After(5 * time.Second):
				}
			}
		}
		b, err := downloadMedia(ctx, rawURL, 200<<20)
		if err != nil {
			return err
		}
		seg := filepath.Join(dir, fmt.Sprintf("seedance_%d.mp4", k))
		if err = os.WriteFile(seg, b, 0600); err != nil {
			return err
		}
		segments = append(segments, seg)
	}
	out := filepath.Join(dir, "seedance_combo.pending.mp4")
	if err := concatSegmentsKeepAudio(ctx, segments, out); err != nil {
		return err
	}
	if err := exec.CommandContext(ctx, ffmpegBin(), "-v", "error", "-xerror", "-i", out, "-f", "null", "-").Run(); err != nil {
		return errors.New("Seedance 成片解码校验失败")
	}
	return os.Rename(out, filepath.Join(dir, "seedance_combo.mp4"))
}

func hasAudioStream(ctx context.Context, path string) bool {
	out, err := exec.CommandContext(ctx, ffprobeBin(), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path).Output()
	return err == nil && strings.Contains(string(out), "audio")
}

func concatSegmentsKeepAudio(ctx context.Context, segs []string, out string) error {
	if len(segs) == 0 {
		return errors.New("没有可拼接的视频段")
	}
	allHaveAudio := true
	for _, p := range segs {
		if !hasAudioStream(ctx, p) {
			allHaveAudio = false
			break
		}
	}
	if !allHaveAudio {
		return concatSegments(ctx, segs, out)
	}
	w, h := probeSize(ctx, segs[0])
	args := []string{"-y", "-loglevel", "error"}
	var filter strings.Builder
	for k, p := range segs {
		args = append(args, "-i", p)
		fmt.Fprintf(&filter, "[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v%d];", k, w, h, w, h, k)
		fmt.Fprintf(&filter, "[%d:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono[a%d];", k, k)
	}
	for k := range segs {
		fmt.Fprintf(&filter, "[v%d][a%d]", k, k)
	}
	fmt.Fprintf(&filter, "concat=n=%d:v=1:a=1[v][a]", len(segs))
	args = append(args, "-filter_complex", filter.String(), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-c:a", "aac", "-ar", "48000", "-ac", "1", "-movflags", "+faststart", out)
	cmd := exec.CommandContext(ctx, ffmpegBin(), args...)
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("拼接带音轨视频失败：%s", truncateMsg(stderr.String(), 160))
	}
	return nil
}

func (s *Service) SeedanceComboPath(ip uint64, id string) (string, error) {
	j, err := s.Get(ip, id)
	if err != nil {
		return "", err
	}
	if j.SeedanceCombo == nil || j.SeedanceCombo.Status != "succeeded" {
		return "", errors.New("Seedance 合成视频尚未完成")
	}
	p := filepath.Join(s.Root, id, "seedance_combo.mp4")
	if _, err = os.Stat(p); err != nil {
		return "", errors.New("Seedance 成片文件不存在")
	}
	return p, nil
}
