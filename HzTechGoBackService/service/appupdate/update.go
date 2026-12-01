// Package appupdate checks a signed release manifest and installs a newer
// Windows build. The manifest and installer are only trusted when the
// installer's SHA-256 is signed by the release key compiled into the program.
package appupdate

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Manifest is latest.json next to the installers.
type Manifest struct {
	Version   string `json:"version"`
	Notes     string `json:"notes"`
	URL       string `json:"url"` // absolute, or relative to the manifest URL
	SHA256    string `json:"sha256"`
	Size      int64  `json:"size"`
	Signature string `json:"signature"` // base64 ed25519 over SignedMessage
}

// SignedMessage binds the version to the exact installer bytes.
func SignedMessage(version, sha string) []byte {
	return []byte("automoney-release\n" + version + "\n" + strings.ToLower(sha))
}

type Status struct {
	Version   string `json:"version"`
	Packaged  bool   `json:"packaged"`
	UpdateURL string `json:"update_url"`
	Latest    string `json:"latest,omitempty"`
	Notes     string `json:"notes,omitempty"`
	Available bool   `json:"available"`
	State     string `json:"state"` // idle | downloading | installing | error
	Progress  int    `json:"progress"`
	Error     string `json:"error,omitempty"`
	CheckedAt string `json:"checked_at,omitempty"`
}

type Service struct {
	Version     string
	Packaged    bool
	ManifestURL string
	DataDir     string
	PublicKey   ed25519.PublicKey
	// Busy returns a reason when paid/long jobs are running and an upgrade must wait.
	Busy func() string
	// Backup copies the database before the installer runs migrations.
	Backup func(dst string) error
	// Launch starts the installer detached; Quit then stops this process.
	Launch func(installer string) error
	Quit   func()
	Client *http.Client

	mu       sync.Mutex
	status   Status
	manifest *Manifest
}

var versionPattern = regexp.MustCompile(`^\d+\.\d+\.\d+$`)

func (s *Service) Status() Status {
	s.mu.Lock()
	defer s.mu.Unlock()
	st := s.status
	st.Version, st.Packaged, st.UpdateURL = s.Version, s.Packaged, s.ManifestURL
	if st.State == "" {
		st.State = "idle"
	}
	return st
}

func (s *Service) client() *http.Client {
	if s.Client != nil {
		return s.Client
	}
	return &http.Client{Timeout: 30 * time.Minute}
}

// Check reads the manifest and records whether it is newer than this build.
func (s *Service) Check(ctx context.Context) (Status, error) {
	if s.ManifestURL == "" {
		return s.Status(), errors.New("未配置升级地址（config.json 的 update_url）")
	}
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, http.MethodGet, s.ManifestURL, nil)
	req.Header.Set("Cache-Control", "no-cache")
	res, err := s.client().Do(req)
	if err != nil {
		return s.Status(), fmt.Errorf("连接升级服务器失败：%v", err)
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return s.Status(), fmt.Errorf("升级服务器返回 %d", res.StatusCode)
	}
	var m Manifest
	if err = json.NewDecoder(io.LimitReader(res.Body, 64<<10)).Decode(&m); err != nil || !versionPattern.MatchString(m.Version) {
		return s.Status(), errors.New("升级清单格式无效")
	}
	if err = s.verifySignature(m); err != nil {
		return s.Status(), err
	}
	s.mu.Lock()
	s.manifest = &m
	s.status.Latest, s.status.Notes = m.Version, m.Notes
	s.status.Available = Newer(m.Version, s.Version)
	s.status.CheckedAt = time.Now().Format(time.RFC3339)
	s.mu.Unlock()
	return s.Status(), nil
}

func (s *Service) verifySignature(m Manifest) error {
	sig, err := base64.StdEncoding.DecodeString(m.Signature)
	if err != nil || len(s.PublicKey) != ed25519.PublicKeySize || !regexp.MustCompile(`^[a-fA-F0-9]{64}$`).MatchString(m.SHA256) || !ed25519.Verify(s.PublicKey, SignedMessage(m.Version, m.SHA256), sig) {
		return errors.New("升级包签名校验失败，已拒绝")
	}
	return nil
}

// Start downloads, verifies and launches the installer in the background.
func (s *Service) Start() error {
	if !s.Packaged {
		return errors.New("开发版不支持自动升级，请在 Windows 安装版中使用")
	}
	s.mu.Lock()
	m := s.manifest
	busyState := s.status.State == "downloading" || s.status.State == "installing"
	s.mu.Unlock()
	if busyState {
		return errors.New("正在升级中")
	}
	if m == nil || !Newer(m.Version, s.Version) {
		return errors.New("没有可用的新版本，请先检查更新")
	}
	if s.Busy != nil {
		if reason := s.Busy(); reason != "" {
			return errors.New("有任务正在运行，请完成后再升级：" + reason)
		}
	}
	s.set("downloading", 0, "")
	go func() {
		if err := s.install(*m); err != nil {
			s.set("error", 0, err.Error())
		}
	}()
	return nil
}

func (s *Service) set(state string, progress int, msg string) {
	s.mu.Lock()
	s.status.State, s.status.Progress, s.status.Error = state, progress, msg
	s.mu.Unlock()
}

func (s *Service) install(m Manifest) error {
	link, err := resolve(s.ManifestURL, m.URL)
	if err != nil {
		return err
	}
	dir := filepath.Join(s.DataDir, "updates")
	if err = os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	dst := filepath.Join(dir, "autoMoney-Setup-"+m.Version+".exe")
	if err = s.download(link, dst, m); err != nil {
		return err
	}
	// A full installer may take several minutes. A job can start after Start's
	// initial check; never terminate it just because the download finished.
	if s.Busy != nil {
		if reason := s.Busy(); reason != "" {
			return errors.New("安装包已下载，请等任务完成后再升级：" + reason)
		}
	}
	s.set("installing", 100, "")
	if s.Backup != nil {
		backup := filepath.Join(s.DataDir, "backups", "monitor-before-"+m.Version+"-"+time.Now().Format("20060102-150405")+".db")
		if err = os.MkdirAll(filepath.Dir(backup), 0700); err != nil {
			return err
		}
		if err = s.Backup(backup); err != nil {
			return fmt.Errorf("升级前备份数据库失败：%v", err)
		}
	}
	if err = s.Launch(dst); err != nil {
		return fmt.Errorf("启动安装程序失败：%v", err)
	}
	if s.Quit != nil {
		time.AfterFunc(time.Second, s.Quit)
	}
	return nil
}

func (s *Service) download(link, dst string, m Manifest) error {
	res, err := s.client().Get(link)
	if err != nil {
		return fmt.Errorf("下载升级包失败：%v", err)
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return fmt.Errorf("下载升级包失败：HTTP %d", res.StatusCode)
	}
	tmp := dst + ".part"
	f, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return err
	}
	defer os.Remove(tmp)
	h := sha256.New()
	var n int64
	buf := make([]byte, 1<<20)
	for {
		k, rerr := res.Body.Read(buf)
		if k > 0 {
			if _, err = f.Write(buf[:k]); err != nil {
				f.Close()
				return err
			}
			h.Write(buf[:k])
			n += int64(k)
			if m.Size > 0 {
				s.set("downloading", int(n*99/m.Size), "")
			}
		}
		if rerr == io.EOF {
			break
		}
		if rerr != nil {
			f.Close()
			return fmt.Errorf("下载中断：%v", rerr)
		}
	}
	if err = f.Close(); err != nil {
		return err
	}
	if (m.Size > 0 && n != m.Size) || !strings.EqualFold(hex.EncodeToString(h.Sum(nil)), m.SHA256) {
		return errors.New("升级包校验失败（大小或 SHA-256 不符），已删除")
	}
	return os.Rename(tmp, dst)
}

func resolve(base, ref string) (string, error) {
	b, err := url.Parse(base)
	if err != nil {
		return "", err
	}
	r, err := url.Parse(ref)
	if err != nil || ref == "" {
		return "", errors.New("升级清单缺少下载地址")
	}
	u := b.ResolveReference(r)
	if u.Scheme != "http" && u.Scheme != "https" {
		return "", errors.New("升级下载地址无效")
	}
	return u.String(), nil
}

// Newer reports whether version a > b (both x.y.z; invalid b counts as 0.0.0).
func Newer(a, b string) bool {
	pa, pb := parts(a), parts(b)
	for i := 0; i < 3; i++ {
		if pa[i] != pb[i] {
			return pa[i] > pb[i]
		}
	}
	return false
}

func parts(v string) [3]int {
	var out [3]int
	for i, p := range strings.SplitN(strings.TrimPrefix(v, "v"), ".", 3) {
		n, _ := strconv.Atoi(p)
		out[i] = n
	}
	return out
}
