package wechatsearch

import (
	"context"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"automoney/dao"
	"gorm.io/gorm"
)

var localPlatformID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)

type CartImporter struct {
	DB         *gorm.DB
	LocalDir   string
	Add        func(ctx context.Context, videoIDs []uint64, ip *uint64) error
	Downloaded func(context.Context) ([]uint64, error)
}

type ImportCartResult struct {
	Imported []uint64 `json:"imported_video_ids"`
	Skipped  int      `json:"skipped"`
	Failed   []string `json:"failed,omitempty"`
}

func (s *Service) SetCartImporter(in CartImporter) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.importer = in
}

func (s *Service) ImportToCart(ctx context.Context, taskID string, objectIDs []string, ipID uint64) (ImportCartResult, error) {
	out := ImportCartResult{}
	if s.importer.DB == nil || s.importer.Add == nil || strings.TrimSpace(s.importer.LocalDir) == "" {
		return out, errors.New("搜索导入购物车未接线，请重启本工作区服务")
	}
	if len(objectIDs) == 0 || len(objectIDs) > 3 {
		return out, errors.New("每次最多导入3个作品到购物车，请减少勾选")
	}
	seen := map[string]bool{}
	ids := make([]string, 0, len(objectIDs))
	for _, id := range objectIDs {
		id = strings.TrimSpace(id)
		if id == "" || !objectIDPattern.MatchString(id) || !localPlatformID.MatchString(id) {
			return out, errors.New("作品ID无效，无法独立导入")
		}
		if seen[id] {
			continue
		}
		seen[id] = true
		ids = append(ids, id)
	}
	if len(ids) == 0 {
		return out, errors.New("没有可导入的作品")
	}

	s.mu.Lock()
	j := s.tasks[taskID]
	if j == nil {
		s.mu.Unlock()
		return out, errors.New("搜索任务不存在")
	}
	if s.busy != "" {
		s.mu.Unlock()
		return out, errors.New("搜索或详情正在执行，请稍后重试")
	}
	wanted := make([]importWanted, 0, len(ids))
	for _, id := range ids {
		nonce := j.Nonces[id]
		var hit *Result
		for i := range j.Task.Results {
			if j.Task.Results[i].ObjectID == id {
				r := j.Task.Results[i]
				hit = &r
				break
			}
		}
		if hit == nil || nonce == "" {
			s.mu.Unlock()
			return out, errors.New("选中作品缺少搜索结果或详情标识，请重新搜索后再导入")
		}
		wanted = append(wanted, importWanted{result: *hit, nonce: nonce})
	}
	s.busy = taskID
	s.mu.Unlock()
	defer func() { s.mu.Lock(); s.busy = ""; s.mu.Unlock() }()

	return s.importItems(ctx, wanted, ipID)
}

type importWanted struct {
	result Result
	nonce  string
}

// DirectItem is a bridge search/profile hit ready for independent play import.
type DirectItem struct {
	Result Result
	Nonce  string
}

// ImportDirect imports up to 3 hits without a UI search task (keyword-pool worker).
func (s *Service) ImportDirect(ctx context.Context, items []DirectItem, ipID uint64) (ImportCartResult, error) {
	out := ImportCartResult{}
	if s.importer.DB == nil || s.importer.Add == nil || strings.TrimSpace(s.importer.LocalDir) == "" {
		return out, errors.New("搜索导入购物车未接线，请重启本工作区服务")
	}
	if len(items) == 0 || len(items) > 3 {
		return out, errors.New("每次最多导入3个作品")
	}
	wanted := make([]importWanted, 0, len(items))
	seen := map[string]bool{}
	for _, it := range items {
		id := strings.TrimSpace(it.Result.ObjectID)
		nonce := strings.TrimSpace(it.Nonce)
		if id == "" || !objectIDPattern.MatchString(id) || !localPlatformID.MatchString(id) || nonce == "" {
			return out, errors.New("作品标识无效，无法独立导入")
		}
		if seen[id] {
			continue
		}
		seen[id] = true
		wanted = append(wanted, importWanted{result: it.Result, nonce: nonce})
	}
	if len(wanted) == 0 {
		return out, errors.New("没有可导入的作品")
	}

	s.mu.Lock()
	if s.busy != "" {
		s.mu.Unlock()
		return out, errors.New("搜索或详情正在执行，请稍后重试")
	}
	s.busy = "keyword-pool"
	s.mu.Unlock()
	defer func() { s.mu.Lock(); s.busy = ""; s.mu.Unlock() }()

	return s.importItems(ctx, wanted, ipID)
}

func (s *Service) importItems(ctx context.Context, wanted []importWanted, ipID uint64) (ImportCartResult, error) {
	out := ImportCartResult{}
	select {
	case s.gate <- struct{}{}:
		defer func() { <-s.gate }()
	case <-ctx.Done():
		return out, ctx.Err()
	}

	st := s.Status(ctx)
	if !st.DetailReady {
		return out, errors.New("桥接详情能力尚未就绪，无法独立导入")
	}

	acc, err := ensureSearchImportAccount(s.importer.DB)
	if err != nil {
		return out, err
	}
	var ipPtr *uint64
	if ipID > 0 {
		ipPtr = &ipID
	}

	for _, it := range wanted {
		vid, fail := s.importOne(ctx, acc.ID, it.result, it.nonce, ipPtr)
		if fail != "" {
			out.Failed = append(out.Failed, fail)
			continue
		}
		if vid == 0 {
			out.Skipped++
			continue
		}
		out.Imported = append(out.Imported, vid)
	}
	if len(out.Imported) == 0 && len(out.Failed) > 0 {
		return out, errors.New(strings.Join(out.Failed, "；"))
	}
	return out, nil
}

func (s *Service) importOne(ctx context.Context, accountID uint64, result Result, nonce string, ip *uint64) (uint64, string) {
	label := result.AuthorName
	if label == "" {
		label = "未知作者"
	}
	title := strings.TrimSpace(result.Title)
	if title == "" {
		title = "无标题"
	}
	title = fmt.Sprintf("[%s] %s", label, title)
	if len([]rune(title)) > 240 {
		rs := []rune(title)
		title = string(rs[:240])
	}

	path := filepath.Join(s.importer.LocalDir, result.ObjectID+".mp4")
	var existing dao.Video
	found := false
	if e := s.importer.DB.Where("account_id = ? AND platform_id = ?", accountID, result.ObjectID).First(&existing).Error; e == nil {
		found = true
		if info, err := os.Lstat(path); err == nil && info.Mode().IsRegular() && info.Size() > 0 {
			// Already imported and downloaded; cart may ignore completed media.
			_ = s.importer.Add(ctx, []uint64{existing.ID}, ip)
			return 0, ""
		}
	} else if e != nil && !errors.Is(e, gorm.ErrRecordNotFound) {
		return 0, title + "：读取本机作品失败"
	}

	raw, e := s.bridge.Request(ctx, "/api/channels/feed/profile", url.Values{"object_id": {result.ObjectID}, "nonce_id": {nonce}})
	if e != nil {
		return 0, title + "：" + e.Error()
	}
	obj := raw
	if v, ok := raw["object"].(map[string]any); ok {
		obj = v
	} else if a, ok := raw["object"].([]any); ok && len(a) == 1 {
		obj, _ = a[0].(map[string]any)
	}
	detail, _, e := normalize(obj)
	if e != nil {
		return 0, title + "：" + e.Error()
	}
	if detail.ObjectID != result.ObjectID || detail.AuthorID != result.AuthorID {
		return 0, title + "：详情身份与搜索结果不一致"
	}
	mediaURL, decodeKey, e := mediaPlayParams(obj)
	if e != nil {
		return 0, title + "：" + e.Error()
	}

	now := time.Now().UTC()
	video := dao.Video{
		AccountID:   accountID,
		PlatformID:  result.ObjectID,
		URL:         "local://wx-search/" + result.ObjectID + "?author=" + url.QueryEscape(result.AuthorID),
		Title:       title,
		Nonce:       nonce,
		Source:      "wx_search_import",
		FirstSeenAt: now,
		LastSeenAt:  now,
	}
	if result.LikeCount != nil {
		video.Likes = *result.LikeCount
		video.LikesExact = true
	}
	if result.CommentCount != nil {
		video.Comments = *result.CommentCount
	}
	if result.FavCount != nil {
		video.Favorites = *result.FavCount
	}
	if result.ForwardCount != nil {
		video.Shares = *result.ForwardCount
	}
	if found {
		video.ID = existing.ID
		video.FirstSeenAt = existing.FirstSeenAt
		if e := s.importer.DB.Save(&video).Error; e != nil {
			return 0, title + "：更新本机作品失败"
		}
	} else if e := s.importer.DB.Create(&video).Error; e != nil {
		return 0, title + "：写入本机作品失败"
	}

	// Cart only accepts not-yet-downloaded items; add before writing the file.
	if e := s.importer.Add(ctx, []uint64{video.ID}, ip); e != nil {
		if !found {
			_ = s.importer.DB.Delete(&dao.Video{}, video.ID).Error
		}
		return 0, title + "：加入购物车失败"
	}
	if _, e = s.bridge.DownloadPlay(ctx, mediaURL, decodeKey, path); e != nil {
		_ = os.Remove(path)
		_ = s.importer.DB.Where("video_id = ?", video.ID).Delete(&dao.CartEntry{}).Error
		if !found {
			_ = s.importer.DB.Delete(&dao.Video{}, video.ID).Error
		}
		return 0, title + "：" + e.Error()
	}
	return video.ID, ""
}

func mediaPlayParams(raw Object) (string, string, error) {
	desc, _ := raw["objectDesc"].(map[string]any)
	list, _ := desc["media"].([]any)
	if len(list) == 0 {
		return "", "", errors.New("详情中没有可下载媒体")
	}
	media, _ := list[0].(map[string]any)
	base := text(media["url"])
	token := text(media["urlToken"])
	if base == "" {
		return "", "", errors.New("详情中没有可下载媒体地址")
	}
	full := base
	if token != "" && !strings.HasSuffix(base, token) {
		full = base + token
	}
	if !strings.HasPrefix(full, "https://") {
		return "", "", errors.New("媒体地址不是允许的HTTPS链接")
	}
	return full, text(media["decodeKey"]), nil
}

func ensureSearchImportAccount(db *gorm.DB) (dao.BenchmarkAccount, error) {
	var acc dao.BenchmarkAccount
	e := db.Where("platform_account_id = ?", "wx_search_import").First(&acc).Error
	if e == nil {
		return acc, nil
	}
	if !errors.Is(e, gorm.ErrRecordNotFound) {
		return acc, errors.New("读取搜索导入账号失败")
	}
	acc = dao.BenchmarkAccount{
		Platform:          "local",
		PlatformAccountID: "wx_search_import",
		HomepageURL:       "local://wx-search",
		DisplayName:       "视频号搜索导入",
		Enabled:           false,
		IntervalMinutes:   60,
		MaxItems:          20,
	}
	if e := db.Create(&acc).Error; e != nil {
		return acc, errors.New("初始化搜索导入账号失败")
	}
	return acc, nil
}
