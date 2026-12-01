package production

import (
	"automoney/dao"

	"gorm.io/gorm"
)

// DeleteImages removes library entries in one ownership group. Keep local files
// and immutable submitted snapshots for existing jobs and audit history.
func (s *Service) DeleteImages(ip uint64, ids []uint64) (int64, error) {
	if len(ids) == 0 || len(ids) > MaterialPageSize {
		return 0, invalid("每次请选择1至100张图片")
	}
	seen := make(map[uint64]bool, len(ids))
	for _, id := range ids {
		if id == 0 || seen[id] {
			return 0, invalid("图片ID无效或重复")
		}
		seen[id] = true
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	var deleted int64
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		var count int64
		q := tx.Model(&dao.ProductionAsset{}).Where("id IN ? AND ip_id = ? AND kind = ?", ids, ip, "image")
		if err := q.Count(&count).Error; err != nil {
			return err
		}
		if count != int64(len(ids)) {
			return invalid("图片归属已变更或图片已删除，请刷新后重新选择")
		}
		// Clear even stale references in another IP's draft. Increment revision so
		// another open page cannot silently restore a removed image selection.
		if err := tx.Model(&dao.ProductionDraft{}).Where("image_id IN ?", ids).Updates(map[string]any{
			"image_id": 0, "revision": gorm.Expr("revision + 1"),
		}).Error; err != nil {
			return err
		}
		r := tx.Where("id IN ? AND ip_id = ? AND kind = ?", ids, ip, "image").Delete(&dao.ProductionAsset{})
		if r.Error != nil {
			return r.Error
		}
		if r.RowsAffected != int64(len(ids)) {
			return invalid("图片归属已变更，请刷新后重试")
		}
		deleted = r.RowsAffected
		return nil
	})
	if err != nil {
		return 0, err
	}
	return deleted, nil
}
