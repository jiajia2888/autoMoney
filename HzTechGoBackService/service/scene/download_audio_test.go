package scene

import (
	"context"
	"errors"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

type timeoutErr struct{}

func (timeoutErr) Error() string   { return "i/o timeout" }
func (timeoutErr) Timeout() bool   { return true }
func (timeoutErr) Temporary() bool { return true }

func TestDownloadCauseHidesSignedURL(t *testing.T) {
	e := &url.Error{Op: "Get", URL: "https://media.example/x.mp4?X-Tos-Signature=secret", Err: timeoutErr{}}
	if got := downloadCause(e); got != "连接超时" {
		t.Fatal(got)
	}
	e = &url.Error{Op: "Get", URL: "https://media.example/x.mp4?X-Tos-Signature=secret", Err: errors.New("不允许读取内网媒体地址")}
	if got := downloadCause(e); strings.Contains(got, "secret") || got != "不允许读取内网媒体地址" {
		t.Fatal(got)
	}
}

func TestStripAudioKeepsVideoOnly(t *testing.T) {
	if _, err := exec.LookPath(ffmpegBin()); err != nil {
		t.Skip("ffmpeg not installed")
	}
	p := filepath.Join(t.TempDir(), "v.mp4")
	ctx := context.Background()
	if err := runFFmpeg(ctx, "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1", "-f", "lavfi", "-i", "sine=d=1", "-shortest", "-c:v", "libx264", "-c:a", "aac", p); err != nil {
		t.Fatal(err)
	}
	if err := stripAudio(ctx, p); err != nil {
		t.Fatal(err)
	}
	out, err := exec.Command(strings.Replace(ffmpegBin(), "ffmpeg", "ffprobe", 1), "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", p).Output()
	if err != nil {
		t.Fatal(err)
	}
	if s := strings.TrimSpace(string(out)); s != "video" {
		t.Fatalf("streams=%q", s)
	}
}

func TestVideoGenNeverSendsEnableAudioFalse(t *testing.T) {
	for _, f := range []string{"workbuddy.go", "combo.go"} {
		b, err := readSource(f)
		if err != nil {
			t.Fatal(err)
		}
		if strings.Contains(b, `"enable_audio": false`) {
			t.Fatalf("%s still sends enable_audio=false (minimax-video-h3 rejects it)", f)
		}
	}
}

func readSource(name string) (string, error) {
	b, err := os.ReadFile(name)
	return string(b), err
}
