package production

import (
	"automoney/dao"
	"automoney/service/transcript"
	"context"
	"fmt"
	"testing"
)

func TestDownloadCopyIntakeOwnershipAndDeduplication(t *testing.T) {
	s, a, b := fixture(t)
	account := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "source", DisplayName: "来源账号", IPID: a}
	s.DB.Create(&account)
	var videos []dao.Video
	for i := 0; i < 6; i++ {
		v := dao.Video{AccountID: account.ID, PlatformID: fmt.Sprint(i), Title: fmt.Sprintf("视频%d", i)}
		s.DB.Create(&v)
		videos = append(videos, v)
		if i != 3 {
			s.DB.Create(&dao.VideoTranscript{VideoID: v.ID, Status: "success", Text: "口播正文", Caption: "不能用发布文案代替"})
		}
	}
	s.DB.Create(&dao.CartEntry{VideoID: videos[1].ID, IPID: b})
	s.DB.Create(&dao.CartEntry{VideoID: videos[2].ID, IPID: 0})
	s.DB.Model(&dao.VideoTranscript{}).Where("video_id = ?", videos[4].ID).Updates(map[string]any{"status": "error", "text": "", "error": "没有识别人声"})
	s.DownloadedIDs = func(context.Context) ([]uint64, error) {
		return []uint64{videos[0].ID, videos[1].ID, videos[2].ID, videos[3].ID, videos[4].ID}, nil
	}
	var queued []uint64
	s.EnqueueTranscript = func(id uint64) error {
		queued = append(queued, id)
		return s.DB.Create(&dao.VideoTranscript{VideoID: id, Status: "queued"}).Error
	}
	if err := s.SyncDownloadedCopies(context.Background()); err != nil {
		t.Fatal(err)
	}
	var copies []dao.ProductionCopy
	s.DB.Order("source_video_id").Find(&copies)
	if len(copies) != 3 || copies[0].IPID != a || copies[1].IPID != b || copies[2].IPID != 0 {
		t.Fatal("wrong IP assignment", copies)
	}
	if copies[0].Body != "口播正文" || copies[0].SourceAccountID != account.ID {
		t.Fatal(copies[0])
	}
	if len(queued) != 1 || queued[0] != videos[3].ID {
		t.Fatal("wrong extraction queued", queued)
	}
	status := s.CopyIntakeStatus(a)
	if status.Downloaded != 3 || status.Imported != 1 || status.Processing != 1 || status.Failed != 1 {
		t.Fatal(status)
	}
	// Completed recognition follows the newest cart assignment, not original account.
	s.DB.Create(&dao.CartEntry{VideoID: videos[3].ID, IPID: b})
	s.DB.Model(&dao.VideoTranscript{}).Where("video_id = ?", videos[3].ID).Updates(map[string]any{"status": "success", "text": "新口播"})
	s.DB.Model(&dao.ProductionCopy{}).Where("id = ?", copies[0].ID).Update("body", "人工编辑正文")
	for i := 0; i < 2; i++ {
		if err := s.SyncDownloadedCopies(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	s.DB.Order("source_video_id").Find(&copies)
	if len(copies) != 4 || copies[0].Body != "人工编辑正文" || copies[2].IPID != 0 || copies[3].IPID != b {
		t.Fatal("duplicates or overwritten copy", copies)
	}
	if len(queued) != 1 {
		t.Fatal("requeued completed/failed work", queued)
	}
}

func TestCopyIntakeWaitsWhenExtractorBusyAndKeepsUnbound(t *testing.T) {
	s, a, _ := fixture(t)
	account := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "source", IPID: a}
	s.DB.Create(&account)
	unbound := dao.BenchmarkAccount{Platform: "dy", PlatformAccountID: "unbound"}
	s.DB.Create(&unbound)
	ids := []uint64{}
	for i, acct := range []uint64{account.ID, account.ID, unbound.ID} {
		v := dao.Video{AccountID: acct, PlatformID: fmt.Sprint(i), Title: "正文"}
		s.DB.Create(&v)
		ids = append(ids, v.ID)
	}
	s.DownloadedIDs = func(context.Context) ([]uint64, error) { return ids, nil }
	called := 0
	s.EnqueueTranscript = func(id uint64) error { called++; return transcript.ErrBusy }
	if err := s.SyncDownloadedCopies(context.Background()); err != nil {
		t.Fatal(err)
	}
	st := s.CopyIntakeStatus(a)
	if called != 1 || st.Pending != 2 || st.Processing != 0 || st.Error != "" {
		t.Fatal(called, st)
	}
	unboundStatus := s.CopyIntakeStatus(0)
	if unboundStatus.Pending != 1 {
		t.Fatal("unbound download was lost", unboundStatus)
	}
	s.EnqueueTranscript = func(id uint64) error { called++; return nil }
	if err := s.SyncDownloadedCopies(context.Background()); err != nil {
		t.Fatal(err)
	}
	st = s.CopyIntakeStatus(a)
	unboundStatus = s.CopyIntakeStatus(0)
	if called != 2 || st.Pending+unboundStatus.Pending != 2 || st.Processing+unboundStatus.Processing != 1 {
		t.Fatal(called, st, unboundStatus)
	}
}
