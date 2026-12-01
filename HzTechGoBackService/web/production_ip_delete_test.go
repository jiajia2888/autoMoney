package web

import (
	"automoney/dao"
	"fmt"
	"strings"
	"testing"
)

func TestProductionIPDeleteRouteUnbindsAndReturnsSummary(t *testing.T) {
	r, s, ip, _ := productionRouter(t)
	copy := dao.ProductionCopy{IPID: ip, Body: "保留文案"}
	if err := s.DB.Create(&copy).Error; err != nil {
		t.Fatal(err)
	}
	data := productionRequest(t, r, "DELETE", fmt.Sprintf("/ips/%d", ip), nil, "", "", 200)["data"].(map[string]any)
	if data["deleted"] != true || data["name"] != "达总" || data["copies"] != float64(1) {
		t.Fatal(data)
	}
	productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/workspace", ip), nil, "", "", 404)
	var kept dao.ProductionCopy
	if err := s.DB.First(&kept, copy.ID).Error; err != nil || kept.IPID != 0 {
		t.Fatal(kept, err)
	}
	productionRequest(t, r, "DELETE", "/ips/not-a-number", nil, "", "", 400)
	productionRequest(t, r, "DELETE", "/ips/999999", nil, "", "", 404)
	productionRequest(t, r, "DELETE", fmt.Sprintf("/ips/%d", ip), strings.NewReader(`{}`), "application/json", "https://evil.example", 403)
}
