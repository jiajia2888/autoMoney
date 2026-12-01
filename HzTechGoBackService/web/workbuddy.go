package web

import (
	"automoney/service/workbuddyconnection"
	"github.com/gin-gonic/gin"
)

func RegisterWorkBuddyRoutes(r *gin.Engine, s *workbuddyconnection.Service) {
	g := r.Group("/api/v1/workbuddy/connection")
	g.Use(func(c *gin.Context) { c.Header("Cache-Control", "no-store") })
	g.GET("", func(c *gin.Context) { ok(c, s.Snapshot()) })
	g.POST("/verify", func(c *gin.Context) { ok(c, s.Verify(c.Request.Context())) })
}
