package localai

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"
)

type roundTrip func(*http.Request) (*http.Response, error)

func (f roundTrip) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestProbeDistinguishesOfflineAndMissingNodes(t *testing.T) {
	for _, tc := range []struct {
		name, stats, nodes string
		online, voice      bool
	}{
		{"offline", "", "", false, false},
		{"wrong service", `{}`, `{}`, false, false},
		{"nodes missing", `{"system":{}}`, `{}`, true, false},
		{"nodes available", `{"system":{}}`, `{"LocalCosyVoice":{},"LocalEchoMimic":{}}`, true, true},
		{"bad nodes", `{"system":{}}`, `invalid`, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			client := &http.Client{Transport: roundTrip(func(r *http.Request) (*http.Response, error) {
				if r.URL.Host != "127.0.0.1:8188" || r.Method != http.MethodGet {
					t.Fatalf("unexpected request: %s", r.URL)
				}
				body := tc.stats
				if r.URL.Path == "/object_info" {
					body = tc.nodes
				} else if r.URL.Path != "/system_stats" {
					t.Fatalf("unexpected path: %s", r.URL.Path)
				}
				if body == "" {
					return nil, errors.New("offline")
				}
				return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(body)), Header: http.Header{}}, nil
			})}
			st := (&Service{Client: client}).Probe(context.Background())
			if st.Online != tc.online || st.Nodes["LocalCosyVoice"] != tc.voice || st.Message == "" {
				t.Fatalf("unexpected status: %+v", st)
			}
		})
	}
}
