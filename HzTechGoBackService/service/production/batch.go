package production

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"

	"automoney/dao"
)

type BatchInput struct {
	ID       string      `json:"batch_id"`
	Revision uint64      `json:"revision"`
	CopyIDs  []uint64    `json:"copy_ids"`
	Pairs    []BatchPair `json:"pairs,omitempty"`
}

// BatchPair is one video of a multi-image batch. CopyID 0 means the draft's
// current text; every image must belong to the IP (checked in generateDraft).
type BatchPair struct {
	ImageID uint64 `json:"image_id"`
	CopyID  uint64 `json:"copy_id"`
}

// MaxBatchPairs caps one image×copy batch (each pair is one paid video).
const MaxBatchPairs = 30

type batchRecord struct {
	Input BatchInput      `json:"input"`
	Jobs  []GenerationJob `json:"jobs"`
}

// GenerateBatch publishes immutable photo jobs under the same lock used by the
// worker's discovery. The manifest makes an uncertain HTTP response safe to retry.
func (s *Service) GenerateBatch(ip uint64, in BatchInput) ([]GenerationJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !jobIDPattern.MatchString(in.ID) || len(in.CopyIDs) > 20 {
		return nil, invalid("每批最多20篇文案，批次标识须有效")
	}
	if len(in.Pairs) > MaxBatchPairs || (len(in.Pairs) > 0 && len(in.CopyIDs) > 0) {
		return nil, invalid("每批最多30条图片×文案组合")
	}
	path := filepath.Join(s.jobRoot(ip), ".batch-"+in.ID+".json")
	if raw, e := os.ReadFile(path); e == nil {
		var old batchRecord
		if json.Unmarshal(raw, &old) != nil {
			return nil, errors.New("invalid batch manifest")
		}
		if !reflect.DeepEqual(old.Input, in) {
			return nil, ErrConflict
		}
		return old.Jobs, nil
	} else if !os.IsNotExist(e) {
		return nil, e
	}
	owner, e := s.IP(ip)
	if e != nil {
		return nil, e
	}
	d, e := s.Draft(ip)
	if e != nil {
		return nil, e
	}
	if d.Revision != in.Revision {
		return nil, ErrConflict
	}
	if d.ImageID == 0 && len(in.Pairs) == 0 {
		return nil, invalid("请先上传或选择一张图片")
	}
	// A batch never falls back to an existing avatar or a hidden landscape setting.
	d.AvatarID = 0
	d.Ratio = "9:16"
	jobs, e := s.Jobs(ip)
	if e != nil {
		return nil, e
	}
	for _, j := range jobs {
		if j.State != "success" && j.State != "failed" {
			return nil, invalid("当前IP还有生成中的任务，请完成后再创建新批次")
		}
	}
	drafts := []dao.ProductionDraft{}
	if len(in.Pairs) > 0 {
		if drafts, e = s.pairDrafts(ip, d, in.Pairs); e != nil {
			return nil, e
		}
	} else if len(in.CopyIDs) == 0 {
		drafts = append(drafts, d)
	} else {
		seen := map[uint64]bool{}
		for _, id := range in.CopyIDs {
			if id == 0 || seen[id] {
				return nil, invalid("文案选择无效或重复")
			}
			seen[id] = true
			var cp dao.ProductionCopy
			if e = s.DB.Where("id = ? AND ip_id = ?", id, ip).First(&cp).Error; e != nil {
				return nil, invalid("所选文案不属于当前IP或已不存在")
			}
			item := d
			item.CopyID = id
			item.Title = cp.Title
			item.Text = cp.Body
			drafts = append(drafts, item)
		}
	}
	created := []GenerationJob{}
	committed := false
	defer func() {
		if !committed {
			for _, j := range created {
				_ = os.RemoveAll(filepath.Join(s.jobRoot(ip), j.ID))
			}
			_ = os.Remove(path + ".new")
		}
	}()
	for _, item := range drafts {
		j, err := s.generateDraft(owner, item, in.ID)
		if err != nil {
			return nil, err
		}
		created = append(created, j)
	}
	raw, e := json.Marshal(batchRecord{Input: in, Jobs: created})
	if e != nil {
		return nil, e
	}
	if e = os.WriteFile(path+".new", raw, 0600); e != nil {
		return nil, e
	}
	if e = os.Rename(path+".new", path); e != nil {
		return nil, e
	}
	committed = true
	return created, nil
}

func (s *Service) pairDrafts(ip uint64, d dao.ProductionDraft, pairs []BatchPair) ([]dao.ProductionDraft, error) {
	seen := map[BatchPair]bool{}
	copies := map[uint64]dao.ProductionCopy{}
	out := make([]dao.ProductionDraft, 0, len(pairs))
	for _, p := range pairs {
		if p.ImageID == 0 || seen[p] {
			return nil, invalid("图片×文案组合无效或重复")
		}
		seen[p] = true
		item := d
		item.ImageID = p.ImageID
		item.CopyID = p.CopyID
		if p.CopyID != 0 {
			cp, ok := copies[p.CopyID]
			if !ok {
				if err := s.DB.Where("id = ? AND ip_id = ?", p.CopyID, ip).First(&cp).Error; err != nil {
					return nil, invalid("所选文案不属于当前IP或已不存在")
				}
				copies[p.CopyID] = cp
			}
			item.Title = cp.Title
			item.Text = cp.Body
		}
		out = append(out, item)
	}
	return out, nil
}
