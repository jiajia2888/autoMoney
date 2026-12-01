package kaipai

// Custom background music. 开拍's open API has no music parameter (none of its
// tasks expose one), so BGM is mixed locally with ffmpeg after a subtitle job's
// video is ready — the same for free templates and paid 开拍 results.

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	MaxBGMBytes      = 50 << 20
	DefaultBGMVolume = 0.25
)

var (
	bgmIDPattern = regexp.MustCompile(`^bgm-[a-f0-9]{12}$`)
	bgmExts      = map[string]bool{".mp3": true, ".m4a": true, ".aac": true, ".wav": true, ".flac": true, ".ogg": true}
)

type BGMTrack struct {
	ID        string    `json:"id"`
	Name      string    `json:"name"`
	Ext       string    `json:"ext"`
	Seconds   float64   `json:"seconds"`
	CreatedAt time.Time `json:"created_at"`
}

// BGMChoice is attached to a subtitle job. Volume scales the music (voice stays at 1).
type BGMChoice struct {
	ID     string  `json:"id"`
	Name   string  `json:"name,omitempty"`
	Volume float64 `json:"volume"`
}

func (s *Service) bgmDir() string   { return filepath.Join(s.Root, "bgm") }
func (s *Service) bgmIndex() string { return filepath.Join(s.bgmDir(), "index.json") }

func ffprobeBin() string { return siblingBin("ffprobe") }
func ffmpegBin() string  { return siblingBin("ffmpeg") }
func siblingBin(name string) string {
	for _, d := range []string{"/opt/homebrew/bin/", "/usr/local/bin/"} {
		if _, err := os.Stat(d + name); err == nil {
			return d + name
		}
	}
	return name
}

func (s *Service) readBGMLocked() ([]BGMTrack, error) {
	out := []BGMTrack{}
	raw, err := os.ReadFile(s.bgmIndex())
	if os.IsNotExist(err) {
		return out, nil
	}
	if err != nil {
		return nil, err
	}
	if json.Unmarshal(raw, &out) != nil {
		return nil, errors.New("背景音乐列表文件损坏")
	}
	return out, nil
}

func (s *Service) writeBGMLocked(list []BGMTrack) error {
	if err := os.MkdirAll(s.bgmDir(), 0755); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(list, "", "  ")
	tmp := s.bgmIndex() + ".tmp"
	if err := os.WriteFile(tmp, b, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, s.bgmIndex())
}

func (s *Service) BGMTracks() ([]BGMTrack, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.readBGMLocked()
}

func (s *Service) BGMFile(id string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.bgmFileLocked(id)
}

func (s *Service) bgmFileLocked(id string) (string, error) {
	if !bgmIDPattern.MatchString(id) {
		return "", errors.New("背景音乐编号无效")
	}
	list, err := s.readBGMLocked()
	if err != nil {
		return "", err
	}
	for _, t := range list {
		if t.ID == id {
			p := filepath.Join(s.bgmDir(), t.ID+t.Ext)
			if _, err := os.Stat(p); err != nil {
				return "", errors.New("背景音乐文件不存在")
			}
			return p, nil
		}
	}
	return "", errors.New("背景音乐不存在，请重新选择")
}

func probeSeconds(ctx context.Context, path, stream string) (float64, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, ffprobeBin(), "-v", "error", "-select_streams", stream, "-show_entries", "stream=codec_type:format=duration", "-of", "json", path).Output()
	if err != nil {
		return 0, err
	}
	var info struct {
		Streams []struct {
			Type string `json:"codec_type"`
		} `json:"streams"`
		Format struct {
			Duration string `json:"duration"`
		} `json:"format"`
	}
	if json.Unmarshal(out, &info) != nil || len(info.Streams) == 0 {
		return 0, errors.New("no stream")
	}
	d, err := strconv.ParseFloat(info.Format.Duration, 64)
	if err != nil || d <= 0 {
		return 0, errors.New("no duration")
	}
	return d, nil
}

// UploadBGM stores one music file after checking it really is decodable audio.
func (s *Service) UploadBGM(ctx context.Context, filename string, r io.Reader) (BGMTrack, error) {
	ext := strings.ToLower(filepath.Ext(filename))
	if !bgmExts[ext] {
		return BGMTrack{}, errors.New("仅支持 mp3 / m4a / aac / wav / flac / ogg 音乐文件")
	}
	name := strings.TrimSpace(strings.TrimSuffix(filepath.Base(filename), filepath.Ext(filename)))
	if name == "" {
		name = "自定义音乐"
	}
	if rs := []rune(name); len(rs) > 60 {
		name = string(rs[:60])
	}
	if err := os.MkdirAll(s.bgmDir(), 0755); err != nil {
		return BGMTrack{}, err
	}
	var rb [6]byte
	_, _ = rand.Read(rb[:])
	t := BGMTrack{ID: "bgm-" + hex.EncodeToString(rb[:]), Name: name, Ext: ext, CreatedAt: time.Now()}
	dst := filepath.Join(s.bgmDir(), t.ID+ext)
	tmp := dst + ".upload"
	f, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return BGMTrack{}, err
	}
	n, err := io.Copy(f, io.LimitReader(r, MaxBGMBytes+1))
	f.Close()
	defer os.Remove(tmp)
	if err != nil {
		return BGMTrack{}, errors.New("写入音乐文件失败")
	}
	if n == 0 || n > MaxBGMBytes {
		return BGMTrack{}, errors.New("音乐文件须在50MB以内且不为空")
	}
	if t.Seconds, err = probeSeconds(ctx, tmp, "a:0"); err != nil || t.Seconds > 1800 {
		return BGMTrack{}, errors.New("不是有效的音乐文件（或超过30分钟）")
	}
	if err = os.Rename(tmp, dst); err != nil {
		return BGMTrack{}, err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	list, err := s.readBGMLocked()
	if err != nil {
		_ = os.Remove(dst)
		return BGMTrack{}, err
	}
	list = append([]BGMTrack{t}, list...)
	if err = s.writeBGMLocked(list); err != nil {
		_ = os.Remove(dst)
		return BGMTrack{}, err
	}
	return t, nil
}

func (s *Service) DeleteBGM(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !bgmIDPattern.MatchString(id) {
		return errors.New("背景音乐编号无效")
	}
	list, err := s.readBGMLocked()
	if err != nil {
		return err
	}
	for i, t := range list {
		if t.ID == id {
			if err = s.writeBGMLocked(append(list[:i:i], list[i+1:]...)); err != nil {
				return err
			}
			_ = os.Remove(filepath.Join(s.bgmDir(), t.ID+t.Ext))
			return nil
		}
	}
	return errors.New("背景音乐不存在")
}

// checkBGM validates a job's choice at submit time so a bad pick fails before any paid work.
func (s *Service) checkBGM(b *BGMChoice) (*BGMChoice, error) {
	if b == nil || b.ID == "" {
		return nil, nil
	}
	if b.Volume == 0 {
		b.Volume = DefaultBGMVolume
	}
	if b.Volume < 0.02 || b.Volume > 1 {
		return nil, errors.New("背景音乐音量须在 2% 至 100% 之间")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, err := s.bgmFileLocked(b.ID); err != nil {
		return nil, err
	}
	list, _ := s.readBGMLocked()
	for _, t := range list {
		if t.ID == b.ID {
			b.Name = t.Name
		}
	}
	c := *b
	return &c, nil
}

// MixBGM lays the music under video (looped to its length, faded out at the end)
// and replaces video in place. The picture stream is copied, never re-encoded.
func MixBGM(ctx context.Context, video, music string, volume float64) error {
	dur, err := probeSeconds(ctx, video, "v:0")
	if err != nil {
		return errors.New("成片时长读取失败")
	}
	_, audioErr := probeSeconds(ctx, video, "a:0")
	fade := 1.5
	if dur < 4 {
		fade = dur / 3
	}
	bgm := fmt.Sprintf("[1:a]volume=%.3f,atrim=0:%.3f,afade=t=out:st=%.3f:d=%.3f", volume, dur, dur-fade, fade)
	var graph string
	if audioErr == nil {
		graph = bgm + "[b];[0:a][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[a]"
	} else {
		graph = bgm + "[a]"
	}
	tmp := strings.TrimSuffix(video, filepath.Ext(video)) + ".bgm.mp4"
	ctx, cancel := context.WithTimeout(ctx, 10*time.Minute)
	defer cancel()
	out, err := exec.CommandContext(ctx, ffmpegBin(), "-y", "-v", "error", "-i", video, "-stream_loop", "-1", "-i", music,
		"-filter_complex", graph, "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
		"-t", fmt.Sprintf("%.3f", dur), "-movflags", "+faststart", tmp).CombinedOutput()
	if err != nil {
		_ = os.Remove(tmp)
		msg := strings.TrimSpace(string(out))
		if len(msg) > 200 {
			msg = msg[:200]
		}
		return fmt.Errorf("背景音乐混音失败：%s", msg)
	}
	// Keep the subtitle-only version beside it, so a bad mix never loses paid output.
	_ = os.Rename(video, strings.TrimSuffix(video, filepath.Ext(video))+".nobgm.mp4")
	return os.Rename(tmp, video)
}

// applyBGM runs after a job's video is ready; it returns "" or a readable error.
func (s *Service) applyBGM(ctx context.Context, video string, b *BGMChoice) string {
	if b == nil {
		return ""
	}
	music, err := s.BGMFile(b.ID)
	if err != nil {
		return err.Error()
	}
	if err = MixBGM(ctx, video, music, b.Volume); err != nil {
		return err.Error()
	}
	return ""
}
