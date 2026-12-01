package web

import (
	"automoney/service/production"
	"automoney/service/scene"
	"context"
	"github.com/gin-gonic/gin"
	"io"
	"strconv"
	"time"
)

func RegisterSceneRoutes(r *gin.Engine, s *scene.Service) {
	g := r.Group("/api/v1/production/scene")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	g.GET("/connection", func(c *gin.Context) {
		ok(c, gin.H{"configured": s.Configured(), "base_url": scene.BaseURL, "workbuddy_available": s.WorkBuddyAvailable()})
	})
	g.PUT("/connection", func(c *gin.Context) {
		var in struct {
			Key string `json:"key"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "请输入平台外部Key")
			return
		}
		if e := s.SetKey(in.Key); e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, gin.H{"configured": true})
	})
	g.GET("/preferences", func(c *gin.Context) {
		ok(c, gin.H{"preferences": s.Preferences(), "styles": scene.Styles})
	})
	g.PUT("/preferences", func(c *gin.Context) {
		var in scene.Preferences
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "默认设置参数错误")
			return
		}
		p, e := s.SetPreferences(in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, gin.H{"preferences": p})
	})
	g.GET("/capabilities", func(c *gin.Context) {
		ctx, cancel := context.WithTimeout(c.Request.Context(), 15*time.Second)
		defer cancel()
		v, e := s.ImageCapabilities(ctx, c.Query("model"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	g.GET("/models", func(c *gin.Context) {
		ctx, cancel := context.WithTimeout(c.Request.Context(), 15*time.Second)
		defer cancel()
		v, e := s.Models(ctx, c.Query("kind"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	g.POST("/outfit-ref", func(c *gin.Context) {
		fh, e := c.FormFile("file")
		if e != nil {
			fail(c, 400, "请选择要上传的衣服参考图")
			return
		}
		f, e := fh.Open()
		if e != nil {
			fail(c, 400, "无法打开衣服参考图")
			return
		}
		defer f.Close()
		raw, e := io.ReadAll(io.LimitReader(f, 12*1024*1024+1))
		if e != nil {
			fail(c, 400, "读取衣服参考图失败")
			return
		}
		refID, e := s.SaveOutfitRef(fh.Filename, raw)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, gin.H{"ref_id": refID, "url": "/api/v1/production/scene/outfit-ref/" + refID})
	})
	g.GET("/outfit-ref/:ref", func(c *gin.Context) {
		p, e := s.OutfitRefFile(c.Param("ref"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.File(p)
	})
	jobs := r.Group("/api/v1/production/ips/:id/scenes")
	library := r.Group("/api/v1/production/ips/:id/scene-videos")
	library.GET("/:clip/poster", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		p, e := s.LibraryPoster(c.Request.Context(), ip, c.Param("clip"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.File(p)
	})
	library.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	library.GET("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		v, e := s.Library(ip)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	library.POST("/import", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		v, e := s.ImportLibrary(ip)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	library.POST("/:clip/save", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		v, e := s.SaveLibraryVideo(ip, c.Param("clip"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	library.GET("/:clip/file", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		_, p, e := s.LibraryVideo(ip, c.Param("clip"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		if c.Query("download") == "1" {
			c.FileAttachment(p, "scene-"+c.Param("clip")+".mp4")
			return
		}
		c.File(p)
	})
	library.POST("/:clip/production-jobs", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in production.VideoGenerationInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "请选择文案和音色")
			return
		}
		v, e := s.GenerateLibraryTalk(ip, c.Param("clip"), in)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	jobs.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	jobs.GET("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		v, e := s.List(ip)
		if e != nil {
			fail(c, 400, "读取场景任务失败")
			return
		}
		ok(c, v)
	})
	jobs.POST("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in scene.Input
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "场景生成参数错误")
			return
		}
		v, e := s.Start(c.Request.Context(), ip, in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	jobs.GET("/:job", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		ctx, cancel := context.WithTimeout(c.Request.Context(), 20*time.Second)
		defer cancel()
		v, e := s.Refresh(ctx, ip, c.Param("job"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	jobs.POST("/:job/video/:index", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		index, e := strconv.Atoi(c.Param("index"))
		if e != nil {
			fail(c, 400, "图片编号错误")
			return
		}
		v, e := s.VideoWithEngine(c.Request.Context(), ip, c.Param("job"), index, c.Query("engine"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	jobs.DELETE("/:job/selection/:index", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		index, err := strconv.Atoi(c.Param("index"))
		if err != nil || index < 1 {
			fail(c, 400, "图片编号错误")
			return
		}
		if err = s.DeleteSelection(ip, c.Param("job"), index); err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, gin.H{"deleted": true})
	})
	jobs.POST("/:job/combo", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		v, e := s.StartCombo(ip, c.Param("job"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	jobs.POST("/:job/motion", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in struct {
			Index int `json:"index"`
		}
		_ = c.ShouldBindJSON(&in)
		v, e := s.StartMotion(ip, c.Param("job"), in.Index)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	jobs.GET("/:job/motion/file", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		p, e := s.MotionPath(ip, c.Param("job"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.Header("Cache-Control", "no-store")
		if c.Query("download") == "1" {
			c.FileAttachment(p, "motion-"+c.Param("job")[:8]+".mp4")
			return
		}
		c.File(p)
	})
	jobs.POST("/:job/production-jobs", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in production.VideoGenerationInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "请选择视频、文案和音色")
			return
		}
		job, e := s.GenerateTalk(ip, c.Param("job"), in)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, job)
	})
	startSeedance := func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var selected []int
		raw, exists := c.GetQuery("index")
		if c.Param("index") != "" {
			raw, exists = c.Param("index"), true
		}
		if exists {
			index, err := strconv.Atoi(raw)
			if err != nil || index < 1 {
				fail(c, 400, "请选择一张有效图片")
				return
			}
			selected = []int{index}
		}
		v, e := s.StartSeedanceCombo(ip, c.Param("job"), selected...)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	}
	jobs.POST("/:job/seedance-combo", startSeedance)
	jobs.POST("/:job/seedance-single/:index", startSeedance)
	jobs.GET("/:job/seedance-combo/file", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		p, e := s.SeedanceComboPath(ip, c.Param("job"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		if c.Query("download") == "1" {
			c.FileAttachment(p, "seedance-"+c.Param("job")[:8]+".mp4")
			return
		}
		c.File(p)
	})
	jobs.GET("/:job/combo/file", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		p, e := s.ComboPath(ip, c.Param("job"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.Header("Cache-Control", "no-store")
		if c.Query("download") == "1" {
			c.FileAttachment(p, "scene-"+c.Param("job")[:8]+".mp4")
			return
		}
		c.File(p)
	})
	jobs.GET("/:job/video/:index/file", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		index, e := strconv.Atoi(c.Param("index"))
		if e != nil {
			fail(c, 400, "图片编号错误")
			return
		}
		p, e := s.CleanVideoPath(ip, c.Param("job"), index)
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		c.Header("Cache-Control", "no-store")
		c.File(p)
	})
}
