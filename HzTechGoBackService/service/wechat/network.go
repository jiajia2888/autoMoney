package wechat

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"net"
	"net/http"
	"time"
)

// NetworkError deliberately omits request URLs, cookies and remote response text.
// Only this type permits the login UI to resume after a transient failure.
type NetworkError struct {
	Stage     string
	Retryable bool
	cause     error
}

func (e *NetworkError) Error() string {
	if errors.Is(e.cause, context.Canceled) {
		return "微信请求已取消"
	}
	return "微信" + e.Stage + "失败，暂未取得响应；请稍后重试（网络异常不代表登录失效）"
}
func (e *NetworkError) Unwrap() error { return e.cause }
func networkError(err error) *NetworkError {
	stage := "连接或响应"
	retry := true
	var dns *net.DNSError
	var cert *tls.CertificateVerificationError
	var unknown x509.UnknownAuthorityError
	var host x509.HostnameError
	if errors.As(err, &dns) {
		stage = "DNS解析"
	}
	if errors.As(err, &cert) || errors.As(err, &unknown) || errors.As(err, &host) {
		stage = "TLS证书校验"
		retry = false
	}
	if errors.Is(err, context.Canceled) {
		retry = false
	}
	return &NetworkError{Stage: stage, Retryable: retry, cause: err}
}
func readOnlyWechatPath(path string) bool {
	switch path {
	case "auth/auth_login_token", "auth/auth_login_status", profilePath,
		"transfer/MmFinderPromotionApiSvr/searchAccount", "transfer/MmFinderPromotionApiSvr/getFinderObject",
		"transfer/MmFinderAssistantBroker/getObjectShortLink":
		return true
	}
	return false
}
func newWechatTransport(server string) *http.Transport {
	t := http.DefaultTransport.(*http.Transport).Clone()
	t.MaxIdleConnsPerHost = 8
	t.TLSHandshakeTimeout = 4 * time.Second
	t.ResponseHeaderTimeout = 15 * time.Second
	if server == "" {
		return t
	}
	t.Proxy = nil
	resolver := func(protocol string) *net.Resolver {
		return &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			return (&net.Dialer{Timeout: time.Second}).DialContext(ctx, protocol, server)
		}}
	}
	// UDP queries to the configured resolver were intermittently dropped on this
	// machine. Prefer TCP DNS; keep UDP as a bounded fallback for TCP-only failures.
	// Both paths use the explicitly configured resolver, never proxy fake-IP DNS.
	primary := &net.Dialer{Timeout: 2500 * time.Millisecond, KeepAlive: 30 * time.Second, Resolver: resolver("tcp")}
	fallback := &net.Dialer{Timeout: 2 * time.Second, KeepAlive: 30 * time.Second, Resolver: resolver("udp")}
	t.DialContext = func(ctx context.Context, network, address string) (net.Conn, error) {
		conn, err := primary.DialContext(ctx, network, address)
		if err == nil || ctx.Err() != nil {
			return conn, err
		}
		return fallback.DialContext(ctx, network, address)
	}
	return t
}
func clientWithTransport(t http.RoundTripper) *client {
	return &client{http: &http.Client{Transport: t, Jar: newSessionJar(), Timeout: 5 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}, base: origin}
}
