package localai

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

type VoiceSettings struct {
	Instruction   string  `json:"instruction,omitempty"`
	Mode          string  `json:"mode"`
	ReferenceText string  `json:"reference_text"`
	Seed          int64   `json:"seed"`
	Speed         float64 `json:"speed"`
}
type PresenterSettings struct {
	Stability string `json:"stability,omitempty"`
	Prompt    string `json:"prompt"`
	Seed      int64  `json:"seed"`
	Steps     int    `json:"steps"`
}
type IPProfile struct {
	ID        string            `json:"id"`
	Name      string            `json:"name"`
	Portrait  string            `json:"portrait"`
	Reference string            `json:"reference"`
	Voice     VoiceSettings     `json:"voice"`
	Presenter PresenterSettings `json:"presenter"`
}
type VideoJob struct {
	Planner       string          `json:"planner,omitempty"`
	AnimationPlan json.RawMessage `json:"animation_plan,omitempty"`
	ID            string          `json:"id"`
	BatchID       string          `json:"batch_id"`
	Index         int             `json:"index"`
	Title         string          `json:"title"`
	Text          string          `json:"text"`
	Profile       IPProfile       `json:"profile"`
	Materials     []string        `json:"materials"`
	Style         string          `json:"style"`
	State         string          `json:"state"`
	Message       string          `json:"message"`
	Attempts      int             `json:"attempts"`
	CreatedAt     time.Time       `json:"created_at"`
	UpdatedAt     time.Time       `json:"updated_at"`
}
type CopyInput struct {
	Planner       string          `json:"planner,omitempty"`
	AnimationPlan json.RawMessage `json:"animation_plan,omitempty"`
	Title         string          `json:"title"`
	Text          string          `json:"text"`
}
type JobRunner func(context.Context, VideoJob, string) error
type VideoQueue struct {
	mu      sync.Mutex
	root    string
	jobs    []VideoJob
	loadErr error
	runner  JobRunner
	ctx     context.Context
	wake    chan struct{}
	wg      sync.WaitGroup
}

func NewVideoQueue(ctx context.Context, root string, runner JobRunner) *VideoQueue {
	q := &VideoQueue{root: root, runner: runner, ctx: ctx, wake: make(chan struct{}, 1), jobs: []VideoJob{}}
	raw, err := os.ReadFile(filepath.Join(root, "queue.json"))
	if err == nil {
		if json.Unmarshal(raw, &q.jobs) != nil {
			q.loadErr = errors.New("视频队列文件损坏，请保留原文件并检查")
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		q.loadErr = err
	}
	if q.loadErr == nil {
		changed := false
		for i := range q.jobs {
			if q.jobs[i].State == "running" {
				q.jobs[i].State = "interrupted"
				q.jobs[i].Message = "服务中断，请确认未完成任务后重试"
				changed = true
			}
		}
		if changed {
			q.loadErr = q.saveLocked()
		}
	}
	q.wg.Add(1)
	go q.loop()
	q.signal()
	return q
}
func (q *VideoQueue) Wait() { q.wg.Wait() }
func (q *VideoQueue) signal() {
	select {
	case q.wake <- struct{}{}:
	default:
	}
}
func newID() string {
	var b [16]byte
	_, err := rand.Read(b[:])
	if err != nil {
		panic(err)
	}
	return hex.EncodeToString(b[:])
}
func (q *VideoQueue) saveLocked() error {
	if err := os.MkdirAll(q.root, 0700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(q.jobs, "", "  ")
	if err != nil {
		return err
	}
	temp := filepath.Join(q.root, "queue.json.tmp")
	if err = os.WriteFile(temp, data, 0600); err != nil {
		return err
	}
	return os.Rename(temp, filepath.Join(q.root, "queue.json"))
}
func (q *VideoQueue) List() ([]VideoJob, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.loadErr != nil {
		return nil, q.loadErr
	}
	// Deep copy prevents callers or a runner from mutating persisted snapshots.
	raw, _ := json.Marshal(q.jobs)
	out := []VideoJob{}
	_ = json.Unmarshal(raw, &out)
	return out, nil
}
func (q *VideoQueue) Add(profile IPProfile, materials []string, style string, copies []CopyInput) ([]VideoJob, error) {
	if len(copies) < 1 || len(copies) > 10 {
		return nil, errors.New("每批请输入1至10篇文案")
	}
	if profile.ID == "" || profile.Portrait == "" || profile.Reference == "" || (len(materials) == 0 && style != "animation" && style != "voice_test") || len(materials) > 20 {
		return nil, errors.New("请选择完整IP和商品素材")
	}
	if err := ValidateProfile(&profile); err != nil {
		return nil, err
	}
	if profile.Voice.Mode != "cross_lingual" && profile.Voice.Mode != "zero_shot" && profile.Voice.Mode != "instruct2" {
		return nil, errors.New("声音模式无效")
	}
	if profile.Voice.Mode == "zero_shot" && strings.TrimSpace(profile.Voice.ReferenceText) == "" {
		return nil, errors.New("原文克隆需要参考录音的准确台词")
	}
	if style != "pip" && style != "voiceover" && style != "brief_pip" && style != "animation" && style != "voice_test" {
		return nil, errors.New("视频样式无效")
	}
	batch := newID()
	items := []VideoJob{}
	now := time.Now().UTC()
	for i, c := range copies {
		if c.Planner == "" {
			c.Planner = "local"
		}
		if c.Planner != "local" && c.Planner != "workbuddy" {
			return nil, errors.New("分镜规划方式无效")
		}
		c.Text = strings.TrimSpace(c.Text)
		c.Title = strings.TrimSpace(c.Title)
		if c.Text == "" || utf8.RuneCountInString(c.Text) > 3000 || utf8.RuneCountInString(c.Title) > 60 {
			return nil, errors.New("每篇文案需为1至3000字，标题不超过60字")
		}
		if c.Title == "" {
			r := []rune(c.Text)
			if len(r) > 16 {
				r = r[:16]
			}
			c.Title = string(r)
		}
		items = append(items, VideoJob{ID: newID(), BatchID: batch, Index: i + 1, Title: c.Title, Text: c.Text, Profile: profile, Materials: append([]string(nil), materials...), Style: style, State: "queued", Message: "等待生成", CreatedAt: now, UpdatedAt: now})
		items[len(items)-1].Planner = c.Planner
		if len(c.AnimationPlan) > 0 {
			if style != "animation" || len(c.AnimationPlan) > 48<<10 || !json.Valid(c.AnimationPlan) {
				return nil, errors.New("动画分镜格式无效")
			}
			items[len(items)-1].AnimationPlan = append(json.RawMessage(nil), c.AnimationPlan...)
		}
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.loadErr != nil {
		return nil, q.loadErr
	}
	if q.ctx.Err() != nil {
		return nil, errors.New("视频队列正在停止")
	}
	active := 0
	for _, j := range q.jobs {
		if j.State == "queued" || j.State == "running" {
			active++
		}
	}
	if active+len(items) > 100 || len(q.jobs)+len(items) > 2000 {
		return nil, errors.New("队列已满，请先处理已有任务")
	}
	// Freeze identity assets once per batch so later profile edits cannot change
	// the voice or face of already submitted scripts.
	for _, asset := range []struct{ source, name string }{{profile.Reference, "reference.wav"}, {profile.Portrait, "portrait.png"}} {
		data, e := os.ReadFile(asset.source)
		if e != nil {
			return nil, errors.New("IP参考声音或头像不存在")
		}
		if len(data) == 0 {
			return nil, errors.New("IP参考声音或头像为空")
		}
		dir := filepath.Join(q.root, "assets", batch)
		if e = os.MkdirAll(dir, 0700); e != nil {
			return nil, e
		}
		dest := filepath.Join(dir, asset.name)
		if e = os.WriteFile(dest, data, 0600); e != nil {
			return nil, e
		}
		if asset.name == "reference.wav" {
			profile.Reference = dest
		} else {
			profile.Portrait = dest
		}
	}
	for i := range items {
		items[i].Profile = profile
	}
	original := q.jobs
	q.jobs = append(append([]VideoJob{}, q.jobs...), items...)
	if err := q.saveLocked(); err != nil {
		q.jobs = original
		return nil, err
	}
	q.signal()
	return items, nil
}
func (q *VideoQueue) Action(id, action string) error {
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.loadErr != nil {
		return q.loadErr
	}
	for i := range q.jobs {
		if q.jobs[i].ID == id {
			old := q.jobs[i]
			switch action {
			case "retry":
				if old.State != "error" && old.State != "interrupted" {
					return errors.New("仅失败或中断任务可以重试")
				}
				q.jobs[i].State = "queued"
				q.jobs[i].Message = "等待重试"
			case "cancel":
				if old.State != "queued" {
					return errors.New("仅等待中的任务可以取消")
				}
				q.jobs[i].State = "cancelled"
				q.jobs[i].Message = "已取消"
			default:
				return errors.New("任务操作无效")
			}
			q.jobs[i].UpdatedAt = time.Now().UTC()
			if err := q.saveLocked(); err != nil {
				q.jobs[i] = old
				return err
			}
			q.signal()
			return nil
		}
	}
	return os.ErrNotExist
}
func (q *VideoQueue) loop() {
	defer q.wg.Done()
	for {
		select {
		case <-q.ctx.Done():
			return
		case <-q.wake:
		}
		for {
			if q.ctx.Err() != nil {
				return
			}
			q.mu.Lock()
			index := -1
			if q.loadErr == nil {
				for i, j := range q.jobs {
					if j.State == "queued" {
						index = i
						break
					}
				}
			}
			if index < 0 {
				q.mu.Unlock()
				break
			}
			q.jobs[index].State = "running"
			q.jobs[index].Message = "正在生成"
			q.jobs[index].Attempts++
			q.jobs[index].UpdatedAt = time.Now().UTC()
			if err := q.saveLocked(); err != nil {
				q.loadErr = err
				q.mu.Unlock()
				break
			}
			raw, _ := json.Marshal(q.jobs[index])
			var job VideoJob
			_ = json.Unmarshal(raw, &job)
			q.mu.Unlock()
			dir := filepath.Join(q.root, job.ID)
			err := os.MkdirAll(dir, 0700)
			if err == nil {
				if q.runner == nil {
					err = errors.New("视频生成器尚未配置")
				} else {
					err = q.runner(q.ctx, job, dir)
				}
			}
			q.mu.Lock()
			j := &q.jobs[index]
			j.UpdatedAt = time.Now().UTC()
			if err != nil {
				j.State = "error"
				j.Message = err.Error()
				if q.ctx.Err() != nil {
					j.State = "interrupted"
					j.Message = "服务中断，可稍后重试"
				}
			} else {
				j.State = "success"
				j.Message = "生成完成"
			}
			if e := q.saveLocked(); e != nil {
				q.loadErr = e
			}
			q.mu.Unlock()
		}
	}
}
