package configs

import (
	"os"
	"path/filepath"
	"testing"
)

func TestLocalConfigAndWechatDNSValidation(t *testing.T) {
	t.Chdir(t.TempDir())
	t.Setenv("AUTOMONEY_WECHAT_DNS_SERVER", "")
	if err := os.WriteFile("config.json", []byte(`{"wechat_dns_server":"223.5.5.5:53"}`), 0600); err != nil {
		t.Fatal(err)
	}
	cfg, err := Load("")
	if err != nil || cfg.WechatDNSServer != "223.5.5.5:53" || cfg.WechatSessionFile == "" {
		t.Fatalf("local config failed %v", err)
	}
	path := filepath.Join(t.TempDir(), "other.json")
	_ = os.WriteFile(path, []byte(`{"wechat_dns_server":""}`), 0600)
	cfg, err = Load(path)
	if err != nil || cfg.WechatDNSServer != "" {
		t.Fatal("explicit config not preferred")
	}
	for _, value := range []string{"example.com:53", "223.5.5.5:80", "223.5.5.5"} {
		t.Setenv("AUTOMONEY_WECHAT_DNS_SERVER", value)
		if _, err = Load(path); err == nil {
			t.Fatalf("invalid DNS accepted %s", value)
		}
	}
}

func TestLayoutDevKeepsRepoPathsPackagedUsesDataDir(t *testing.T) {
	repo := t.TempDir()
	for _, d := range []string{"HxTechPages", "scripts", "svc"} {
		os.MkdirAll(filepath.Join(repo, d), 0700)
	}
	t.Chdir(filepath.Join(repo, "svc"))
	t.Setenv("AUTOMONEY_HOME", "")
	t.Setenv("AUTOMONEY_SQLITE_PATH", "")
	t.Setenv("AUTOMONEY_PAGES_DIR", "")
	t.Setenv("AUTOMONEY_PYTHON", "")
	cfg, err := Load("")
	if err != nil || cfg.Layout.Packaged || cfg.SQLitePath != filepath.Join("..", ".local", "monitor.db") || cfg.PagesDir != filepath.Join("..", "HxTechPages") || cfg.CollectorScript != filepath.Join("..", "scripts", "douyin_collector.py") {
		t.Fatalf("dev layout changed: %+v %v", cfg, err)
	}

	home := t.TempDir()
	t.Chdir(t.TempDir())
	t.Setenv("AUTOMONEY_HOME", home)
	os.WriteFile(filepath.Join(home, "config.json"), []byte(`{"address":"127.0.0.1:9011"}`), 0600)
	cfg, err = Load("")
	exe, _ := os.Executable()
	exe, _ = filepath.EvalSymlinks(exe)
	app := filepath.Dir(exe)
	if err != nil || !cfg.Layout.Packaged || cfg.SQLitePath != filepath.Join(home, "monitor.db") || cfg.ProfileDir != filepath.Join(home, "douyin-profile") {
		t.Fatalf("packaged data dir wrong: %+v %v", cfg, err)
	}
	if cfg.PagesDir != filepath.Join(app, "pages") || cfg.CollectorScript != filepath.Join(app, "scripts", "douyin_collector.py") || cfg.Layout.ToolsDir != filepath.Join(app, "runtime", "bin") {
		t.Fatalf("packaged app files wrong: %+v", cfg)
	}
	if cfg.Address != "127.0.0.1:9011" {
		t.Fatal("config.json in the data dir was not read")
	}
}
