package kaipai

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func needFFmpeg(t *testing.T) {
	if _, err := exec.LookPath(ffmpegBin()); err != nil {
		t.Skip("ffmpeg not installed")
	}
}

func makeMedia(t *testing.T, dir string) (string, string) {
	video, music := filepath.Join(dir, "output.mp4"), filepath.Join(dir, "song.mp3")
	run := func(args ...string) {
		if out, err := exec.Command(ffmpegBin(), append([]string{"-y", "-v", "error"}, args...)...).CombinedOutput(); err != nil {
			t.Fatalf("%v %s", err, out)
		}
	}
	run("-f", "lavfi", "-i", "color=c=blue:s=160x284:d=5", "-f", "lavfi", "-i", "sine=f=440:d=5", "-c:v", "libx264", "-c:a", "aac", "-shortest", video)
	run("-f", "lavfi", "-i", "sine=f=880:d=2", music)
	return video, music
}

func TestUploadBGMAndMixKeepsOriginal(t *testing.T) {
	needFFmpeg(t)
	dir := t.TempDir()
	s := &Service{Root: dir}
	video, music := makeMedia(t, dir)
	if _, err := s.UploadBGM(context.Background(), "note.txt", strings.NewReader("x")); err == nil {
		t.Fatal("non-audio extension accepted")
	}
	if _, err := s.UploadBGM(context.Background(), "fake.mp3", strings.NewReader("not audio")); err == nil {
		t.Fatal("garbage audio accepted")
	}
	f, _ := os.Open(music)
	tr, err := s.UploadBGM(context.Background(), "我的BGM.mp3", f)
	f.Close()
	if err != nil || tr.Name != "我的BGM" || tr.Seconds <= 0 {
		t.Fatal(tr, err)
	}
	if _, err = s.checkBGM(&BGMChoice{ID: tr.ID, Volume: 3}); err == nil {
		t.Fatal("volume out of range accepted")
	}
	c, err := s.checkBGM(&BGMChoice{ID: tr.ID})
	if err != nil || c.Volume != DefaultBGMVolume || c.Name != "我的BGM" {
		t.Fatal(c, err)
	}
	if msg := s.applyBGM(context.Background(), video, c); msg != "" {
		t.Fatal(msg)
	}
	if _, err = os.Stat(filepath.Join(dir, "output.nobgm.mp4")); err != nil {
		t.Fatal("subtitle-only version not kept")
	}
	d, err := probeSeconds(context.Background(), video, "a:0")
	if err != nil || d < 4.5 || d > 5.5 { // music looped to the full video length
		t.Fatal(d, err)
	}
	if err = s.DeleteBGM(tr.ID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.checkBGM(&BGMChoice{ID: tr.ID}); err == nil {
		t.Fatal("deleted track still usable")
	}
}
