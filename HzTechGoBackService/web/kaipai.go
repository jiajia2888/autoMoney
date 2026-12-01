package web

import (
	"automoney/service/kaipai"
	"strconv"

	"github.com/gin-gonic/gin"
)

func RegisterKaipaiRoutes(r *gin.Engine, s *kaipai.Service) {
	if r == nil || s == nil {
		return
	}
	g := r.Group("/api/v1/kaipai")

	g.GET("/status", func(c *gin.Context) {
		ok(c, s.Status(c.Request.Context()))
	})

	g.PUT("/credentials", func(c *gin.Context) {
		var in struct {
			AK string `json:"ak"`
			SK string `json:"sk"`
		}
		if err := c.ShouldBindJSON(&in); err != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		if err := s.SaveCredentials(in.AK, in.SK); err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, s.Status(c.Request.Context()))
	})

	g.GET("/ip-styles", func(c *gin.Context) {
		v, err := s.IPStyles()
		if err != nil {
			fail(c, 500, err.Error())
			return
		}
		ok(c, v)
	})
	g.PUT("/ip-styles/:ip", func(c *gin.Context) {
		ip, err := strconv.ParseUint(c.Param("ip"), 10, 64)
		if err != nil {
			fail(c, 400, "IP 编号无效")
			return
		}
		var st kaipai.IPStyle
		if c.ShouldBindJSON(&st) != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		v, err := s.SetIPStyle(ip, &st)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, v)
	})
	g.DELETE("/ip-styles/:ip", func(c *gin.Context) {
		ip, err := strconv.ParseUint(c.Param("ip"), 10, 64)
		if err != nil {
			fail(c, 400, "IP 编号无效")
			return
		}
		v, err := s.SetIPStyle(ip, nil)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, v)
	})

	g.GET("/catalog", func(c *gin.Context) {
		refresh := c.Query("refresh") == "1"
		res, err := s.Catalog(c.Request.Context(), refresh)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, res)
	})

	g.GET("/sources", func(c *gin.Context) {
		sources, err := s.Sources(c.Request.Context())
		if err != nil {
			fail(c, 500, "读取视频源失败")
			return
		}
		ok(c, sources)
	})

	g.GET("/sources/file", func(c *gin.Context) {
		p, err := s.SourceFile(c.Request.Context(), c.Query("key"))
		if err != nil {
			fail(c, 404, err.Error())
			return
		}
		c.Header("Cache-Control", "private, max-age=600")
		c.File(p)
	})
	g.POST("/sources/upload", func(c *gin.Context) {
		fail(c, 400, "开拍仅接收生产流水线已完成成片，请先在生产流水线生成视频")
	})

	g.GET("/jobs", func(c *gin.Context) {
		ok(c, s.ListJobs())
	})

	g.GET("/local/templates", func(c *gin.Context) {
		tpls, err := s.LocalTemplates(c.Request.Context())
		if err != nil {
			fail(c, 500, err.Error())
			return
		}
		ok(c, tpls)
	})

	g.GET("/local/templates/:tpl/preview", func(c *gin.Context) {
		p, err := s.LocalPreview(c.Request.Context(), c.Param("tpl"))
		if err != nil {
			fail(c, 404, err.Error())
			return
		}
		c.Header("Cache-Control", "max-age=3600")
		c.File(p)
	})

	g.POST("/local/jobs", func(c *gin.Context) {
		var in struct {
			SourceKey  string            `json:"source_key"`
			TemplateID string            `json:"template_id"`
			TopTitle   string            `json:"top_title"`
			BGM        *kaipai.BGMChoice `json:"bgm"`
		}
		if err := c.ShouldBindJSON(&in); err != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		job, err := s.CreateLocalJob(c.Request.Context(), in.SourceKey, in.TemplateID, in.TopTitle, in.BGM)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, job)
	})

	g.POST("/jobs", func(c *gin.Context) {
		var in struct {
			SourceKey string            `json:"source_key"`
			TaskName  string            `json:"task_name"`
			Params    map[string]any    `json:"params"`
			BGM       *kaipai.BGMChoice `json:"bgm"`
		}
		if err := c.ShouldBindJSON(&in); err != nil {
			fail(c, 400, "无效 JSON")
			return
		}
		job, err := s.CreateJob(c.Request.Context(), in.SourceKey, in.TaskName, in.Params, in.BGM)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, job)
	})

	g.GET("/bgm", func(c *gin.Context) {
		v, err := s.BGMTracks()
		if err != nil {
			fail(c, 500, err.Error())
			return
		}
		ok(c, v)
	})
	g.POST("/bgm", func(c *gin.Context) {
		fh, err := c.FormFile("file")
		if err != nil {
			fail(c, 400, "未收到音乐文件，请重新选择")
			return
		}
		if fh.Size <= 0 || fh.Size > kaipai.MaxBGMBytes {
			fail(c, 400, "音乐文件须在50MB以内且不为空")
			return
		}
		f, err := fh.Open()
		if err != nil {
			fail(c, 400, "读取音乐文件失败")
			return
		}
		defer f.Close()
		t, err := s.UploadBGM(c.Request.Context(), fh.Filename, f)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, t)
	})
	g.DELETE("/bgm/:id", func(c *gin.Context) {
		if err := s.DeleteBGM(c.Param("id")); err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, gin.H{})
	})
	g.GET("/bgm/:id/file", func(c *gin.Context) {
		p, err := s.BGMFile(c.Param("id"))
		if err != nil {
			fail(c, 404, err.Error())
			return
		}
		c.Header("Cache-Control", "private, max-age=600")
		c.File(p)
	})

	g.DELETE("/jobs/:id", func(c *gin.Context) {
		if err := s.DeleteJob(c.Param("id")); err != nil {
			fail(c, 404, err.Error())
			return
		}
		ok(c, gin.H{"deleted": true})
	})

	g.GET("/jobs/:id/file", func(c *gin.Context) {
		p, err := s.JobFile(c.Param("id"))
		if err != nil {
			fail(c, 404, err.Error())
			return
		}
		if c.Query("download") == "1" {
			c.Header("Content-Disposition", `attachment; filename="kaipai-subtitled.mp4"`)
		}
		c.File(p)
	})
}
