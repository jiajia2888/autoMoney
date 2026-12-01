package web

import (
	"automoney/dao"
	"automoney/service/download"
	"automoney/service/frames"
	"automoney/service/production"
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"time"
)

func RegisterFrameRoutes(r *gin.Engine, db *gorm.DB, s *frames.Service) {
	group := r.Group("/api/v1/videos/:id/frames")
	group.Use(func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			c.Abort()
			return
		}
		var v dao.Video
		if db.First(&v, n).Error != nil {
			fail(c, 404, "视频不存在")
			c.Abort()
			return
		}
		o := frames.Options{Mode: c.DefaultQuery("mode", "count")}
		var err error
		if c.Query("count") != "" {
			o.Count, err = strconv.Atoi(c.Query("count"))
			if err != nil {
				fail(c, 400, "无效数量")
				c.Abort()
				return
			}
		}
		if c.Query("interval") != "" {
			o.Interval, err = strconv.ParseFloat(c.Query("interval"), 64)
			if err != nil {
				fail(c, 400, "无效间隔")
				c.Abort()
				return
			}
		}
		o, err = frames.Normalize(o)
		if err != nil {
			fail(c, 400, err.Error())
			c.Abort()
			return
		}
		c.Set("frameOptions", o)
		c.Header("Cache-Control", "no-store")
	})
	group.GET("", func(c *gin.Context) { n, _ := id(c); ok(c, s.Get(n, c.MustGet("frameOptions").(frames.Options))) })
	group.POST("", func(c *gin.Context) {
		n, _ := id(c)
		j, e := s.Start(n, c.MustGet("frameOptions").(frames.Options))
		if e != nil {
			status := 400
			if errors.Is(e, frames.ErrBusy) {
				status = 409
			}
			fail(c, status, e.Error())
			return
		}
		ok(c, j)
	})
	group.POST("/cancel", func(c *gin.Context) {
		n, _ := id(c)
		s.Cancel(n)
		ok(c, s.Get(n, c.MustGet("frameOptions").(frames.Options)))
	})
	group.GET("/images/:frame", func(c *gin.Context) {
		n, _ := id(c)
		index, e := strconv.Atoi(c.Param("frame"))
		if e != nil {
			fail(c, 400, "无效帧序号")
			return
		}
		p, e := s.Image(n, index, c.MustGet("frameOptions").(frames.Options))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.Header("Content-Type", "image/jpeg")
		c.File(p)
	})
	group.GET("/archive", func(c *gin.Context) {
		n, _ := id(c)
		p, e := s.Archive(n, c.MustGet("frameOptions").(frames.Options))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		c.FileAttachment(p, fmt.Sprintf("video-%d-frames.zip", n))
	})
	group.POST("/ensure20", func(c *gin.Context) {
		n, _ := id(c)
		ok(c, s.EnsurePipelineSlice(n, true))
	})
	group.GET("/workbuddy", func(c *gin.Context) {
		n, _ := id(c)
		ok(c, s.GetPick(n))
	})
	group.POST("/workbuddy", func(c *gin.Context) {
		n, _ := id(c)
		var in struct {
			Force bool `json:"force"`
		}
		_ = c.ShouldBindJSON(&in)
		j, err := s.PickTop3(n, in.Force)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, j)
	})
	group.PUT("/workbuddy", func(c *gin.Context) {
		n, _ := id(c)
		var in struct {
			Indices []int `json:"indices"`
		}
		if c.ShouldBindJSON(&in) != nil || len(in.Indices) == 0 {
			fail(c, 400, "请提供精选切片序号")
			return
		}
		j, err := s.SaveCustomPick(n, in.Indices)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, j)
	})
}

type PipelineSliceVideo struct {
	ID          uint64         `json:"id"`
	Title       string         `json:"title"`
	Platform    string         `json:"platform"`
	AccountID   uint64         `json:"account_id"`
	AccountName string         `json:"account_name"`
	LikeCount   int64          `json:"like_count"`
	PublishedAt *time.Time     `json:"published_at"`
	IPID        uint64         `json:"ip_id"`
	IPName      string         `json:"ip_name"`
	PreviewURL  string         `json:"preview_url"`
	Slice       frames.Job     `json:"slice"`
	Pick        frames.PickJob `json:"pick"`
}

type PipelineSliceGroup struct {
	IPID        uint64               `json:"ip_id"`
	IPName      string               `json:"ip_name"`
	TotalCount  int                  `json:"total_count"`
	SlicedCount int                  `json:"sliced_count"`
	PickedCount int                  `json:"picked_count"`
	Videos      []PipelineSliceVideo `json:"videos"`
}

func RegisterPipelineSliceRoutes(r *gin.Engine, db *gorm.DB, s *frames.Service, downloads *download.Service, prod *production.Service) {
	if db == nil || s == nil || downloads == nil {
		return
	}
	r.GET("/api/v1/production/slices", func(c *gin.Context) {
		c.Header("Cache-Control", "no-store")
		downloadedIDs, err := downloads.DownloadedIDs(c.Request.Context())
		if err != nil {
			fail(c, 500, "读取已下载视频列表失败")
			return
		}
		if len(downloadedIDs) == 0 {
			ok(c, gin.H{"groups": []PipelineSliceGroup{}, "total_videos": 0, "sliced_videos": 0, "picked_videos": 0})
			return
		}
		currentIP, _ := strconv.ParseUint(c.Query("ip_id"), 10, 64)
		autoSlice := c.DefaultQuery("auto_slice", "1") != "0"

		var rows []sliceRow
		err = db.Table("videos AS v").
			Select("v.id, v.title, a.platform, v.account_id, a.display_name AS account_name, v.likes AS like_count, v.published_at, COALESCE(NULLIF(c.ip_id, 0), a.ip_id, 0) AS ip_id, COALESCE(p.name, '') AS ip_name").
			Joins("JOIN benchmark_accounts AS a ON a.id = v.account_id").
			Joins("LEFT JOIN cart_entries AS c ON c.video_id = v.id").
			Joins("LEFT JOIN production_ips AS p ON p.id = COALESCE(NULLIF(c.ip_id, 0), a.ip_id, 0)").
			Where("v.id IN ?", downloadedIDs).
			Order("COALESCE(v.published_at, v.first_seen_at) DESC, v.id DESC").
			Scan(&rows).Error
		if err != nil {
			fail(c, 500, "读取已下载视频详情失败")
			return
		}

		if c.Query("scope") == "pipeline" && prod != nil && prod.Pipeline != nil {
			rows, err = pipelineRows(db, s, prod.Pipeline, rows)
			if err != nil {
				fail(c, 500, err.Error())
				return
			}
		}

		groupMap := map[uint64]*PipelineSliceGroup{}
		var priorityPending []uint64
		var otherPending []uint64
		totalVideos := 0
		slicedVideos := 0
		pickedVideos := 0

		for _, r := range rows {
			totalVideos++
			ipName := strings.TrimSpace(r.IPName)
			if r.IPID == 0 || ipName == "" {
				r.IPID = 0
				ipName = "未关联IP"
			}
			sliceJob := s.GetPipelineSlice(r.ID)
			if sliceJob.Status == "not_started" && autoSlice {
				if currentIP > 0 && r.IPID == currentIP {
					priorityPending = append(priorityPending, r.ID)
				} else {
					otherPending = append(otherPending, r.ID)
				}
				sliceJob = frames.Job{Status: "running"}
			}
			if sliceJob.Status == "success" {
				slicedVideos++
			}
			pickJob := s.GetPick(r.ID)
			if pickJob.Status == "success" {
				pickedVideos++
			}
			g, exists := groupMap[r.IPID]
			if !exists {
				g = &PipelineSliceGroup{
					IPID:   r.IPID,
					IPName: ipName,
					Videos: []PipelineSliceVideo{},
				}
				groupMap[r.IPID] = g
			}
			g.TotalCount++
			if sliceJob.Status == "success" {
				g.SlicedCount++
			}
			if pickJob.Status == "success" {
				g.PickedCount++
			}
			g.Videos = append(g.Videos, PipelineSliceVideo{
				ID:          r.ID,
				Title:       r.Title,
				Platform:    r.Platform,
				AccountID:   r.AccountID,
				AccountName: r.AccountName,
				LikeCount:   r.LikeCount,
				PublishedAt: r.PublishedAt,
				IPID:        r.IPID,
				IPName:      ipName,
				PreviewURL:  fmt.Sprintf("/api/v1/videos/%d/media/poster", r.ID),
				Slice:       sliceJob,
				Pick:        pickJob,
			})
		}

		if autoSlice && (len(priorityPending) > 0 || len(otherPending) > 0) {
			s.QueuePipelineSlices(append(priorityPending, otherPending...))
		}

		groups := make([]PipelineSliceGroup, 0, len(groupMap))
		for _, g := range groupMap {
			groups = append(groups, *g)
		}
		sort.Slice(groups, func(i, j int) bool {
			a, b := groups[i], groups[j]
			if currentIP > 0 {
				if a.IPID == currentIP && b.IPID != currentIP {
					return true
				}
				if b.IPID == currentIP && a.IPID != currentIP {
					return false
				}
			}
			if (a.IPID == 0) != (b.IPID == 0) {
				return a.IPID != 0
			}
			return a.IPID < b.IPID
		})

		ok(c, gin.H{
			"groups":        groups,
			"total_videos":  totalVideos,
			"sliced_videos": slicedVideos,
			"picked_videos": pickedVideos,
		})
	})

	if prod != nil {
		r.POST("/api/v1/production/ips/:id/images/from-frame", func(c *gin.Context) {
			ipID, yes := id(c)
			if !yes {
				return
			}
			var in struct {
				VideoID    uint64 `json:"video_id"`
				Indices    []int  `json:"indices"`
				Category   string `json:"category"`
				NamePrefix string `json:"name_prefix"`
			}
			if c.ShouldBindJSON(&in) != nil || in.VideoID == 0 || len(in.Indices) == 0 || len(in.Indices) > 20 {
				fail(c, 400, "请选择要存入当前IP图片池的切片")
				return
			}
			cat := strings.TrimSpace(in.Category)
			if cat == "" {
				cat = "WorkBuddy切片选优"
			}
			prefix := strings.TrimSpace(in.NamePrefix)
			if prefix == "" {
				var v dao.Video
				if db.First(&v, in.VideoID).Error == nil && strings.TrimSpace(v.Title) != "" {
					runes := []rune(strings.TrimSpace(v.Title))
					if len(runes) > 18 {
						runes = runes[:18]
					}
					prefix = string(runes)
				} else {
					prefix = fmt.Sprintf("视频#%d", in.VideoID)
				}
			}
			created := make([]dao.ProductionAsset, 0, len(in.Indices))
			for _, idx := range in.Indices {
				p, err := s.Image(in.VideoID, idx, frames.PipelineOptions)
				if err != nil {
					fail(c, 400, fmt.Sprintf("第 %d 张切片不存在，请先完成 20 张切片", idx))
					return
				}
				f, err := os.Open(p)
				if err != nil {
					fail(c, 500, "读取本机切片图片失败")
					return
				}
				name := fmt.Sprintf("%s · 第%d张", prefix, idx)
				asset, saveErr := prod.SaveImage(ipID, name, cat, f)
				f.Close()
				if saveErr != nil {
					fail(c, 400, saveErr.Error())
					return
				}
				created = append(created, asset)
			}
			ok(c, gin.H{"assets": created})
		})

		r.POST("/api/v1/production/ips/:id/pipeline-videos", func(c *gin.Context) {
			ipID, yes := id(c)
			if !yes {
				return
			}
			if prod.Pipeline == nil {
				fail(c, 501, "二创片源列表未启用")
				return
			}
			var in struct {
				VideoID uint64 `json:"video_id"`
			}
			if c.ShouldBindJSON(&in) != nil || in.VideoID == 0 {
				fail(c, 400, "请选择要加入二创的视频")
				return
			}
			if err := db.First(&dao.ProductionIP{}, ipID).Error; err != nil {
				fail(c, 404, "IP 不存在")
				return
			}
			ids, err := downloads.DownloadedIDs(c.Request.Context())
			if err != nil {
				fail(c, 500, "读取已下载视频列表失败")
				return
			}
			if !slices.Contains(ids, in.VideoID) {
				fail(c, 400, "该视频还没有下载完成，下载后才能加入二创")
				return
			}
			if err := prod.Pipeline.Add(ipID, in.VideoID); err != nil {
				fail(c, 500, "保存二创片源失败")
				return
			}
			if s.GetPipelineSlice(in.VideoID).Status == "not_started" {
				s.QueuePipelineSlices([]uint64{in.VideoID})
			}
			ok(c, gin.H{"ip_id": ipID, "video_id": in.VideoID})
		})
		r.DELETE("/api/v1/production/ips/:id/pipeline-videos/:video", func(c *gin.Context) {
			ipID, yes := id(c)
			if !yes {
				return
			}
			videoID, err := strconv.ParseUint(c.Param("video"), 10, 64)
			if err != nil || videoID == 0 || prod.Pipeline == nil {
				fail(c, 400, "视频无效")
				return
			}
			if err := prod.Pipeline.Remove(ipID, videoID); err != nil {
				fail(c, 500, "移出二创片源失败")
				return
			}
			ok(c, gin.H{"ip_id": ipID, "video_id": videoID})
		})

		r.POST("/api/v1/production/ips/:id/slices/upload", func(c *gin.Context) {
			ipID, yes := id(c)
			if !yes {
				return
			}
			var ip dao.ProductionIP
			if err := db.First(&ip, ipID).Error; err != nil {
				fail(c, 404, "IP 不存在")
				return
			}
			fh, err := c.FormFile("file")
			if err != nil {
				fail(c, 400, "未收到视频文件或上传中断，请重新选择视频上传")
				return
			}
			if fh.Size <= 0 {
				fail(c, 400, "视频文件为空")
				return
			}
			ext := strings.ToLower(filepath.Ext(fh.Filename))
			switch ext {
			case ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", "":
			default:
				fail(c, 400, "仅支持常见视频格式（mp4 / mov / m4v / webm / mkv）")
				return
			}

			var randBuf [4]byte
			_, _ = rand.Read(randBuf[:])
			platformID := fmt.Sprintf("local_%d_%s", time.Now().UnixNano(), hex.EncodeToString(randBuf[:]))
			targetPath, err := downloads.LocalVideoPath(platformID)
			if err != nil {
				fail(c, 500, err.Error())
				return
			}
			if err := os.MkdirAll(filepath.Dir(targetPath), 0755); err != nil {
				fail(c, 500, "创建本地视频目录失败")
				return
			}

			src, err := fh.Open()
			if err != nil {
				fail(c, 400, "读取上传视频失败")
				return
			}
			uploadTmp := targetPath + ".upload" + ext
			dst, err := os.OpenFile(uploadTmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
			if err != nil {
				src.Close()
				fail(c, 500, "保存上传视频失败")
				return
			}
			_, copyErr := io.Copy(dst, src)
			src.Close()
			dst.Close()
			defer os.Remove(uploadTmp)
			if copyErr != nil {
				fail(c, 500, "写入上传视频失败")
				return
			}

			probeCtx, cancelProbe := context.WithTimeout(c.Request.Context(), 20*time.Second)
			probeOut, probeErr := exec.CommandContext(probeCtx, "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", uploadTmp).Output()
			cancelProbe()
			if probeErr != nil || !strings.Contains(string(probeOut), "video") {
				fail(c, 400, "上传的文件不是有效的视频文件")
				return
			}

			remuxTmp := targetPath + ".tmp.mp4"
			remuxCtx, cancelRemux := context.WithTimeout(c.Request.Context(), 2*time.Minute)
			remuxErr := exec.CommandContext(remuxCtx, "ffmpeg", "-y", "-i", uploadTmp, "-c", "copy", "-movflags", "+faststart", remuxTmp).Run()
			cancelRemux()
			if remuxErr != nil {
				_ = os.Remove(remuxTmp)
				transCtx, cancelTrans := context.WithTimeout(c.Request.Context(), 4*time.Minute)
				transErr := exec.CommandContext(transCtx, "ffmpeg", "-y", "-i", uploadTmp, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", remuxTmp).Run()
				cancelTrans()
				if transErr != nil {
					_ = os.Remove(remuxTmp)
					fail(c, 400, "视频转码 MP4 失败，请换一个 MP4/MOV 视频重试")
					return
				}
			}
			if err := os.Rename(remuxTmp, targetPath); err != nil {
				_ = os.Remove(remuxTmp)
				fail(c, 500, "保存本地视频文件失败")
				return
			}

			var acc dao.BenchmarkAccount
			err = db.Where("platform_account_id = ?", "local_upload").First(&acc).Error
			if errors.Is(err, gorm.ErrRecordNotFound) {
				acc = dao.BenchmarkAccount{
					Platform:          "local",
					PlatformAccountID: "local_upload",
					HomepageURL:       "local://upload",
					DisplayName:       "本地上传",
					Enabled:           false,
					IntervalMinutes:   60,
					MaxItems:          20,
				}
				if err := db.Create(&acc).Error; err != nil {
					_ = os.Remove(targetPath)
					fail(c, 500, "初始化本地上传账号失败")
					return
				}
			} else if err != nil {
				_ = os.Remove(targetPath)
				fail(c, 500, "读取本地上传账号失败")
				return
			}

			title := strings.TrimSpace(c.PostForm("title"))
			if title == "" {
				base := strings.TrimSuffix(filepath.Base(fh.Filename), filepath.Ext(fh.Filename))
				title = strings.TrimSpace(base)
			}
			if title == "" {
				title = fmt.Sprintf("本地视频 %s", time.Now().Format("01-02 15:04"))
			}
			if runes := []rune(title); len(runes) > 120 {
				title = string(runes[:120])
			}

			now := time.Now()
			v := dao.Video{
				AccountID:   acc.ID,
				PlatformID:  platformID,
				URL:         "local://" + platformID,
				Title:       title,
				PublishedAt: &now,
				FirstSeenAt: now,
			}
			txErr := db.Transaction(func(tx *gorm.DB) error {
				if err := tx.Create(&v).Error; err != nil {
					return err
				}
				return tx.Create(&dao.CartEntry{VideoID: v.ID, IPID: ipID}).Error
			})
			if txErr != nil {
				_ = os.Remove(targetPath)
				fail(c, 500, "写入本地视频记录失败")
				return
			}

			if c.Query("pipeline") == "1" && prod.Pipeline != nil {
				if err := prod.Pipeline.Add(ipID, v.ID); err != nil {
					fail(c, 500, "视频已保存，但加入二创片源失败，请在「从已下载视频选」中添加")
					return
				}
			}
			if c.DefaultQuery("auto_slice", "1") != "0" {
				s.QueuePipelineSlices([]uint64{v.ID})
			}
			ok(c, gin.H{"video_id": v.ID, "ip_id": ipID, "title": v.Title})
		})
	}
}

type sliceRow = struct {
	ID          uint64     `json:"id"`
	Title       string     `json:"title"`
	Platform    string     `json:"platform"`
	AccountID   uint64     `json:"account_id"`
	AccountName string     `json:"account_name"`
	LikeCount   int64      `json:"like_count"`
	PublishedAt *time.Time `json:"published_at"`
	IPID        uint64     `json:"ip_id"`
	IPName      string     `json:"ip_name"`
}

// pipelineRows keeps only downloaded videos the user added to an IP's 视频二创,
// grouped under that IP (most recently added first). On first use, videos the
// user already picked frames for are seeded so existing work stays visible.
func pipelineRows(db *gorm.DB, s *frames.Service, store *production.PipelineVideos, rows []sliceRow) ([]sliceRow, error) {
	byID := make(map[uint64]sliceRow, len(rows))
	for _, r := range rows {
		byID[r.ID] = r
	}
	members, err := store.All(func() map[uint64][]uint64 {
		seed := map[uint64][]uint64{}
		for _, r := range rows {
			if r.IPID > 0 && s.GetPick(r.ID).Status == "success" {
				seed[r.IPID] = append(seed[r.IPID], r.ID)
			}
		}
		return seed
	})
	if err != nil {
		return nil, err
	}
	var ips []dao.ProductionIP
	if err := db.Select("id", "name").Find(&ips).Error; err != nil {
		return nil, fmt.Errorf("读取 IP 列表失败")
	}
	names := map[uint64]string{}
	for _, ip := range ips {
		names[ip.ID] = ip.Name
	}
	out := []sliceRow{}
	for ip, ids := range members {
		name, exists := names[ip]
		if !exists {
			continue
		}
		for _, vid := range ids {
			r, downloaded := byID[vid]
			if !downloaded {
				continue
			}
			r.IPID, r.IPName = ip, name
			out = append(out, r)
		}
	}
	return out, nil
}
