package wechatsearch

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

type Task struct {
	ID          string    `json:"id"`
	Keyword     string    `json:"keyword"`
	State       string    `json:"state"`
	Message     string    `json:"message"`
	Pages       int       `json:"pages"`
	TargetPages int       `json:"target_pages"`
	Scanned     int       `json:"scanned"`
	Duplicates  int       `json:"duplicates"`
	HasMore     bool      `json:"has_more"`
	Results     []Result  `json:"results"`
	CreatedAt   time.Time `json:"created_at"`
	UpdatedAt   time.Time `json:"updated_at"`
}
type stored struct {
	Task    Task              `json:"task"`
	Cursor  string            `json:"cursor"`
	Cursors []string          `json:"cursors"`
	Nonces  map[string]string `json:"nonces"`
}
type Service struct {
	mu       sync.Mutex
	ctx      context.Context
	bridge   Bridge
	file     string
	tasks    map[string]*stored
	busy     string
	cancel   context.CancelFunc
	gate     chan struct{}
	loadErr  error
	wg       sync.WaitGroup
	importer CartImporter
}

func New(ctx context.Context, file string, b Bridge) *Service {
	s := &Service{ctx: ctx, file: file, bridge: b, tasks: map[string]*stored{}, gate: make(chan struct{}, 1)}
	raw, e := os.ReadFile(file)
	if os.IsNotExist(e) {
		return s
	}
	if e != nil || json.Unmarshal(raw, &s.tasks) != nil || s.tasks == nil {
		s.loadErr = errors.New("搜索任务文件无法读取，请检查本机任务存储；原文件未覆盖")
		s.tasks = map[string]*stored{}
		return s
	}
	for _, j := range s.tasks {
		if j == nil || j.Nonces == nil {
			s.loadErr = errors.New("搜索任务存储结构无效")
			return s
		}
		if j.Task.State == "running" || j.Task.State == "queued" {
			j.Task.State = "interrupted"
			j.Task.Message = "服务重启，任务已中断；可新建任务重试"
			j.Task.UpdatedAt = time.Now().UTC()
		}
	}
	return s
}
func (s *Service) Wait()                             { s.wg.Wait() }
func (s *Service) Status(ctx context.Context) Status { return status(ctx, s.bridge) }
func (s *Service) save() error {
	if s.loadErr != nil {
		return s.loadErr
	}
	if e := os.MkdirAll(filepath.Dir(s.file), 0700); e != nil {
		return errors.New("创建搜索任务目录失败")
	}
	raw, e := json.Marshal(s.tasks)
	if e != nil {
		return errors.New("编码搜索任务失败")
	}
	tmp, e := os.CreateTemp(filepath.Dir(s.file), ".wechat-search-*")
	if e != nil {
		return errors.New("保存搜索任务失败")
	}
	name := tmp.Name()
	defer os.Remove(name)
	if e = tmp.Chmod(0600); e == nil {
		_, e = tmp.Write(raw)
	}
	if e == nil {
		e = tmp.Sync()
	}
	closeErr := tmp.Close()
	if e == nil {
		e = closeErr
	}
	if e == nil {
		e = os.Rename(name, s.file)
	}
	if e != nil {
		return errors.New("保存搜索任务失败，请检查磁盘")
	}
	return nil
}
func clone(t Task) Task { t.Results = append([]Result{}, t.Results...); return t }
func (s *Service) List() ([]Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.loadErr != nil {
		return nil, s.loadErr
	}
	out := []Task{}
	for _, j := range s.tasks {
		t := clone(j.Task)
		t.Results = []Result{}
		out = append(out, t)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.After(out[j].CreatedAt) })
	return out, nil
}
func (s *Service) Get(id string) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j := s.tasks[id]
	if j == nil {
		return Task{}, errors.New("搜索任务不存在")
	}
	return clone(j.Task), nil
}
func (s *Service) Start(keyword string, pages int) (Task, error) {
	keyword = strings.TrimSpace(keyword)
	if keyword == "" || len(keyword) > 100 || pages < 1 || pages > 5 {
		return Task{}, errors.New("关键词需为1至100字节，本轮页数需为1至5")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.loadErr != nil {
		return Task{}, s.loadErr
	}
	if s.busy != "" {
		return Task{}, errors.New("另一个搜索或详情请求正在执行，请完成或取消后重试")
	}
	if len(s.tasks) >= 100 {
		return Task{}, errors.New("搜索任务已达100个，请先清理已结束的任务")
	}
	var key [16]byte
	if _, e := rand.Read(key[:]); e != nil {
		return Task{}, errors.New("创建任务ID失败")
	}
	id := hex.EncodeToString(key[:])
	now := time.Now().UTC()
	j := &stored{Task: Task{ID: id, Keyword: keyword, State: "queued", Message: "等待检查搜索连接", TargetPages: pages, Results: []Result{}, CreatedAt: now, UpdatedAt: now}, Nonces: map[string]string{}}
	s.tasks[id] = j
	if e := s.save(); e != nil {
		delete(s.tasks, id)
		return Task{}, e
	}
	s.launch(j)
	return clone(j.Task), nil
}
func (s *Service) launch(j *stored) {
	ctx, cancel := context.WithTimeout(s.ctx, 4*time.Minute)
	s.busy = j.Task.ID
	s.cancel = cancel
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		defer cancel()
		s.run(ctx, j.Task.ID)
		s.mu.Lock()
		s.busy = ""
		s.cancel = nil
		s.mu.Unlock()
	}()
}
func (s *Service) Next(id string) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j := s.tasks[id]
	if j == nil {
		return Task{}, errors.New("搜索任务不存在")
	}
	if s.busy != "" {
		return Task{}, errors.New("另一个搜索或详情请求正在执行")
	}
	if j.Task.State != "paused" || !j.Task.HasMore || j.Task.Pages >= 10 || len(j.Task.Results) >= 500 {
		return Task{}, errors.New("该任务无法继续翻页，请新建任务")
	}
	old := j.Task
	j.Task.State = "queued"
	j.Task.TargetPages = j.Task.Pages + 1
	j.Task.Message = "准备获取下一页"
	if e := s.save(); e != nil {
		j.Task = old
		return Task{}, e
	}
	s.launch(j)
	return clone(j.Task), nil
}
func (s *Service) Cancel(id string) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j := s.tasks[id]
	if j == nil {
		return Task{}, errors.New("搜索任务不存在")
	}
	if j.Task.State != "queued" && j.Task.State != "running" {
		return clone(j.Task), nil
	}
	j.Task.State = "cancelled"
	j.Task.Message = "已取消，保留此前成功页面的结果"
	j.Task.UpdatedAt = time.Now().UTC()
	if s.busy == id && s.cancel != nil {
		s.cancel()
	}
	e := s.save()
	return clone(j.Task), e
}
func (s *Service) Delete(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	j := s.tasks[id]
	if j == nil {
		return errors.New("搜索任务不存在")
	}
	if j.Task.State == "running" || j.Task.State == "queued" || s.busy == id {
		return errors.New("请先取消并等待任务结束")
	}
	delete(s.tasks, id)
	if e := s.save(); e != nil {
		s.tasks[id] = j
		return e
	}
	return nil
}
func (s *Service) progress(id, state, msg string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	j := s.tasks[id]
	if j == nil || j.Task.State == "cancelled" {
		return false
	}
	j.Task.State = state
	j.Task.Message = msg
	j.Task.UpdatedAt = time.Now().UTC()
	if e := s.save(); e != nil {
		j.Task.State = "error"
		j.Task.Message = e.Error()
		return false
	}
	return true
}
func (s *Service) run(ctx context.Context, id string) {
	select {
	case s.gate <- struct{}{}:
		defer func() { <-s.gate }()
	case <-ctx.Done():
		return
	}
	if !s.progress(id, "running", "正在检查本机桥接连接") {
		return
	}
	st := s.Status(ctx)
	if !st.SearchReady {
		s.progress(id, "error", st.Message)
		return
	}
	for {
		if ctx.Err() != nil {
			s.progress(id, "error", "搜索超时或服务停止，保留此前成功页面")
			return
		}
		s.mu.Lock()
		j := s.tasks[id]
		if j.Task.State == "cancelled" {
			s.mu.Unlock()
			return
		}
		keyword, cursor := j.Task.Keyword, j.Cursor
		s.mu.Unlock()
		if !s.progress(id, "running", "正在读取关键词搜索结果") {
			return
		}
		raw, e := s.bridge.Request(ctx, "/api/channels/feed/search", url.Values{"keyword": {keyword}, "next_marker": {cursor}})
		if e != nil {
			s.progress(id, "error", e.Error())
			return
		}
		value, exists := raw["objectList"]
		if !exists {
			value = raw["object"]
		}
		rows, ok := value.([]any)
		if !ok || len(rows) == 0 {
			s.progress(id, "error", "微信未返回有效搜索列表，未将空结果当作成功")
			return
		}
		next := nextSearchCursor(raw)
		parsed := []Result{}
		nonces := map[string]string{}
		for _, v := range rows {
			m, ok := v.(map[string]any)
			if !ok {
				e = errors.New("搜索作品结构无效")
				break
			}
			var r Result
			var n string
			r, n, e = normalize(m)
			if e != nil {
				break
			}
			parsed = append(parsed, r)
			nonces[r.ObjectID] = n
		}
		if e != nil {
			s.progress(id, "error", e.Error())
			return
		}
		s.mu.Lock()
		j = s.tasks[id]
		if j.Task.State == "cancelled" || ctx.Err() != nil {
			s.mu.Unlock()
			return
		}
		repeated := false
		for _, c := range j.Cursors {
			if next != "" && next == c {
				repeated = true
			}
		}
		if next != "" && next == cursor {
			repeated = true
		}
		if repeated {
			s.mu.Unlock()
			s.progress(id, "error", "分页游标重复，已停止，未保存本页")
			return
		}
		old := *j
		old.Task = clone(j.Task)
		old.Nonces = map[string]string{}
		for k, v := range j.Nonces {
			old.Nonces[k] = v
		}
		old.Cursors = append([]string{}, j.Cursors...)
		seen := map[string]bool{}
		for _, r := range j.Task.Results {
			seen[r.ObjectID] = true
		}
		added := 0
		for _, r := range parsed {
			if seen[r.ObjectID] {
				j.Task.Duplicates++
				continue
			}
			if len(j.Task.Results) >= 500 {
				break
			}
			seen[r.ObjectID] = true
			j.Task.Results = append(j.Task.Results, r)
			j.Nonces[r.ObjectID] = nonces[r.ObjectID]
			added++
		}
		if added == 0 {
			*j = old
			s.mu.Unlock()
			s.progress(id, "error", "该页全部为重复作品，已停止翻页")
			return
		}
		j.Task.Scanned += len(rows)
		j.Task.Pages++
		j.Cursor = next
		if next != "" {
			j.Cursors = append(j.Cursors, next)
		}
		j.Task.HasMore = next != "" && j.Task.Pages < 10 && len(j.Task.Results) < 500
		j.Task.UpdatedAt = time.Now().UTC()
		done := j.Task.Pages >= j.Task.TargetPages || !j.Task.HasMore
		if done {
			j.Task.State = "done"
			j.Task.Message = "已到搜索结尾或达到本任务上限"
			if j.Task.HasMore {
				j.Task.State = "paused"
				j.Task.Message = "本轮搜索完成，可继续获取下一页"
			}
		}
		if e = s.save(); e != nil {
			*j = old
			j.Task.State = "error"
			j.Task.Message = e.Error()
			s.mu.Unlock()
			return
		}
		s.mu.Unlock()
		if done {
			return
		}
		select {
		case <-ctx.Done():
			s.progress(id, "error", "搜索超时或服务停止")
			return
		case <-time.After(time.Second):
		}
	}
}
func (s *Service) Detail(ctx context.Context, id, objectID string) (Result, error) {
	s.mu.Lock()
	j := s.tasks[id]
	if j == nil {
		s.mu.Unlock()
		return Result{}, errors.New("搜索任务不存在")
	}
	if s.busy != "" {
		s.mu.Unlock()
		return Result{}, errors.New("搜索或详情正在执行，请稍后重试")
	}
	var target *Result
	for i := range j.Task.Results {
		if j.Task.Results[i].ObjectID == objectID {
			r := j.Task.Results[i]
			target = &r
			break
		}
	}
	nonce := j.Nonces[objectID]
	if target == nil || nonce == "" {
		s.mu.Unlock()
		return Result{}, errors.New("该结果缺少详情所需标识")
	}
	s.busy = id
	s.mu.Unlock()
	defer func() { s.mu.Lock(); s.busy = ""; s.mu.Unlock() }()
	select {
	case s.gate <- struct{}{}:
		defer func() { <-s.gate }()
	case <-ctx.Done():
		return Result{}, ctx.Err()
	}
	st := s.Status(ctx)
	if !st.DetailReady {
		return Result{}, errors.New("桥接详情能力尚未就绪")
	}
	raw, e := s.bridge.Request(ctx, "/api/channels/feed/profile", url.Values{"object_id": {objectID}, "nonce_id": {nonce}})
	if e != nil {
		return Result{}, e
	}
	obj := raw
	if v, ok := raw["object"].(map[string]any); ok {
		obj = v
	} else if a, ok := raw["object"].([]any); ok && len(a) == 1 {
		obj, _ = a[0].(map[string]any)
	}
	r, _, e := normalize(obj)
	if e != nil {
		return Result{}, e
	}
	if r.ObjectID != target.ObjectID || r.AuthorID != target.AuthorID {
		return Result{}, errors.New("详情的作品或作者ID与搜索结果不一致，未采信响应")
	}
	r.DetailVerified = true
	s.mu.Lock()
	defer s.mu.Unlock()
	for i := range j.Task.Results {
		if j.Task.Results[i].ObjectID == objectID {
			old := j.Task.Results[i]
			j.Task.Results[i] = r
			if e = s.save(); e != nil {
				j.Task.Results[i] = old
				return Result{}, e
			}
			break
		}
	}
	return r, nil
}
