package workbuddyconnection

import (
	"context"
	"errors"
	"strings"
	"testing"
)

func TestStatusDoesNotProbeAndVerificationNeedsRealReply(t *testing.T) {
	for _, tc := range []struct {
		text string
		err  error
		want string
	}{
		{"Authentication required. Please use /login", nil, "auth_error"},
		{"", nil, "error"}, {"some secret response", errors.New("secret-key"), "error"},
		{"OK\n", nil, "connected"}, {"好的，收到：AUTOMONEY_OK。", nil, "connected"}, {"", context.DeadlineExceeded, "error"},
	} {
		calls := 0
		s := Service{Find: func() (string, string) { return "node", "entry" }, Probe: func(context.Context, string, string) (string, error) { calls++; return tc.text, tc.err }}
		for i := 0; i < 3; i++ {
			if st := s.Snapshot(); st.State != "unchecked" {
				t.Fatal(st)
			}
		}
		if calls != 0 {
			t.Fatal("GET triggered model request")
		}
		st := s.Verify(context.Background())
		if st.State != tc.want || st.CheckedAt == nil || calls != 1 {
			t.Fatal(st, calls)
		}
		if strings.Contains(st.Message, "secret") {
			t.Fatal("raw output leaked", st)
		}
		if s.Snapshot().State != tc.want || calls != 1 {
			t.Fatal("status not cached")
		}
	}
}

func TestMissingInstallationAndConcurrentProbe(t *testing.T) {
	s := Service{Find: func() (string, string) { return "", "" }, Probe: func(context.Context, string, string) (string, error) { t.Fatal("unexpected probe"); return "", nil }}
	if s.Snapshot().State != "not_installed" || s.Verify(context.Background()).State != "not_installed" {
		t.Fatal("missing CLI not reported")
	}
	started, release, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	s = Service{Find: func() (string, string) { return "node", "entry" }, Probe: func(context.Context, string, string) (string, error) { close(started); <-release; return "OK", nil }}
	go func() { s.Verify(context.Background()); close(done) }()
	<-started
	if st := s.Verify(context.Background()); st.State != "checking" {
		t.Fatal(st)
	}
	close(release)
	<-done
	if s.Snapshot().State != "connected" {
		t.Fatal("not completed")
	}
}

func TestLastCheckSurvivesRestart(t *testing.T) {
	file := t.TempDir() + "/wb.json"
	find := func() (string, string) { return "node", "entry" }
	a := Service{File: file, Find: find, Probe: func(context.Context, string, string) (string, error) { return "OK", nil }}
	if a.Verify(context.Background()).State != "connected" {
		t.Fatal("verify failed")
	}
	b := Service{File: file, Find: find}
	if st := b.Snapshot(); st.State != "connected" || st.CheckedAt == nil {
		t.Fatalf("restart lost status: %+v", st)
	}
}
