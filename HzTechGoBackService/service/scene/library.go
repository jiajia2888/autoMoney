package scene

import (
	"automoney/service/production"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"time"
)

type LibraryVideo struct {
	ID               string    `json:"id"`
	IPID             uint64    `json:"ip_id"`
	SceneID          string    `json:"scene_id"`
	SourceVideoID    uint64    `json:"source_video_id"`
	SourceImageIndex int       `json:"source_image_index,omitempty"`
	Engine           string    `json:"engine"`
	SHA256           string    `json:"sha256"`
	Seconds          int       `json:"seconds"`
	Saved            bool      `json:"saved"`
	CreatedAt        time.Time `json:"created_at"`
	URL              string    `json:"url"`
}

func (s *Service) libraryRoot(ip uint64) string {
	return filepath.Join(s.Root, "library", strconv.FormatUint(ip, 10))
}

// archiveVideoLocked must run under videoMu before an output is overwritten.
// Its content-addressed snapshot is separate from the user's explicit save flag.
func (s *Service) archiveVideoLocked(j Job, engine string) error {
	var c *Combo
	filename := "combo_clean.mp4"
	if engine == "workbuddy" {
		c = j.Combo
	} else if engine == "seedance" && j.SeedanceCombo != nil {
		c = &j.SeedanceCombo.Combo
		filename = "seedance_combo.mp4"
	}
	if engine == "motion" && j.Motion != nil {
		c = &j.Motion.Combo
		filename = "motion.mp4"
	}
	if c == nil || c.Status != "succeeded" {
		return nil
	}
	src, err := os.Open(filepath.Join(s.Root, j.ID, filename))
	if err != nil {
		return err
	}
	defer src.Close()
	hash := sha256.New()
	if _, err = io.Copy(hash, src); err != nil {
		return err
	}
	sha := fmt.Sprintf("%x", hash.Sum(nil))
	identity := sha256.Sum256([]byte(j.ID + ":" + engine + ":" + sha))
	id := fmt.Sprintf("%x", identity[:16])
	dir := filepath.Join(s.libraryRoot(j.IPID), id)
	if _, err = os.Stat(filepath.Join(dir, "meta.json")); err == nil {
		return nil
	} else if !os.IsNotExist(err) {
		return err
	}
	if err = os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	if _, err = src.Seek(0, io.SeekStart); err != nil {
		return err
	}
	out, err := os.OpenFile(filepath.Join(dir, "video.part.mp4"), os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	_, err = io.Copy(out, src)
	ce := out.Close()
	if err != nil {
		return err
	}
	if ce != nil {
		return ce
	}
	if err = os.Rename(filepath.Join(dir, "video.part.mp4"), filepath.Join(dir, "video.mp4")); err != nil {
		return err
	}
	created := c.StartedAt
	if created.IsZero() {
		created = j.CreatedAt
	}
	meta := LibraryVideo{ID: id, IPID: j.IPID, SceneID: j.ID, SourceVideoID: j.VideoID, Engine: engine, SHA256: sha, Seconds: c.Seconds, CreatedAt: created, URL: fmt.Sprintf("/api/v1/production/ips/%d/scene-videos/%s/file", j.IPID, id)}
	if len(c.Indices) == 1 {
		meta.SourceImageIndex = c.Indices[0]
	}
	return atomicJSON(filepath.Join(dir, "meta.json"), meta)
}

func (s *Service) ImportLibrary(ip uint64) ([]LibraryVideo, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	if _, err := s.Production.IP(ip); err != nil {
		return nil, err
	}
	jobs, err := s.List(ip)
	if err != nil {
		return nil, err
	}
	for _, j := range jobs {
		for _, engine := range []string{"workbuddy", "seedance", "motion"} {
			if err = s.archiveVideoLocked(j, engine); err != nil {
				return nil, errors.New("历史视频文件归档失败，请核对本地文件")
			}
		}
	}
	return s.Library(ip)
}

func (s *Service) Library(ip uint64) ([]LibraryVideo, error) {
	paths, err := filepath.Glob(filepath.Join(s.libraryRoot(ip), "*", "meta.json"))
	if err != nil {
		return nil, err
	}
	items := []LibraryVideo{}
	for _, p := range paths {
		b, e := os.ReadFile(p)
		if e != nil {
			return nil, e
		}
		var v LibraryVideo
		if json.Unmarshal(b, &v) != nil || v.IPID != ip || !validID.MatchString(v.ID) {
			return nil, errors.New("视频库记录无效")
		}
		items = append(items, v)
	}
	sort.Slice(items, func(i, j int) bool { return items[i].CreatedAt.After(items[j].CreatedAt) })
	return items, nil
}

func (s *Service) LibraryVideo(ip uint64, id string) (LibraryVideo, string, error) {
	var v LibraryVideo
	if !validID.MatchString(id) {
		return v, "", errors.New("视频编号无效")
	}
	dir := filepath.Join(s.libraryRoot(ip), id)
	b, err := os.ReadFile(filepath.Join(dir, "meta.json"))
	if err != nil || json.Unmarshal(b, &v) != nil || v.IPID != ip || v.ID != id {
		return v, "", errors.New("视频不属于当前IP或不存在")
	}
	p := filepath.Join(dir, "video.mp4")
	if _, err = os.Stat(p); err != nil {
		return v, "", errors.New("库视频文件不存在")
	}
	return v, p, nil
}

func (s *Service) SaveLibraryVideo(ip uint64, id string) (LibraryVideo, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	v, p, err := s.LibraryVideo(ip, id)
	if err != nil {
		return v, err
	}
	v.Saved = true
	return v, atomicJSON(filepath.Join(filepath.Dir(p), "meta.json"), v)
}

func (s *Service) GenerateLibraryTalk(ip uint64, id string, in production.VideoGenerationInput) (production.GenerationJob, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	v, p, err := s.LibraryVideo(ip, id)
	if err != nil {
		return production.GenerationJob{}, production.InputError(err.Error())
	}
	if in.Engine != v.Engine {
		return production.GenerationJob{}, production.InputError("视频引擎与所选素材不符")
	}
	in.ClipID = v.ID
	return s.Production.GenerateFromVideo(ip, v.SceneID, v.SourceVideoID, p, in)
}

func (s *Service) LibraryPoster(ctx context.Context, ip uint64, id string) (string, error) {
	_, video, err := s.LibraryVideo(ip, id)
	if err != nil {
		return "", err
	}
	poster := filepath.Join(filepath.Dir(video), "poster.jpg")
	if _, err = os.Stat(poster); err == nil {
		return poster, nil
	}
	tmp, err := os.CreateTemp(filepath.Dir(video), ".poster-*.jpg")
	if err != nil {
		return "", err
	}
	name := tmp.Name()
	tmp.Close()
	defer os.Remove(name)
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	if err = exec.CommandContext(ctx, ffmpegBin(), "-y", "-v", "error", "-i", video, "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "3", name).Run(); err != nil {
		return "", errors.New("视频封面提取失败")
	}
	if err = os.Rename(name, poster); err != nil {
		return "", err
	}
	return poster, nil
}
