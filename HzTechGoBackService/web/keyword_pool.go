package web

import (
	"automoney/service/keywordpool"
	"github.com/gin-gonic/gin"
)

func RegisterKeywordPoolRoutes(r *gin.Engine, s *keywordpool.Service) {
	g := r.Group("/api/v1/keyword-pools")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store"); c.Next() })
	g.GET("", func(c *gin.Context) {
		rows, e := s.List()
		if e != nil {
			fail(c, 500, e.Error())
			return
		}
		ok(c, rows)
	})
	g.POST("", func(c *gin.Context) {
		var in keywordpool.CreateInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效订阅参数")
			return
		}
		row, e := s.Create(in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, row)
	})
	g.GET("/:id", func(c *gin.Context) {
		row, e := s.Get(c.Param("id"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		ok(c, row)
	})
	g.PATCH("/:id", func(c *gin.Context) {
		var in keywordpool.PatchInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效更新参数")
			return
		}
		row, e := s.Patch(c.Param("id"), in)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, row)
	})
	g.DELETE("/:id", func(c *gin.Context) {
		if e := s.Delete(c.Param("id")); e != nil {
			fail(c, 404, e.Error())
			return
		}
		ok(c, gin.H{"deleted": true})
	})
}
