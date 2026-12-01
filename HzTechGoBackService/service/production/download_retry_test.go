package production

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRetryDownloadOnlyRequestsDownloadAndPreservesSnapshot(t *testing.T) {
	s, ip, other := fixture(t)
	id := strings.Repeat("d", 32)
	path, _ := s.jobPath(ip, id)
	os.MkdirAll(filepath.Dir(path), 0700)
	for _, state := range []string{"composing", "compose_submitting", "audio_ready", "success", "failed", "video_ready"} {
		raw, _ := json.Marshal(map[string]any{"id": id, "ip_id": ip, "state": state, "compose_id": 169921, "download_paused": true})
		os.WriteFile(path, raw, 0600)
		err := s.RetryDownload(ip, id)
		if (err == nil) != (state == "video_ready") {
			t.Fatalf("state=%s err=%v", state, err)
		}
		if b, _ := os.ReadFile(path); string(b) != string(raw) {
			t.Fatal("snapshot overwritten")
		}
	}
	if err := s.RetryDownload(other, id); err == nil {
		t.Fatal("cross-IP retry allowed")
	}
	if err := s.RetryDownload(ip, id); err != nil {
		t.Fatal("not idempotent", err)
	}
	if _, err := os.Stat(filepath.Join(filepath.Dir(path), "retry-download")); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(filepath.Dir(path), ".deleted"), []byte("deleted"), 0600)
	if err := s.RetryDownload(ip, id); err == nil {
		t.Fatal("deleted job retry allowed")
	}
}
