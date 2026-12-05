package wechatsearch

import (
	"context"
	"errors"
	"fmt"
	"net/url"
	"path/filepath"
	"strings"
	"time"

	"automoney/dao"
)

type CartState struct {
	VideoID    uint64 `json:"video_id"`
	Selected   bool   `json:"selected"`
	Downloaded bool   `json:"downloaded"`
}

// AddToCart stores search identities without fetching or downloading media.
func (s *Service) AddToCart(ctx context.Context, taskID string, objectIDs []string, ipID uint64) (map[string]CartState, error) {
	if s.importer.DB == nil || s.importer.Add == nil {
		return nil, errors.New("搜索购物车未接线，请重启服务")
	}
	if len(objectIDs) == 0 || len(objectIDs) > 200 {
		return nil, errors.New("每次请选择1至200个作品")
	}
	s.mu.Lock()
	j := s.tasks[taskID]
	if j == nil {
		s.mu.Unlock()
		return nil, errors.New("搜索任务不存在")
	}
	wanted := []importWanted{}
	seen := map[string]bool{}
	for _, id := range objectIDs {
		if seen[id] {
			continue
		}
		seen[id] = true
		var hit *Result
		for _, r := range j.Task.Results {
			if r.ObjectID == id {
				copy := r
				hit = &copy
				break
			}
		}
		if hit == nil || !localPlatformID.MatchString(id) || !objectIDPattern.MatchString(id) || j.Nonces[id] == "" || hit.AuthorID == "" {
			s.mu.Unlock()
			return nil, errors.New("作品身份不完整，请重新搜索")
		}
		wanted = append(wanted, importWanted{result: *hit, nonce: j.Nonces[id]})
	}
	s.mu.Unlock()
	db := s.importer.DB.WithContext(ctx)
	if ipID > 0 {
		var ip dao.ProductionIP
		if err := db.First(&ip, ipID).Error; err != nil {
			return nil, errors.New("生产IP不存在")
		}
	}
	acc, err := ensureSearchImportAccount(db)
	if err != nil {
		return nil, err
	}
	ids := []uint64{}
	for _, it := range wanted {
		r := it.result
		title := fmt.Sprintf("[%s] %s", r.AuthorName, r.Title)
		if rs := []rune(title); len(rs) > 240 {
			title = string(rs[:240])
		}
		now := time.Now().UTC()
		v := dao.Video{AccountID: acc.ID, PlatformID: r.ObjectID, Title: title, Source: "wx_search_import", Nonce: it.nonce,
			URL: "local://wx-search/" + r.ObjectID + "?author=" + url.QueryEscape(r.AuthorID), FirstSeenAt: now, LastSeenAt: now}
		if r.LikeCount != nil {
			v.Likes, v.LikesExact = *r.LikeCount, true
		}
		if r.FavCount != nil {
			v.Favorites = *r.FavCount
		}
		if r.CommentCount != nil {
			v.Comments = *r.CommentCount
		}
		if r.ForwardCount != nil {
			v.Shares = *r.ForwardCount
		}
		if err := db.Where("account_id = ? AND platform_id = ?", acc.ID, r.ObjectID).Assign(map[string]any{"nonce": v.Nonce, "url": v.URL}).FirstOrCreate(&v).Error; err != nil {
			return nil, err
		}
		ids = append(ids, v.ID)
	}
	if err := s.importer.Add(ctx, ids, &ipID); err != nil {
		return nil, err
	}
	return s.CartStates(ctx, taskID)
}

func (s *Service) CartStates(ctx context.Context, taskID string) (map[string]CartState, error) {
	t, err := s.Get(taskID)
	if err != nil {
		return nil, err
	}
	states := map[string]CartState{}
	if s.importer.DB == nil {
		return states, nil
	}
	objects := []string{}
	for _, r := range t.Results {
		objects = append(objects, r.ObjectID)
	}
	if len(objects) == 0 {
		return states, nil
	}
	var videos []dao.Video
	if err := s.importer.DB.WithContext(ctx).Where("source = ? AND platform_id IN ?", "wx_search_import", objects).Find(&videos).Error; err != nil {
		return nil, err
	}
	ids := []uint64{}
	for _, v := range videos {
		ids = append(ids, v.ID)
	}
	if len(ids) == 0 {
		return states, nil
	}
	var entries []dao.CartEntry
	if err := s.importer.DB.WithContext(ctx).Where("video_id IN ?", ids).Find(&entries).Error; err != nil {
		return nil, err
	}
	selected := map[uint64]bool{}
	for _, e := range entries {
		selected[e.VideoID] = true
	}
	done := map[uint64]bool{}
	if s.importer.Downloaded != nil {
		downloaded, err := s.importer.Downloaded(ctx)
		if err != nil {
			return nil, err
		}
		for _, id := range downloaded {
			done[id] = true
		}
	}
	for _, v := range videos {
		states[v.PlatformID] = CartState{VideoID: v.ID, Selected: selected[v.ID] && !done[v.ID], Downloaded: done[v.ID]}
	}
	return states, nil
}

// DownloadCartVideo keeps bridge identities separate from promoteweb export IDs.
func (s *Service) DownloadCartVideo(ctx context.Context, v dao.Video, path string) error {
	u, err := url.Parse(v.URL)
	if err != nil || v.Source != "wx_search_import" || !localPlatformID.MatchString(v.PlatformID) || v.Nonce == "" || u.Scheme != "local" || u.Host != "wx-search" || strings.TrimPrefix(u.Path, "/") != v.PlatformID || u.Query().Get("author") == "" {
		return errors.New("搜索片源身份不完整，请重新搜索并加入购物车")
	}
	if filepath.Clean(path) != filepath.Join(s.importer.LocalDir, v.PlatformID+".mp4") {
		return errors.New("搜索片源保存路径不匹配")
	}
	select {
	case s.gate <- struct{}{}:
		defer func() { <-s.gate }()
	case <-ctx.Done():
		return ctx.Err()
	}
	if !s.Status(ctx).DetailReady {
		return errors.New("电脑微信搜索连接尚未就绪，请连接后重试下载")
	}
	raw, err := s.bridge.Request(ctx, "/api/channels/feed/profile", url.Values{"object_id": {v.PlatformID}, "nonce_id": {v.Nonce}})
	if err != nil {
		return err
	}
	obj := raw
	if item, ok := raw["object"].(map[string]any); ok {
		obj = item
	} else if items, ok := raw["object"].([]any); ok && len(items) == 1 {
		obj, _ = items[0].(map[string]any)
	}
	detail, _, err := normalize(obj)
	if err != nil {
		return err
	}
	if detail.ObjectID != v.PlatformID || detail.AuthorID != u.Query().Get("author") {
		return errors.New("作品或作者身份与搜索结果不一致")
	}
	media, key, err := mediaPlayParams(obj)
	if err != nil {
		return err
	}
	_, err = s.bridge.DownloadPlay(ctx, media, key, path)
	return err
}
