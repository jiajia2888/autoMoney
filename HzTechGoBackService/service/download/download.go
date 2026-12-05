package download

import (
	"automoney/dao"
	"automoney/util/proctree"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"gorm.io/gorm"
)

var ErrBusy = errors.New("正在下载另一条视频，请完成后重试")
var numericID = regexp.MustCompile(`^[0-9]{10,30}$`)
var xhsID = regexp.MustCompile(`^[a-fA-F0-9]{24}$`)
var localID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)

type Job struct {
	Status   string `json:"status"`
	Error    string `json:"error,omitempty"`
	Bytes    int64  `json:"bytes,omitempty"`
	Filename string `json:"filename,omitempty"`
}
type Service struct {
	DB                                         *gorm.DB
	Python, Script, Root, Credentials, Profile string
	XhsScript, XhsCredentials, XhsProfile      string
	Ctx                                        context.Context
	Run                                        func(context.Context, dao.Video) error
	WechatRun                                  func(context.Context, dao.Video, string) error
	SearchRun                                  func(context.Context, dao.Video, string) error
	mu                                         sync.Mutex
	jobs                                       map[uint64]Job
	busy                                       bool
	wg                                         sync.WaitGroup
}

func (s *Service) video(id uint64) (dao.Video, error) {
	var v dao.Video
	var a dao.BenchmarkAccount
	if s.DB.First(&v, id).Error != nil || s.DB.First(&a, v.AccountID).Error != nil {
		return v, gorm.ErrRecordNotFound
	}
	if a.Platform == "wx" && s.WechatRun != nil && v.PlatformID != "" && len(v.PlatformID) <= 191 && v.Nonce != "" {
		return v, nil
	}
	if a.Platform == "xhs" && xhsID.MatchString(v.PlatformID) && strings.HasPrefix(v.URL, "https://www.xiaohongshu.com/explore/"+v.PlatformID) {
		return v, nil
	}
	if a.Platform == "local" && localID.MatchString(v.PlatformID) {
		return v, nil
	}
	if a.Platform != "dy" || !numericID.MatchString(v.PlatformID) || v.URL != "https://www.douyin.com/video/"+v.PlatformID {
		return v, errors.New("仅支持已收录的抖音、视频号、小红书或本地上传视频")
	}
	return v, nil
}
func (s *Service) isWechat(v dao.Video) bool {
	var a dao.BenchmarkAccount
	return s.DB.First(&a, v.AccountID).Error == nil && a.Platform == "wx"
}
func (s *Service) isXhs(v dao.Video) bool {
	var a dao.BenchmarkAccount
	return s.DB.First(&a, v.AccountID).Error == nil && a.Platform == "xhs"
}
func (s *Service) isLocal(v dao.Video) bool {
	var a dao.BenchmarkAccount
	return s.DB.First(&a, v.AccountID).Error == nil && a.Platform == "local"
}
func (s *Service) LocalVideoPath(platformID string) (string, error) {
	if !localID.MatchString(platformID) {
		return "", errors.New("无效的本地视频标识")
	}
	return filepath.Join(filepath.Dir(s.Root), "local", platformID+".mp4"), nil
}
func (s *Service) path(v dao.Video) string {
	if s.isWechat(v) {
		return filepath.Join(filepath.Dir(s.Root), "wechat", fmt.Sprintf("%d-%x.mp4", v.ID, sha256.Sum256([]byte(v.PlatformID))))
	}
	if s.isXhs(v) {
		return filepath.Join(filepath.Dir(s.Root), "xhs", v.PlatformID+".mp4")
	}
	if s.isLocal(v) {
		return filepath.Join(filepath.Dir(s.Root), "local", v.PlatformID+".mp4")
	}
	return filepath.Join(s.Root, v.PlatformID+".mp4")
}
func (s *Service) verified(v dao.Video) (Job, error) {
	p := s.path(v)
	info, err := os.Lstat(p)
	if errors.Is(err, os.ErrNotExist) {
		return Job{Status: "not_started"}, nil
	}
	if err != nil {
		return Job{}, errors.New("无法读取本机视频文件")
	}
	maxSize := int64(150 * 1024 * 1024)
	if s.isLocal(v) {
		maxSize = 500 * 1024 * 1024
	}
	if !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > maxSize {
		return Job{}, errors.New("本机视频文件无效")
	}
	ctx, cancel := context.WithTimeout(s.Ctx, 20*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, "ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", p).Output()
	var probe struct {
		Streams []struct {
			Type string `json:"codec_type"`
		} `json:"streams"`
	}
	if err == nil && json.Unmarshal(out, &probe) == nil {
		for _, stream := range probe.Streams {
			if stream.Type == "video" {
				return Job{Status: "success", Bytes: info.Size(), Filename: filepath.Base(p)}, nil
			}
		}
	}
	return Job{}, errors.New("本机视频未通过完整性校验")
}
func (s *Service) Get(id uint64) (Job, error) {
	v, err := s.video(id)
	if err != nil {
		return Job{}, err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if j, ok := s.jobs[id]; ok {
		if j.Status == "success" {
			info, e := os.Lstat(s.path(v))
			if errors.Is(e, os.ErrNotExist) {
				delete(s.jobs, id)
				return Job{Status: "not_started"}, nil
			}
			if e != nil || !info.Mode().IsRegular() || info.Size() != j.Bytes {
				return Job{}, errors.New("本机视频文件已变动，请检查后重试")
			}
		}
		return j, nil
	}
	j, err := s.verified(v)
	if err != nil {
		return Job{}, err
	}
	if j.Status == "success" {
		if s.jobs == nil {
			s.jobs = map[uint64]Job{}
		}
		s.jobs[id] = j
	}
	return j, nil
}

// DownloadedIDs returns verified local files before list pagination is applied.
// Missing and incomplete files remain in the not-downloaded category.
func (s *Service) DownloadedIDs(ctx context.Context) ([]uint64, error) {
	var rows []struct {
		ID         uint64
		PlatformID string
		Platform   string
	}
	err := s.DB.WithContext(ctx).Table("videos").Select("videos.id, videos.platform_id, benchmark_accounts.platform").Joins("JOIN benchmark_accounts ON benchmark_accounts.id = videos.account_id").Scan(&rows).Error
	if err != nil {
		return nil, err
	}
	ids := make([]uint64, 0)
	for _, row := range rows {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		var p string
		if row.Platform == "wx" {
			p = filepath.Join(filepath.Dir(s.Root), "wechat", fmt.Sprintf("%d-%x.mp4", row.ID, sha256.Sum256([]byte(row.PlatformID))))
		} else if row.Platform == "xhs" && xhsID.MatchString(row.PlatformID) {
			p = filepath.Join(filepath.Dir(s.Root), "xhs", row.PlatformID+".mp4")
		} else if row.Platform == "dy" && numericID.MatchString(row.PlatformID) {
			p = filepath.Join(s.Root, row.PlatformID+".mp4")
		} else if row.Platform == "local" && localID.MatchString(row.PlatformID) {
			p = filepath.Join(filepath.Dir(s.Root), "local", row.PlatformID+".mp4")
		} else {
			continue
		}
		info, err := os.Lstat(p)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		if !info.Mode().IsRegular() || info.Size() <= 0 {
			continue
		}
		j, err := s.Get(row.ID)
		if err == nil && j.Status == "success" {
			ids = append(ids, row.ID)
		}
	}
	return ids, nil
}

func (s *Service) Start(id uint64) (Job, error) {
	if _, err := s.Get(id); err != nil {
		return Job{}, err
	}
	v, err := s.video(id)
	if err != nil {
		return Job{}, err
	}
	if s.isXhs(v) && v.Nonce == "normal" {
		return Job{}, errors.New("该作品为小红书图文笔记（非视频），请点击“提取文案”获取完整图文正文或点“原笔记”查看图片")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if j, ok := s.jobs[id]; ok && (j.Status == "success" || j.Status == "running") {
		return j, nil
	}
	if s.busy {
		return Job{}, ErrBusy
	}
	if s.Ctx.Err() != nil {
		return Job{}, errors.New("下载服务正在停止")
	}
	if s.jobs == nil {
		s.jobs = map[uint64]Job{}
	}
	job := Job{Status: "running"}
	s.jobs[id] = job
	s.busy = true
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		ctx, cancel := context.WithTimeout(s.Ctx, 4*time.Minute)
		defer cancel()
		run := s.Run
		if run == nil {
			run = s.runPython
		}
		var err error
		if s.isLocal(v) && v.Source == "wx_search_import" {
			if s.SearchRun == nil {
				err = errors.New("搜索片源下载未接线，请重启服务")
			} else {
				err = s.SearchRun(ctx, v, s.path(v))
			}
		} else if s.isWechat(v) {
			err = s.WechatRun(ctx, v, s.path(v))
		} else if s.isXhs(v) && s.Run == nil {
			err = s.runXhsPython(ctx, v)
		} else {
			err = run(ctx, v)
		}
		result := Job{Status: "error", Error: "下载未完成，请重试"}
		if err != nil {
			result.Error = err.Error()
		} else {
			result, err = s.verified(v)
			if err != nil || result.Status != "success" {
				result = Job{Status: "error", Error: "未取得有效视频文件"}
			}
		}
		s.mu.Lock()
		s.jobs[id] = result
		s.busy = false
		s.mu.Unlock()
	}()
	return job, nil
}
func (s *Service) File(id uint64) (string, string, error) {
	j, err := s.Get(id)
	if err != nil {
		return "", "", err
	}
	if j.Status != "success" {
		return "", "", errors.New("视频尚未下载完成")
	}
	v, err := s.video(id)
	if err != nil {
		return "", "", err
	}
	p := s.path(v)
	info, err := os.Lstat(p)
	if err != nil || !info.Mode().IsRegular() || info.Size() != j.Bytes {
		return "", "", errors.New("视频文件已变动，请重新检查")
	}
	return p, j.Filename, nil
}
func (s *Service) Wait() { s.wg.Wait() }
func (s *Service) runPython(ctx context.Context, v dao.Video) error {
	return s.execDownloadScript(ctx, s.Script, v.URL, s.Root, s.Credentials, s.Profile)
}
func (s *Service) runXhsPython(ctx context.Context, v dao.Video) error {
	script := s.XhsScript
	if script == "" {
		script = filepath.Join(filepath.Dir(s.Script), "download_xhs.py")
	}
	return s.execDownloadScript(ctx, script, v.URL, filepath.Join(filepath.Dir(s.Root), "xhs"), s.XhsCredentials, s.XhsProfile)
}
func (s *Service) execDownloadScript(ctx context.Context, script, url, outDir, creds, profile string) error {
	abs := func(p string) string { a, _ := filepath.Abs(p); return a }
	cmd := exec.CommandContext(ctx, abs(s.Python), abs(script), "--url", url, "--output-dir", abs(outDir), "--credentials-file", abs(creds), "--profile", abs(profile))
	for _, item := range os.Environ() {
		if !strings.HasPrefix(item, "PYTHONPATH=") && !strings.HasPrefix(item, "PYTHONHOME=") && !strings.HasPrefix(item, "VIRTUAL_ENV=") {
			cmd.Env = append(cmd.Env, item)
		}
	}
	proctree.Group(cmd)
	cmd.WaitDelay = 5 * time.Second
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &bytes.Buffer{}
	err := cmd.Run()
	if ctx.Err() != nil {
		return errors.New("下载超时或服务已停止，请重试")
	}
	var result struct {
		Error string `json:"error"`
		Bytes int64  `json:"bytes"`
	}
	if json.Unmarshal(out.Bytes(), &result) != nil {
		return errors.New("下载进程未返回有效结果")
	}
	if result.Error != "" {
		return fmt.Errorf("%s", result.Error)
	}
	if err != nil || result.Bytes <= 0 {
		return errors.New("下载未完成")
	}
	return nil
}
func (s *Service) ExtractXhsNote(ctx context.Context, v dao.Video) (string, string, error) {
	abs := func(p string) string { a, _ := filepath.Abs(p); return a }
	script := s.XhsScript
	if script == "" {
		script = filepath.Join(filepath.Dir(s.Script), "download_xhs.py")
	}
	cmd := exec.CommandContext(ctx, abs(s.Python), abs(script), "--extract-note", "--url", v.URL, "--credentials-file", abs(s.XhsCredentials), "--profile", abs(s.XhsProfile))
	for _, item := range os.Environ() {
		if !strings.HasPrefix(item, "PYTHONPATH=") && !strings.HasPrefix(item, "PYTHONHOME=") && !strings.HasPrefix(item, "VIRTUAL_ENV=") {
			cmd.Env = append(cmd.Env, item)
		}
	}
	proctree.Group(cmd)
	cmd.WaitDelay = 5 * time.Second
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &bytes.Buffer{}
	err := cmd.Run()
	if ctx.Err() != nil {
		return "", "", errors.New("提取超时或已取消")
	}
	var result struct {
		Text    string `json:"text"`
		Caption string `json:"caption"`
		Error   string `json:"error"`
	}
	if json.Unmarshal(out.Bytes(), &result) != nil {
		return "", "", errors.New("小红书正文提取未返回有效结果")
	}
	if result.Error != "" {
		return "", "", fmt.Errorf("%s", result.Error)
	}
	if err != nil || strings.TrimSpace(result.Text) == "" {
		return "", "", errors.New("未能读取小红书笔记正文")
	}
	return result.Text, result.Caption, nil
}

type CommentItem struct {
	ID          string        `json:"id"`
	Nickname    string        `json:"nickname"`
	Content     string        `json:"content"`
	Likes       int64         `json:"likes"`
	IPLocation  string        `json:"ip_location"`
	CreateTime  int64         `json:"create_time"`
	SubComments []CommentItem `json:"sub_comments,omitempty"`
}

type CommentsResult struct {
	PlatformID string        `json:"platform_id"`
	Total      int64         `json:"total"`
	Likes      int64         `json:"likes"`
	Favorites  int64         `json:"favorites"`
	Shares     int64         `json:"shares"`
	Comments   []CommentItem `json:"comments"`
}

func (s *Service) ExtractXhsComments(ctx context.Context, id uint64) (CommentsResult, error) {
	v, err := s.video(id)
	if err != nil {
		return CommentsResult{}, err
	}
	if !s.isXhs(v) {
		return CommentsResult{}, errors.New("当前仅支持小红书笔记评论提取")
	}
	abs := func(p string) string { a, _ := filepath.Abs(p); return a }
	script := s.XhsScript
	if script == "" {
		script = filepath.Join(filepath.Dir(s.Script), "download_xhs.py")
	}
	c, cancel := context.WithTimeout(ctx, 35*time.Second)
	defer cancel()
	cmd := exec.CommandContext(c, abs(s.Python), abs(script), "--extract-comments", "--url", v.URL, "--credentials-file", abs(s.XhsCredentials), "--profile", abs(s.XhsProfile))
	for _, item := range os.Environ() {
		if !strings.HasPrefix(item, "PYTHONPATH=") && !strings.HasPrefix(item, "PYTHONHOME=") && !strings.HasPrefix(item, "VIRTUAL_ENV=") {
			cmd.Env = append(cmd.Env, item)
		}
	}
	proctree.Group(cmd)
	cmd.WaitDelay = 5 * time.Second
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &bytes.Buffer{}
	runErr := cmd.Run()
	if c.Err() != nil {
		return CommentsResult{}, errors.New("拉取小红书评论超时，请稍后重试")
	}
	var res struct {
		CommentsResult
		Error string `json:"error"`
	}
	if json.Unmarshal(out.Bytes(), &res) != nil {
		return CommentsResult{}, errors.New("拉取小红书评论未返回有效结果")
	}
	if res.Error != "" {
		return CommentsResult{}, fmt.Errorf("%s", res.Error)
	}
	if runErr != nil {
		return CommentsResult{}, errors.New("拉取小红书评论未完成")
	}
	updates := map[string]any{}
	if res.Likes > 0 {
		updates["likes"] = res.Likes
	}
	if res.Favorites >= 0 {
		updates["favorites"] = res.Favorites
	}
	if res.Total >= 0 {
		updates["comments"] = res.Total
	}
	if res.Shares >= 0 {
		updates["shares"] = res.Shares
	}
	if len(updates) > 0 {
		s.DB.Model(&dao.Video{}).Where("id = ?", v.ID).Updates(updates)
	}
	return res.CommentsResult, nil
}
