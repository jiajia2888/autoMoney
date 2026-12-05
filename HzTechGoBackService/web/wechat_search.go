package web

import (
	"automoney/service/wechatsearch"
	"github.com/gin-gonic/gin"
)

func RegisterWechatSearchRoutes(r *gin.Engine, s *wechatsearch.Service) {
	g := r.Group("/api/v1/wechat/search")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store"); c.Next() })
	g.GET("/status", func(c *gin.Context) { ok(c, s.Status(c.Request.Context())) })
	g.GET("/tasks", func(c *gin.Context) {
		rows, e := s.List()
		if e != nil {
			fail(c, 500, e.Error())
			return
		}
		ok(c, rows)
	})
	g.POST("/tasks", func(c *gin.Context) {
		var in struct {
			Keyword string `json:"keyword"`
			Pages   int    `json:"pages"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效搜索参数")
			return
		}
		t, e := s.Start(in.Keyword, in.Pages)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, t)
	})
	g.GET("/tasks/:task", func(c *gin.Context) {
		t, e := s.Get(c.Param("task"))
		if e != nil {
			fail(c, 404, e.Error())
			return
		}
		ok(c, t)
	})
	g.POST("/tasks/:task/next", func(c *gin.Context) {
		t, e := s.Next(c.Param("task"))
		if e != nil {
			fail(c, 409, e.Error())
			return
		}
		ok(c, t)
	})
	g.POST("/tasks/:task/cancel", func(c *gin.Context) {
		t, e := s.Cancel(c.Param("task"))
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, t)
	})
	g.DELETE("/tasks/:task", func(c *gin.Context) {
		if e := s.Delete(c.Param("task")); e != nil {
			fail(c, 409, e.Error())
			return
		}
		ok(c, gin.H{"deleted": true})
	})
	g.POST("/tasks/:task/detail", func(c *gin.Context) {
		var in struct {
			ObjectID string `json:"object_id"`
		}
		if c.ShouldBindJSON(&in) != nil || in.ObjectID == "" || len(in.ObjectID) > 256 {
			fail(c, 400, "无效作品ID")
			return
		}
		t, e := s.Detail(c.Request.Context(), c.Param("task"), in.ObjectID)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, t)
	})
	g.POST("/tasks/:task/import-cart", func(c *gin.Context) {
		var in struct {
			ObjectIDs []string `json:"object_ids"`
			IPID      uint64   `json:"ip_id"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效导入参数")
			return
		}
		t, e := s.ImportToCart(c.Request.Context(), c.Param("task"), in.ObjectIDs, in.IPID)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, t)
	})
	g.GET("/tasks/:task/cart", func(c *gin.Context) {
		state, err := s.CartStates(c.Request.Context(), c.Param("task"))
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, state)
	})
	g.POST("/tasks/:task/cart", func(c *gin.Context) {
		var in struct {
			ObjectIDs []string `json:"object_ids"`
			IPID      uint64   `json:"ip_id"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "无效选品参数")
			return
		}
		state, err := s.AddToCart(c.Request.Context(), c.Param("task"), in.ObjectIDs, in.IPID)
		if err != nil {
			fail(c, 400, err.Error())
			return
		}
		ok(c, state)
	})
}
