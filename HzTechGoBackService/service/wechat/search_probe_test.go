package wechat

import (
	"context"
	"encoding/json"
	"net/url"
	"os"
	"testing"
	"time"
)

// Explicitly opt in to at most one identity check and one five-item search.
// Uses this repository's session and never logs credentials or response bodies.
func TestProbeKeywordSearch(t *testing.T) {
	if os.Getenv("AUTOMONEY_PROBE_KEYWORD") != "1" {
		t.Skip("opt-in real keyword search")
	}
	saved, err := (store{path: "../../../.local/wechat-session.enc"}).load()
	if err != nil || saved == nil {
		t.Fatal("本仓库视频号会话不可用，请重新扫码")
	}
	c := clientWithDNS("223.5.5.5:53")
	c.setSession(saved.Session)
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	if _, err = c.profile(ctx); err != nil {
		t.Fatalf("身份核验未通过：%v", err)
	}
	d, err := c.form(ctx, "transfer/MMFinderPromotionLiveDspApiSvr/searchFinderObject", createPage, url.Values{"query": {"俞敏洪"}, "targetUsername": {""}, "limit": {"5"}, "offset": {"0"}})
	if err != nil {
		t.Fatal(err)
	}
	items, ok := d["feedInfos"].([]any)
	if !ok {
		t.Fatal("搜索响应未返回feedInfos，不能确认搜索可用")
	}
	if len(items) == 0 {
		t.Fatal("搜索返回空feedInfos，不能确认全站关键词搜索可用")
	}
	raw, err := json.Marshal(d)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile("../../../.local/checks/wechat-keyword-probe.json", raw, 0600); err != nil {
		t.Fatal(err)
	}
	t.Logf("实时搜索返回 %d 条，仅保存本机私有验收文件，尚需核对视频与作者结构", len(items))
}
