package keywordpool

import (
	"context"
	"errors"
	"fmt"
	"net/url"
	"strings"
	"time"

	"automoney/dao"
	"automoney/service/wechatsearch"
	"gorm.io/gorm"
)

type Bridge = wechatsearch.Bridge

type Deps struct {
	Bridge            Bridge
	ImportDirect      func(ctx context.Context, items []wechatsearch.DirectItem, ipID uint64) (wechatsearch.ImportCartResult, error)
	EnqueueTranscript func(videoID uint64) error
	Copies            CopyWriter
	MaxImportPerRun   int
	Tick              time.Duration
}

func (s *Service) Configure(d Deps) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.deps = d
	if s.deps.MaxImportPerRun <= 0 {
		s.deps.MaxImportPerRun = 1
	}
	if s.deps.Tick <= 0 {
		s.deps.Tick = 45 * time.Second
	}
}

func (s *Service) Start(ctx context.Context) {
	s.mu.Lock()
	if s.running {
		s.mu.Unlock()
		return
	}
	s.running = true
	s.mu.Unlock()
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		tick := time.NewTicker(s.deps.Tick)
		defer tick.Stop()
		s.tick(ctx)
		for {
			select {
			case <-ctx.Done():
				return
			case <-tick.C:
				s.tick(ctx)
			}
		}
	}()
}

func (s *Service) Wait() { s.wg.Wait() }

func (s *Service) tick(ctx context.Context) {
	if s.deps.Bridge == nil || s.deps.ImportDirect == nil {
		return
	}
	_ = s.drainPending(ctx)
	sub, ok := s.nextDueSubscription()
	if !ok {
		return
	}
	if err := s.runSubscription(ctx, sub); err != nil {
		_ = s.updateStatus(sub.ID, "error", err.Error(), nil)
	}
}

func (s *Service) nextDueSubscription() (Subscription, bool) {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return Subscription{}, false
	}
	now := time.Now().UTC()
	var best *Subscription
	for i := range d.Subscriptions {
		row := d.Subscriptions[i]
		if !row.Enabled {
			continue
		}
		if row.LastRunAt != nil {
			next := row.LastRunAt.Add(time.Duration(row.IntervalMinutes) * time.Minute)
			if now.Before(next) {
				continue
			}
		}
		if best == nil || row.UpdatedAt.Before(best.UpdatedAt) {
			cp := row
			best = &cp
		}
	}
	if best == nil {
		return Subscription{}, false
	}
	return *best, true
}

func (s *Service) runSubscription(ctx context.Context, sub Subscription) error {
	_ = s.updateStatus(sub.ID, "searching", "正在搜索并筛选点赞达标作品", nil)
	st := wechatsearch.BridgeStatus(ctx, s.deps.Bridge)
	if !st.SearchReady || !st.DetailReady {
		msg := st.Message
		if msg == "" {
			msg = "桥接未就绪"
		}
		_ = s.updateStatus(sub.ID, "waiting", "等待桥接："+msg, func(row *Subscription) {
			now := time.Now().UTC()
			row.LastRunAt = &now
		})
		return nil
	}

	cursor := ""
	importedThisRun := 0
	processed := 0
	pages := sub.PagesPerRun
	if pages < 1 {
		pages = 1
	}
	for page := 0; page < pages; page++ {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		raw, err := s.deps.Bridge.Request(ctx, "/api/channels/feed/search", url.Values{
			"keyword":     {sub.Keyword},
			"next_marker": {cursor},
		})
		if err != nil {
			return err
		}
		list, _ := raw["objectList"].([]any)
		if list == nil {
			list, _ = raw["object_list"].([]any)
		}
		for _, row := range list {
			obj, _ := row.(map[string]any)
			if obj == nil {
				continue
			}
			hit, nonce, err := wechatsearch.ParseFeedItem(wechatsearch.Object(obj))
			if err != nil {
				continue
			}
			processed++
			if !PassesLikeThreshold(hit, sub.MinLikes) {
				_ = s.markSeen(sub.ID, hit.ObjectID)
				continue
			}
			if s.hasSeen(sub.ID, hit.ObjectID) {
				continue
			}
			if importedThisRun >= s.deps.MaxImportPerRun {
				continue
			}
			_ = s.updateStatus(sub.ID, "importing", "正在独立导入："+hit.ObjectID, nil)
			res, err := s.deps.ImportDirect(ctx, []wechatsearch.DirectItem{{Result: hit, Nonce: nonce}}, sub.IPID)
			_ = s.markSeen(sub.ID, hit.ObjectID)
			if err != nil {
				_ = s.updateStatus(sub.ID, "error", err.Error(), func(row *Subscription) {
					row.Processed += processed
					now := time.Now().UTC()
					row.LastRunAt = &now
				})
				return err
			}
			for _, vid := range res.Imported {
				importedThisRun++
				if s.deps.EnqueueTranscript != nil {
					_ = s.deps.EnqueueTranscript(vid)
				}
				_ = s.addPending(PendingIngest{SubscriptionID: sub.ID, VideoID: vid, Keyword: sub.Keyword, IPID: sub.IPID})
			}
			if res.Skipped > 0 {
				// already on disk: try enqueue + pending if we can resolve video id
				if vid, ok := s.lookupLocalVideo(hit.ObjectID); ok {
					if s.deps.EnqueueTranscript != nil {
						_ = s.deps.EnqueueTranscript(vid)
					}
					_ = s.addPending(PendingIngest{SubscriptionID: sub.ID, VideoID: vid, Keyword: sub.Keyword, IPID: sub.IPID})
				}
			}
		}
		cursor = wechatsearch.SearchCursor(raw)
		if cursor == "" {
			break
		}
	}

	_ = s.updateStatus(sub.ID, "idle", fmt.Sprintf("本轮完成：扫描 %d，新导入 %d", processed, importedThisRun), func(row *Subscription) {
		row.Processed += processed
		row.Imported += importedThisRun
		now := time.Now().UTC()
		row.LastRunAt = &now
	})
	_ = s.drainPending(ctx)
	return nil
}

func (s *Service) lookupLocalVideo(objectID string) (uint64, bool) {
	if s.db == nil {
		return 0, false
	}
	var v dao.Video
	err := s.db.Where("platform_id = ? AND source = ?", objectID, "wx_search_import").Order("id DESC").First(&v).Error
	if err != nil {
		return 0, false
	}
	return v.ID, true
}

func (s *Service) addPending(p PendingIngest) error {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return err
	}
	for _, x := range d.Pending {
		if x.SubscriptionID == p.SubscriptionID && x.VideoID == p.VideoID {
			return nil
		}
	}
	d.Pending = append(d.Pending, p)
	if len(d.Pending) > 500 {
		d.Pending = d.Pending[len(d.Pending)-500:]
	}
	return s.store.save(d)
}

func (s *Service) drainPending(ctx context.Context) error {
	if s.deps.Copies == nil || s.db == nil {
		return nil
	}
	s.store.mu.Lock()
	d, err := s.store.load()
	if err != nil {
		s.store.mu.Unlock()
		return err
	}
	pending := append([]PendingIngest{}, d.Pending...)
	s.store.mu.Unlock()

	keep := make([]PendingIngest, 0, len(pending))
	segmentAdds := map[string]int{}
	for _, p := range pending {
		if ctx.Err() != nil {
			keep = append(keep, p)
			continue
		}
		var t dao.VideoTranscript
		err := s.db.Where("video_id = ? AND status = ?", p.VideoID, "success").First(&t).Error
		if errors.Is(err, gorm.ErrRecordNotFound) || strings.TrimSpace(t.Text) == "" {
			// still waiting / failed later stays pending until success
			var st dao.VideoTranscript
			if s.db.Where("video_id = ?", p.VideoID).First(&st).Error == nil && (st.Status == "error" || st.Status == "cancelled") {
				continue // drop failed
			}
			keep = append(keep, p)
			continue
		}
		if err != nil {
			keep = append(keep, p)
			continue
		}
		var v dao.Video
		if s.db.First(&v, p.VideoID).Error != nil {
			continue
		}
		_, segs, e := IngestKeywordSegments(s.deps.Copies, p.IPID, v, t.Text, p.Keyword)
		if e != nil {
			// no keyword segment: drop; other errors retry
			if strings.Contains(e.Error(), "未找到含关键词") {
				continue
			}
			keep = append(keep, p)
			continue
		}
		segmentAdds[p.SubscriptionID] += len(segs)
	}

	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err = s.store.load()
	if err != nil {
		return err
	}
	d.Pending = keep
	for i := range d.Subscriptions {
		if n := segmentAdds[d.Subscriptions[i].ID]; n > 0 {
			d.Subscriptions[i].Segments += n
			d.Subscriptions[i].UpdatedAt = time.Now().UTC()
		}
	}
	return s.store.save(d)
}
