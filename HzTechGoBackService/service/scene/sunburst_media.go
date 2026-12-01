package scene

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"os/exec"
	"runtime"
	"strconv"
	"strings"
	"time"
)

// The supplier's legacy endpoint is a literal public address. It currently has
// no working HTTPS equivalent, and must never receive API credentials.
func legacySunburstMedia(raw string) bool {
	u, e := url.Parse(raw)
	return e == nil && u.Scheme == "http" && u.Host == "23.82.124.227:7666" && u.User == nil && u.RawQuery == "" && u.Fragment == "" && sunburstLegacyMediaPath.MatchString(u.EscapedPath())
}

func localSystemMediaProxy(ctx context.Context) *url.URL {
	if runtime.GOOS != "darwin" {
		return nil
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	raw, e := exec.CommandContext(ctx, "/usr/sbin/scutil", "--proxy").Output()
	if e != nil {
		return nil
	}
	return parseLocalMediaProxy(string(raw))
}

func parseLocalMediaProxy(raw string) *url.URL {
	values := map[string]string{}
	for _, line := range strings.Split(raw, "\n") {
		f := strings.Fields(line)
		if len(f) == 3 && f[1] == ":" {
			values[f[0]] = f[2]
		}
	}
	host := values["HTTPProxy"]
	ip := net.ParseIP(host)
	port, e := strconv.Atoi(values["HTTPPort"])
	if values["HTTPEnable"] != "1" || ip == nil || !ip.IsLoopback() || e != nil || port < 1 || port > 65535 {
		return nil
	}
	return &url.URL{Scheme: "http", Host: net.JoinHostPort(host, strconv.Itoa(port))}
}

func fetchSunburstHTTPMedia(ctx context.Context, raw string, limit int64, proxy *url.URL) ([]byte, error) {
	if !legacySunburstMedia(raw) {
		return nil, errors.New("XMLink图片节点不在已确认范围")
	}
	tr := &http.Transport{DialContext: (&net.Dialer{Timeout: 10 * time.Second}).DialContext}
	if proxy != nil {
		tr.Proxy = http.ProxyURL(proxy)
	}
	defer tr.CloseIdleConnections()
	client := &http.Client{Transport: tr, Timeout: 45 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	req, e := http.NewRequestWithContext(ctx, "GET", raw, nil)
	if e != nil {
		return nil, e
	}
	res, e := client.Do(req)
	if e != nil {
		return nil, errors.New("XMLink图片已返回，下载失败；请保留任务，不要重复生图")
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return nil, errors.New("XMLink图片节点返回非成功状态；不会自动重新生图")
	}
	b, e := io.ReadAll(io.LimitReader(res.Body, limit+1))
	if e != nil || int64(len(b)) > limit {
		return nil, errors.New("XMLink图片读取失败或超过文件大小限制")
	}
	return b, nil
}
