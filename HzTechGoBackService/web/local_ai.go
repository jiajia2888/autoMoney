package web

import (
	"automoney/service/localai"
	"github.com/gin-gonic/gin"
)

func RegisterLocalAIRoutes(r *gin.Engine) {
	s := localai.New()
	r.GET("/api/v1/local-ai/status", func(c *gin.Context) {
		ok(c, s.Probe(c.Request.Context()))
	})
}
