package production

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"sync"
)

// PipelineVideos records which downloaded videos the user explicitly added to an
// IP's 视频二创 pipeline. Downloading a video, or binding its benchmark account to
// an IP, no longer puts it into the pipeline (or starts slicing it) by itself.
// Stored as a small JSON file so no database migration is needed.
type PipelineVideos struct {
	Path string
	mu   sync.Mutex
}

type pipelineFile struct {
	IPs map[string][]uint64 `json:"ips"`
}

func (p *PipelineVideos) load() (pipelineFile, bool, error) {
	f := pipelineFile{IPs: map[string][]uint64{}}
	data, err := os.ReadFile(p.Path)
	if errors.Is(err, os.ErrNotExist) {
		return f, false, nil
	}
	if err != nil {
		return f, true, err
	}
	if err := json.Unmarshal(data, &f); err != nil {
		return pipelineFile{IPs: map[string][]uint64{}}, true, errors.New("二创片源列表文件损坏")
	}
	if f.IPs == nil {
		f.IPs = map[string][]uint64{}
	}
	return f, true, nil
}

func (p *PipelineVideos) save(f pipelineFile) error {
	if err := os.MkdirAll(filepath.Dir(p.Path), 0700); err != nil {
		return err
	}
	data, err := json.Marshal(f)
	if err != nil {
		return err
	}
	tmp := p.Path + ".tmp"
	if err := os.WriteFile(tmp, data, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, p.Path)
}

// All returns ip -> video ids (most recently added first). When the file does not
// exist yet, seed (if non-nil) is saved once as the initial list, so videos the
// user already worked on are kept after upgrading.
func (p *PipelineVideos) All(seed func() map[uint64][]uint64) (map[uint64][]uint64, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	f, exists, err := p.load()
	if err != nil {
		return nil, err
	}
	if !exists && seed != nil {
		for ip, ids := range seed() {
			if ip > 0 && len(ids) > 0 {
				f.IPs[strconv.FormatUint(ip, 10)] = dedupe(ids)
			}
		}
		if err := p.save(f); err != nil {
			return nil, err
		}
	}
	out := map[uint64][]uint64{}
	for k, ids := range f.IPs {
		ip, err := strconv.ParseUint(k, 10, 64)
		if err == nil && ip > 0 {
			out[ip] = append([]uint64(nil), ids...)
		}
	}
	return out, nil
}

// Add puts a video at the front of the IP's pipeline list; adding twice is a no-op.
func (p *PipelineVideos) Add(ip, video uint64) error {
	if ip == 0 || video == 0 {
		return errors.New("IP 或视频无效")
	}
	return p.update(ip, func(ids []uint64) []uint64 {
		for _, id := range ids {
			if id == video {
				return ids
			}
		}
		return append([]uint64{video}, ids...)
	})
}

// Remove takes a video out of the pipeline list only; files, slices and picks are kept.
func (p *PipelineVideos) Remove(ip, video uint64) error {
	return p.update(ip, func(ids []uint64) []uint64 {
		out := ids[:0]
		for _, id := range ids {
			if id != video {
				out = append(out, id)
			}
		}
		return out
	})
}

func (p *PipelineVideos) update(ip uint64, fn func([]uint64) []uint64) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	f, _, err := p.load()
	if err != nil {
		return err
	}
	key := strconv.FormatUint(ip, 10)
	next := fn(append([]uint64(nil), f.IPs[key]...))
	if len(next) == 0 {
		delete(f.IPs, key)
	} else {
		f.IPs[key] = next
	}
	return p.save(f)
}

func dedupe(ids []uint64) []uint64 {
	seen := map[uint64]bool{}
	out := make([]uint64, 0, len(ids))
	for _, id := range ids {
		if id > 0 && !seen[id] {
			seen[id] = true
			out = append(out, id)
		}
	}
	return out
}
