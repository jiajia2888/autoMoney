// Package wechatsearch adapts the local wx_channel bridge without sharing the
// promote web login or importing platform protocols from the reference app.
package wechatsearch

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

type Object = map[string]any
type Bridge interface {
	Request(context.Context, string, url.Values) (Object, error)
	DownloadPlay(ctx context.Context, mediaURL, decodeKey, dest string) (int64, error)
}
type Client struct {
	TokenFile string
	HTTP      *http.Client
}

func NewClient(tokenFile string) *Client {
	return &Client{TokenFile: tokenFile, HTTP: &http.Client{Transport: &http.Transport{Proxy: nil}, Timeout: 75 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
}
func (b *Client) Request(ctx context.Context, path string, q url.Values) (Object, error) {
	req, e := http.NewRequestWithContext(ctx, "GET", "http://127.0.0.1:2026"+path+"?"+q.Encode(), nil)
	if e != nil {
		return nil, errors.New("桥接请求无效")
	}
	token, e := os.ReadFile(b.TokenFile)
	if e != nil {
		return nil, errors.New("缺少本机桥接访问令牌，请先准备并启动桥接")
	}
	req.Header.Set("X-Local-Auth", strings.TrimSpace(string(token)))
	res, e := b.HTTP.Do(req)
	if e != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, errors.New("无法连接本机视频号桥接（2026端口），请检查桥接服务")
	}
	defer res.Body.Close()
	if res.StatusCode == 401 || res.StatusCode == 403 {
		return nil, errors.New("桥接授权失败，请检查本工作区节点令牌")
	}
	if res.StatusCode != 200 {
		return nil, fmt.Errorf("桥接请求失败（HTTP %d）", res.StatusCode)
	}
	raw, e := io.ReadAll(io.LimitReader(res.Body, (8<<20)+1))
	if e != nil || len(raw) > 8<<20 {
		return nil, errors.New("桥接响应读取失败或超过8MiB")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var data Object
	if dec.Decode(&data) != nil || data == nil {
		return nil, errors.New("桥接未返回有效JSON对象")
	}
	var extra any
	if dec.Decode(&extra) != io.EOF {
		return nil, errors.New("桥接响应包含无效附加内容")
	}
	return unwrap(data)
}

// DownloadPlay streams decrypted media from the local bridge play proxy.
// mediaURL must already include any required urlToken; decodeKey may be empty.
func (b *Client) DownloadPlay(ctx context.Context, mediaURL, decodeKey, dest string) (int64, error) {
	if !strings.HasPrefix(mediaURL, "https://") || strings.ContainsAny(mediaURL, "\r\n") {
		return 0, errors.New("媒体地址无效，未开始下载")
	}
	q := url.Values{"url": {mediaURL}}
	if strings.TrimSpace(decodeKey) != "" {
		q.Set("key", decodeKey)
	}
	req, e := http.NewRequestWithContext(ctx, "GET", "http://127.0.0.1:2026/api/video/play?"+q.Encode(), nil)
	if e != nil {
		return 0, errors.New("桥接下载请求无效")
	}
	token, e := os.ReadFile(b.TokenFile)
	if e != nil {
		return 0, errors.New("缺少本机桥接访问令牌，请先准备并启动桥接")
	}
	req.Header.Set("X-Local-Auth", strings.TrimSpace(string(token)))
	// Play downloads can exceed the short JSON API timeout used by Request().
	httpClient := b.HTTP
	if httpClient == nil || httpClient.Timeout > 0 && httpClient.Timeout < 4*time.Minute {
		httpClient = &http.Client{
			Transport: &http.Transport{Proxy: nil},
			Timeout:   4 * time.Minute,
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return http.ErrUseLastResponse
			},
		}
	}
	res, e := httpClient.Do(req)
	if e != nil {
		if ctx.Err() != nil {
			return 0, ctx.Err()
		}
		return 0, errors.New("无法连接本机视频号桥接下载通道")
	}
	defer res.Body.Close()
	if res.StatusCode == 401 || res.StatusCode == 403 {
		return 0, errors.New("桥接授权失败，请检查本工作区节点令牌")
	}
	if res.StatusCode != 200 {
		return 0, fmt.Errorf("桥接下载失败（HTTP %d）", res.StatusCode)
	}
	if e := os.MkdirAll(filepath.Dir(dest), 0700); e != nil {
		return 0, errors.New("创建本机媒体目录失败")
	}
	tmp := dest + ".part"
	_ = os.Remove(tmp)
	f, e := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if e != nil {
		return 0, errors.New("创建临时视频文件失败")
	}
	var size int64
	header := make([]byte, 0, 32)
	buf := make([]byte, 256<<10)
	ok := false
	defer func() {
		_ = f.Close()
		if !ok {
			_ = os.Remove(tmp)
		}
	}()
	for {
		n, readErr := res.Body.Read(buf)
		if n > 0 {
			size += int64(n)
			if size > 500<<20 {
				return 0, errors.New("视频超过本机单文件500MB上限")
			}
			if len(header) < 32 {
				need := 32 - len(header)
				if need > n {
					need = n
				}
				header = append(header, buf[:need]...)
			}
			if _, e = f.Write(buf[:n]); e != nil {
				return 0, errors.New("写入本机视频失败")
			}
		}
		if readErr == io.EOF {
			break
		}
		if readErr != nil {
			if ctx.Err() != nil {
				return 0, ctx.Err()
			}
			return 0, errors.New("桥接下载中断")
		}
	}
	if len(header) < 12 || string(header[4:8]) != "ftyp" {
		return 0, errors.New("下载内容未通过MP4校验，未导入购物车")
	}
	if e = f.Sync(); e != nil {
		return 0, errors.New("同步本机视频失败")
	}
	if e = f.Close(); e != nil {
		return 0, errors.New("关闭临时视频失败")
	}
	if e = os.Rename(tmp, dest); e != nil {
		_ = os.Remove(tmp)
		return 0, errors.New("保存本机视频失败")
	}
	ok = true
	return size, nil
}

func unwrap(data Object) (Object, error) {
	for depth := 0; depth < 7; depth++ {
		if data["success"] == false {
			return nil, errors.New("桥接操作失败，请检查视频号页面状态")
		}
		for _, k := range []string{"code", "errCode", "errcode"} {
			if v, ok := data[k]; ok && v != nil && fmt.Sprint(v) != "0" {
				return nil, errors.New("桥接或微信返回业务错误，未采信结果")
			}
		}
		for _, k := range []string{"BaseResponse", "baseResponse", "baseResp"} {
			if obj, ok := data[k].(map[string]any); ok {
				for _, f := range []string{"Ret", "ret"} {
					if v, ok := obj[f]; ok && fmt.Sprint(v) != "0" {
						return nil, errors.New("微信拒绝请求，未采信结果")
					}
				}
			}
		}
		if inner, ok := data["data"].(map[string]any); ok {
			data = inner
		} else {
			return data, nil
		}
	}
	return nil, errors.New("桥接响应嵌套过深")
}

type Status struct {
	State       string `json:"state"`
	Message     string `json:"message"`
	Clients     int    `json:"clients"`
	SearchReady bool   `json:"search_ready"`
	DetailReady bool   `json:"detail_ready"`
}

// BridgeStatus reports local bridge readiness without a search task service.
func BridgeStatus(ctx context.Context, b Bridge) Status { return status(ctx, b) }

func status(ctx context.Context, b Bridge) Status {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	raw, e := b.Request(ctx, "/api/channels/status", nil)
	if e != nil {
		return Status{State: "offline", Message: e.Error()}
	}
	st := Status{State: "waiting", Message: "桥接在线，尚未收到可执行搜索的视频号页面连接", Clients: integer(raw["clients"]), SearchReady: integer(raw["search_ready_clients"]) > 0, DetailReady: integer(raw["profile_ready_clients"]) > 0}
	fresh := 0
	if rows, ok := raw["client_list"].([]any); ok {
		for _, r := range rows {
			if m, ok := r.(map[string]any); ok && m["fresh"] == true {
				fresh++
			}
		}
	}
	if fresh > 1 {
		st.State = "multiple"
		st.Message = "检测到多个活跃页面，请仅保留一个执行会话"
		st.SearchReady = false
		st.DetailReady = false
	} else if st.SearchReady {
		st.State = "ready"
		st.Message = "关键词搜索已就绪"
		if !st.DetailReady {
			st.Message += "，详情能力尚未就绪"
		}
	}
	return st
}
func integer(v any) int { n, _ := json.Number(fmt.Sprint(v)).Int64(); return int(n) }
func text(v any) string {
	switch n := v.(type) {
	case string:
		return n
	case json.Number:
		return n.String()
	default:
		return ""
	}
}

// nextSearchCursor accepts both historical lastBuffer/nextMarker and current lastBuff.
func nextSearchCursor(raw Object) string {
	for _, key := range []string{"lastBuffer", "lastBuff", "nextMarker"} {
		if next := text(raw[key]); next != "" {
			return next
		}
	}
	return ""
}

type Result struct {
	ObjectID       string `json:"object_id"`
	AuthorID       string `json:"author_id"`
	AuthorName     string `json:"author_name"`
	Title          string `json:"title"`
	FavCount       *int64 `json:"fav_count"`
	LikeCount      *int64 `json:"like_count"`
	CommentCount   *int64 `json:"comment_count"`
	ForwardCount   *int64 `json:"forward_count"`
	DetailVerified bool   `json:"detail_verified"`
}

var objectIDPattern = regexp.MustCompile(`^[0-9]{1,256}$`)

// ParseFeedItem normalizes one bridge feed/profile object and returns its nonce.
func ParseFeedItem(raw Object) (Result, string, error) { return normalize(raw) }

// SearchCursor returns the next-page marker from a search response.
func SearchCursor(raw Object) string { return nextSearchCursor(raw) }

func normalize(raw Object) (Result, string, error) {
	contact, _ := raw["contact"].(map[string]any)
	desc, _ := raw["objectDesc"].(map[string]any)
	out := Result{ObjectID: text(raw["id"]), AuthorID: text(contact["username"]), AuthorName: text(contact["nickname"]), Title: text(desc["description"])}
	if !objectIDPattern.MatchString(out.ObjectID) || out.AuthorID == "" || len(out.AuthorID) > 191 {
		return out, "", errors.New("搜索结果缺少有效作品或作者ID")
	}
	if len([]rune(out.Title)) > 2000 {
		out.Title = string([]rune(out.Title)[:2000])
	}
	if len([]rune(out.AuthorName)) > 80 {
		out.AuthorName = string([]rune(out.AuthorName)[:80])
	}
	if len(text(raw["objectNonceId"])) > 4096 {
		return out, "", errors.New("作品详情标识长度异常")
	}
	for key, dest := range map[string]**int64{"favCount": &out.FavCount, "likeCount": &out.LikeCount, "commentCount": &out.CommentCount, "forwardCount": &out.ForwardCount} {
		v := raw[key]
		if v == nil {
			continue
		}
		n, ok := v.(json.Number)
		if !ok {
			return out, "", errors.New("互动计数不是原始整数")
		}
		num, e := n.Int64()
		if e != nil || num < 0 {
			return out, "", errors.New("互动计数无效")
		}
		*dest = &num
	}
	return out, text(raw["objectNonceId"]), nil
}
