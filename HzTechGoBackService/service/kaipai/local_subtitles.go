package kaipai

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type LocalTemplate struct {
	ID               string `json:"id"`
	Name             string `json:"name"`
	Desc             string `json:"desc"`
	SupportsTopTitle bool   `json:"supports_top_title"`
	PreviewURL       string `json:"preview_url"`
}

var templateIDPattern = regexp.MustCompile(`^[a-z0-9_]{1,40}$`)

// LocalPreview renders (once) and returns a static preview image of a free template.
func (s *Service) LocalPreview(ctx context.Context, id string) (string, error) {
	if !templateIDPattern.MatchString(id) {
		return "", errors.New("模板编号无效")
	}
	dir := filepath.Join(s.Root, "previews")
	p := filepath.Join(dir, id+".jpg")
	if st, err := os.Stat(p); err == nil && st.Size() > 0 {
		return p, nil
	}
	if err := os.MkdirAll(dir, 0700); err != nil {
		return "", err
	}
	if _, err := s.runLocalScript(ctx, 30*time.Second, "preview", "--template", id, "--output", p); err != nil {
		return "", err
	}
	if st, err := os.Stat(p); err != nil || st.Size() == 0 {
		return "", errors.New("模板预览生成失败")
	}
	return p, nil
}

func (s *Service) runLocalScript(ctx context.Context, timeout time.Duration, args ...string) ([]byte, error) {
	if strings.TrimSpace(s.LocalScript) == "" {
		return nil, errors.New("未配置本地字幕渲染脚本路径")
	}
	c, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	fullArgs := append([]string{s.LocalScript}, args...)
	cmd := exec.CommandContext(c, s.pythonBin(), fullArgs...)
	cmd.Env = s.cleanEnv()
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	err := cmd.Run()
	if stdout.Len() > 0 {
		return stdout.Bytes(), err
	}
	if err != nil {
		msg := strings.TrimSpace(stderr.String())
		if msg == "" {
			msg = err.Error()
		}
		return nil, errors.New(msg)
	}
	return nil, errors.New("本地字幕脚本未返回输出")
}

func (s *Service) LocalTemplates(ctx context.Context) ([]LocalTemplate, error) {
	out, err := s.runLocalScript(ctx, 15*time.Second, "templates")
	if len(out) == 0 {
		return nil, err
	}
	var resp struct {
		OK        bool            `json:"ok"`
		Templates []LocalTemplate `json:"templates"`
		Error     string          `json:"error"`
	}
	if json.Unmarshal(out, &resp) != nil || !resp.OK {
		if resp.Error != "" {
			return nil, errors.New(resp.Error)
		}
		return nil, errors.New("读取本地字幕模板失败")
	}
	for i := range resp.Templates {
		resp.Templates[i].PreviewURL = "/api/v1/kaipai/local/templates/" + resp.Templates[i].ID + "/preview"
	}
	return resp.Templates, nil
}

func (s *Service) CreateLocalJob(ctx context.Context, sourceKey, templateID, topTitle string, bgm *BGMChoice) (Job, error) {
	templateID = strings.TrimSpace(templateID)
	if templateID == "" {
		templateID = "jianjie_huangbai"
	}
	bgm, err := s.checkBGM(bgm)
	if err != nil {
		return Job{}, err
	}
	sources, err := s.Sources(ctx)
	if err != nil {
		return Job{}, err
	}
	var chosen *SourceVideo
	for i := range sources {
		if sources[i].Key == sourceKey {
			chosen = &sources[i]
			break
		}
	}
	if chosen == nil {
		return Job{}, errors.New("未找到所选输入视频，请刷新后重试")
	}

	var rb [6]byte
	_, _ = rand.Read(rb[:])
	jobID := "loc-" + strconv.FormatInt(time.Now().Unix(), 10) + "-" + hex.EncodeToString(rb[:])
	outPath := filepath.Join(s.Root, "jobs", jobID, "output.mp4")
	now := time.Now()
	job := Job{
		ID:         jobID,
		SourceKey:  chosen.Key,
		SourceName: chosen.Title,
		TaskName:   "本地免费 · " + templateID,
		Params: map[string]any{
			"template_id": templateID,
			"top_title":   strings.TrimSpace(topTitle),
		},
		BGM:        bgm,
		Status:     "queued",
		OutputPath: outPath,
		CreatedAt:  now,
		UpdatedAt:  now,
	}

	s.mu.Lock()
	s.loadJobsLocked()
	s.jobs = append([]Job{job}, s.jobs...)
	s.saveJobsLocked()
	s.mu.Unlock()

	srcPath := chosen.Path
	titleArg := strings.TrimSpace(topTitle)
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		baseCtx := s.Ctx
		if baseCtx == nil {
			baseCtx = context.Background()
		}
		select { // wait for a render slot; "queued" until then
		case s.localSlot() <- struct{}{}:
		case <-baseCtx.Done():
			s.setJobStatus(jobID, "error")
			return
		}
		defer func() { <-s.localSlot() }()
		s.setJobStatus(jobID, "running")
		out, runErr := s.runLocalScript(baseCtx, 10*time.Minute,
			"render",
			"--video", srcPath,
			"--output", outPath,
			"--template", templateID,
			"--top-title", titleArg,
		)
		var res struct {
			OK    bool   `json:"ok"`
			Error string `json:"error"`
		}
		_ = json.Unmarshal(out, &res)
		bgmErr := ""
		if res.OK {
			bgmErr = s.applyBGM(baseCtx, outPath, bgm)
		}

		s.mu.Lock()
		defer s.mu.Unlock()
		s.loadJobsLocked()
		for i := range s.jobs {
			if s.jobs[i].ID == jobID {
				s.jobs[i].UpdatedAt = time.Now()
				s.jobs[i].BGMError = bgmErr
				if res.OK {
					s.jobs[i].Status = "success"
				} else {
					s.jobs[i].Status = "error"
					if res.Error != "" {
						s.jobs[i].Error = res.Error
					} else if runErr != nil {
						s.jobs[i].Error = runErr.Error()
					} else {
						s.jobs[i].Error = "本地加字幕失败"
					}
				}
				break
			}
		}
		s.saveJobsLocked()
	}()

	return job, nil
}
