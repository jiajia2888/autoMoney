package production

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"gorm.io/gorm"
)

const maxVoiceCloneSource = int64(500 << 20)

var voiceCloneID = regexp.MustCompile(`^[a-f0-9]{32}$`)

type VoiceCloneJob struct {
	ID        string    `json:"id"`
	IPID      uint64    `json:"ip_id"`
	Name      string    `json:"name"`
	TeamNo    string    `json:"team_no"`
	State     string    `json:"state"`
	RemoteID  uint64    `json:"remote_id,omitempty"`
	Error     string    `json:"error,omitempty"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}

func (s *Service) voiceCloneRoot() string {
	return filepath.Join(filepath.Dir(s.Root), "voice-clones")
}

func saveVoiceCloneJob(path string, job VoiceCloneJob) error {
	job.UpdatedAt = time.Now()
	raw, err := json.MarshalIndent(job, "", "  ")
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err = os.WriteFile(tmp, raw, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func readVoiceCloneJob(path string) (VoiceCloneJob, error) {
	var job VoiceCloneJob
	raw, err := os.ReadFile(path)
	if err != nil {
		return job, err
	}
	if len(raw) > 64<<10 || json.Unmarshal(raw, &job) != nil {
		return job, errors.New("声音克隆任务记录无效")
	}
	return job, nil
}

func (s *Service) CreateVoiceClone(ipID uint64, name, requestID string, source io.Reader) (VoiceCloneJob, error) {
	var job VoiceCloneJob
	ip, err := s.IP(ipID)
	if err != nil {
		return job, err
	}
	name = strings.TrimSpace(name)
	if name == "" || !clean(name, 80) {
		return job, invalid("声音名称需为1至80字")
	}
	if ip.TeamNo == "" || !teamNumber.MatchString(ip.TeamNo) {
		return job, invalid("请先核验当前IP的超级编导团队号")
	}
	id := strings.TrimSpace(requestID)
	if id == "" {
		var token [16]byte
		if _, err = rand.Read(token[:]); err != nil {
			return job, err
		}
		id = hex.EncodeToString(token[:])
	} else if !voiceCloneID.MatchString(id) {
		return job, invalid("声音克隆请求标识无效")
	}
	dir := filepath.Join(s.voiceCloneRoot(), strconv.FormatUint(ipID, 10), id)
	statePath := filepath.Join(dir, "job.json")
	if existing, readErr := readVoiceCloneJob(statePath); readErr == nil {
		if existing.ID != id || existing.IPID != ipID || existing.TeamNo != ip.TeamNo || existing.Name != name {
			return job, invalid("声音克隆请求标识已用于其他任务")
		}
		return existing, nil
	} else if !os.IsNotExist(readErr) {
		return job, readErr
	}
	if err = os.MkdirAll(dir, 0700); err != nil {
		return job, err
	}
	sourcePath := filepath.Join(dir, "source.media")
	f, err := os.OpenFile(sourcePath, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return job, err
	}
	written, copyErr := io.Copy(f, io.LimitReader(source, maxVoiceCloneSource+1))
	closeErr := f.Close()
	if copyErr != nil || closeErr != nil || written == 0 || written > maxVoiceCloneSource {
		_ = os.RemoveAll(dir)
		return job, invalid("请选择不超过500MB且包含清晰人声的音频或视频")
	}
	now := time.Now()
	job = VoiceCloneJob{ID: id, IPID: ipID, Name: name, TeamNo: ip.TeamNo, State: "queued", CreatedAt: now, UpdatedAt: now}
	if err = saveVoiceCloneJob(statePath, job); err != nil {
		_ = os.RemoveAll(dir)
		return VoiceCloneJob{}, err
	}
	ctx := s.Ctx
	if ctx == nil {
		ctx = context.Background()
	}
	s.voiceCloneWG.Add(1)
	go func() {
		defer s.voiceCloneWG.Done()
		defer os.Remove(sourcePath)
		defer os.Remove(filepath.Join(dir, "training.mp3"))
		runErr := s.runVoiceClone(ctx, sourcePath, statePath, ip.TeamNo, name, id)
		if runErr == nil {
			return
		}
		current, readErr := readVoiceCloneJob(statePath)
		if readErr != nil {
			current = job
		}
		if current.State == "submitting" {
			current.State = "unknown"
			current.Error = "克隆提交结果待核对，系统不会自动重复提交"
		} else if ctx.Err() != nil {
			current.State = "interrupted"
			current.Error = "服务停止，克隆状态需在超级编导中核对"
		} else if current.State != "success" && current.State != "failed" {
			current.State = "failed"
			current.Error = "声音克隆未完成，请检查素材后重试"
		}
		_ = saveVoiceCloneJob(statePath, current)
	}()
	return job, nil
}

func (s *Service) runVoiceClone(ctx context.Context, sourcePath, statePath, teamNo, name, id string) error {
	if s.RunVoiceClone != nil {
		return s.RunVoiceClone(ctx, sourcePath, statePath, teamNo, name, id)
	}
	if s.Python == "" || s.CloneScript == "" {
		return errors.New("声音克隆适配器未配置")
	}
	cmd := exec.CommandContext(ctx, s.Python, s.CloneScript,
		"--source", sourcePath, "--state", statePath, "--team-no", teamNo, "--name", name, "--job-id", id)
	cmd.Stdout = io.Discard
	cmd.Stderr = io.Discard
	return cmd.Run()
}

func (s *Service) VoiceClone(ipID uint64, id string) (VoiceCloneJob, error) {
	if !voiceCloneID.MatchString(id) {
		return VoiceCloneJob{}, invalid("声音克隆任务ID无效")
	}
	job, err := readVoiceCloneJob(filepath.Join(s.voiceCloneRoot(), strconv.FormatUint(ipID, 10), id, "job.json"))
	if err != nil {
		if os.IsNotExist(err) {
			return job, gorm.ErrRecordNotFound
		}
		return job, err
	}
	if job.ID != id || job.IPID != ipID {
		return VoiceCloneJob{}, invalid("声音克隆任务归属不符")
	}
	return job, nil
}

func (s *Service) WaitVoiceClones() {
	s.voiceCloneWG.Wait()
}
