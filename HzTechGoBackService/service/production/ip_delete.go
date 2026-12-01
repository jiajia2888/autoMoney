package production

import (
	"automoney/dao"
	"errors"
	"os"

	"gorm.io/gorm"
)

type IPDeleteResult struct {
	ID          uint64 `json:"id"`
	Name        string `json:"name"`
	Copies      int64  `json:"copies"`
	Assets      int64  `json:"assets"`
	Accounts    int64  `json:"accounts"`
	CartEntries int64  `json:"cart_entries"`
	Drafts      int64  `json:"drafts"`
}

func (s *Service) hasActiveGeneration(ip uint64) (bool, error) {
	entries, err := os.ReadDir(s.jobRoot(ip))
	if os.IsNotExist(err) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	for _, entry := range entries {
		if !entry.IsDir() || !jobIDPattern.MatchString(entry.Name()) {
			continue
		}
		job, err := s.Job(ip, entry.Name())
		if err != nil {
			return false, err
		}
		if !job.Deleted && job.State != "success" && job.State != "failed" {
			return true, nil
		}
	}
	return false, nil
}

// DeleteIP removes only the production grouping and its editable draft.
// User assets, copies, account links and cart assignments remain available in
// the shared library as unbound records. Immutable job files stay on disk for
// billing/audit traceability and cannot be resumed through a deleted IP.
func (s *Service) DeleteIP(id uint64) (IPDeleteResult, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	result := IPDeleteResult{ID: id}
	owner, err := s.IP(id)
	if err != nil {
		return result, err
	}
	result.Name = owner.Name
	active, err := s.hasActiveGeneration(id)
	if err != nil {
		return result, err
	}
	if active {
		return result, invalid("仍有数字人任务正在生成或等待核对，暂不能删除IP")
	}
	if s.DeleteGuard != nil {
		if err = s.DeleteGuard(id); err != nil {
			return result, err
		}
	}
	err = s.DB.Transaction(func(tx *gorm.DB) error {
		var copies []dao.ProductionCopy
		if err := tx.Where("ip_id = ?", id).Find(&copies).Error; err != nil {
			return err
		}
		result.Copies = int64(len(copies))
		for _, copy := range copies {
			if copy.SourceVideoID == nil {
				continue
			}
			var duplicate int64
			if err := tx.Model(&dao.ProductionCopy{}).Where("id <> ? AND ip_id = 0 AND source_video_id = ?", copy.ID, *copy.SourceVideoID).Count(&duplicate).Error; err != nil {
				return err
			}
			if duplicate > 0 {
				if err := tx.Model(&dao.ProductionCopy{}).Where("id = ?", copy.ID).Update("source_video_id", nil).Error; err != nil {
					return err
				}
			}
		}
		updates := []struct {
			model any
			count *int64
		}{
			{&dao.ProductionCopy{}, &result.Copies},
			{&dao.ProductionAsset{}, &result.Assets},
			{&dao.BenchmarkAccount{}, &result.Accounts},
			{&dao.CartEntry{}, &result.CartEntries},
		}
		for _, update := range updates {
			r := tx.Model(update.model).Where("ip_id = ?", id).Update("ip_id", 0)
			if r.Error != nil {
				return r.Error
			}
			*update.count = r.RowsAffected
		}
		r := tx.Where("ip_id = ?", id).Delete(&dao.ProductionDraft{})
		if r.Error != nil {
			return r.Error
		}
		result.Drafts = r.RowsAffected
		r = tx.Delete(&dao.ProductionIP{}, id)
		if r.Error != nil {
			return r.Error
		}
		if r.RowsAffected != 1 {
			return gorm.ErrRecordNotFound
		}
		return nil
	})
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return result, gorm.ErrRecordNotFound
	}
	return result, err
}
