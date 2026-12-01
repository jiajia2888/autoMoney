package benchmark

import (
	"automoney/util/proctree"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type PythonCrawler struct{ Python, Script, Profile, CredentialsFile string }

func (p PythonCrawler) execute(ctx context.Context, args ...string) ([]byte, error) {
	python, err := filepath.Abs(p.Python)
	if err != nil {
		return nil, err
	}
	script, err := filepath.Abs(p.Script)
	if err != nil {
		return nil, err
	}
	profile, err := filepath.Abs(p.Profile)
	if err != nil {
		return nil, err
	}
	if _, err = os.Stat(python); err != nil {
		return nil, fmt.Errorf("采集环境未安装，请运行 make collector-setup")
	}
	cmd := exec.CommandContext(ctx, python, append([]string{script, "--profile", profile}, args...)...)
	for _, v := range os.Environ() {
		if !strings.HasPrefix(v, "PYTHONPATH=") && !strings.HasPrefix(v, "PYTHONHOME=") && !strings.HasPrefix(v, "VIRTUAL_ENV=") {
			cmd.Env = append(cmd.Env, v)
		}
	}
	cmd.Env = append(cmd.Env, "PYTHONUNBUFFERED=1")
	proctree.Group(cmd)
	cmd.WaitDelay = 5 * time.Second
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &bytes.Buffer{}
	err = cmd.Run()
	if ctx.Err() != nil {
		return nil, fmt.Errorf("采集超时或任务取消")
	}
	var envelope struct {
		Error string `json:"error"`
	}
	_ = json.Unmarshal(out.Bytes(), &envelope)
	if err != nil {
		if envelope.Error != "" {
			return nil, fmt.Errorf("%s", envelope.Error)
		}
		return nil, fmt.Errorf("采集进程失败，请运行 make collector-doctor 检查环境")
	}
	if envelope.Error != "" {
		return nil, fmt.Errorf("%s", envelope.Error)
	}
	return out.Bytes(), nil
}
func (p PythonCrawler) FetchPosts(ctx context.Context, r Request) (Result, error) {
	args := []string{"--mode", "collect", "--url", r.HomepageURL, "--max-items", strconv.Itoa(r.MaxItems)}
	if p.CredentialsFile != "" {
		path, err := filepath.Abs(p.CredentialsFile)
		if err != nil {
			return Result{}, fmt.Errorf("登录配置路径无效")
		}
		args = append(args, "--credentials-file", path)
	}
	out, err := p.execute(ctx, args...)
	if err != nil {
		return Result{}, err
	}
	var result Result
	if err = json.Unmarshal(out, &result); err != nil {
		return result, fmt.Errorf("采集响应格式错误")
	}
	if len(result.Posts) == 0 {
		return result, fmt.Errorf("未获取作品，无法确认账号无作品；请检查登录或验证提示")
	}
	if len(result.Posts) > r.MaxItems {
		return result, fmt.Errorf("采集器超过任务数量上限")
	}
	for _, v := range result.Posts {
		if v.PlatformID == "" || v.Likes < 0 {
			return result, fmt.Errorf("采集响应含无效作品")
		}
		if !strings.HasPrefix(v.URL, "https://www.douyin.com/video/") && !strings.HasPrefix(v.URL, "https://www.xiaohongshu.com/explore/") {
			return result, fmt.Errorf("采集响应含无效作品链接")
		}
	}
	return result, nil
}
func (p PythonCrawler) Login(ctx context.Context) error {
	args := []string{"--mode", "login"}
	if p.CredentialsFile != "" {
		if path, err := filepath.Abs(p.CredentialsFile); err == nil {
			args = append(args, "--credentials-file", path)
		}
	}
	_, err := p.execute(ctx, args...)
	return err
}

func (p PythonCrawler) ResolveCreator(ctx context.Context, query string) (string, string, error) {
	args := []string{"--mode", "resolve", "--url", query}
	if p.CredentialsFile != "" {
		if path, err := filepath.Abs(p.CredentialsFile); err == nil {
			args = append(args, "--credentials-file", path)
		}
	}
	out, err := p.execute(ctx, args...)
	if err != nil {
		return "", "", err
	}
	var res struct {
		UserID      string `json:"user_id"`
		HomepageURL string `json:"homepage_url"`
	}
	if err := json.Unmarshal(out, &res); err != nil || res.UserID == "" {
		return "", "", fmt.Errorf("无法解析该小红书博主身份")
	}
	return res.UserID, res.HomepageURL, nil
}
