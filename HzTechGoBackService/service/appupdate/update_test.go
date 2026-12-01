package appupdate

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"
)

func TestFullDownloadRechecksJobsBeforeBackupAndInstall(t *testing.T) {
	pub, priv, _ := ed25519.GenerateKey(nil)
	m, srv := release(t, priv, "0.1.2", []byte("full-installer"))
	s := &Service{Version: "0.1.1", Packaged: true, ManifestURL: srv.URL + "/latest.json", DataDir: t.TempDir(), PublicKey: pub,
		Busy:   func() string { return "刚启动的生成任务" },
		Backup: func(string) error { t.Fatal("backed up while busy"); return nil },
		Launch: func(string) error { t.Fatal("installed while busy"); return nil },
	}
	if err := s.install(m); err == nil || !strings.Contains(err.Error(), "任务完成") {
		t.Fatalf("expected busy error after download, got %v", err)
	}
}

func release(t *testing.T, priv ed25519.PrivateKey, version string, payload []byte) (Manifest, *httptest.Server) {
	sum := sha256.Sum256(payload)
	sha := hex.EncodeToString(sum[:])
	m := Manifest{Version: version, Notes: "测试", URL: "setup.exe", SHA256: sha, Size: int64(len(payload)), Signature: base64.StdEncoding.EncodeToString(ed25519.Sign(priv, SignedMessage(version, sha)))}
	var served = payload
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/latest.json" {
			json.NewEncoder(w).Encode(m)
			return
		}
		w.Write(served)
	}))
	t.Cleanup(srv.Close)
	return m, srv
}

func TestSignedUpdateDownloadsVerifiesAndLaunches(t *testing.T) {
	pub, priv, _ := ed25519.GenerateKey(nil)
	payload := []byte("installer-bytes")
	_, srv := release(t, priv, "0.1.1", payload)
	launched, quit, backedUp := "", make(chan bool, 1), ""
	s := &Service{Version: "0.1.0", Packaged: true, ManifestURL: srv.URL + "/latest.json", DataDir: t.TempDir(), PublicKey: pub,
		Busy:   func() string { return "" },
		Backup: func(dst string) error { backedUp = dst; return os.WriteFile(dst, []byte("db"), 0600) },
		Launch: func(p string) error { launched = p; return nil },
		Quit:   func() { quit <- true }}
	st, err := s.Check(context.Background())
	if err != nil || !st.Available || st.Latest != "0.1.1" {
		t.Fatal(st, err)
	}
	if err = s.Start(); err != nil {
		t.Fatal(err)
	}
	select {
	case <-quit:
	case <-time.After(5 * time.Second):
		t.Fatal("never quit", s.Status())
	}
	if got, _ := os.ReadFile(launched); string(got) != string(payload) || backedUp == "" {
		t.Fatal("wrong installer launched or no backup", launched, backedUp)
	}
}

func TestRejectsForeignKeyTamperedBytesBusyAndDevBuild(t *testing.T) {
	pub, _, _ := ed25519.GenerateKey(nil)
	_, otherPriv, _ := ed25519.GenerateKey(nil)
	_, srv := release(t, otherPriv, "0.2.0", []byte("x"))
	s := &Service{Version: "0.1.0", Packaged: true, ManifestURL: srv.URL + "/latest.json", DataDir: t.TempDir(), PublicKey: pub}
	if _, err := s.Check(context.Background()); err == nil {
		t.Fatal("foreign signature accepted")
	}

	pub2, priv2, _ := ed25519.GenerateKey(nil)
	m, _ := release(t, priv2, "0.2.0", []byte("real"))
	evil := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/latest.json" {
			json.NewEncoder(w).Encode(m)
			return
		}
		w.Write([]byte("fake")) // same length, different bytes
	}))
	defer evil.Close()
	launched := false
	s = &Service{Version: "0.1.0", Packaged: true, ManifestURL: evil.URL + "/latest.json", DataDir: t.TempDir(), PublicKey: pub2, Launch: func(string) error { launched = true; return nil }}
	if _, err := s.Check(context.Background()); err != nil {
		t.Fatal(err)
	}
	s.Busy = func() string { return "数字人 1 条" }
	if err := s.Start(); err == nil {
		t.Fatal("upgrade started while busy")
	}
	s.Busy = nil
	if err := s.Start(); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 50 && s.Status().State == "downloading"; i++ {
		time.Sleep(50 * time.Millisecond)
	}
	if st := s.Status(); st.State != "error" || launched {
		t.Fatal("tampered installer not rejected", st)
	}
	s.Packaged = false
	if err := s.Start(); err == nil {
		t.Fatal("dev build allowed to self-update")
	}
	if !Newer("0.10.0", "0.9.9") || Newer("0.1.0", "0.1.0") || Newer("0.0.9", "0.1.0") {
		t.Fatal("version compare")
	}
}
