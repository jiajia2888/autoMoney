package production

import (
	"automoney/dao"
	"automoney/service/transcript"
	"context"
	"errors"
	"strings"
	"time"
)

// A cart entry with IP 0 explicitly clears ownership; only absent entries inherit.
const sourceIPSQL = "COALESCE((SELECT ce.ip_id FROM cart_entries ce WHERE ce.video_id = v.id), a.ip_id, 0)"

// MaterialPageSize keeps production copy, image, and voice libraries consistent.
const MaterialPageSize = 100

type CopyIntakeStatus struct {
	Downloaded int       `json:"downloaded"`
	Imported   int       `json:"imported"`
	Pending    int       `json:"pending"`
	Processing int       `json:"processing"`
	Failed     int       `json:"failed"`
	Error      string    `json:"error,omitempty"`
	UpdatedAt  time.Time `json:"updated_at"`
}
type intakeRow struct {
	VideoID uint64
	IPID    uint64
	Status  string
	Text    string
	Error   string
	HasCopy bool
}

type CopySource struct {
	VideoID     uint64 `json:"video_id"`
	Title       string `json:"title"`
	AccountID   uint64 `json:"account_id"`
	AccountName string `json:"account_name"`
	Platform    string `json:"platform"`
	Added       bool   `json:"added"`
}

type CopySourceFilter struct {
	Query     string
	Platform  string
	AccountID string
	Page      int
}

func (s *Service) CopySourceAccounts(ip uint64) ([]dao.BenchmarkAccount, error) {
	rows := make([]dao.BenchmarkAccount, 0)
	err := s.DB.Where("id IN (SELECT v.account_id FROM videos v JOIN benchmark_accounts a ON a.id=v.account_id WHERE "+sourceIPSQL+" = ?) OR id IN (SELECT source_account_id FROM production_copies WHERE ip_id = ?)", ip, ip).
		Select("id,display_name,platform").Order("id ASC").Find(&rows).Error
	return rows, err
}

func (s *Service) CopySources(ip uint64, filter CopySourceFilter) ([]CopySource, int64, error) {
	q := s.DB.Table("video_transcripts AS t").Joins("JOIN videos AS v ON v.id=t.video_id").Joins("JOIN benchmark_accounts AS a ON a.id=v.account_id").
		Where("t.status = ? AND TRIM(t.text) <> ''", "success").Where(sourceIPSQL+" = ?", ip)
	if filter.Query != "" {
		q = q.Where("v.title LIKE ? OR a.display_name LIKE ?", "%"+filter.Query+"%", "%"+filter.Query+"%")
	}
	if filter.Platform != "" {
		q = q.Where("a.platform = ?", filter.Platform)
	}
	if filter.AccountID != "" {
		q = q.Where("v.account_id = ?", filter.AccountID)
	}
	var total int64
	if err := q.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	page := filter.Page
	if page < 1 {
		page = 1
	}
	rows := make([]CopySource, 0)
	err := q.Select("v.id AS video_id,v.title,v.account_id,a.display_name AS account_name,a.platform,EXISTS(SELECT 1 FROM production_copies p WHERE p.ip_id = ? AND p.source_video_id=v.id) AS added", ip).
		Order("t.updated_at DESC").Limit(MaterialPageSize).Offset((page - 1) * MaterialPageSize).Scan(&rows).Error
	return rows, total, err
}

func (s *Service) CopyIntakeStatus(ip uint64) CopyIntakeStatus {
	s.intakeMu.Lock()
	defer s.intakeMu.Unlock()
	st := s.intakeStatus[ip]
	if s.intakeError != "" {
		st.Error = s.intakeError
	}
	return st
}
func (s *Service) StartCopyIntake(ctx context.Context) {
	s.intakeWG.Add(1)
	go func() {
		defer s.intakeWG.Done()
		tick := time.NewTicker(10 * time.Second)
		defer tick.Stop()
		for {
			if ctx.Err() != nil {
				return
			}
			if err := s.SyncDownloadedCopies(ctx); err != nil {
				s.intakeMu.Lock()
				s.intakeError = "下载文案同步失败：" + err.Error()
				s.intakeMu.Unlock()
			}
			select {
			case <-ctx.Done():
				return
			case <-tick.C:
			}
		}
	}()
}
func (s *Service) WaitCopyIntake() { s.intakeWG.Wait() }

// Poll verified local downloads, reuse successful transcripts, and enqueue at
// most one new extraction per pass. Existing failed/cancelled work needs an
// explicit retry; opening the pool never repeatedly starts failing recognition.
func (s *Service) SyncDownloadedCopies(ctx context.Context) error {
	s.intakeRunMu.Lock()
	defer s.intakeRunMu.Unlock()
	if s.DownloadedIDs == nil {
		return nil
	}
	ids, err := s.DownloadedIDs(ctx)
	if err != nil {
		return err
	}
	all := []intakeRow{}
	for from := 0; from < len(ids); from += 400 {
		to := from + 400
		if to > len(ids) {
			to = len(ids)
		}
		var rows []intakeRow
		err = s.DB.WithContext(ctx).Table("videos AS v").Joins("JOIN benchmark_accounts AS a ON a.id=v.account_id").Joins("LEFT JOIN video_transcripts AS t ON t.video_id=v.id").
			Where("v.id IN ?", ids[from:to]).Where("(" + sourceIPSQL + " = 0 OR " + sourceIPSQL + " IN (SELECT id FROM production_ips))").
			Select("v.id AS video_id," + sourceIPSQL + " AS ip_id,COALESCE(t.status,'not_started') AS status,COALESCE(t.text,'') AS text,COALESCE(t.error,'') AS error,EXISTS(SELECT 1 FROM production_copies p WHERE p.ip_id=" + sourceIPSQL + " AND p.source_video_id=v.id) AS has_copy").Order("v.id DESC").Scan(&rows).Error
		if err != nil {
			return err
		}
		all = append(all, rows...)
	}
	stats := map[uint64]CopyIntakeStatus{}
	enqueued := false
	for _, row := range all {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		st := stats[row.IPID]
		st.Downloaded++
		st.UpdatedAt = time.Now().UTC()
		switch {
		case row.HasCopy:
			st.Imported++
		case row.Status == "success" && strings.TrimSpace(row.Text) != "":
			// Recheck ownership immediately before importing so a queued download
			// follows a cart reassignment rather than the IP selected in the browser.
			var owner uint64
			if err = s.DB.Table("videos AS v").Joins("JOIN benchmark_accounts AS a ON a.id=v.account_id").Where("v.id = ?", row.VideoID).Select(sourceIPSQL).Scan(&owner).Error; err != nil {
				return err
			}
			if owner != row.IPID {
				continue
			}
			_, err = s.AddCopy(row.IPID, dao.ProductionCopy{SourceVideoID: &row.VideoID})
			if err != nil {
				st.Failed++
				st.Error = err.Error()
			} else {
				st.Imported++
			}
		case row.Status == "running" || row.Status == "queued":
			st.Processing++
		case row.Status == "not_started" || row.Status == "":
			st.Pending++
			if !enqueued && s.EnqueueTranscript != nil {
				err = s.EnqueueTranscript(row.VideoID)
				if err == nil {
					st.Pending--
					st.Processing++
					enqueued = true
				} else if errors.Is(err, transcript.ErrBusy) {
					enqueued = true
				} else {
					st.Error = err.Error()
				}
			}
		default:
			st.Failed++
			st.Error = row.Error
			if st.Error == "" {
				st.Error = "未提取到有效口播，请手动重试提取"
			}
		}
		stats[row.IPID] = st
	}
	s.intakeMu.Lock()
	s.intakeStatus = stats
	s.intakeError = ""
	s.intakeMu.Unlock()
	return nil
}
