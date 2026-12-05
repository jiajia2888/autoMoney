package localai

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestPrepareReferenceAudioWavAndComfySync(t *testing.T) {
	if _, err := exec.LookPath("ffmpeg"); err != nil {
		t.Skip("ffmpeg")
	}
	root := t.TempDir()
	profileDir := filepath.Join(root, "profile")
	inputDir := filepath.Join(root, "input")
	src := filepath.Join(root, "src.wav")
	out, err := exec.Command("ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
		"-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-ac", "1", "-ar", "16000", src).CombinedOutput()
	if err != nil {
		t.Fatalf("fixture: %v %s", err, out)
	}
	raw, err := os.ReadFile(src)
	if err != nil {
		t.Fatal(err)
	}
	wav, err := PrepareReferenceAudio(bytes.NewReader(nil), raw, "demo.wav", profileDir, inputDir)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = os.Stat(wav); err != nil {
		t.Fatal(err)
	}
	comfy := filepath.Join(inputDir, ComfyCloneReferenceName)
	if _, err = os.Stat(comfy); err != nil {
		t.Fatal("comfy sync missing", err)
	}
}

func TestDetectAudioExtRejectsUnknown(t *testing.T) {
	if _, err := detectAudioExt([]byte("not-audio"), "x.bin"); err == nil {
		t.Fatal("expected reject")
	}
}
