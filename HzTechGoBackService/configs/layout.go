package configs

import (
	"os"
	"path/filepath"
	"runtime"
)

// Layout says where the program files and the user's data live.
//
// Dev (running from the repo's HzTechGoBackService folder): unchanged, everything
// relative to the repo (../HxTechPages, ../scripts, ../.local, ../.venv).
//
// Packaged (installed autoMoney.exe): program files sit next to the executable
//
//	<app>\autoMoney.exe  <app>\pages\  <app>\scripts\  <app>\runtime\python\  <app>\runtime\bin\
//
// and data goes to %LOCALAPPDATA%\autoMoney (Windows) or the user config dir,
// so upgrades can replace <app> without touching data. AUTOMONEY_HOME overrides
// the data dir.
type Layout struct {
	Packaged bool
	AppDir   string
	DataDir  string
	ToolsDir string // bundled ffmpeg/ffprobe/whisper-cli; empty in dev
}

func detectLayout() Layout {
	if isDir("../HxTechPages") && isDir("../scripts") {
		data := "../.local"
		if v := os.Getenv("AUTOMONEY_HOME"); v != "" {
			data = v
		}
		return Layout{AppDir: "..", DataDir: data}
	}
	app := "."
	if exe, err := os.Executable(); err == nil {
		if real, err := filepath.EvalSymlinks(exe); err == nil {
			exe = real
		}
		app = filepath.Dir(exe)
	}
	return Layout{Packaged: true, AppDir: app, DataDir: defaultDataDir(), ToolsDir: filepath.Join(app, "runtime", "bin")}
}

func defaultDataDir() string {
	if v := os.Getenv("AUTOMONEY_HOME"); v != "" {
		return v
	}
	if runtime.GOOS == "windows" {
		if v := os.Getenv("LOCALAPPDATA"); v != "" {
			return filepath.Join(v, "autoMoney")
		}
	}
	if dir, err := os.UserConfigDir(); err == nil {
		return filepath.Join(dir, "autoMoney")
	}
	return "autoMoney-data"
}

// pythonPath is the interpreter: the repo venv in dev, the bundled runtime when packaged.
func (l Layout) pythonPath() string {
	if l.Packaged {
		if runtime.GOOS == "windows" {
			return filepath.Join(l.AppDir, "runtime", "python", "python.exe")
		}
		return filepath.Join(l.AppDir, "runtime", "python", "bin", "python3")
	}
	if runtime.GOOS == "windows" {
		return filepath.Join(l.AppDir, ".venv", "Scripts", "python.exe")
	}
	return filepath.Join(l.AppDir, ".venv", "bin", "python")
}

func (l Layout) pagesDir() string {
	if l.Packaged {
		return filepath.Join(l.AppDir, "pages")
	}
	return filepath.Join(l.AppDir, "HxTechPages")
}

func isDir(p string) bool { st, err := os.Stat(p); return err == nil && st.IsDir() }
