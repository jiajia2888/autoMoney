package web

import (
	"errors"
	"net"
	"net/http"
	"net/url"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"automoney/base"
	"automoney/dao"
	"automoney/service/download"
	"automoney/service/monitor"
	"automoney/service/wechat"
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
)

func ok(c *gin.Context, data any) {
	c.JSON(http.StatusOK, base.APIResponse{Code: 0, Message: "ok", Data: data})
}
func fail(c *gin.Context, status int, msg string) {
	c.JSON(status, base.APIResponse{Code: status, Message: msg})
}
func id(c *gin.Context) (uint64, bool) {
	n, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil || n == 0 {
		fail(c, 400, "无效 ID")
		return 0, false
	}
	return n, true
}

func NewRouter(db *gorm.DB, pagesDir string, monitors ...*monitor.Monitor) *gin.Engine {
	return NewRouterWithDownloads(db, pagesDir, nil, monitors...)
}

func NewRouterWithDownloads(db *gorm.DB, pagesDir string, downloads *download.Service, monitors ...*monitor.Monitor) *gin.Engine {
	var m *monitor.Monitor
	if len(monitors) > 0 {
		m = monitors[0]
	}
	r := gin.New()
	r.Use(gin.Logger(), gin.Recovery())
	// Local personal app: mutations from other origins are rejected; only loopback listening is allowed by main.
	r.Use(func(c *gin.Context) {
		host := c.Request.Host
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
		if host != "localhost" {
			ip := net.ParseIP(host)
			if ip == nil || !ip.IsLoopback() {
				fail(c, 403, "本地版仅接受本机访问")
				c.Abort()
				return
			}
		}
		c.Header("X-Content-Type-Options", "nosniff")
		c.Header("X-Frame-Options", "DENY")
		limit := int64(1 << 20)
		if c.Request.Method == "POST" && c.FullPath() == "/api/v1/production/ips/:id/images" {
			limit = 13 << 20
		}
		// Local video upload has no shared middleware cap; each handler streams or
		// validates its own input. Voice cloning is explicitly capped at 500 MiB
		// plus multipart overhead before ParseMultipartForm can spool it to disk.
		bigUpload := c.Request.Method == "POST" && (c.FullPath() == "/api/v1/production/ips/:id/slices/upload" || c.FullPath() == "/api/v1/kaipai/sources/upload")
		if c.Request.Method == "POST" && c.FullPath() == "/api/v1/production/ips/:id/voice-clones" {
			limit = 501 << 20
		}
		if c.Request.Method == "POST" && c.FullPath() == "/api/v1/kaipai/bgm" {
			limit = 51 << 20
		}
		if !bigUpload {
			c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, limit)
		}
		if c.Request.Method != "GET" && c.Request.Method != "HEAD" && c.Request.Method != "OPTIONS" {
			if origin := c.GetHeader("Origin"); origin != "" {
				u, err := url.Parse(origin)
				if err != nil || u.Host != c.Request.Host {
					fail(c, 403, "请求来源不匹配")
					c.Abort()
					return
				}
			}
			if c.GetHeader("Sec-Fetch-Site") == "cross-site" {
				fail(c, 403, "不接受跨站写入")
				c.Abort()
				return
			}
		}
		c.Next()
	})
	r.GET("/healthz", func(c *gin.Context) { ok(c, gin.H{"service": "autoMoney"}) })
	RegisterLocalAIRoutes(r)
	r.GET("/api/v1/status", func(c *gin.Context) {
		busy := false
		if m != nil {
			busy = m.Busy()
		}
		ok(c, gin.H{"database_configured": db != nil, "benchmark_crawler": "python_expert_adapter", "busy": busy, "local_only": true})
	})
	r.GET("/", func(c *gin.Context) {
		c.Header("Cache-Control", "no-cache")
		c.File(filepath.Join(pagesDir, "index.html"))
	})
	r.Static("/assets", filepath.Join(pagesDir, "assets"))
	api := r.Group("/api/v1")
	api.Use(func(c *gin.Context) {
		if db == nil || m == nil {
			fail(c, 503, "监控服务未初始化")
			c.Abort()
			return
		}
		c.Next()
	})
	api.GET("/accounts", func(c *gin.Context) {
		var rows []dao.BenchmarkAccount
		if err := platformQuery(db.Model(&dao.BenchmarkAccount{}), c, true).Order("id ASC").Find(&rows).Error; err != nil {
			fail(c, 500, "读取账号失败")
			return
		}
		ok(c, rows)
	})
	api.POST("/accounts", func(c *gin.Context) {
		var in monitor.AccountInput
		if err := c.ShouldBindJSON(&in); err != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		if err := in.Validate(); err != nil {
			fail(c, 400, err.Error())
			return
		}
		platform := c.DefaultQuery("platform", "dy")
		var sec, xhsHomepage string
		var err error
		if platform == "wx" {
			sec = strings.TrimSpace(in.Input)
			if !wechat.ValidFinderID(sec) {
				err = errors.New("请先搜索并选择视频号作者")
			}
		} else if platform == "dy" {
			sec, err = monitor.Normalize(in.Input)
		} else if platform == "xhs" {
			sec, xhsHomepage, err = m.ResolveXhs(c.Request.Context(), in.Input)
		} else {
			err = errors.New("无效平台")
		}
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		a := dao.BenchmarkAccount{Platform: platform, PlatformAccountID: sec, HomepageURL: "https://www.douyin.com/user/" + sec, DisplayName: strings.TrimSpace(in.DisplayName), IPID: in.IPID, AutoDownload: in.AutoDownload, Enabled: in.Enabled, IntervalMinutes: in.IntervalMinutes, Threshold: in.Threshold, MaxItems: in.MaxItems, NotifyNew: in.NotifyNew, NotifyThreshold: in.NotifyThreshold, NextCheckAt: time.Now().UTC(), LastStatus: "pending"}
		if platform == "wx" {
			a.HomepageURL = ""
			a.Threshold = 10000
		} else if platform == "xhs" {
			if xhsHomepage != "" {
				a.HomepageURL = xhsHomepage
			} else {
				a.HomepageURL = monitor.NormalizeXhsHomepage(in.Input, sec)
			}
		}
		if sec == monitor.KnownID {
			a.DouyinNumber = "80185543890"
		}
		var existing dao.BenchmarkAccount
		if db.Where("platform_account_id = ?", sec).First(&existing).Error == nil {
			fail(c, 409, "该账号已在监控列表中")
			return
		}
		if err := db.Create(&a).Error; err != nil {
			fail(c, 500, "保存账号失败")
			return
		}
		ok(c, a)
	})
	api.PATCH("/accounts/:id", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		var a dao.BenchmarkAccount
		if db.First(&a, n).Error != nil {
			fail(c, 404, "账号不存在")
			return
		}
		var in monitor.AccountInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		if err := in.Validate(); err != nil {
			fail(c, 400, err.Error())
			return
		}
		prevInterval := a.IntervalMinutes
		a.DisplayName = strings.TrimSpace(in.DisplayName)
		a.IPID = in.IPID
		a.AutoDownload = in.AutoDownload
		a.Enabled = in.Enabled
		a.IntervalMinutes = in.IntervalMinutes
		a.Threshold = in.Threshold
		if a.Platform == "wx" {
			a.Threshold = 10000
		}
		a.MaxItems = in.MaxItems
		a.NotifyNew = in.NotifyNew
		a.NotifyThreshold = in.NotifyThreshold
		if prevInterval != a.IntervalMinutes || a.NextCheckAt.IsZero() {
			a.NextCheckAt = time.Now().UTC().Add(time.Duration(a.IntervalMinutes) * time.Minute)
		}
		if err := db.Save(&a).Error; err != nil {
			fail(c, 500, "保存规则失败")
			return
		}
		ok(c, a)
	})
	api.DELETE("/accounts/:id", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		if m.Busy() {
			fail(c, 409, "任务执行中，请结束后再删除账号")
			return
		}
		var extracting int64
		if db.Model(&dao.VideoTranscript{}).Where("account_id = ? AND status IN ?", n, []string{"queued", "running"}).Count(&extracting).Error != nil || extracting > 0 {
			fail(c, 409, "该账号有文案提取任务，请结束后再删除")
			return
		}
		err := db.Transaction(func(tx *gorm.DB) error {
			var a dao.BenchmarkAccount
			if err := tx.First(&a, n).Error; err != nil {
				return err
			}
			if e := tx.Where("video_id IN (SELECT id FROM videos WHERE account_id = ?)", n).Delete(&dao.CartEntry{}).Error; e != nil {
				return e
			}
			for _, model := range []any{&dao.Video{}, &dao.Notification{}, &dao.CrawlRun{}, &dao.VideoTranscript{}} {
				if err := tx.Where("account_id = ?", n).Delete(model).Error; err != nil {
					return err
				}
			}
			return tx.Delete(&a).Error
		})
		if err != nil {
			fail(c, 404, "删除失败或账号不存在")
			return
		}
		ok(c, gin.H{"deleted": true})
	})
	api.POST("/accounts/:id/check", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		run, err := m.Enqueue(n, "collect")
		if err != nil {
			status := 409
			if errors.Is(err, gorm.ErrRecordNotFound) {
				status = 404
			}
			fail(c, status, err.Error())
			return
		}
		ok(c, run)
	})
	api.POST("/collector/login", func(c *gin.Context) {
		action := "login"
		if c.Query("platform") == "xhs" {
			action = "login:xhs"
		}
		run, err := m.Enqueue(0, action)
		if err != nil {
			fail(c, 409, err.Error())
			return
		}
		ok(c, run)
	})
	api.GET("/videos", func(c *gin.Context) {
		q := platformQuery(db.Model(&dao.Video{}), c, false)
		if c.Query("platform") == "wx" && c.Query("download_status") == "downloaded" {
			q = db.Model(&dao.Video{}).Where("(account_id IN (SELECT id FROM benchmark_accounts WHERE platform = ?) OR (source = ? AND account_id IN (SELECT id FROM benchmark_accounts WHERE platform = ?)))", "wx", "wx_search_import", "local")
		}
		if status := c.Query("download_status"); status != "" {
			if status != "downloaded" && status != "not_downloaded" {
				fail(c, 400, "下载状态筛选无效")
				return
			}
			if downloads == nil {
				fail(c, 503, "本地下载状态服务未接入")
				return
			}
			ids, err := downloads.DownloadedIDs(c.Request.Context())
			if err != nil {
				fail(c, 500, "读取本地下载状态失败")
				return
			}
			if len(ids) == 0 {
				if status == "downloaded" {
					q = q.Where("1 = 0")
				}
			} else if status == "downloaded" {
				q = q.Where("id IN ?", ids)
			} else {
				q = q.Where("id NOT IN ?", ids)
			}
		}
		if v := c.Query("account_id"); v != "" {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				fail(c, 400, "账号筛选无效")
				return
			}
			q = q.Where("account_id = ?", n)
		}
		if v := c.Query("ip_id"); v != "" {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				fail(c, 400, "IP筛选无效")
				return
			}
			q = q.Where("account_id IN (SELECT id FROM benchmark_accounts WHERE ip_id = ?)", n)
		}
		if v := c.Query("cart_ip_id"); v != "" {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				fail(c, 400, "片源IP筛选无效")
				return
			}
			q = q.Where("COALESCE((SELECT ip_id FROM cart_entries WHERE video_id = videos.id), (SELECT ip_id FROM benchmark_accounts WHERE id = videos.account_id), 0) = ?", n)
		}
		if v := c.Query("min_likes"); v != "" {
			n, err := strconv.ParseInt(v, 10, 64)
			if err != nil || n < 0 {
				fail(c, 400, "点赞条件无效")
				return
			}
			q = q.Where("likes > ?", n)
		}
		if c.Query("exact_only") == "true" {
			q = q.Where("likes_exact = ?", true)
		}
		if c.Query("over_10k") == "true" {
			q = q.Where("(first_over_10k_at IS NOT NULL OR likes > ?)", 10000)
		}
		shanghai := time.FixedZone("Asia/Shanghai", 8*60*60)
		var dateFrom, dateTo time.Time
		for _, filter := range []struct{ key, operator string }{{"over_date_from", ">="}, {"over_date_to", "<"}} {
			if value := c.Query(filter.key); value != "" {
				d, err := time.ParseInLocation("2006-01-02", value, shanghai)
				if err != nil {
					fail(c, 400, "发现日期格式应为 YYYY-MM-DD")
					return
				}
				if filter.key == "over_date_from" {
					dateFrom = d
				} else {
					dateTo = d
					d = d.AddDate(0, 0, 1)
				}
				q = q.Where("first_over_10k_at "+filter.operator+" ?", d.UTC())
			}
		}
		if !dateFrom.IsZero() && !dateTo.IsZero() && dateFrom.After(dateTo) {
			fail(c, 400, "开始日期不能晚于结束日期")
			return
		}
		if c.Query("cohort") == "new" {
			q = q.Where("published_at >= (SELECT baseline_at FROM benchmark_accounts WHERE benchmark_accounts.id = videos.account_id)")
		}
		if c.Query("cohort") == "historical" {
			q = q.Where("published_at < (SELECT baseline_at FROM benchmark_accounts WHERE benchmark_accounts.id = videos.account_id)")
		}
		for _, filter := range []struct{ key, op string }{{"published_from", ">="}, {"published_to", "<"}} {
			if value := c.Query(filter.key); value != "" {
				d, err := time.ParseInLocation("2006-01-02", value, shanghai)
				if err != nil {
					fail(c, 400, "发布日期格式应为 YYYY-MM-DD")
					return
				}
				if filter.key == "published_to" {
					d = d.AddDate(0, 0, 1)
				}
				q = q.Where("published_at "+filter.op+" ?", d.UTC())
			}
		}
		if v := c.Query("q"); v != "" {
			q = q.Where("title LIKE ?", "%"+v+"%")
		}
		var total int64
		if q.Count(&total).Error != nil {
			fail(c, 500, "统计视频失败")
			return
		}
		page, _ := strconv.Atoi(c.DefaultQuery("page", "1"))
		if page < 1 {
			page = 1
		}
		if page > 100000 {
			page = 100000
		}
		order := "likes DESC, id DESC"
		if c.Query("sort") == "newest" {
			order = "published_at DESC, id DESC"
		}
		if c.Query("sort") == "seen" {
			order = "first_seen_at DESC, id DESC"
		}
		if c.Query("sort") == "over_date" {
			order = "first_over_10k_at IS NULL ASC, first_over_10k_at DESC, id DESC"
		}
		var rows []dao.Video
		query := q.Order(order)
		showAll := c.Query("all") == "true"
		if showAll {
			page = 1
		} else {
			query = query.Limit(24).Offset((page - 1) * 24)
		}
		if query.Find(&rows).Error != nil {
			fail(c, 500, "读取视频失败")
			return
		}
		pageSize := 24
		if showAll {
			pageSize = len(rows)
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": pageSize, "all": showAll})
	})
	api.GET("/notifications", func(c *gin.Context) {
		var rows []dao.Notification
		q := platformQuery(db.Model(&dao.Notification{}), c, false).Where("kind <> ?", "baseline")
		var from, to time.Time
		zone := time.FixedZone("Asia/Shanghai", 8*60*60)
		for _, f := range []struct{ key, op string }{{"date_from", ">="}, {"date_to", "<"}} {
			if value := c.Query(f.key); value != "" {
				d, err := time.ParseInLocation("2006-01-02", value, zone)
				if err != nil {
					fail(c, 400, "提醒日期格式应为 YYYY-MM-DD")
					return
				}
				if f.key == "date_from" {
					from = d
				} else {
					to = d
					d = d.AddDate(0, 0, 1)
				}
				q = q.Where("created_at "+f.op+" ?", d.UTC())
			}
		}
		if !from.IsZero() && !to.IsZero() && from.After(to) {
			fail(c, 400, "开始日期不能晚于结束日期")
			return
		}
		if v := c.Query("account_id"); v != "" {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				fail(c, 400, "账号筛选无效")
				return
			}
			q = q.Where("account_id = ?", n)
		}
		if v := c.Query("ip_id"); v != "" {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				fail(c, 400, "IP筛选无效")
				return
			}
			q = q.Where("account_id IN (SELECT id FROM benchmark_accounts WHERE ip_id = ?)", n)
		}

		if k := c.Query("kind"); k == "threshold" || k == "new" {
			q = q.Where("kind = ?", k)
		}
		if c.Query("unread") == "true" {
			q = q.Where("read = ?", false)
		}
		if q.Order("id DESC").Limit(100).Find(&rows).Error != nil {
			fail(c, 500, "读取提醒失败")
			return
		}
		if len(rows) > 0 {
			var accs []dao.BenchmarkAccount
			db.Find(&accs)
			accMap := map[uint64]dao.BenchmarkAccount{}
			for _, a := range accs {
				accMap[a.ID] = a
			}
			vids := make([]uint64, 0, len(rows))
			for _, r := range rows {
				if r.VideoID > 0 {
					vids = append(vids, r.VideoID)
				}
			}
			vidMap := map[uint64]dao.Video{}
			if len(vids) > 0 {
				var vs []dao.Video
				db.Select("id, nonce, likes, published_at").Where("id IN ?", vids).Find(&vs)
				for _, v := range vs {
					vidMap[v.ID] = v
				}
			}
			for i := range rows {
				if a, ok := accMap[rows[i].AccountID]; ok {
					rows[i].Platform = a.Platform
					rows[i].AccountName = a.DisplayName
					rows[i].AccountInterval = a.IntervalMinutes
					rows[i].AccountLastCheckedAt = a.LastCheckedAt
					next := a.NextCheckAt
					rows[i].AccountNextCheckAt = &next
				}
				if v, ok := vidMap[rows[i].VideoID]; ok {
					rows[i].VideoNonce = v.Nonce
					rows[i].VideoLikes = v.Likes
					rows[i].VideoPublishedAt = v.PublishedAt
				}
			}
		}
		ok(c, rows)
	})
	api.POST("/notifications/read", func(c *gin.Context) {
		if platformQuery(db.Model(&dao.Notification{}), c, false).Where("read = ?", false).Update("read", true).Error != nil {
			fail(c, 500, "更新失败")
			return
		}
		ok(c, gin.H{"read": true})
	})
	api.POST("/runs/:id/cancel", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		if err := m.Cancel(n); err != nil {
			fail(c, 409, err.Error())
			return
		}
		ok(c, gin.H{"cancel_requested": true})
	})

	api.GET("/runs", func(c *gin.Context) {
		var rows []dao.CrawlRun
		if platformQuery(db.Model(&dao.CrawlRun{}), c, false).Order("id DESC").Limit(100).Find(&rows).Error != nil {
			fail(c, 500, "读取任务失败")
			return
		}
		if len(rows) > 0 {
			var accs []dao.BenchmarkAccount
			db.Find(&accs)
			accMap := map[uint64]dao.BenchmarkAccount{}
			for _, a := range accs {
				accMap[a.ID] = a
			}
			for i := range rows {
				if a, ok := accMap[rows[i].AccountID]; ok {
					rows[i].Platform = a.Platform
					rows[i].AccountName = a.DisplayName
				} else if rows[i].Kind == "login:xhs" {
					rows[i].Platform = "xhs"
					rows[i].AccountName = "连接小红书"
				} else if rows[i].Kind == "login" {
					rows[i].Platform = "dy"
					rows[i].AccountName = "连接抖音"
				}
			}
		}
		ok(c, rows)
	})
	api.GET("/overview", func(c *gin.Context) {
		counts := map[string]int64{}
		for name, model := range map[string]any{"accounts": &dao.BenchmarkAccount{}, "videos": &dao.Video{}, "alerts": &dao.Notification{}} {
			q := platformQuery(db.Model(model), c, name == "accounts")
			if name == "alerts" {
				q = q.Where("kind <> ? AND read = ?", "baseline", false)
			}
			var n int64
			if q.Count(&n).Error != nil {
				fail(c, 500, "统计失败")
				return
			}
			counts[name] = n
		}
		var enabled int64
		platformQuery(db.Model(&dao.BenchmarkAccount{}), c, true).Where("enabled = ?", true).Count(&enabled)
		counts["enabled"] = enabled
		var hits int64
		platformQuery(db.Model(&dao.Video{}), c, false).Where("likes > ?", 10000).Count(&hits)
		counts["hits"] = hits
		ok(c, counts)
	})
	api.GET("/monitor/schedule", func(c *gin.Context) {
		var accs []dao.BenchmarkAccount
		if db.Order("platform ASC, id ASC").Find(&accs).Error != nil {
			fail(c, 500, "读取监控时间配置失败")
			return
		}
		var lastChecked, nextCheck *time.Time
		for i := range accs {
			a := &accs[i]
			if a.LastCheckedAt != nil && (lastChecked == nil || a.LastCheckedAt.After(*lastChecked)) {
				t := *a.LastCheckedAt
				lastChecked = &t
			}
			if a.Enabled && (nextCheck == nil || a.NextCheckAt.Before(*nextCheck)) {
				t := a.NextCheckAt
				nextCheck = &t
			}
		}
		sched := m.GetSchedule()
		ok(c, gin.H{
			"interval_minutes": sched.IntervalMinutes,
			"window_start":     sched.WindowStart,
			"window_end":       sched.WindowEnd,
			"in_window":        m.InScheduleWindow(time.Now()),
			"last_checked_at":  lastChecked,
			"next_check_at":    nextCheck,
			"accounts":         accs,
		})
	})
	api.PUT("/monitor/schedule", func(c *gin.Context) {
		var in struct {
			Scope            string          `json:"scope"`
			IntervalMinutes  int             `json:"interval_minutes"`
			WindowStart      string          `json:"window_start"`
			WindowEnd        string          `json:"window_end"`
			AccountIntervals map[string]int  `json:"account_intervals"`
			AccountEnabled   map[string]bool `json:"account_enabled"`
			NotifyOnlyHits   *bool           `json:"notify_only_hits"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		if in.WindowStart == "" {
			in.WindowStart = "00:00"
		}
		if in.WindowEnd == "" {
			in.WindowEnd = "23:59"
		}
		if in.IntervalMinutes == 0 {
			in.IntervalMinutes = m.GetSchedule().IntervalMinutes
		}
		sched := monitor.ScheduleConfig{
			IntervalMinutes: in.IntervalMinutes,
			WindowStart:     strings.TrimSpace(in.WindowStart),
			WindowEnd:       strings.TrimSpace(in.WindowEnd),
		}
		if err := sched.Validate(); err != nil {
			fail(c, 400, err.Error())
			return
		}
		if err := m.SaveSchedule(sched); err != nil {
			fail(c, 500, "保存监控时段失败")
			return
		}
		var accs []dao.BenchmarkAccount
		if db.Find(&accs).Error != nil {
			fail(c, 500, "读取账号失败")
			return
		}
		now := time.Now().UTC()
		updated := 0
		for _, a := range accs {
			changed := false
			targetInterval := a.IntervalMinutes
			if in.Scope == "all" || (in.Scope != "" && in.Scope != "custom" && a.Platform == in.Scope) {
				targetInterval = sched.IntervalMinutes
				changed = true
			}
			idKey := strconv.FormatUint(a.ID, 10)
			if customInt, ok := in.AccountIntervals[idKey]; ok {
				if customInt < 5 || customInt > 10080 {
					fail(c, 400, "单个账号检查间隔需为 5 至 10080 分钟")
					return
				}
				targetInterval = customInt
				changed = true
			}
			if en, ok := in.AccountEnabled[idKey]; ok && en != a.Enabled {
				a.Enabled = en
				changed = true
			}
			if in.NotifyOnlyHits != nil && (in.Scope == "all" || a.Platform == in.Scope || in.Scope == "custom") {
				wantNew := !*in.NotifyOnlyHits
				if a.NotifyNew != wantNew || !a.NotifyThreshold {
					a.NotifyNew = wantNew
					a.NotifyThreshold = true
					changed = true
				}
			}
			if changed {
				a.IntervalMinutes = targetInterval
				if a.LastCheckedAt != nil {
					next := a.LastCheckedAt.Add(time.Duration(targetInterval) * time.Minute)
					if next.Before(now) {
						next = now.Add(30 * time.Second)
					}
					a.NextCheckAt = next
				} else {
					a.NextCheckAt = now.Add(time.Duration(targetInterval) * time.Minute)
				}
				if db.Save(&a).Error == nil {
					updated++
				}
			}
		}
		ok(c, gin.H{"updated": updated, "schedule": sched})
	})
	r.NoRoute(func(c *gin.Context) { fail(c, 404, "route not found") })
	return r
}

// Optional platform filters preserve older clients while preventing mixed UI data.
func platformQuery(q *gorm.DB, c *gin.Context, account bool) *gorm.DB {
	p := c.Query("platform")
	if p == "" || p == "all" {
		return q
	}
	if account {
		return q.Where("platform = ?", p)
	}
	return q.Where("account_id IN (?)", q.Session(&gorm.Session{NewDB: true}).Model(&dao.BenchmarkAccount{}).Select("id").Where("platform = ?", p))
}
