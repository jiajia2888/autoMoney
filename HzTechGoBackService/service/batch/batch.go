// Package batch chains the production pipeline for one source video:
// N saved base clips × N copies → N 超级编导 digital-human jobs → optional
// subtitle job (local free template or paid 开拍) for each finished video.
//
// It reuses the single-item services and only stores the links between them,
// so every job stays visible and resumable in its own page as well.
package batch

import (
	"automoney/service/kaipai"
	"automoney/service/production"
	"automoney/service/scene"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

const MaxItems = 10

var (
	batchIDPattern    = regexp.MustCompile(`^[a-f0-9]{32}$`)
	templateIDPattern = regexp.MustCompile(`^[a-z0-9_]{1,40}$`)
)

type Talker interface {
	LibraryVideo(ip uint64, id string) (scene.LibraryVideo, string, error)
	SaveLibraryVideo(ip uint64, id string) (scene.LibraryVideo, error)
	GenerateLibraryTalk(ip uint64, id string, in production.VideoGenerationInput) (production.GenerationJob, error)
}

// DirectTalker sends the source video itself (an uploaded local clip, no scene
// change) straight to 超级编导 as the avatar footage.
type DirectTalker func(ip, video uint64, in production.VideoGenerationInput) (production.GenerationJob, error)

type JobReader interface {
	Job(ip uint64, id string) (production.GenerationJob, error)
}

type Subtitler interface {
	CreateLocalJob(ctx context.Context, sourceKey, templateID, topTitle string, bgm *kaipai.BGMChoice) (kaipai.Job, error)
	CreateJob(ctx context.Context, sourceKey, taskName string, params map[string]any, bgm *kaipai.BGMChoice) (kaipai.Job, error)
	ListJobs() []kaipai.Job
}

// Subtitle is the template applied after each digital human succeeds. Kind "" means none.
type Subtitle struct {
	Kind       string            `json:"kind,omitempty"` // "" | local | kaipai
	TemplateID string            `json:"template_id,omitempty"`
	TaskName   string            `json:"task_name,omitempty"`
	Params     map[string]any    `json:"params,omitempty"`
	Label      string            `json:"label,omitempty"`
	BGM        *kaipai.BGMChoice `json:"bgm,omitempty"`
}

type ItemInput struct {
	ClipID string `json:"clip_id"`
	CopyID uint64 `json:"copy_id"`
	Title  string `json:"title"`
	Text   string `json:"text"`
}

type Input struct {
	ID       string      `json:"id"`
	VideoID  uint64      `json:"video_id"`
	VoiceID  uint64      `json:"voice_id"`
	Speed    float64     `json:"speed"`
	Direct   bool        `json:"direct,omitempty"` // use the source video itself as every item's footage
	Subtitle Subtitle    `json:"subtitle"`
	Items    []ItemInput `json:"items"`
}

type Item struct {
	ClipID        string `json:"clip_id"`
	Engine        string `json:"engine"`
	CopyID        uint64 `json:"copy_id"`
	Title         string `json:"title"`
	JobID         string `json:"job_id,omitempty"`
	SubmitError   string `json:"submit_error,omitempty"`
	SubtitleJobID string `json:"subtitle_job_id,omitempty"`
	SubtitleError string `json:"subtitle_error,omitempty"`

	// Live view, filled on read only.
	JobState       string `json:"job_state,omitempty"`
	JobError       string `json:"job_error,omitempty"`
	VideoURL       string `json:"video_url,omitempty"`
	SubtitleStatus string `json:"subtitle_status,omitempty"`
	FinalURL       string `json:"final_url,omitempty"`
}

type Batch struct {
	ID        string    `json:"id"`
	IPID      uint64    `json:"ip_id"`
	VideoID   uint64    `json:"video_id"`
	VoiceID   uint64    `json:"voice_id"`
	Speed     float64   `json:"speed"`
	Direct    bool      `json:"direct,omitempty"`
	Subtitle  Subtitle  `json:"subtitle"`
	Items     []Item    `json:"items"`
	CreatedAt time.Time `json:"created_at"`
	Done      bool      `json:"done"`
}

type Service struct {
	Root      string
	Ctx       context.Context
	Scene     Talker
	Direct    DirectTalker
	Jobs      JobReader
	Subtitles Subtitler
	mu        sync.Mutex
}

func (s *Service) path(ip uint64, id string) string {
	return filepath.Join(s.Root, fmt.Sprintf("%d", ip), id+".json")
}

func (s *Service) load(ip uint64, id string) (Batch, error) {
	var b Batch
	raw, err := os.ReadFile(s.path(ip, id))
	if err != nil {
		return b, err
	}
	if err = json.Unmarshal(raw, &b); err == nil && (b.IPID != ip || b.ID != id) {
		err = errors.New("批次归属不匹配")
	}
	return b, err
}

func (s *Service) save(b Batch) error {
	for i := range b.Items { // never persist the live view
		it := &b.Items[i]
		it.JobState, it.JobError, it.VideoURL, it.SubtitleStatus, it.FinalURL = "", "", "", "", ""
	}
	raw, err := json.MarshalIndent(b, "", "  ")
	if err != nil {
		return err
	}
	p := s.path(b.IPID, b.ID)
	if err = os.MkdirAll(filepath.Dir(p), 0700); err != nil {
		return err
	}
	if err = os.WriteFile(p+".tmp", raw, 0600); err != nil {
		return err
	}
	return os.Rename(p+".tmp", p)
}

func validSubtitle(sub Subtitle) error {
	if sub.BGM != nil && sub.BGM.ID != "" && sub.Kind == "" {
		return errors.New("加背景音乐需同时选择字幕模版")
	}
	switch sub.Kind {
	case "":
		return nil
	case "local":
		if !templateIDPattern.MatchString(sub.TemplateID) {
			return errors.New("免费字幕模版无效")
		}
	case "kaipai":
		if strings.TrimSpace(sub.TaskName) == "" || len(sub.TaskName) > 64 {
			return errors.New("请选择开拍字幕模版")
		}
	default:
		return errors.New("字幕类型无效")
	}
	return nil
}

// itemJobID is stable per batch slot so a retried create returns the same 超级编导 job.
func itemJobID(batch string, i int) string {
	h := sha256.Sum256([]byte(fmt.Sprintf("automoney:batch:%s:%d", batch, i)))
	return hex.EncodeToString(h[:16])
}

// Create submits one digital-human job per item. Re-posting the same batch ID returns
// the stored batch, so an uncertain network retry never doubles paid work.
func (s *Service) Create(ip uint64, in Input) (Batch, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !batchIDPattern.MatchString(in.ID) {
		return Batch{}, errors.New("批次编号无效")
	}
	if old, err := s.load(ip, in.ID); err == nil {
		return s.view(old), nil
	}
	if in.VideoID == 0 || len(in.Items) == 0 || len(in.Items) > MaxItems {
		return Batch{}, fmt.Errorf("每批需要1至%d条底片与文案", MaxItems)
	}
	if in.VoiceID == 0 || in.Speed < 0.5 || in.Speed > 2 {
		return Batch{}, errors.New("请选择声音，语速范围0.5至2倍")
	}
	if err := validSubtitle(in.Subtitle); err != nil {
		return Batch{}, err
	}
	if in.Direct && s.Direct == nil {
		return Batch{}, errors.New("原片直合成未启用")
	}
	b := Batch{ID: in.ID, IPID: ip, VideoID: in.VideoID, VoiceID: in.VoiceID, Speed: in.Speed, Direct: in.Direct, Subtitle: in.Subtitle, CreatedAt: time.Now()}
	for k, it := range in.Items {
		if it.CopyID == 0 || strings.TrimSpace(it.Text) == "" {
			return Batch{}, fmt.Errorf("第 %d 条缺少文案", k+1)
		}
		if in.Direct {
			b.Items = append(b.Items, Item{Engine: production.DirectEngine, CopyID: it.CopyID, Title: strings.TrimSpace(it.Title)})
			continue
		}
		v, _, err := s.Scene.LibraryVideo(ip, it.ClipID)
		if err != nil {
			return Batch{}, fmt.Errorf("第 %d 条底片不可用：%v", k+1, err)
		}
		if v.SourceVideoID != in.VideoID {
			return Batch{}, fmt.Errorf("第 %d 条底片不属于当前原片", k+1)
		}
		b.Items = append(b.Items, Item{ClipID: it.ClipID, Engine: v.Engine, CopyID: it.CopyID, Title: strings.TrimSpace(it.Title)})
	}
	if err := s.save(b); err != nil { // record intent before any paid submission
		return Batch{}, err
	}
	for k := range b.Items {
		it := &b.Items[k]
		if b.Direct {
			job, err := s.Direct(ip, b.VideoID, production.VideoGenerationInput{
				ID: itemJobID(b.ID, k), Engine: production.DirectEngine, CopyID: it.CopyID, VoiceID: in.VoiceID, Speed: in.Speed, Text: in.Items[k].Text,
			})
			if err != nil {
				it.SubmitError = err.Error()
			} else {
				it.JobID = job.ID
			}
			continue
		}
		if _, err := s.Scene.SaveLibraryVideo(ip, it.ClipID); err != nil {
			it.SubmitError = "底片入库失败：" + err.Error()
			continue
		}
		job, err := s.Scene.GenerateLibraryTalk(ip, it.ClipID, production.VideoGenerationInput{
			ID: itemJobID(b.ID, k), Engine: it.Engine, CopyID: it.CopyID, VoiceID: in.VoiceID, Speed: in.Speed, Text: in.Items[k].Text,
		})
		if err != nil {
			it.SubmitError = err.Error()
			continue
		}
		it.JobID = job.ID
	}
	if err := s.save(b); err != nil {
		return Batch{}, err
	}
	return s.view(b), nil
}

// List returns the IP's batches for one source video (0 = all), newest first, with live status.
func (s *Service) List(ip, video uint64) ([]Batch, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	entries, err := os.ReadDir(filepath.Join(s.Root, fmt.Sprintf("%d", ip)))
	if os.IsNotExist(err) {
		return []Batch{}, nil
	}
	if err != nil {
		return nil, err
	}
	out := []Batch{}
	for _, e := range entries {
		id, ok := strings.CutSuffix(e.Name(), ".json")
		if !ok || !batchIDPattern.MatchString(id) {
			continue
		}
		b, err := s.load(ip, id)
		if err != nil || (video != 0 && b.VideoID != video) {
			continue
		}
		out = append(out, s.view(b))
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.After(out[j].CreatedAt) })
	return out, nil
}

func (s *Service) subtitleJobs() map[string]kaipai.Job {
	m := map[string]kaipai.Job{}
	if s.Subtitles != nil {
		for _, j := range s.Subtitles.ListJobs() {
			m[j.ID] = j
		}
	}
	return m
}

func (s *Service) view(b Batch) Batch {
	subs := s.subtitleJobs()
	for i := range b.Items {
		it := &b.Items[i]
		if it.JobID == "" {
			continue
		}
		if j, err := s.Jobs.Job(b.IPID, it.JobID); err == nil {
			it.JobState, it.JobError = j.State, j.Error
			if j.State == "success" {
				it.VideoURL = fmt.Sprintf("/api/v1/production/ips/%d/jobs/%s/file", b.IPID, it.JobID)
			}
		} else {
			it.JobError = err.Error()
		}
		if sj, ok := subs[it.SubtitleJobID]; ok {
			it.SubtitleStatus = sj.Status
			if sj.Error != "" && it.SubtitleError == "" {
				it.SubtitleError = sj.Error
			}
			if sj.Status == "success" {
				it.FinalURL = "/api/v1/kaipai/jobs/" + sj.ID + "/file"
			}
		}
	}
	return b
}

// Advance starts the subtitle step for every item whose digital human just finished.
func (s *Service) Advance(ctx context.Context) {
	s.mu.Lock()
	defer s.mu.Unlock()
	ips, err := os.ReadDir(s.Root)
	if err != nil {
		return
	}
	for _, ipDir := range ips {
		var ip uint64
		if _, err := fmt.Sscan(ipDir.Name(), &ip); err != nil || ip == 0 {
			continue
		}
		files, _ := os.ReadDir(filepath.Join(s.Root, ipDir.Name()))
		for _, f := range files {
			id, ok := strings.CutSuffix(f.Name(), ".json")
			if !ok || !batchIDPattern.MatchString(id) {
				continue
			}
			b, err := s.load(ip, id)
			if err != nil || b.Done {
				continue
			}
			if s.advanceOne(ctx, &b) {
				_ = s.save(b)
			}
		}
	}
}

func (s *Service) advanceOne(ctx context.Context, b *Batch) bool {
	changed, open := false, false
	for i := range b.Items {
		it := &b.Items[i]
		if it.JobID == "" {
			continue
		}
		j, err := s.Jobs.Job(b.IPID, it.JobID)
		if err != nil || (j.State != "success" && j.State != "failed") {
			open = true
			continue
		}
		if j.State != "success" || b.Subtitle.Kind == "" || it.SubtitleJobID != "" || it.SubtitleError != "" {
			continue
		}
		source := fmt.Sprintf("prod:%d/%s", b.IPID, it.JobID)
		var sj kaipai.Job
		if b.Subtitle.Kind == "local" {
			sj, err = s.Subtitles.CreateLocalJob(ctx, source, b.Subtitle.TemplateID, "", b.Subtitle.BGM)
		} else {
			sj, err = s.Subtitles.CreateJob(ctx, source, b.Subtitle.TaskName, b.Subtitle.Params, b.Subtitle.BGM)
		}
		if err != nil {
			it.SubtitleError = "字幕提交失败：" + err.Error()
		} else {
			it.SubtitleJobID = sj.ID
		}
		changed = true
	}
	if !open && !b.Done {
		b.Done = true
		changed = true
	}
	return changed
}

// Run advances batches until ctx ends.
func (s *Service) Run(ctx context.Context, every time.Duration) {
	t := time.NewTicker(every)
	defer t.Stop()
	for {
		s.Advance(ctx)
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
	}
}
