package wechat

import (
	"automoney/dao"
	"context"
	"crypto/tls"
	"errors"
	"net/http"
	"net/http/httptrace"
	"net/url"
	"os"
	"strconv"
	"testing"
	"time"
)

// Opt-in real-network diagnostic; never prints headers, cookies, QR or response bodies.
func TestDiagnosticWechatNetwork(t *testing.T) {
	if os.Getenv("AUTOMONEY_PROBE_WECHAT") != "1" {
		t.Skip("explicit real-network diagnostic only")
	}
	for i := 0; i < 6; i++ {
		start := time.Now()
		c := clientWithDNS("223.5.5.5:53")
		trace := &httptrace.ClientTrace{
			DNSDone: func(v httptrace.DNSDoneInfo) {
				t.Logf("request=%d dns_ms=%d addresses=%d error_type=%T", i, time.Since(start).Milliseconds(), len(v.Addrs), v.Err)
			},
			ConnectDone: func(network, addr string, e error) {
				t.Logf("request=%d connect_ms=%d network=%s error_type=%T", i, time.Since(start).Milliseconds(), network, e)
			},
			TLSHandshakeDone: func(_ tls.ConnectionState, e error) {
				t.Logf("request=%d tls_ms=%d error_type=%T", i, time.Since(start).Milliseconds(), e)
			},
			GotFirstResponseByte: func() { t.Logf("request=%d first_byte_ms=%d", i, time.Since(start).Milliseconds()) },
		}
		ctx := httptrace.WithClientTrace(context.Background(), trace)
		data, e := c.post(ctx, "auth/auth_login_token", loginPage, map[string]any{})
		_, ok := data["token"].(string)
		if e != nil || !ok {
			t.Errorf("request=%d QR failed after %s: %v", i, time.Since(start), e)
		} else {
			t.Logf("request=%d QR passed after %s", i, time.Since(start))
		}
	}
}

func TestDiagnosticWechatCollection(t *testing.T) {
	if os.Getenv("AUTOMONEY_PROBE_WECHAT_COLLECTION") != "1" {
		t.Skip("explicit real-network diagnostic only")
	}
	db, err := dao.OpenLocal("", "../../../.local/monitor.db")
	if err != nil {
		t.Fatal("database unavailable")
	}
	sql, _ := db.DB()
	defer sql.Close()
	var a dao.BenchmarkAccount
	if db.First(&a, 3).Error != nil {
		t.Fatal("source account unavailable")
	}
	saved, err := (store{path: "../../../.local/wechat-session.enc"}).load()
	if err != nil || saved == nil {
		t.Fatal("session unavailable")
	}
	c := clientWithDNS("223.5.5.5:53")
	c.setSession(saved.Session)
	c.http.Timeout = 25 * time.Second
	c.http.Transport.(*http.Transport).ResponseHeaderTimeout = 24 * time.Second
	start := time.Now()
	trace := &httptrace.ClientTrace{DNSDone: func(v httptrace.DNSDoneInfo) {
		t.Logf("dns_ms=%d addresses=%d error_type=%T", time.Since(start).Milliseconds(), len(v.Addrs), v.Err)
	}, TLSHandshakeDone: func(_ tls.ConnectionState, e error) {
		t.Logf("tls_ms=%d error_type=%T", time.Since(start).Milliseconds(), e)
	}, WroteRequest: func(v httptrace.WroteRequestInfo) {
		t.Logf("wrote_ms=%d error_type=%T", time.Since(start).Milliseconds(), v.Err)
	}, GotFirstResponseByte: func() { t.Logf("first_byte_ms=%d", time.Since(start).Milliseconds()) }}
	values := url.Values{"encryptedUsername": {a.PlatformAccountID}, "startTs": {"0"}, "endTs": {strconv.FormatInt(time.Now().Unix(), 10)}, "limit": {"5"}}
	ctx, cancel := context.WithTimeout(httptrace.WithClientTrace(context.Background(), trace), 26*time.Second)
	defer cancel()
	d, err := c.requestOnce(ctx, "transfer/MmFinderPromotionApiSvr/getFinderObject", createPage, []byte(values.Encode()), "application/x-www-form-urlencoded")
	if err != nil {
		var n *NetworkError
		if errors.As(err, &n) {
			t.Logf("cause_type=%T", n.cause)
		}
		t.Fatal(err)
	}
	rows, _ := d["objects"].([]any)
	t.Logf("collection_ms=%d videos=%d", time.Since(start).Milliseconds(), len(rows))
	if len(rows) == 0 {
		t.Fatal("no videos")
	}
}
