package scene

import (
	"errors"
	"fmt"
	"path/filepath"
)

func (s *Service) selectionDeletePath(id string, index int) string {
	return filepath.Join(s.Root, fmt.Sprintf("%s-%d.selection-deleted", id, index))
}

// DeleteSelection hides one card while retaining generated assets and audit data.
// A separate marker cannot be overwritten by a background task saving its job.
func (s *Service) DeleteSelection(ip uint64, id string, index int) error {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return err
	}
	found := false
	for _, item := range j.Items {
		if item.Index == index {
			found = true
		}
	}
	if !found {
		return errors.New("无效图片编号")
	}
	if deletionUnsafe(j.Status) ||
		(j.Combo != nil && deletionUnsafe(j.Combo.Status)) ||
		(j.SeedanceCombo != nil && deletionUnsafe(j.SeedanceCombo.Status)) ||
		(j.Motion != nil && deletionUnsafe(j.Motion.Status)) {
		return errors.New("任务仍在生成或等待确认，暂不能删除卡片")
	}
	for _, item := range j.Items {
		if deletionUnsafe(item.Status) || deletionUnsafe(item.VideoStatus) {
			return errors.New("任务仍在生成或等待确认，暂不能删除卡片")
		}
	}
	return atomicJSON(s.selectionDeletePath(id, index), true)
}
