package web

import (
	"automoney/service/batch"
	"automoney/service/copyvariant"
	"automoney/service/kaipai"
	"automoney/service/production"
	"automoney/service/scene"
	"testing"

	"github.com/gin-gonic/gin"
)

// Registering the production-area route groups together must not clash:
// gin panics on duplicate paths, which leaves the service unable to start.
func TestProductionAreaRoutesRegisterTogether(t *testing.T) {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	defer func() {
		if p := recover(); p != nil {
			t.Fatalf("route registration panicked: %v", p)
		}
	}()
	RegisterProductionRoutes(r, &production.Service{})
	RegisterSceneRoutes(r, &scene.Service{})
	RegisterCopyVariantRoutes(r, &copyvariant.Service{})
	RegisterKaipaiRoutes(r, &kaipai.Service{})
	RegisterBatchRoutes(r, &batch.Service{})
}
