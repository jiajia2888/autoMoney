package appupdate

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"automoney/util/proctree"
	"automoney/util/workbuddy"
)

// Check is one line of the environment self-check shown on the page.
type Check struct {
	Name   string `json:"name"`
	OK     bool   `json:"ok"`
	Detail string `json:"detail"`
	Fix    string `json:"fix,omitempty"`
}

type DoctorInput struct {
	AppDir, DataDir, Python, WhisperModel string
	Packaged                              bool
}

// Doctor reports what this computer is missing. It only reads and runs
// version/import probes; it never logs in or starts paid work.
func Doctor(ctx context.Context, in DoctorInput) []Check {
	out := []Check{}
	add := func(name string, ok bool, detail, fix string) {
		c := Check{Name: name, OK: ok, Detail: detail}
		if !ok {
			c.Fix = fix
		}
		out = append(out, c)
	}
	probe := filepath.Join(in.DataDir, ".write-probe")
	err := os.WriteFile(probe, []byte("ok"), 0600)
	os.Remove(probe)
	add("数据目录", err == nil, in.DataDir, "数据目录不可写，请检查磁盘空间或权限")

	pyOut, pyErr := run(ctx, 60*time.Second, in.Python, "-c", "import sys,cv2,numpy,PIL,httpx,playwright;print(sys.version.split()[0])")
	add("Python 运行环境", pyErr == nil, firstLine(pyOut, in.Python), "安装包内 Python 缺失或依赖损坏，请重新安装")

	for _, tool := range []string{"ffmpeg", "ffprobe"} {
		o, e := run(ctx, 20*time.Second, tool, "-version")
		add(tool, e == nil, firstLine(o, ""), "未找到 "+tool+"，请重新安装")
	}
	wc, e := exec.LookPath("whisper-cli")
	add("whisper-cli（口播提取）", e == nil, wc, "未找到 whisper-cli，请重新安装")
	st, e := os.Stat(in.WhisperModel)
	add("Whisper 模型", e == nil && st.Size() > 100<<20, in.WhisperModel, "未找到语音模型，口播文案提取不可用")

	node, entry := workbuddy.Find()
	add("WorkBuddy CLI（洗稿/去水印/换装）", node != "" && entry != "", strings.TrimSpace(node+" "+entry), "请安装并登录 WorkBuddy 客户端")
	sd := superdirProfile()
	_, e = os.Stat(sd)
	add("超级编导登录数据", e == nil, sd, "请安装超级编导客户端并登录一次")
	chrome := findChrome()
	add("Google Chrome（抖音/小红书采集）", chrome != "", chrome, "请安装 Google Chrome")
	if runtime.GOOS == "windows" {
		f := filepath.Join(in.AppDir, "fonts", "SourceHanSerifCN-Heavy.otf")
		_, e = os.Stat(f)
		add("字幕字体", e == nil, f, "字体缺失，字幕会退回系统字体")
	}
	return out
}

func run(ctx context.Context, timeout time.Duration, name string, args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, name, args...)
	proctree.Group(cmd)
	b, err := cmd.CombinedOutput()
	if err != nil {
		return strings.TrimSpace(string(b) + " " + err.Error()), err
	}
	return string(b), nil
}

func firstLine(s, fallback string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if len(s) > 160 {
		s = s[:160]
	}
	if s == "" {
		return fallback
	}
	return s
}

func superdirProfile() string {
	if v := os.Getenv("SUPERDIR_PROFILE"); v != "" {
		return v
	}
	base := ""
	if runtime.GOOS == "windows" {
		base = os.Getenv("APPDATA")
	} else {
		home, _ := os.UserHomeDir()
		base = filepath.Join(home, "Library", "Application Support")
	}
	return filepath.Join(base, "超级编导", "Partitions", "view", "Local Storage", "leveldb")
}

func findChrome() string {
	var c []string
	if runtime.GOOS == "windows" {
		for _, base := range []string{os.Getenv("ProgramFiles"), os.Getenv("ProgramFiles(x86)"), os.Getenv("LOCALAPPDATA")} {
			if base != "" {
				c = append(c, filepath.Join(base, "Google", "Chrome", "Application", "chrome.exe"))
			}
		}
	} else {
		c = append(c, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
	}
	for _, p := range c {
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}
	return ""
}
