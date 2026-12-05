package localai

import (
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const ComfyCloneReferenceName = "ip-clone-reference.wav"

// PrepareReferenceAudio accepts wav/mp3/m4a/aac/ogg or common video containers,
// converts to mono 24kHz PCM WAV (max 20s), and mirrors it into ComfyUI input.
func PrepareReferenceAudio(src io.Reader, header []byte, originalName, profileDir, comfyInputDir string) (wavPath string, err error) {
	if len(header) == 0 {
		return "", errors.New("参考声音文件为空")
	}
	ext, err := detectAudioExt(header, originalName)
	if err != nil {
		return "", err
	}
	if err = os.MkdirAll(profileDir, 0700); err != nil {
		return "", err
	}
	tmp := filepath.Join(profileDir, fmt.Sprintf("upload-%d%s", time.Now().UnixNano(), ext))
	f, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return "", err
	}
	if _, err = f.Write(header); err != nil {
		f.Close()
		os.Remove(tmp)
		return "", err
	}
	if _, err = io.Copy(f, src); err != nil {
		f.Close()
		os.Remove(tmp)
		return "", err
	}
	if err = f.Close(); err != nil {
		os.Remove(tmp)
		return "", err
	}
	defer os.Remove(tmp)

	out := filepath.Join(profileDir, fmt.Sprintf("reference-%d.wav", time.Now().UnixNano()))
	if err = convertReferenceToWAV(tmp, out); err != nil {
		os.Remove(out)
		return "", err
	}
	if err = SyncComfyReference(out, comfyInputDir); err != nil {
		os.Remove(out)
		return "", err
	}
	return out, nil
}

func SyncComfyReference(wavPath, comfyInputDir string) error {
	if strings.TrimSpace(comfyInputDir) == "" {
		return nil
	}
	if err := os.MkdirAll(comfyInputDir, 0700); err != nil {
		return err
	}
	dest := filepath.Join(comfyInputDir, ComfyCloneReferenceName)
	data, err := os.ReadFile(wavPath)
	if err != nil {
		return err
	}
	tmp := dest + ".tmp"
	if err = os.WriteFile(tmp, data, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, dest)
}

func convertReferenceToWAV(src, dest string) error {
	ffmpeg, err := exec.LookPath("ffmpeg")
	if err != nil {
		ffmpeg = "ffmpeg"
	}
	cmd := exec.Command(ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
		"-i", src, "-t", "20", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", dest)
	out, err := cmd.CombinedOutput()
	if err != nil {
		msg := strings.TrimSpace(string(out))
		if msg == "" {
			msg = err.Error()
		}
		return fmt.Errorf("参考声音转换失败：%s", msg)
	}
	info, err := os.Stat(dest)
	if err != nil || info.Size() < 1000 {
		return errors.New("参考声音无效，请上传清晰人声（建议6～20秒）")
	}
	return nil
}

func detectAudioExt(header []byte, name string) (string, error) {
	lower := strings.ToLower(name)
	mime := http.DetectContentType(header)
	switch {
	case len(header) >= 12 && string(header[:4]) == "RIFF" && string(header[8:12]) == "WAVE":
		return ".wav", nil
	case len(header) >= 3 && string(header[:3]) == "ID3", mime == "audio/mpeg", strings.HasSuffix(lower, ".mp3"):
		return ".mp3", nil
	case len(header) >= 8 && (string(header[4:8]) == "ftyp" || mime == "audio/mp4" || mime == "video/mp4"),
		strings.HasSuffix(lower, ".m4a"), strings.HasSuffix(lower, ".mp4"), strings.HasSuffix(lower, ".m4v"), strings.HasSuffix(lower, ".mov"):
		return ".mp4", nil
	case mime == "audio/ogg", strings.HasSuffix(lower, ".ogg"), strings.HasSuffix(lower, ".opus"):
		return ".ogg", nil
	case mime == "audio/aac", strings.HasSuffix(lower, ".aac"):
		return ".aac", nil
	case mime == "audio/wav", mime == "audio/x-wav", strings.HasSuffix(lower, ".wav"):
		return ".wav", nil
	default:
		return "", errors.New("参考声音请上传 WAV/MP3/M4A/AAC/OGG，或含人声的 MP4/MOV（最大20MB）")
	}
}
