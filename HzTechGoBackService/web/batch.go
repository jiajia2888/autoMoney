package web

import (
	"automoney/service/batch"
	"github.com/gin-gonic/gin"
	"strconv"
)

func RegisterBatchRoutes(r *gin.Engine, s *batch.Service) {
	g := r.Group("/api/v1/production/ips/:id/pipeline-batches")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	g.GET("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		video, _ := strconv.ParseUint(c.Query("video"), 10, 64)
		v, e := s.List(ip, video)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
	g.POST("", func(c *gin.Context) {
		ip, yes := id(c)
		if !yes {
			return
		}
		var in batch.Input
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "批量生成参数错误")
			return
		}
		v, e := s.Create(ip, in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, v)
	})
}
