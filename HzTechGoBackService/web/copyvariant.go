package web

import (
	"automoney/service/copyvariant"
	"github.com/gin-gonic/gin"
	"strconv"
)

func RegisterCopyVariantRoutes(r *gin.Engine, s *copyvariant.Service) {
	g := r.Group("/api/v1/production/ips/:id/copy-variants/:video")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	handle := func(action string) gin.HandlerFunc {
		return func(c *gin.Context) {
			ip, yes := id(c)
			if !yes {
				return
			}
			video, e := strconv.ParseUint(c.Param("video"), 10, 64)
			if e != nil || video == 0 {
				fail(c, 400, "视频编号无效")
				return
			}
			var j copyvariant.Job
			switch action {
			case "start":
				var in struct {
					Persona string `json:"persona"`
					Count   int    `json:"count"`
				}
				_ = c.ShouldBindJSON(&in)
				j, e = s.StartVariants(ip, video, in.Persona, in.Count)
			case "save":
				var i int
				i, e = strconv.Atoi(c.Param("index"))
				if e == nil {
					j, e = s.SaveCopy(ip, video, i)
				}
			default:
				j, e = s.Get(ip, video)
			}
			if e != nil {
				fail(c, 400, e.Error())
				return
			}
			ok(c, j)
		}
	}
	g.GET("", handle("get"))
	g.POST("", handle("start"))
	g.POST("/copies/:index", handle("save"))

	wb := r.Group("/api/v1/production/ips/:id/copy-workbench")
	wb.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	wb.GET("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		j, e := s.GetWorkbench(ip)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, j)
	})
	wb.POST("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in copyvariant.WorkbenchInput
		if e := c.ShouldBindJSON(&in); e != nil {
			fail(c, 400, "请求参数无效")
			return
		}
		j, e := s.StartWorkbench(ip, in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, j)
	})
	wb.POST("/copies/:index", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		idx, e := strconv.Atoi(c.Param("index"))
		if e != nil {
			fail(c, 400, "文案编号无效")
			return
		}
		var in struct {
			Category string `json:"category"`
		}
		_ = c.ShouldBindJSON(&in)
		j, e := s.SaveWorkbenchCopy(ip, idx, in.Category)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, j)
	})
}
