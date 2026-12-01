package wechat

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// A connection reset before the QR response used to abort the entire login.
func TestQRRecoversTransientConnectionFailure(t *testing.T) {
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if calls.Add(1) == 1 {
			conn, _, e := w.(http.Hijacker).Hijack()
			if e != nil {
				t.Error(e)
				return
			}
			conn.Close()
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"data": map[string]any{"token": "test-qr"}})
	}))
	defer server.Close()
	l := NewLogin(filepath.Join(t.TempDir(), "session.enc"))
	l.factory = func() *client { c := newClient(); c.base = server.URL; return c }
	result, err := l.Start(context.Background())
	if err != nil || !strings.HasPrefix(result.QRImage, "data:image/png;base64,") {
		t.Fatalf("二维码获取失败，应自动恢复一次断连: %v", err)
	}
	if calls.Load() != 2 {
		t.Fatalf("calls=%d", calls.Load())
	}
}
func TestWechatBusinessFailuresNeverRetried(t *testing.T) {
	for _, status := range []int{401, 403, 429, 200} {
		t.Run(http.StatusText(status), func(t *testing.T) {
			calls := 0
			c := newClient()
			c.http.Transport = shareTransport(func(r *http.Request) (*http.Response, error) {
				calls++
				return &http.Response{StatusCode: status, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(`{"errCode":-330}`))}, nil
			})
			_, err := c.post(context.Background(), profilePath, loginPage, map[string]any{})
			if err == nil || calls != 1 {
				t.Fatalf("err=%v calls=%d", err, calls)
			}
		})
	}
}
func TestWechatRetriesDoNotLeakRequestAndStopOnCancel(t *testing.T) {
	c := newClient()
	calls := 0
	c.http.Transport = shareTransport(func(r *http.Request) (*http.Response, error) { calls++; return nil, io.ErrUnexpectedEOF })
	_, err := c.post(context.Background(), "auth/auth_login_token", loginPage, map[string]any{"token": "never-leak"})
	if err == nil || strings.Contains(err.Error(), "never-leak") || calls != 3 {
		t.Fatalf("err=%v calls=%d", err, calls)
	}
	calls = 0
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err = c.post(ctx, profilePath, loginPage, map[string]any{})
	if err == nil || calls != 0 {
		t.Fatalf("cancel: %v calls=%d", err, calls)
	}
}
func TestWechatDoesNotRetryUnknownMutations(t *testing.T) {
	c := newClient()
	calls := 0
	c.http.Transport = shareTransport(func(r *http.Request) (*http.Response, error) { calls++; return nil, io.ErrUnexpectedEOF })
	_, err := c.post(context.Background(), "unknown/create", loginPage, map[string]any{})
	if err == nil || calls != 1 {
		t.Fatalf("err=%v calls=%d", err, calls)
	}
}
func TestWechatVerifyKeepsSavedSessionOnTransientFailure(t *testing.T) {
	l, path := loginFixture(t, func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":{"selfAccountInfo":{"username":"u","nickName":"n"}}}`))
	})
	if err := l.store.save(credential{Session: "private-session", Identity: Identity{Username: "u", Nickname: "n"}}); err != nil {
		t.Fatal(err)
	}
	l.factory = func() *client {
		c := newClient()
		c.http.Transport = shareTransport(func(*http.Request) (*http.Response, error) { return nil, io.ErrUnexpectedEOF })
		return c
	}
	if _, err := l.Verify(context.Background()); err == nil || errors.Is(err, ErrExpired) {
		t.Fatal(err)
	}
	restored := NewLogin(path)
	status, err := restored.Status()
	if err != nil || !status.Configured {
		t.Fatal(status, err)
	}
}

func TestSlowMonitoringDoesNotBlockConnectionStatus(t *testing.T) {
	started, release := make(chan struct{}), make(chan struct{})
	l, _ := loginFixture(t, func(w http.ResponseWriter, r *http.Request) {
		close(started)
		<-release
		w.Write([]byte(`{"data":{}}`))
	})
	if err := l.store.save(credential{Session: "test", Identity: Identity{Username: "test"}}); err != nil {
		t.Fatal(err)
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		l.form(context.Background(), "transfer/MmFinderPromotionApiSvr/searchAccount", nil)
	}()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		close(release)
		t.Fatal("request did not reach server")
	}
	status := make(chan struct{})
	go func() { l.Status(); close(status) }()
	select {
	case <-status:
		close(release)
	case <-time.After(150 * time.Millisecond):
		close(release)
		<-done
		t.Fatal("监控网络等待阻塞了连接状态和登录入口")
	}
	<-done
}

func TestDisconnectDuringVerifyCannotRestoreOldSession(t *testing.T) {
	started, release := make(chan struct{}), make(chan struct{})
	l, _ := loginFixture(t, func(w http.ResponseWriter, r *http.Request) {
		close(started)
		<-release
		w.Write([]byte(`{"data":{"selfAccountInfo":{"username":"old","nickName":"old"}}}`))
	})
	if err := l.store.save(credential{Session: "old-session", Identity: Identity{Username: "old"}}); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { _, err := l.Verify(context.Background()); done <- err }()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("request not started")
	}
	if err := l.Disconnect(); err != nil {
		t.Fatal(err)
	}
	close(release)
	if err := <-done; err == nil {
		t.Fatal("outdated verification succeeded")
	}
	status, err := l.Status()
	if err != nil || status.Configured {
		t.Fatal("disconnected session restored", status, err)
	}
}
func TestNewLoginSharesConnectionsButNotCookies(t *testing.T) {
	l := NewLoginWithDNS(filepath.Join(t.TempDir(), "session"), "127.0.0.1:53")
	a, b := l.factory(), l.factory()
	if a.http.Transport != b.http.Transport {
		t.Fatal("transport not shared")
	}
	a.setSession("private")
	if b.session() != "" {
		t.Fatal("separate QR client inherited session cookies")
	}
}

func TestOldMonitorAuthFailureDoesNotClearNewVerifiedSession(t *testing.T) {
	started, release := make(chan struct{}), make(chan struct{})
	l, _ := loginFixture(t, func(w http.ResponseWriter, r *http.Request) {
		if strings.HasSuffix(r.URL.Path, "searchAccount") {
			close(started)
			<-release
			w.Write([]byte(`{"errCode":-330}`))
			return
		}
		w.Write([]byte(`{"data":{"selfAccountInfo":{"username":"current","nickName":"当前投手"}}}`))
	})
	if err := l.store.save(credential{Session: "old-session", Identity: Identity{Username: "current"}}); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		_, err := l.form(context.Background(), "transfer/MmFinderPromotionApiSvr/searchAccount", nil)
		done <- err
	}()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("request not started")
	}
	if _, err := l.Verify(context.Background()); err != nil {
		close(release)
		t.Fatal(err)
	}
	close(release)
	if err := <-done; !errors.Is(err, ErrExpired) {
		t.Fatal(err)
	}
	status, err := l.Status()
	if err != nil || !status.Configured {
		t.Fatal("old request cleared current login", status, err)
	}
}
