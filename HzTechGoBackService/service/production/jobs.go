package production

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"automoney/dao"
)

// Job snapshots and remote IDs live next to their artifacts, independently of
// editable drafts. Atomic JSON replacement preserves resumability across restarts.
type GenerationJob struct {
	Deleted          bool            `json:"-"`
	CopyID           uint64          `json:"copy_id,omitempty"`
	VoiceAssetID     uint64          `json:"voice_asset_id,omitempty"`
	SourceSceneID    string          `json:"source_scene_id,omitempty"`
	SourceClipID     string          `json:"source_clip_id,omitempty"`
	SourceEngine     string          `json:"source_engine,omitempty"`
	SourceVideoID    uint64          `json:"source_video_id,omitempty"`
	SourceVideoSHA   string          `json:"source_video_sha,omitempty"`
	BatchID          string          `json:"batch_id,omitempty"`
	ImageID          uint64          `json:"image_id,omitempty"`
	ImageName        string          `json:"image_name,omitempty"`
	IPName           string          `json:"ip_name,omitempty"`
	ID               string          `json:"id"`
	IPID             uint64          `json:"ip_id"`
	State            string          `json:"state"`
	Title            string          `json:"title"`
	Text             string          `json:"text"`
	TeamNo           string          `json:"team_no"`
	VoiceID          uint64          `json:"voice_id"`
	AvatarID         uint64          `json:"avatar_id"`
	AvatarName       string          `json:"avatar_name,omitempty"`
	Speed            float64         `json:"speed"`
	OrderID          string          `json:"order_id"`
	CreatedAt        time.Time       `json:"created_at"`
	Error            string          `json:"error,omitempty"`
	DownloadAttempts int             `json:"download_attempts,omitempty"`
	DownloadPaused   bool            `json:"download_paused,omitempty"`
	DownloadRetryAt  float64         `json:"download_retry_at,omitempty"`
	Verification     json.RawMessage `json:"verification,omitempty"`
}

var jobIDPattern = regexp.MustCompile(`^[a-f0-9]{32}$`)

func (s *Service) jobRoot(ip uint64) string {
	return filepath.Join(filepath.Dir(s.Root), "jobs", strconv.FormatUint(ip, 10))
}
func (s *Service) jobPath(ip uint64, id string) (string, error) {
	if !jobIDPattern.MatchString(id) {
		return "", invalid("任务ID无效")
	}
	return filepath.Join(s.jobRoot(ip), id, "job.json"), nil
}
func (s *Service) Job(ip uint64, id string) (GenerationJob, error) {
	var job GenerationJob
	path, err := s.jobPath(ip, id)
	if err != nil {
		return job, err
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return job, invalid("生成任务不存在")
	}
	if json.Unmarshal(data, &job) != nil || job.IPID != ip || job.ID != id {
		return job, invalid("任务数据无效")
	}
	if _, e := os.Stat(filepath.Join(filepath.Dir(path), ".deleted")); e == nil {
		job.Deleted = true
	} else if !os.IsNotExist(e) {
		return job, e
	}
	if data, e := os.ReadFile(filepath.Join(filepath.Dir(path), "worker-error.txt")); e == nil {
		job.Error = string(data)
	}
	if strings.HasSuffix(job.State, "submitting") && job.Error == "" {
		job.Error = "提交状态待核对；为避免重复扣费，未自动重发"
	}
	return job, nil
}
func (s *Service) Jobs(ip uint64) ([]GenerationJob, error) {
	entries, err := os.ReadDir(s.jobRoot(ip))
	if os.IsNotExist(err) {
		return []GenerationJob{}, nil
	}
	if err != nil {
		return nil, err
	}
	jobs := []GenerationJob{}
	for _, entry := range entries {
		if entry.IsDir() && jobIDPattern.MatchString(entry.Name()) {
			if _, e := os.Stat(filepath.Join(s.jobRoot(ip), entry.Name(), "job.json")); os.IsNotExist(e) {
				continue
			}
			j, e := s.Job(ip, entry.Name())
			if e != nil {
				return nil, e
			}
			if j.Deleted {
				continue
			}
			if j.BatchID != "" {
				if !jobIDPattern.MatchString(j.BatchID) {
					return nil, invalid("批次数据无效")
				}
				if _, e := os.Stat(filepath.Join(s.jobRoot(ip), ".batch-"+j.BatchID+".json")); os.IsNotExist(e) {
					continue
				} else if e != nil {
					return nil, e
				}
			}
			jobs = append(jobs, j)
		}
	}
	sort.Slice(jobs, func(i, j int) bool { return jobs[i].CreatedAt.After(jobs[j].CreatedAt) })
	if len(jobs) > 50 {
		jobs = jobs[:50]
	}
	return jobs, nil
}

// RetryDownload requests only the credential-free download phase. The Python
// worker consumes this marker under its job lock; no job snapshot is overwritten.
func (s *Service) RetryDownload(ip uint64, id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, err := s.IP(ip); err != nil {
		return err
	}
	j, err := s.Job(ip, id)
	if err != nil {
		return err
	}
	if j.Deleted || j.State != "video_ready" {
		return invalid("仅可重试已合成但尚未下载的成片")
	}
	path, err := s.jobPath(ip, id)
	if err != nil {
		return err
	}
	f, err := os.OpenFile(filepath.Join(filepath.Dir(path), "retry-download"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if os.IsExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	return f.Close()
}

// DeleteGenerationJob removes a terminal result from the library. Keep its immutable
// task and remote IDs for billing audit and retry deduplication; shared inputs
// and avatar caches must not be removed with a result card.
func (s *Service) DeleteGenerationJob(ip uint64, id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	job, err := s.Job(ip, id)
	if err != nil {
		return err
	}
	if job.State != "success" && job.State != "failed" {
		return invalid("任务仍在生成或等待核对，暂不能删除")
	}
	if job.Deleted {
		return nil
	}
	path, _ := s.jobPath(ip, id)
	return os.WriteFile(filepath.Join(filepath.Dir(path), ".deleted"), []byte(time.Now().UTC().Format(time.RFC3339)), 0600)
}

// Keep the existing scene entry point for callers using the shared result library.
func (s *Service) DeleteSceneJob(ip uint64, id string) error {
	return s.DeleteGenerationJob(ip, id)
}

func (s *Service) Generate(ip uint64, revision uint64) (GenerationJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var zero GenerationJob
	owner, err := s.IP(ip)
	if err != nil {
		return zero, err
	}
	d, err := s.Draft(ip)
	if err != nil {
		return zero, err
	}
	if d.Revision != revision {
		return zero, ErrConflict
	}
	jobs, err := s.Jobs(ip)
	if err != nil {
		return zero, err
	}
	for _, j := range jobs {
		if j.State != "success" && j.State != "failed" {
			return j, nil
		}
	}
	return s.generateDraft(owner, d, "")
}

func (s *Service) generateDraft(owner dao.ProductionIP, d dao.ProductionDraft, batchID string) (GenerationJob, error) {
	ip := owner.ID
	var zero GenerationJob
	var err error
	if strings.TrimSpace(d.Text) == "" || !clean(d.Text, MaxGenerationTextLength) || d.Speed < 0.5 || d.Speed > 2 {
		return zero, invalid("生成文案须为1至5000字，语速0.5至2倍")
	}
	if d.Ratio != "9:16" {
		return zero, invalid("当前成片支持竖屏9:16，请修改画幅")
	}
	if !teamNumber.MatchString(owner.TeamNo) {
		return zero, invalid("请先核验并同步团队资源")
	}
	assets := map[string]dao.ProductionAsset{}
	selected := map[string]uint64{"voice": d.VoiceID}
	if d.ImageID > 0 {
		selected["image"] = d.ImageID
	} else {
		selected["avatar"] = d.AvatarID
	}
	for kind, id := range selected {
		var a dao.ProductionAsset
		if err = s.DB.Where("id = ? AND ip_id = ? AND kind = ? AND available = ?", id, ip, kind, true).First(&a).Error; err != nil {
			return zero, ErrInvalid
		}
		assets[kind] = a
	}
	if d.ImageID == 0 && assets["voice"].TeamID != assets["avatar"].TeamID {
		return zero, ErrInvalid
	}
	raw := make([]byte, 16)
	if _, err = rand.Read(raw); err != nil {
		return zero, err
	}
	id := hex.EncodeToString(raw)
	job := GenerationJob{BatchID: batchID, ImageID: d.ImageID, ImageName: assets["image"].Name, IPName: owner.Name, ID: id, IPID: ip, State: "new", Title: d.Title, Text: d.Text, TeamNo: owner.TeamNo, VoiceID: assets["voice"].RemoteID, AvatarID: assets["avatar"].RemoteID, Speed: d.Speed, OrderID: id, CreatedAt: time.Now()}
	job.CopyID = d.CopyID
	if d.ImageID == 0 {
		job.AvatarName = assets["avatar"].Name
	}
	path, _ := s.jobPath(ip, id)
	if err = os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		return zero, err
	}
	if d.ImageID > 0 {
		source, e := s.ImageFile(d.ImageID)
		if e != nil {
			return zero, e
		}
		input, e := os.Open(source)
		if e != nil {
			return zero, e
		}
		defer input.Close()
		out, e := os.OpenFile(filepath.Join(filepath.Dir(path), "source.png"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if e != nil {
			return zero, e
		}
		_, e = io.Copy(out, input)
		closeErr := out.Close()
		if e != nil {
			return zero, e
		}
		if closeErr != nil {
			return zero, closeErr
		}
	}
	data, _ := json.MarshalIndent(job, "", "  ")
	if err = os.WriteFile(path+".new", data, 0600); err != nil {
		return zero, err
	}
	if err = os.Rename(path+".new", path); err != nil {
		return zero, err
	}
	return job, nil
}
func (s *Service) GenerationFile(ip uint64, id string) (string, error) {
	job, err := s.Job(ip, id)
	if err != nil {
		return "", err
	}
	if job.Deleted {
		return "", invalid("成片记录已删除")
	}
	if job.State != "success" {
		return "", invalid("成片尚未完成媒体验收")
	}
	path, _ := s.jobPath(ip, id)
	file := filepath.Join(filepath.Dir(path), "output.mp4")
	if _, err = os.Stat(file); err != nil {
		return "", invalid("成片文件不存在")
	}
	return file, nil
}

// One worker serializes paid submissions and polls stored IDs. A process stop in
// submitting state requires reconciliation; it never triggers another paid POST.
func (s *Service) StartGeneration(ctx context.Context) {
	go func() {
		ticker := time.NewTicker(5 * time.Second)
		defer ticker.Stop()
		for {
			s.advanceJobs(ctx)
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
			}
		}
	}()
}
func (s *Service) advanceJobs(ctx context.Context) {
	entries, err := os.ReadDir(filepath.Join(filepath.Dir(s.Root), "jobs"))
	if err != nil {
		return
	}
	for _, entry := range entries {
		ip, e := strconv.ParseUint(entry.Name(), 10, 64)
		if e != nil || ip == 0 {
			continue
		}
		s.mu.Lock()
		jobs, e := s.Jobs(ip)
		s.mu.Unlock()
		if e != nil {
			continue
		}
		for _, job := range jobs {
			if job.State == "success" || job.State == "failed" || strings.HasSuffix(job.State, "submitting") {
				continue
			}
			if ctx.Err() != nil {
				return
			}
			path, _ := s.jobPath(ip, job.ID)
			if job.State == "video_ready" && (job.DownloadPaused || job.DownloadRetryAt > float64(time.Now().Unix())) {
				if _, err := os.Stat(filepath.Join(filepath.Dir(path), "retry-download")); err != nil {
					continue
				}
			}
			taskCtx, cancel := context.WithTimeout(ctx, 4*time.Minute)
			cmd := exec.CommandContext(taskCtx, s.Python, filepath.Join(filepath.Dir(s.Script), "superdir_generate.py"), path)
			output, e := cmd.Output()
			cancel()
			if e != nil {
				var result struct {
					Error string `json:"error"`
				}
				_ = json.Unmarshal(output, &result)
				if result.Error == "" {
					result.Error = "生成适配器执行失败；已保留远端任务，请检查本机环境"
				}
				// The adapter owns the remote state. Do not overwrite its snapshot or retry
				// any uncertain write; expose a separate, bounded worker error instead.
				_ = os.WriteFile(filepath.Join(filepath.Dir(path), "worker-error.txt"), []byte(fmt.Sprintf("%s", result.Error)), 0600)
			} else {
				_ = os.Remove(filepath.Join(filepath.Dir(path), "worker-error.txt"))
			}
		}
	}
}
