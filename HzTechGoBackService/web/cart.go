package web

import (
	"automoney/service/cart"
	"errors"
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
)

func RegisterCartRoutes(r *gin.Engine, s *cart.Service) {
	g := r.Group("/api/v1")
	failure := func(c *gin.Context, e error) {
		if errors.Is(e, cart.ErrInput) {
			fail(c, 400, e.Error())
		} else if errors.Is(e, gorm.ErrRecordNotFound) {
			fail(c, 404, "账号不存在")
		} else {
			fail(c, 500, "购物车操作失败，请重试")
		}
	}
	g.GET("/cart", func(c *gin.Context) {
		items, e := s.Pending(c.Request.Context())
		if e != nil {
			failure(c, e)
			return
		}
		ok(c, items)
	})
	g.POST("/cart", func(c *gin.Context) {
		var in struct {
			IDs []uint64 `json:"video_ids"`
			IP  *uint64  `json:"ip_id"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "选品参数无效")
			return
		}
		if e := s.Add(c.Request.Context(), in.IDs, in.IP); e != nil {
			failure(c, e)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	g.PATCH("/cart/ip", func(c *gin.Context) {
		var in struct {
			IDs []uint64 `json:"video_ids"`
			IP  *uint64  `json:"ip_id"`
		}
		if c.ShouldBindJSON(&in) != nil || in.IP == nil {
			fail(c, 400, "IP参数无效")
			return
		}
		if e := s.Assign(c.Request.Context(), in.IDs, *in.IP); e != nil {
			failure(c, e)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	g.DELETE("/cart", func(c *gin.Context) {
		var in struct {
			IDs []uint64 `json:"video_ids"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "移除参数无效")
			return
		}
		if e := s.Remove(c.Request.Context(), in.IDs); e != nil {
			failure(c, e)
			return
		}
		ok(c, gin.H{"removed": true})
	})
	g.PATCH("/accounts/:id/ip", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		var in struct {
			IP *uint64 `json:"ip_id"`
		}
		if c.ShouldBindJSON(&in) != nil || in.IP == nil {
			fail(c, 400, "IP参数无效")
			return
		}
		if e := s.AssignAccount(c.Request.Context(), n, *in.IP); e != nil {
			failure(c, e)
			return
		}
		ok(c, gin.H{"saved": true})
	})
}
