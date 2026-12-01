package web

import (
	"context"

	"automoney/service/appupdate"

	"github.com/gin-gonic/gin"
)

// RegisterAppRoutes exposes version, upgrade, self-check and quit for the installed app.
func RegisterAppRoutes(r *gin.Engine, u *appupdate.Service, doctor func(context.Context) []appupdate.Check, quit func()) {
	g := r.Group("/api/v1/app")
	g.GET("/info", func(c *gin.Context) { ok(c, u.Status()) })
	g.POST("/update/check", func(c *gin.Context) {
		st, err := u.Check(c.Request.Context())
		if err != nil {
			fail(c, 502, err.Error())
			return
		}
		ok(c, st)
	})
	g.POST("/update", func(c *gin.Context) {
		if err := u.Start(); err != nil {
			fail(c, 409, err.Error())
			return
		}
		ok(c, u.Status())
	})
	g.GET("/doctor", func(c *gin.Context) { ok(c, doctor(c.Request.Context())) })
	g.POST("/quit", func(c *gin.Context) {
		if !u.Packaged {
			fail(c, 409, "开发版请在终端停止服务")
			return
		}
		ok(c, gin.H{"quitting": true})
		go quit()
	})
}
