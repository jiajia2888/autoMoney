package scene

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"time"
)

// DownloadImage never sends the platform key to a media host. Resolve and dial
// the same checked address, including on redirects, to avoid DNS rebinding.
func DownloadImage(ctx context.Context, rawURL string) ([]byte, error) {
	return downloadMedia(ctx, rawURL, 12*1024*1024)
}

func downloadMedia(ctx context.Context, rawURL string, limit int64) ([]byte, error) {
	check := checkMediaURL
	if e := check(rawURL); e != nil {
		return nil, e
	}
	// publicIPs refuses hosts that resolve to internal addresses. Proxy fake-IP
	// ranges (198.18.0.0/15) count as public: they are only reachable via the proxy.
	publicIPs := func(ctx context.Context, host string) ([]net.IPAddr, error) {
		ips, e := net.DefaultResolver.LookupIPAddr(ctx, host)
		if e != nil {
			return nil, e
		}
		if len(ips) == 0 {
			return nil, errors.New("媒体域名无法解析")
		}
		for _, a := range ips {
			if !a.IP.IsGlobalUnicast() || a.IP.IsPrivate() || a.IP.IsLoopback() || a.IP.IsLinkLocalUnicast() {
				return nil, errors.New("不允许读取内网媒体地址")
			}
		}
		return ips, nil
	}
	// With HTTPS_PROXY set (e.g. Clash fake-IP mode) direct dials to the resolved
	// address time out, so media goes through the proxy after the same host check.
	// Only the configured proxy address itself may be dialed without that check.
	proxyAddr := ""
	if pu, e := http.ProxyFromEnvironment(&http.Request{URL: &url.URL{Scheme: "https", Host: "media.invalid"}}); e == nil && pu != nil {
		port := pu.Port()
		if port == "" {
			port = map[string]string{"https": "443", "socks5": "1080"}[pu.Scheme]
			if port == "" {
				port = "80"
			}
		}
		proxyAddr = net.JoinHostPort(pu.Hostname(), port)
	}
	if legacySunburstMedia(rawURL) {
		return fetchSunburstHTTPMedia(ctx, rawURL, limit, localSystemMediaProxy(ctx))
	}
	tr := &http.Transport{TLSHandshakeTimeout: 10 * time.Second,
		Proxy: func(r *http.Request) (*url.URL, error) {
			pu, e := http.ProxyFromEnvironment(r)
			if e != nil || pu == nil {
				return pu, e
			}
			if _, e = publicIPs(r.Context(), r.URL.Hostname()); e != nil {
				return nil, e
			}
			return pu, nil
		},
		DialContext: func(ctx context.Context, network, address string) (net.Conn, error) {
			d := net.Dialer{Timeout: 15 * time.Second}
			if proxyAddr != "" && address == proxyAddr {
				return d.DialContext(ctx, network, address)
			}
			host, port, e := net.SplitHostPort(address)
			if e != nil {
				return nil, e
			}
			ips, e := publicIPs(ctx, host)
			if e != nil {
				return nil, e
			}
			return d.DialContext(ctx, network, net.JoinHostPort(ips[0].IP.String(), port))
		}}
	defer tr.CloseIdleConnections()
	client := http.Client{Transport: tr, Timeout: 45 * time.Second, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) >= 3 {
			return errors.New("媒体跳转次数过多")
		}
		return check(r.URL.String())
	}}
	req, e := http.NewRequestWithContext(ctx, "GET", rawURL, nil)
	if e != nil {
		return nil, e
	}
	res, e := client.Do(req)
	if e != nil {
		return nil, fmt.Errorf("下载生成媒体失败（%s），平台可能已生成，可点重试重新下载", downloadCause(e))
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return nil, errors.New("生成媒体下载返回非成功状态")
	}
	b, e := io.ReadAll(io.LimitReader(res.Body, limit+1))
	if e != nil || int64(len(b)) > limit {
		return nil, errors.New("生成媒体读取失败或超过文件大小限制")
	}
	return b, nil
}

// XMLink currently emits this confirmed public image-object endpoint over HTTP.
// Keep the exception exact; all other media still requires HTTPS. Redirects are
// checked again, and the transport independently rejects non-public addresses.
var sunburstLegacyMediaPath = regexp.MustCompile(`^/media/controllers/controller-a-v2/images/evt-[A-Za-z0-9_-]+$`)

func checkMediaURL(raw string) error {
	u, err := url.Parse(raw)
	if err != nil || u.Hostname() == "" || u.User != nil || u.Fragment != "" {
		return errors.New("生成媒体地址无效")
	}
	if u.Scheme == "https" {
		return nil
	}
	if u.Scheme == "http" && u.Host == "23.82.124.227:7666" && u.RawQuery == "" && sunburstLegacyMediaPath.MatchString(u.EscapedPath()) {
		return nil
	}
	return errors.New("生成媒体必须是公开HTTPS地址或已确认的XMLink图片节点")
}

// downloadCause keeps the user-facing reason short and never echoes the
// (signed) media URL.
func downloadCause(e error) string {
	var ue *url.Error
	if errors.As(e, &ue) {
		e = ue.Err
	}
	var ne net.Error
	if errors.As(e, &ne) && ne.Timeout() {
		return "连接超时"
	}
	return truncateMsg(e.Error(), 80)
}
