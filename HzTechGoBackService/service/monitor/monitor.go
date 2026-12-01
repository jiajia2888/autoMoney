package monitor

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"automoney/dao"
	"automoney/service/benchmark"
	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

var ErrBusy = errors.New("已有任务执行或排队，请等待当前任务结束")
var validID = regexp.MustCompile(`^MS4wLj[A-Za-z0-9_-]{20,180}$`)
var validXhsID = regexp.MustCompile(`^[a-fA-F0-9]{24}$`)

const KnownID = "MS4wLjABAAAAovmrcujSuO71ql7DfF0X6PymlOfV5komvBZscsJ75H-TaRccS6pAudUnWcYAuX0E"

func Normalize(input string) (string, error) {
	input = strings.TrimSpace(input)
	if input == "80185543890" {
		return KnownID, nil
	}
	if validID.MatchString(input) {
		return input, nil
	}
	u, err := url.Parse(input)
	if err != nil || u.Scheme != "https" || (u.Host != "www.douyin.com" && u.Host != "m.douyin.com") {
		return "", errors.New("请粘贴抖音完整主页链接；普通抖音号暂仅支持已核验的 80185543890")
	}
	parts := strings.Split(strings.Trim(u.Path, "/"), "/")
	if len(parts) >= 2 && parts[len(parts)-2] == "user" && validID.MatchString(parts[len(parts)-1]) {
		return parts[len(parts)-1], nil
	}
	return "", errors.New("无法识别主页，请使用 https://www.douyin.com/user/… 链接")
}

var xhsURLPattern = regexp.MustCompile(`https?://[^\s<>"'，。]+`)

func expandXhsShortLink(rawURL string) string {
	u, err := url.Parse(rawURL)
	if err != nil || (u.Host != "xhslink.com" && u.Host != "www.xhslink.com") {
		return rawURL
	}
	client := &http.Client{
		Timeout: 8 * time.Second,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) >= 5 {
				return http.ErrUseLastResponse
			}
			host := req.URL.Hostname()
			if strings.HasSuffix(host, "xiaohongshu.com") && strings.Contains(req.URL.Path, "/user/profile/") {
				return http.ErrUseLastResponse
			}
			return nil
		},
	}
	req, err := http.NewRequest("GET", rawURL, nil)
	if err != nil {
		return rawURL
	}
	req.Header.Set("User-Agent", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148")
	resp, err := client.Do(req)
	if err != nil {
		return rawURL
	}
	defer resp.Body.Close()
	if loc := resp.Header.Get("Location"); loc != "" {
		return loc
	}
	if resp.Request != nil && resp.Request.URL != nil {
		return resp.Request.URL.String()
	}
	return rawURL
}

func NormalizeXhs(input string) (string, error) {
	sec, _, err := NormalizeXhsWithHomepage(input)
	return sec, err
}

func NormalizeXhsWithHomepage(input string) (string, string, error) {
	input = strings.TrimSpace(input)
	if validXhsID.MatchString(input) {
		sec := strings.ToLower(input)
		return sec, "https://www.xiaohongshu.com/user/profile/" + sec, nil
	}
	candidate := input
	if m := xhsURLPattern.FindString(input); m != "" {
		candidate = expandXhsShortLink(m)
	}
	u, err := url.Parse(candidate)
	if err == nil && (u.Host == "www.xiaohongshu.com" || u.Host == "xiaohongshu.com" || strings.HasSuffix(u.Host, ".xiaohongshu.com")) {
		parts := strings.Split(strings.Trim(u.Path, "/"), "/")
		for i, p := range parts {
			if (p == "profile" || p == "user") && i+1 < len(parts) && validXhsID.MatchString(parts[i+1]) {
				sec := strings.ToLower(parts[i+1])
				return sec, NormalizeXhsHomepage(candidate, sec), nil
			}
			if p != "explore" && p != "item" && validXhsID.MatchString(p) {
				sec := strings.ToLower(p)
				return sec, NormalizeXhsHomepage(candidate, sec), nil
			}
		}
	}
	return "", "", errors.New("无法直接从输入提取主页标识；请在手机小红书打开博主主页 → 点右上角「···」→「分享」→「复制链接」粘贴，或先连接小红书后输入博主昵称")
}

func (m *Monitor) ResolveXhs(ctx context.Context, input string) (string, string, error) {
	if sec, hp, err := NormalizeXhsWithHomepage(input); err == nil {
		return sec, hp, nil
	}
	if m != nil {
		if pc, ok := m.Crawler.(benchmark.PlatformCrawler); ok && pc.Xhs != nil {
			if resolver, ok := pc.Xhs.(interface {
				ResolveCreator(context.Context, string) (string, string, error)
			}); ok {
				rctx, cancel := context.WithTimeout(ctx, 25*time.Second)
				defer cancel()
				sec, hp, err := resolver.ResolveCreator(rctx, input)
				if err == nil && validXhsID.MatchString(sec) {
					sec = strings.ToLower(sec)
					if hp == "" {
						hp = "https://www.xiaohongshu.com/user/profile/" + sec
					}
					return sec, hp, nil
				}
				if err != nil {
					return "", "", err
				}
			}
		}
	}
	return "", "", errors.New("请在手机小红书打开该博主主页 → 点右上角「···」→「分享」→「复制链接」粘贴到这里；或先点击右上角「连接小红书 / Cookie」扫码登录后再按昵称搜索")
}

func NormalizeXhsHomepage(input, sec string) string {
	baseURL := "https://www.xiaohongshu.com/user/profile/" + sec
	candidate := strings.TrimSpace(input)
	if m := xhsURLPattern.FindString(candidate); m != "" {
		candidate = m
	}
	u, err := url.Parse(candidate)
	if err != nil || (u.Host != "www.xiaohongshu.com" && u.Host != "xiaohongshu.com") {
		return baseURL
	}
	q := url.Values{}
	if token := strings.TrimSpace(u.Query().Get("xsec_token")); token != "" {
		q.Set("xsec_token", token)
		source := strings.TrimSpace(u.Query().Get("xsec_source"))
		if source == "" {
			source = "pc_note"
		}
		q.Set("xsec_source", source)
	}
	if len(q) > 0 {
		return baseURL + "?" + q.Encode()
	}
	return baseURL
}

type AccountInput struct {
	Input           string `json:"input"`
	DisplayName     string `json:"display_name"`
	IPID            uint64 `json:"ip_id"`
	AutoDownload    bool   `json:"auto_download"`
	IntervalMinutes int    `json:"interval_minutes"`
	Threshold       int64  `json:"threshold"`
	MaxItems        int    `json:"max_items"`
	Enabled         bool   `json:"enabled"`
	NotifyNew       bool   `json:"notify_new"`
	NotifyThreshold bool   `json:"notify_threshold"`
}

func (v AccountInput) Validate() error {
	if v.IntervalMinutes < 5 || v.IntervalMinutes > 10080 {
		return errors.New("检查间隔需为 5 至 10080 分钟")
	}
	if v.Threshold < 0 || v.Threshold > 1000000000 {
		return errors.New("点赞阈值需为 0 至 10 亿")
	}
	if v.MaxItems < 1 || v.MaxItems > 500 {
		return errors.New("每次扫描上限需为 1 至 500 条")
	}
	if len([]rune(strings.TrimSpace(v.DisplayName))) < 1 || len([]rune(strings.TrimSpace(v.DisplayName))) > 80 {
		return errors.New("账号名称需为 1 至 80 个字")
	}
	return nil
}

type work struct {
	RunID, AccountID uint64
	Kind             string
}
type ScheduleConfig struct {
	IntervalMinutes int    `json:"interval_minutes"`
	WindowStart     string `json:"window_start"`
	WindowEnd       string `json:"window_end"`
}

var hhmmPattern = regexp.MustCompile(`^([01]\d|2[0-3]):([0-5]\d)$`)

func (s ScheduleConfig) Validate() error {
	if s.IntervalMinutes < 5 || s.IntervalMinutes > 10080 {
		return errors.New("检查间隔需为 5 至 10080 分钟")
	}
	if !hhmmPattern.MatchString(s.WindowStart) || !hhmmPattern.MatchString(s.WindowEnd) {
		return errors.New("监控时段格式应为 HH:MM（如 00:00 至 23:59）")
	}
	return nil
}

type Monitor struct {
	DB             *gorm.DB
	Crawler        benchmark.Crawler
	AutoDownload   func(videoID uint64) error
	ScheduleFile   string
	mu             sync.Mutex
	autoDownloadMu sync.Mutex
	busy           bool
	activeRunID    uint64
	currentCancel  context.CancelFunc
	cancelPending  bool
	queue          chan work
}

func New(db *gorm.DB, c benchmark.Crawler) *Monitor {
	return &Monitor{DB: db, Crawler: c, ScheduleFile: "../.local/monitor_schedule.json", queue: make(chan work, 1)}
}

func (m *Monitor) GetSchedule() ScheduleConfig {
	cfg := ScheduleConfig{IntervalMinutes: 60, WindowStart: "00:00", WindowEnd: "23:59"}
	if m == nil || m.ScheduleFile == "" {
		return cfg
	}
	raw, err := os.ReadFile(m.ScheduleFile)
	if err != nil {
		return cfg
	}
	var saved ScheduleConfig
	if json.Unmarshal(raw, &saved) == nil {
		if saved.IntervalMinutes >= 5 && saved.IntervalMinutes <= 10080 {
			cfg.IntervalMinutes = saved.IntervalMinutes
		}
		if hhmmPattern.MatchString(saved.WindowStart) {
			cfg.WindowStart = saved.WindowStart
		}
		if hhmmPattern.MatchString(saved.WindowEnd) {
			cfg.WindowEnd = saved.WindowEnd
		}
	}
	return cfg
}

func (m *Monitor) SaveSchedule(cfg ScheduleConfig) error {
	if err := cfg.Validate(); err != nil {
		return err
	}
	if m == nil || m.ScheduleFile == "" {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(m.ScheduleFile), 0700); err != nil {
		return err
	}
	raw, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(m.ScheduleFile, raw, 0600)
}

func (m *Monitor) InScheduleWindow(now time.Time) bool {
	cfg := m.GetSchedule()
	if cfg.WindowStart == "" || cfg.WindowEnd == "" || (cfg.WindowStart == "00:00" && cfg.WindowEnd == "23:59") {
		return true
	}
	shanghai := time.FixedZone("Asia/Shanghai", 8*3600)
	cur := now.In(shanghai).Format("15:04")
	if cfg.WindowStart <= cfg.WindowEnd {
		return cur >= cfg.WindowStart && cur <= cfg.WindowEnd
	}
	return cur >= cfg.WindowStart || cur <= cfg.WindowEnd
}

func (m *Monitor) Start(ctx context.Context) {
	// Interrupted runs are terminal and retry on the next due tick.
	now := time.Now().UTC()
	m.DB.Model(&dao.CrawlRun{}).Where("status IN ?", []string{"queued", "running"}).Updates(map[string]any{"status": "interrupted", "message": "服务重启，任务中断；等待下一轮检查", "finished_at": now})
	go func() {
		ticker := time.NewTicker(15 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case w := <-m.queue:
				if ctx.Err() != nil {
					m.release()
					return
				}
				m.execute(ctx, w)
				m.release()
			case <-ticker.C:
				if !m.InScheduleWindow(time.Now()) {
					continue
				}
				var a dao.BenchmarkAccount
				err := m.DB.Where("enabled = ? AND next_check_at <= ?", true, time.Now().UTC()).Order("next_check_at ASC").First(&a).Error
				if err == nil {
					_, _ = m.Enqueue(a.ID, "collect")
				}
			}
		}
	}()
}
func (m *Monitor) release() {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.busy = false
	m.currentCancel = nil
	m.activeRunID = 0
	m.cancelPending = false
}
func (m *Monitor) Busy() bool { m.mu.Lock(); defer m.mu.Unlock(); return m.busy }
func (m *Monitor) Enqueue(accountID uint64, kind string) (dao.CrawlRun, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.busy {
		return dao.CrawlRun{}, ErrBusy
	}
	if kind == "collect" {
		var a dao.BenchmarkAccount
		if err := m.DB.First(&a, accountID).Error; err != nil {
			return dao.CrawlRun{}, err
		}
	}
	run := dao.CrawlRun{AccountID: accountID, Kind: kind, Status: "queued", Message: "等待执行"}
	if err := m.DB.Create(&run).Error; err != nil {
		return run, err
	}
	m.busy = true
	m.activeRunID = run.ID
	m.cancelPending = false
	m.queue <- work{run.ID, accountID, kind}
	return run, nil
}
func (m *Monitor) Cancel(runID uint64) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if !m.busy || m.activeRunID != runID {
		return errors.New("任务已经结束或不存在")
	}
	m.cancelPending = true
	if m.currentCancel != nil {
		m.currentCancel()
	}
	return nil
}

func (m *Monitor) execute(parent context.Context, w work) {
	ctx, cancel := context.WithTimeout(parent, 12*time.Minute)
	defer cancel()
	m.mu.Lock()
	m.currentCancel = cancel
	if m.cancelPending {
		cancel()
	}
	m.mu.Unlock()
	m.DB.Model(&dao.CrawlRun{}).Where("id = ?", w.RunID).Updates(map[string]any{"status": "running", "message": "正在检查；如需扫码/验证，请查看专用浏览器窗口"})
	if w.Kind == "login" || strings.HasPrefix(w.Kind, "login:") {
		platform := "dy"
		if strings.HasPrefix(w.Kind, "login:") {
			platform = strings.TrimPrefix(w.Kind, "login:")
		}
		var err error
		if pc, ok := m.Crawler.(interface {
			LoginPlatform(context.Context, string) error
		}); ok {
			err = pc.LoginPlatform(ctx, platform)
		} else {
			err = m.Crawler.Login(ctx)
		}
		if err == nil {
			m.DB.Model(&dao.BenchmarkAccount{}).Where("platform = ? AND enabled = ? AND last_status = ?", platform, true, "error").Update("next_check_at", time.Now().UTC())
		}
		m.finish(w.RunID, err)
		return
	}
	var a dao.BenchmarkAccount
	if err := m.DB.First(&a, w.AccountID).Error; err != nil {
		m.finish(w.RunID, err)
		return
	}
	if a.Platform == "wx" {
		m.DB.Model(&dao.CrawlRun{}).Where("id = ?", w.RunID).Update("message", "正在读取视频号作品，使用已保存的加热平台会话；历史作品分批扫描")
	}
	request := benchmark.Request{Backfill: a.Platform == "wx" && !a.HistoryComplete, Platform: a.Platform, AccountID: a.PlatformAccountID, HomepageURL: a.HomepageURL, MaxItems: a.MaxItems}
	if a.Platform == "wx" && !a.HistoryComplete {
		request.Cursor = a.HistoryCursor
		if a.HistoryEnd != nil {
			request.EndTs = a.HistoryEnd.Unix()
		}
	}
	result, err := m.Crawler.FetchPosts(ctx, request)
	result.Backfill = a.Platform == "wx" && !a.HistoryComplete
	if err == nil {
		err = m.Apply(a.ID, w.RunID, result, time.Now().UTC())
	}
	if err != nil {
		now := time.Now().UTC()
		errText := err.Error()
		delay := failureRetryDelay(errText, time.Duration(a.IntervalMinutes)*time.Minute)
		m.DB.Model(&dao.BenchmarkAccount{}).Where("id = ?", a.ID).Updates(map[string]any{"last_status": "error", "last_error": errText, "last_checked_at": now, "next_check_at": now.Add(delay)})
		m.finish(w.RunID, err)
	}
}

// networkFailureMarkers identify failures where the request never reached the platform
// (local proxy tunnel, DNS, connection timeout). They say nothing about login state.
var networkFailureMarkers = []string{"网络连接失败", "DNS解析失败", "net::ERR_", "ReadTimeout", "ConnectTimeout", "ConnectError", "Timeout 30000ms exceeded"}

const networkRetryDelay = 30 * time.Minute

// failureRetryDelay schedules the next check after a failed one. Network failures retry soon
// (never later than the normal interval) and must be checked first, because their messages
// may mention login only to say it is not the cause. Verification/login problems back off to
// at least 6 hours so a risk-control page is not hammered.
func failureRetryDelay(errText string, interval time.Duration) time.Duration {
	for _, marker := range networkFailureMarkers {
		if strings.Contains(errText, marker) {
			if interval > 0 && interval < networkRetryDelay {
				return interval
			}
			return networkRetryDelay
		}
	}
	if strings.Contains(errText, "验证") || strings.Contains(errText, "扫码") || strings.Contains(errText, "登录") || strings.Contains(errText, "风险") {
		if interval < 6*time.Hour {
			return 6 * time.Hour
		}
	}
	return interval
}

// loginExpiryNote reports the platform-set login expiry so the user can renew before it lapses.
func loginExpiryNote(expires *time.Time, now time.Time) string {
	if expires == nil || expires.IsZero() {
		return ""
	}
	local := expires.In(time.Local).Format("2006-01-02")
	if left := expires.Sub(now); left <= 7*24*time.Hour {
		if left <= 0 {
			return "；登录 Cookie 已到平台设定的有效期（" + local + "），请在「连接小红书」扫码续期"
		}
		return "；登录 Cookie 将于 " + local + " 到期，请提前在「连接小红书」扫码续期"
	}
	return "；登录 Cookie 有效期至 " + local
}

func (m *Monitor) finish(runID uint64, err error) {
	now := time.Now().UTC()
	status, msg := "success", "登录已完成"
	if err != nil {
		status = "error"
		msg = err.Error()
	}
	m.DB.Model(&dao.CrawlRun{}).Where("id = ?", runID).Updates(map[string]any{"status": status, "message": msg, "finished_at": now})
}

// Apply atomically updates videos and creates deduplicated alerts. Imported display-only samples never reach this method.
func (m *Monitor) Apply(accountID, runID uint64, result benchmark.Result, now time.Time) error {
	if len(result.Posts) == 0 {
		if result.Backfill && result.Complete {
			return m.DB.Transaction(func(tx *gorm.DB) error {
				var a dao.BenchmarkAccount
				if err := tx.First(&a, accountID).Error; err != nil {
					return err
				}
				updates := map[string]any{
					"last_status":      "success",
					"last_error":       "",
					"last_checked_at":  now,
					"next_check_at":    now.Add(time.Duration(a.IntervalMinutes) * time.Minute),
					"history_complete": true,
				}
				if err := tx.Model(&dao.BenchmarkAccount{}).Where("id = ?", accountID).Updates(updates).Error; err != nil {
					return err
				}
				return tx.Model(&dao.CrawlRun{}).Where("id = ?", runID).Updates(map[string]any{
					"status":      "success",
					"complete":    true,
					"message":     "历史作品扫描已到结尾；后续检查近期作品",
					"finished_at": now,
				}).Error
			})
		}
		return errors.New("空响应未写入：无法确认是否为正常无作品")
	}
	var autoDownloadIDs []uint64
	err := m.DB.Transaction(func(tx *gorm.DB) error {
		var a dao.BenchmarkAccount
		if err := tx.First(&a, accountID).Error; err != nil {
			return err
		}
		first := a.BaselineAt == nil
		baseline := first || result.Backfill
		count, alerts := 0, 0
		seen := map[string]bool{}
		for _, p := range result.Posts {
			if seen[p.PlatformID] {
				continue
			}
			seen[p.PlatformID] = true
			if p.PlatformID == "" || p.Likes < 0 {
				return errors.New("作品缺少有效 ID 或点赞数")
			}
			var v dao.Video
			err := tx.Where("account_id = ? AND platform_id = ?", a.ID, p.PlatformID).First(&v).Error
			fresh := errors.Is(err, gorm.ErrRecordNotFound)
			if err != nil && !fresh {
				return err
			}
			if fresh {
				v = dao.Video{AccountID: a.ID, PlatformID: p.PlatformID, FirstSeenAt: now}
				count++
			}
			if p.Likes > 10000 && v.FirstOver10kAt == nil {
				v.FirstOver10kAt = &now
				// A previous exact observation at <=10000 brackets a crossing.
				// Otherwise the actual crossing predates our first observation.
				v.AlreadyOver10k = fresh || !v.LikesExact || v.Likes > 10000
			}
			v.Title = p.Title
			v.URL = p.URL
			v.CoverURL = p.CoverURL
			v.Likes = p.Likes
			v.LikesExact = true
			v.LikesDisplay = ""
			if fresh || p.Comments > 0 {
				v.Comments = p.Comments
			}
			if fresh || p.Favorites > 0 {
				v.Favorites = p.Favorites
			}
			if fresh || p.Shares > 0 {
				v.Shares = p.Shares
			}
			if fresh || p.PublishedAt != nil {
				v.PublishedAt = p.PublishedAt
			}
			v.LastSeenAt = now
			v.Source = "douyin_api"
			if a.Platform == "wx" {
				v.Source = "wechat_promote_web"
			} else if a.Platform == "xhs" {
				v.Source = "xhs_web"
			}
			v.Hearts = p.Hearts
			v.Nonce = p.Nonce
			if err := tx.Save(&v).Error; err != nil {
				return err
			}
			hitAuto := false
			send := func(kind, title, key string) (bool, error) {
				n := dao.Notification{EventKey: key, AccountID: a.ID, VideoID: v.ID, Kind: kind, Title: title, URL: v.URL, CreatedAt: now}
				res := tx.Clauses(clause.OnConflict{DoNothing: true}).Create(&n)
				if res.Error == nil {
					alerts += int(res.RowsAffected)
				}
				return res.RowsAffected > 0, res.Error
			}
			// First import is a baseline; older videos discovered later are not reported as newly published.
			if !baseline && fresh && a.NotifyNew && a.BaselineAt != nil && ((p.PublishedAt != nil && !p.PublishedAt.Before(*a.BaselineAt)) || (a.Platform == "xhs" && p.PublishedAt == nil)) {
				newLabel := "发布了新视频："
				if a.Platform == "xhs" {
					if p.Nonce == "video" {
						newLabel = "发布了新视频笔记："
					} else {
						newLabel = "发布了新图文笔记："
					}
				}
				created, err := send("new", a.DisplayName+" "+newLabel+p.Title, fmt.Sprintf("new:%d:%s", a.ID, p.PlatformID))
				if err != nil {
					return err
				}
				hitAuto = created
			}
			if !baseline && a.NotifyThreshold && p.Likes > a.Threshold {
				threshMsg := fmt.Sprintf("%s 视频点赞超过 %d：%s", a.DisplayName, a.Threshold, p.Title)
				if a.Platform == "wx" {
					threshMsg = fmt.Sprintf("%s 视频大拇指超过 %d：%s", a.DisplayName, a.Threshold, p.Title)
				} else if a.Platform == "xhs" {
					noteKind := "图文笔记"
					if p.Nonce == "video" {
						noteKind = "视频笔记"
					}
					threshMsg = fmt.Sprintf("%s %s点赞超过 %d：%s", a.DisplayName, noteKind, a.Threshold, p.Title)
				}
				created, err := send("threshold", threshMsg, fmt.Sprintf("threshold:%d:%s:%d", a.ID, p.PlatformID, a.Threshold))
				if err != nil {
					return err
				}
				hitAuto = hitAuto || created
			}
			if a.AutoDownload && hitAuto {
				autoDownloadIDs = append(autoDownloadIDs, v.ID)
			}
			// Remember baseline hits without notifying, so later refreshes don't announce existing hits.
			if baseline && p.Likes > a.Threshold {
				key := fmt.Sprintf("threshold:%d:%s:%d", a.ID, p.PlatformID, a.Threshold)
				n := dao.Notification{EventKey: key, AccountID: a.ID, VideoID: v.ID, Kind: "baseline", Read: true, Title: "历史基线", URL: v.URL, CreatedAt: now}
				if err := tx.Clauses(clause.OnConflict{DoNothing: true}).Create(&n).Error; err != nil {
					return err
				}
			}
		}
		updates := map[string]any{"last_status": "success", "last_error": "", "last_checked_at": now, "next_check_at": now.Add(time.Duration(a.IntervalMinutes) * time.Minute)}
		if first {
			updates["baseline_at"] = now
		}
		if result.Backfill {
			updates["history_cursor"] = result.NextCursor
			updates["history_end"] = result.RangeEnd
			updates["history_complete"] = result.Complete
			if !result.Complete {
				if result.NextCursor == "" {
					return errors.New("历史扫描未完成且缺少续页游标")
				}
				updates["next_check_at"] = now.Add(30 * time.Second)
			}
		}
		if err := tx.Model(&a).Updates(updates).Error; err != nil {
			return err
		}
		unit := "条视频（指标：点赞）"
		if a.Platform == "wx" {
			unit = "条视频（指标：大拇指）"
		} else if a.Platform == "xhs" {
			unit = "篇图文/视频笔记（指标：点赞/收藏）"
		}
		message := fmt.Sprintf("已检查 %d %s，新增收录 %d 条，提醒 %d 条", len(seen), unit, count, alerts)
		if baseline {
			message += "；历史基线批次，不推送历史视频"
			if result.Backfill && !result.Complete {
				message += "；30 秒后继续扫描更早的历史作品"
			}
		}
		if !result.Complete {
			message += "；仅覆盖本次扫描范围"
		}
		if a.Platform == "xhs" {
			message += loginExpiryNote(result.LoginExpiresAt, now)
		}
		return tx.Model(&dao.CrawlRun{}).Where("id = ?", runID).Updates(map[string]any{"status": "success", "scanned": len(seen), "new_count": count, "alert_count": alerts, "complete": result.Complete, "stop_reason": result.StopReason, "message": message, "finished_at": now}).Error
	})
	if err == nil {
		m.dispatchAutoDownloads(runID, autoDownloadIDs)
	}
	return err
}

// dispatchAutoDownloads runs only after the collection transaction commits.
// One dispatcher is shared by all monitor runs so a burst of alerts cannot
// race for the download service's single worker.
func (m *Monitor) dispatchAutoDownloads(runID uint64, videoIDs []uint64) {
	if m.AutoDownload == nil || len(videoIDs) == 0 {
		return
	}
	ids := append([]uint64(nil), videoIDs...)
	go func() {
		m.autoDownloadMu.Lock()
		defer m.autoDownloadMu.Unlock()

		succeeded := 0
		failed := make([]string, 0)
		for _, videoID := range ids {
			if err := m.AutoDownload(videoID); err != nil {
				if len(failed) < 3 {
					failed = append(failed, fmt.Sprintf("视频%d：%v", videoID, err))
				}
				continue
			}
			succeeded++
		}
		summary := fmt.Sprintf("；自动下载成功 %d 条", succeeded)
		failedCount := len(ids) - succeeded
		if failedCount > 0 {
			summary += fmt.Sprintf("，失败 %d 条", failedCount)
			if len(failed) > 0 {
				summary += "（" + strings.Join(failed, "；") + "）"
			}
		}
		var run dao.CrawlRun
		if m.DB.First(&run, runID).Error == nil {
			m.DB.Model(&run).Update("message", run.Message+summary)
		}
	}()
}
