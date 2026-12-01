package monitor

import (
	"strings"
	"testing"
	"time"
)

func TestFailureRetryDelaySeparatesNetworkFromLogin(t *testing.T) {
	interval := 720 * time.Minute
	cases := []struct {
		msg  string
		want time.Duration
	}{
		{"网络连接失败（net::ERR_TUNNEL_CONNECTION_FAILED：本机代理隧道未连通），已连续尝试 3 次；这不是账号失效，无需扫码", 30 * time.Minute},
		{"正在打开博主主页失败（Error）：Page.goto: net::ERR_TUNNEL_CONNECTION_FAILED at https://www.xiaohongshu.com/user/profile/x", 30 * time.Minute},
		// Mentions 登录 only to say it is not the cause; must not get the 6h login backoff.
		{"微信DNS解析失败，暂未取得响应；请稍后重试（网络异常不代表登录失效）", 30 * time.Minute},
		{"请求账号作品接口失败（ReadTimeout），请在连接抖音中检查登录配置或运行 make collector-doctor", 30 * time.Minute},
		{"小红书登录已失效或尚未登录，请先连接小红书账号", interval},
		{"未获取作品，无法确认账号无作品", interval},
	}
	for _, c := range cases {
		if got := failureRetryDelay(c.msg, interval); got != c.want {
			t.Errorf("%q: got %v want %v", c.msg, got, c.want)
		}
	}
	if got := failureRetryDelay("小红书触发安全保护验证", time.Hour); got != 6*time.Hour {
		t.Errorf("verification backoff: got %v", got)
	}
	if got := failureRetryDelay("net::ERR_NAME_NOT_RESOLVED", 10*time.Minute); got != 10*time.Minute {
		t.Errorf("network retry must not exceed interval: got %v", got)
	}
}

func TestLoginExpiryNote(t *testing.T) {
	now := time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC)
	if loginExpiryNote(nil, now) != "" {
		t.Fatal("unknown expiry must add nothing")
	}
	far := now.Add(200 * 24 * time.Hour)
	if s := loginExpiryNote(&far, now); !strings.Contains(s, "有效期至") {
		t.Fatalf("far expiry: %q", s)
	}
	soon := now.Add(3 * 24 * time.Hour)
	if s := loginExpiryNote(&soon, now); !strings.Contains(s, "提前") {
		t.Fatalf("soon expiry: %q", s)
	}
	past := now.Add(-time.Hour)
	if s := loginExpiryNote(&past, now); !strings.Contains(s, "已到") {
		t.Fatalf("past expiry: %q", s)
	}
}
