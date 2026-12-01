package production

import (
	"automoney/dao"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

type VideoGenerationInput struct {
	ClipID  string  `json:"clip_id,omitempty"`
	ID      string  `json:"id"`
	Engine  string  `json:"engine"`
	CopyID  uint64  `json:"copy_id"`
	VoiceID uint64  `json:"voice_id"`
	Speed   float64 `json:"speed"`
	Text    string  `json:"text"`
}

// DirectEngine marks a job whose avatar footage is the source video itself
// (an uploaded local clip used as-is, without a scene change).
const DirectEngine = "direct"

// The caller resolves the video through its IP-scoped scene service. A stable
// job ID makes uncertain HTTP retries return the original immutable snapshot.
func (s *Service) GenerateFromVideo(ip uint64, sceneID string, sourceVideo uint64, source string, in VideoGenerationInput) (GenerationJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var zero GenerationJob
	if in.ClipID != "" && !jobIDPattern.MatchString(in.ClipID) {
		return zero, invalid("库视频编号无效")
	}
	if !jobIDPattern.MatchString(in.ID) || !jobIDPattern.MatchString(sceneID) || (in.Engine != "workbuddy" && in.Engine != "seedance" && in.Engine != "motion" && in.Engine != DirectEngine) || in.CopyID == 0 || in.VoiceID == 0 || in.Speed < 0.5 || in.Speed > 2 {
		return zero, invalid("请选择视频、文案和音色，语速范围0.5至2倍")
	}
	path, _ := s.jobPath(ip, in.ID)
	if _, err := os.Stat(path); err == nil {
		old, e := s.Job(ip, in.ID)
		if e != nil {
			return zero, e
		}
		if old.Deleted {
			return zero, invalid("成片记录已删除，请重新发起生成")
		}
		if old.SourceSceneID != sceneID || old.SourceClipID != in.ClipID || old.SourceEngine != in.Engine || old.CopyID != in.CopyID || old.VoiceAssetID != in.VoiceID || old.Speed != in.Speed || old.Text != in.Text {
			return zero, ErrConflict
		}
		return old, nil
	} else if !os.IsNotExist(err) {
		return zero, err
	}
	owner, err := s.IP(ip)
	if err != nil {
		return zero, err
	}
	if !teamNumber.MatchString(owner.TeamNo) {
		return zero, invalid("请先核验并同步当前IP的超级编导资源")
	}
	var cp dao.ProductionCopy
	if err = s.DB.Where("id = ? AND ip_id = ?", in.CopyID, ip).First(&cp).Error; err != nil {
		return zero, invalid("文案不属于当前IP或已不存在")
	}
	if strings.TrimSpace(cp.Body) == "" || !clean(cp.Body, MaxGenerationTextLength) {
		return zero, invalid("生成文案须为1至5000字")
	}
	if cp.Body != in.Text {
		return zero, invalid("文案已更新，请重新打开核对后生成")
	}
	var voice dao.ProductionAsset
	if err = s.DB.Where("id = ? AND ip_id = ? AND kind = ? AND available = ?", in.VoiceID, ip, "voice", true).First(&voice).Error; err != nil || voice.RemoteID == 0 {
		return zero, invalid("请选择当前IP可用的超级编导音色")
	}
	input, err := os.Open(source)
	if err != nil {
		return zero, invalid("场景视频文件不可用")
	}
	defer input.Close()
	info, err := input.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > 500<<20 {
		return zero, invalid("场景视频须为500MB以内的有效文件")
	}
	dir := filepath.Dir(path)
	if err = os.MkdirAll(dir, 0700); err != nil {
		return zero, err
	}
	committed := false
	defer func() {
		if !committed {
			_ = os.RemoveAll(dir)
		}
	}()
	out, err := os.OpenFile(filepath.Join(dir, "source-video.mp4"), os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
	if err != nil {
		return zero, err
	}
	hash := sha256.New()
	_, err = io.Copy(io.MultiWriter(out, hash), input)
	closeErr := out.Close()
	if err != nil {
		return zero, err
	}
	if closeErr != nil {
		return zero, closeErr
	}
	job := GenerationJob{ID: in.ID, IPID: ip, IPName: owner.Name, CopyID: cp.ID, VoiceAssetID: in.VoiceID, SourceSceneID: sceneID, SourceEngine: in.Engine, SourceVideoID: sourceVideo, SourceVideoSHA: fmt.Sprintf("%x", hash.Sum(nil)), State: "new", Title: cp.Title, Text: cp.Body, TeamNo: owner.TeamNo, VoiceID: voice.RemoteID, Speed: in.Speed, OrderID: in.ID, CreatedAt: time.Now()}
	job.SourceClipID = in.ClipID
	raw, err := json.MarshalIndent(job, "", "  ")
	if err != nil {
		return zero, err
	}
	if err = os.WriteFile(path+".new", raw, 0600); err != nil {
		return zero, err
	}
	if err = os.Rename(path+".new", path); err != nil {
		return zero, err
	}
	committed = true
	return job, nil
}
