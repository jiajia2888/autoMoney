package kaipai

import (
	"automoney/service/download"
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"gorm.io/gorm"
)

type Service struct {
	DB          *gorm.DB
	Downloads   *download.Service
	Root        string
	ProdRoot    string
	CredsPath   string
	Python      string
	Script      string
	LocalScript string
	Ctx         context.Context

	mu   sync.Mutex
	wg   sync.WaitGroup
	jobs []Job

	slotsOnce  sync.Once
	localSlots chan struct{}
	paidMu     sync.Mutex
}

// MaxLocalRenders caps concurrent free-template renders: each one runs Whisper on the
// whole video, so picking many templates at once must queue instead of all starting.
const MaxLocalRenders = 2

func (s *Service) localSlot() chan struct{} {
	s.slotsOnce.Do(func() { s.localSlots = make(chan struct{}, MaxLocalRenders) })
	return s.localSlots
}

func (s *Service) setJobStatus(id, status string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.loadJobsLocked()
	for i := range s.jobs {
		if s.jobs[i].ID == id {
			s.jobs[i].Status, s.jobs[i].UpdatedAt = status, time.Now()
		}
	}
	s.saveJobsLocked()
}

type StatusInfo struct {
	SDKInstalled bool   `json:"sdk_installed"`
	SDKError     string `json:"sdk_error,omitempty"`
	AKConfigured bool   `json:"ak_configured"`
	AKMasked     string `json:"ak_masked,omitempty"`
	PythonPath   string `json:"python_path"`
}

type SourceVideo struct {
	Key        string `json:"key"`
	Kind       string `json:"kind"` // production: completed pipeline output only
	Title      string `json:"title"`
	SubLabel   string `json:"sub_label"`
	Path       string `json:"-"`
	PreviewURL string `json:"preview_url,omitempty"`
	UpdatedAt  string `json:"updated_at,omitempty"`
	IPID       uint64 `json:"ip_id,omitempty"`
	IPName     string `json:"ip_name,omitempty"`
}

type Job struct {
	ID         string         `json:"id"`
	SourceKey  string         `json:"source_key"`
	SourceName string         `json:"source_name"`
	TaskName   string         `json:"task_name"`
	Params     map[string]any `json:"params,omitempty"`
	Status     string         `json:"status"` // queued | running | success | error
	TaskID     string         `json:"task_id,omitempty"`
	ResultURL  string         `json:"result_url,omitempty"`
	OutputPath string         `json:"-"`
	Error      string         `json:"error,omitempty"`
	BGM        *BGMChoice     `json:"bgm,omitempty"`
	BGMError   string         `json:"bgm_error,omitempty"` // video is still delivered without music
	CreatedAt  time.Time      `json:"created_at"`
	UpdatedAt  time.Time      `json:"updated_at"`
}

func (s *Service) Wait() { s.wg.Wait() }

func (s *Service) jobsFile() string {
	return filepath.Join(s.Root, "jobs.json")
}

func (s *Service) catalogFile() string {
	return filepath.Join(s.Root, "catalog.json")
}

func (s *Service) uploadsDir() string {
	return filepath.Join(s.Root, "uploads")
}

func (s *Service) loadJobsLocked() {
	if s.jobs != nil {
		return
	}
	raw, err := os.ReadFile(s.jobsFile())
	if err != nil {
		s.jobs = []Job{}
		return
	}
	var list []Job
	if json.Unmarshal(raw, &list) == nil {
		for i := range list {
			if list[i].OutputPath == "" && strings.TrimSpace(list[i].ID) != "" {
				// OutputPath is intentionally not serialized because it is an internal path.
				// Reconstruct the stable per-job location so completed videos survive restarts.
				list[i].OutputPath = filepath.Join(s.Root, "jobs", list[i].ID, "output.mp4")
			}
			if list[i].Status == "queued" || list[i].Status == "running" {
				list[i].Status = "error"
				list[i].Error = "服务重启，任务已中断"
			}
		}
		s.jobs = list
		return
	}
	s.jobs = []Job{}
}

func (s *Service) saveJobsLocked() {
	_ = os.MkdirAll(s.Root, 0755)
	raw, err := json.MarshalIndent(s.jobs, "", "  ")
	if err != nil {
		return
	}
	tmp := s.jobsFile() + ".tmp"
	if os.WriteFile(tmp, raw, 0600) == nil {
		_ = os.Rename(tmp, s.jobsFile())
	}
}

func (s *Service) pythonBin() string {
	if strings.TrimSpace(s.Python) != "" {
		return s.Python
	}
	return "python3"
}

func (s *Service) cleanEnv() []string {
	env := make([]string, 0, len(os.Environ()))
	for _, item := range os.Environ() {
		if !strings.HasPrefix(item, "PYTHONPATH=") && !strings.HasPrefix(item, "PYTHONHOME=") && !strings.HasPrefix(item, "VIRTUAL_ENV=") {
			env = append(env, item)
		}
	}
	return env
}

func (s *Service) runAdapter(ctx context.Context, timeout time.Duration, args ...string) ([]byte, error) {
	c, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	fullArgs := append([]string{s.Script, "--creds-file", s.CredsPath}, args...)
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
	return nil, errors.New("开拍适配器未返回输出")
}

func (s *Service) readMaskedAK() string {
	ak := strings.TrimSpace(os.Getenv("MT_AK"))
	if ak == "" && s.CredsPath != "" {
		if raw, err := os.ReadFile(s.CredsPath); err == nil {
			var c struct {
				AK string `json:"ak"`
			}
			if json.Unmarshal(raw, &c) == nil {
				ak = strings.TrimSpace(c.AK)
			}
		}
	}
	if len(ak) <= 6 {
		if ak == "" {
			return ""
		}
		return "***"
	}
	return ak[:3] + "****" + ak[len(ak)-3:]
}

func (s *Service) Status(ctx context.Context) StatusInfo {
	info := StatusInfo{
		AKMasked:   s.readMaskedAK(),
		PythonPath: s.pythonBin(),
	}
	out, err := s.runAdapter(ctx, 15*time.Second, "check")
	if err != nil && len(out) == 0 {
		info.SDKError = err.Error()
		return info
	}
	var parsed struct {
		SDKInstalled bool   `json:"sdk_installed"`
		SDKError     string `json:"sdk_error"`
		AKConfigured bool   `json:"ak_configured"`
	}
	if json.Unmarshal(out, &parsed) == nil {
		info.SDKInstalled = parsed.SDKInstalled
		info.SDKError = parsed.SDKError
		info.AKConfigured = parsed.AKConfigured
	}
	return info
}

func (s *Service) SaveCredentials(ak, sk string) error {
	ak = strings.TrimSpace(ak)
	sk = strings.TrimSpace(sk)
	if ak == "" || sk == "" {
		return errors.New("请同时填写 MT_AK 和 MT_SK")
	}
	if err := os.MkdirAll(filepath.Dir(s.CredsPath), 0755); err != nil {
		return err
	}
	raw, err := json.MarshalIndent(map[string]string{"ak": ak, "sk": sk}, "", "  ")
	if err != nil {
		return err
	}
	tmp := s.CredsPath + ".tmp"
	if err := os.WriteFile(tmp, raw, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, s.CredsPath)
}

func (s *Service) Catalog(ctx context.Context, refresh bool) (map[string]any, error) {
	if !refresh {
		if raw, err := os.ReadFile(s.catalogFile()); err == nil {
			var cached map[string]any
			if json.Unmarshal(raw, &cached) == nil {
				cached["cached"] = true
				return cached, nil
			}
		}
	}
	out, runErr := s.runAdapter(ctx, 90*time.Second, "catalog")
	if len(out) == 0 {
		if runErr != nil {
			return nil, runErr
		}
		return nil, errors.New("拉取开拍任务目录失败")
	}
	var resp map[string]any
	if err := json.Unmarshal(out, &resp); err != nil {
		return nil, errors.New("开拍任务目录返回格式无效")
	}
	if okVal, _ := resp["ok"].(bool); !okVal {
		msg, _ := resp["error"].(string)
		if msg == "" {
			msg = "拉取开拍任务目录失败"
		}
		return nil, errors.New(msg)
	}
	resp["fetched_at"] = time.Now().Format(time.RFC3339)
	resp["cached"] = false
	_ = os.MkdirAll(s.Root, 0755)
	if b, err := json.MarshalIndent(resp, "", "  "); err == nil {
		_ = os.WriteFile(s.catalogFile(), b, 0600)
	}
	return resp, nil
}

func (s *Service) Sources(ctx context.Context) ([]SourceVideo, error) {
	sources := make([]SourceVideo, 0)

	// Completed and locally downloaded results from the production pipeline.
	if s.ProdRoot != "" {
		jobsDir := filepath.Join(filepath.Dir(s.ProdRoot), "jobs")
		if ipDirs, err := os.ReadDir(jobsDir); err == nil {
			for _, ipDir := range ipDirs {
				if !ipDir.IsDir() {
					continue
				}
				jobDirs, err := os.ReadDir(filepath.Join(jobsDir, ipDir.Name()))
				if err != nil {
					continue
				}
				for _, jd := range jobDirs {
					if !jd.IsDir() {
						continue
					}
					if _, err := os.Stat(filepath.Join(jobsDir, ipDir.Name(), jd.Name(), ".deleted")); !os.IsNotExist(err) {
						continue
					}
					mp4 := filepath.Join(jobsDir, ipDir.Name(), jd.Name(), "output.mp4")
					info, err := os.Stat(mp4)
					if err != nil || info.Size() <= 0 {
						continue
					}
					var meta struct {
						ID    string `json:"id"`
						IPID  uint64 `json:"ip_id"`
						State string `json:"state"`
						Title string `json:"title"`
					}
					raw, err := os.ReadFile(filepath.Join(jobsDir, ipDir.Name(), jd.Name(), "job.json"))
					ip := parseIP(ipDir.Name())
					if err != nil || json.Unmarshal(raw, &meta) != nil || ip == 0 || meta.IPID != ip || meta.ID != jd.Name() || meta.State != "success" {
						continue
					}
					title := strings.TrimSpace(meta.Title)
					if title == "" {
						title = "流水线成片 " + jd.Name()
					}

					sources = append(sources, SourceVideo{
						IPID:       parseIP(ipDir.Name()),
						Key:        fmt.Sprintf("prod:%s/%s", ipDir.Name(), jd.Name()),
						Kind:       "production",
						Title:      title,
						SubLabel:   "流水线成片 · IP #" + ipDir.Name(),
						Path:       mp4,
						PreviewURL: fmt.Sprintf("/api/v1/production/ips/%s/jobs/%s/file", ipDir.Name(), jd.Name()),
						UpdatedAt:  info.ModTime().Format(time.RFC3339),
					})
				}
			}
		}
	}

	if err := s.fillIPNames(ctx, sources); err != nil {
		return nil, err
	}
	filtered := sources[:0]
	for _, source := range sources {
		if source.IPID > 0 {
			filtered = append(filtered, source)
		}
	}
	sources = filtered
	sort.SliceStable(sources, func(i, j int) bool {
		return sources[i].UpdatedAt > sources[j].UpdatedAt
	})
	return sources, nil
}

func (s *Service) ListJobs() []Job {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.loadJobsLocked()
	out := make([]Job, len(s.jobs))
	copy(out, s.jobs)
	return out
}

func (s *Service) JobFile(id string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.loadJobsLocked()
	for _, j := range s.jobs {
		if j.ID == id {
			if j.Status != "success" || j.OutputPath == "" {
				return "", errors.New("成片尚未生成完成")
			}
			if _, err := os.Stat(j.OutputPath); err != nil {
				return "", errors.New("成片文件不存在")
			}
			return j.OutputPath, nil
		}
	}
	return "", errors.New("任务不存在")
}

func (s *Service) DeleteJob(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.loadJobsLocked()
	for i, j := range s.jobs {
		if j.ID == id {
			if j.OutputPath != "" {
				_ = os.Remove(j.OutputPath)
			}
			s.jobs = append(s.jobs[:i], s.jobs[i+1:]...)
			s.saveJobsLocked()
			return nil
		}
	}
	return errors.New("任务不存在")
}

func (s *Service) CreateJob(ctx context.Context, sourceKey, taskName string, params map[string]any, bgm *BGMChoice) (Job, error) {
	taskName = strings.TrimSpace(taskName)
	if taskName == "" {
		return Job{}, errors.New("请先选择开拍任务 / 风格")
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
	jobID := "kp-" + strconv.FormatInt(time.Now().Unix(), 10) + "-" + hex.EncodeToString(rb[:])
	outPath := filepath.Join(s.Root, "jobs", jobID, "output.mp4")
	now := time.Now()
	job := Job{
		ID:         jobID,
		SourceKey:  chosen.Key,
		SourceName: chosen.Title,
		TaskName:   taskName,
		Params:     params,
		BGM:        bgm,
		Status:     "running",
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
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		paramsJSON, _ := json.Marshal(params)
		baseCtx := s.Ctx
		if baseCtx == nil {
			baseCtx = context.Background()
		}
		s.paidMu.Lock()
		out, runErr := s.runAdapter(baseCtx, 15*time.Minute,
			"run",
			"--task-name", taskName,
			"--video", srcPath,
			"--params-json", string(paramsJSON),
			"--output", outPath,
		)
		s.paidMu.Unlock()
		var res struct {
			OK        bool   `json:"ok"`
			TaskID    string `json:"task_id"`
			ResultURL string `json:"result_url"`
			Error     string `json:"error"`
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
				s.jobs[i].TaskID = res.TaskID
				s.jobs[i].ResultURL = res.ResultURL
				if res.OK {
					s.jobs[i].Status = "success"
				} else {
					s.jobs[i].Status = "error"
					if res.Error != "" {
						s.jobs[i].Error = res.Error
					} else if runErr != nil {
						s.jobs[i].Error = runErr.Error()
					} else {
						s.jobs[i].Error = "开拍加字幕未完成"
					}
				}
				break
			}
		}
		s.saveJobsLocked()
	}()

	return job, nil
}

func parseIP(name string) uint64 {
	v, _ := strconv.ParseUint(name, 10, 64)
	return v
}

func (s *Service) fillIPNames(ctx context.Context, sources []SourceVideo) error {
	if s.DB == nil {
		for i := range sources {
			sources[i].IPName = fmt.Sprintf("IP #%d", sources[i].IPID)
		}
		return nil
	}
	var rows []struct {
		ID   uint64
		Name string
	}
	if err := s.DB.WithContext(ctx).Table("production_ips").Select("id, name").Scan(&rows).Error; err != nil {
		return err
	}
	names := map[uint64]string{}
	for _, r := range rows {
		names[r.ID] = r.Name
	}
	for i := range sources {
		if n, ok := names[sources[i].IPID]; ok {
			sources[i].IPName = n
		} else {
			sources[i].IPID = 0
		}
	}
	return nil
}

// SourceFile serves only eligible completed pipeline outputs from Sources.
func (s *Service) SourceFile(ctx context.Context, key string) (string, error) {
	sources, err := s.Sources(ctx)
	if err != nil {
		return "", err
	}
	for _, src := range sources {
		if src.Key == key && src.Path != "" {
			return src.Path, nil
		}
	}
	return "", errors.New("未找到该视频")
}
