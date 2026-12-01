package web

import (
	"automoney/service/kaipai"
	"github.com/gin-gonic/gin"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestKaipaiDirectUploadRejectedBeforeReadingFile(t *testing.T) {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	RegisterKaipaiRoutes(r, &kaipai.Service{Root: t.TempDir()})
	w := httptest.NewRecorder()
	r.ServeHTTP(w, httptest.NewRequest("POST", "/api/v1/kaipai/sources/upload", strings.NewReader("no file needed")))
	if w.Code != 400 || !strings.Contains(w.Body.String(), "仅接收生产流水线已完成成片") {
		t.Fatal(w.Code, w.Body.String())
	}
}
