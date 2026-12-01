package scene

import "errors"

func deletionUnsafe(status string) bool {
	return status == "queued" || status == "submitting" || status == "running" || status == "pending" || status == "unknown"
}

// CanDeleteIP blocks removal while any paid or resumable scene operation is
// still in flight. Completed history may remain on disk for audit purposes.
func (s *Service) CanDeleteIP(ip uint64) error {
	jobs, err := s.List(ip)
	if err != nil {
		return err
	}
	for _, job := range jobs {
		if job.Status == "running" ||
			(job.Combo != nil && job.Combo.Status == "running") ||
			(job.SeedanceCombo != nil && job.SeedanceCombo.Status == "running") ||
			(job.Motion != nil && job.Motion.Status == "running") {
			return errors.New("仍有场景图片或视频任务正在生成，暂不能删除IP")
		}
		for _, item := range job.Items {
			if deletionUnsafe(item.Status) || deletionUnsafe(item.VideoStatus) {
				return errors.New("仍有场景图片或视频任务正在生成，暂不能删除IP")
			}
		}
	}
	return nil
}
