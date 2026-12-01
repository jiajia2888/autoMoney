package copyvariant

import (
	"automoney/dao"
	"automoney/service/production"
	"automoney/service/transcript"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type Variant struct {
	Title  string `json:"title"`
	Body   string `json:"body"`
	CopyID uint64 `json:"copy_id,omitempty"`
}
type Job struct {
	IPID      uint64    `json:"ip_id"`
	VideoID   uint64    `json:"video_id"`
	Persona   string    `json:"persona,omitempty"`
	Count     int       `json:"count,omitempty"`
	Status    string    `json:"status"`
	Error     string    `json:"error,omitempty"`
	Source    string    `json:"source"`
	Framework string    `json:"framework"`
	Variants  []Variant `json:"variants"`
	Engine    string    `json:"engine"`
	UpdatedAt time.Time `json:"updated_at"`
}
type Service struct {
	Root              string
	Ctx               context.Context
	Transcripts       *transcript.Service
	Production        *production.Service
	Generate          func(context.Context, string, int) (string, error)
	GenerateWorkbench func(context.Context, WorkbenchInput) (string, error)
	mu                sync.Mutex
	active            map[string]bool
	wg                sync.WaitGroup
}

type WorkbenchInput struct {
	CopyID     uint64   `json:"copy_id"`
	Title      string   `json:"title"`
	Text       string   `json:"text"`
	Mode       string   `json:"mode"`
	Directions []string `json:"directions"`
	Persona    string   `json:"persona"`
	Count      int      `json:"count"`
}

type WorkbenchJob struct {
	IPID         uint64    `json:"ip_id"`
	SourceCopyID uint64    `json:"source_copy_id,omitempty"`
	SourceTitle  string    `json:"source_title,omitempty"`
	SourceText   string    `json:"source_text,omitempty"`
	Mode         string    `json:"mode,omitempty"`
	Directions   []string  `json:"directions,omitempty"`
	Persona      string    `json:"persona,omitempty"`
	Count        int       `json:"count,omitempty"`
	Status       string    `json:"status"`
	Error        string    `json:"error,omitempty"`
	Framework    string    `json:"framework,omitempty"`
	Variants     []Variant `json:"variants,omitempty"`
	Engine       string    `json:"engine"`
	UpdatedAt    time.Time `json:"updated_at"`
}

func (s *Service) Wait() { s.wg.Wait() }
func (s *Service) path(ip, video uint64) string {
	return filepath.Join(s.Root, fmt.Sprintf("%d-%d.json", ip, video))
}
func (s *Service) read(ip, video uint64) (Job, error) {
	j := Job{IPID: ip, VideoID: video, Status: "not_started", Engine: "WorkBuddy CLI"}
	b, e := os.ReadFile(s.path(ip, video))
	if os.IsNotExist(e) {
		return j, nil
	}
	if e != nil {
		return j, e
	}
	e = json.Unmarshal(b, &j)
	if e == nil && (j.IPID != ip || j.VideoID != video) {
		e = errors.New("任务归属不匹配")
	}
	return j, e
}
func (s *Service) save(j Job) error {
	j.UpdatedAt = time.Now()
	b, e := json.Marshal(j)
	if e != nil {
		return e
	}
	if e = os.MkdirAll(s.Root, 0700); e != nil {
		return e
	}
	p := s.path(j.IPID, j.VideoID)
	if e = os.WriteFile(p+".tmp", b, 0600); e != nil {
		return e
	}
	return os.Rename(p+".tmp", p)
}
func (s *Service) Get(ip, video uint64) (Job, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j, e := s.read(ip, video)
	if e == nil && (j.Status == "extracting" || j.Status == "generating") && !s.active[s.path(ip, video)] {
		j.Status = "interrupted"
		j.Error = "服务重启，任务已中断，请重新生成"
	}
	return j, e
}
func (s *Service) Start(ip, video uint64) (Job, error) {
	return s.StartWithPersona(ip, video, "")
}
func (s *Service) StartWithPersona(ip, video uint64, persona string) (Job, error) {
	return s.StartVariants(ip, video, persona, DefaultCount)
}

// DefaultCount keeps the original three-variant behaviour; batches ask for one per base video.
const DefaultCount, MaxCount = 3, 10

// StartVariants extracts the video's speech and rewrites it into exactly count variants.
func (s *Service) StartVariants(ip, video uint64, persona string, count int) (Job, error) {
	if count == 0 {
		count = DefaultCount
	}
	if count < 1 || count > MaxCount {
		return Job{}, fmt.Errorf("裂变篇数须为1至%d篇", MaxCount)
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, e := s.Production.IP(ip); e != nil {
		return Job{}, e
	}
	if _, _, e := s.Transcripts.Get(video); e != nil {
		return Job{}, errors.New("视频不存在")
	}
	key := s.path(ip, video)
	if s.active[key] {
		return s.read(ip, video)
	}
	for _, active := range s.active {
		if active {
			return Job{}, errors.New("正在裂变另一条文案，请稍后再试")
		}
	}
	if s.Ctx == nil || s.Ctx.Err() != nil {
		return Job{}, errors.New("文案裂变服务未启动")
	}
	j := Job{IPID: ip, VideoID: video, Persona: strings.TrimSpace(persona), Count: count, Status: "extracting", Engine: "WorkBuddy CLI"}
	if e := s.save(j); e != nil {
		return Job{}, e
	}
	if s.active == nil {
		s.active = map[string]bool{}
	}
	s.active[key] = true
	s.wg.Add(1)
	go s.run(j)
	return j, nil
}
func (s *Service) run(j Job) {
	defer s.wg.Done()
	defer func() { s.mu.Lock(); delete(s.active, s.path(j.IPID, j.VideoID)); s.mu.Unlock() }()
	ctx, cancel := context.WithTimeout(s.Ctx, 38*time.Minute)
	defer cancel()
	update := func() { s.mu.Lock(); defer s.mu.Unlock(); _ = s.save(j) }
	fail := func(e error) { j.Status = "error"; j.Error = e.Error(); update() }
	row, e := s.Transcripts.Enqueue(j.VideoID)
	if e != nil {
		fail(e)
		return
	}
	for row.Status != "success" {
		if row.Status != "queued" && row.Status != "running" {
			fail(errors.New("口播提取失败：" + row.Error))
			return
		}
		select {
		case <-ctx.Done():
			fail(errors.New("口播提取等待超时或服务停止"))
			return
		case <-time.After(time.Second):
		}
		_, row, e = s.Transcripts.Get(j.VideoID)
		if e != nil {
			fail(errors.New("读取口播失败"))
			return
		}
	}
	j.Source = strings.TrimSpace(row.Text)
	if len([]rune(j.Source)) < 10 || len([]rune(j.Source)) > 20000 {
		fail(errors.New("口播正文须为10至20000字，不使用视频标题替代"))
		return
	}
	j.Status = "generating"
	update()
	var raw string
	if s.Generate != nil {
		raw, e = s.Generate(ctx, j.Source, j.wanted())
	} else {
		raw, e = RunCLIVariants(ctx, j.Source, j.Persona, j.wanted())
	}
	if e != nil {
		fail(e)
		return
	}
	j.Framework, j.Variants, e = ParseCount(raw, j.wanted())
	if e != nil {
		fail(e)
		return
	}
	j.Status = "success"
	update()
}
func (j Job) wanted() int {
	if j.Count < 1 {
		return DefaultCount
	}
	return j.Count
}

func Parse(raw string) (string, []Variant, error) { return ParseCount(raw, DefaultCount) }

func ParseCount(raw string, count int) (string, []Variant, error) {
	start, end := strings.Index(raw, "{"), strings.LastIndex(raw, "}")
	if start < 0 || end <= start {
		return "", nil, errors.New("CLI未返回有效文案，请重试")
	}
	var v struct {
		Framework string    `json:"framework"`
		Variants  []Variant `json:"variants"`
	}
	if json.Unmarshal([]byte(raw[start:end+1]), &v) != nil || strings.TrimSpace(v.Framework) == "" || len(v.Variants) != count {
		return "", nil, fmt.Errorf("CLI返回的框架或%d篇文案不完整", count)
	}
	seen := map[string]bool{}
	for i := range v.Variants {
		x := &v.Variants[i]
		x.Title = strings.TrimSpace(x.Title)
		x.Body = strings.TrimSpace(x.Body)
		x.CopyID = 0
		if x.Title == "" || len([]rune(x.Title)) > 255 || len([]rune(x.Body)) < 10 || len([]rune(x.Body)) > 20000 || seen[x.Body] {
			return "", nil, errors.New("CLI返回空白、重复或长度不合规的文案")
		}
		seen[x.Body] = true
	}
	return v.Framework, v.Variants, nil
}
func (s *Service) SaveCopy(ip, video uint64, index int) (Job, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j, e := s.read(ip, video)
	if e != nil {
		return j, e
	}
	if j.Status != "success" || index < 0 || index >= len(j.Variants) {
		return j, errors.New("文案尚未完成或编号无效")
	}
	v := &j.Variants[index]
	if v.CopyID != 0 {
		return j, nil
	}
	source, e := s.Production.AddCopy(ip, dao.ProductionCopy{SourceVideoID: &video})
	if e != nil {
		return j, e
	}
	c, e := s.Production.AddCopy(ip, dao.ProductionCopy{Title: v.Title, Body: v.Body, Category: "文案裂变", SourceCopyID: source.ID})
	if e != nil {
		return j, e
	}
	v.CopyID = c.ID
	e = s.save(j)
	return j, e
}

func (s *Service) workbenchPath(ip uint64) string {
	return filepath.Join(s.Root, fmt.Sprintf("workbench-%d.json", ip))
}

func (s *Service) readWorkbench(ip uint64) (WorkbenchJob, error) {
	j := WorkbenchJob{IPID: ip, Status: "not_started", Engine: "WorkBuddy CLI"}
	b, e := os.ReadFile(s.workbenchPath(ip))
	if os.IsNotExist(e) {
		return j, nil
	}
	if e != nil {
		return j, e
	}
	e = json.Unmarshal(b, &j)
	if e == nil && j.IPID != ip {
		e = errors.New("任务归属不匹配")
	}
	return j, e
}

func (s *Service) saveWorkbench(j WorkbenchJob) error {
	j.UpdatedAt = time.Now()
	b, e := json.Marshal(j)
	if e != nil {
		return e
	}
	if e = os.MkdirAll(s.Root, 0700); e != nil {
		return e
	}
	p := s.workbenchPath(j.IPID)
	if e = os.WriteFile(p+".tmp", b, 0600); e != nil {
		return e
	}
	return os.Rename(p+".tmp", p)
}

func (s *Service) GetWorkbench(ip uint64) (WorkbenchJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j, e := s.readWorkbench(ip)
	if e == nil && j.Status == "generating" && !s.active[s.workbenchPath(ip)] {
		j.Status = "interrupted"
		j.Error = "服务重启，任务已中断，请重新生成"
	}
	return j, e
}

func (s *Service) StartWorkbench(ip uint64, in WorkbenchInput) (WorkbenchJob, error) {
	count := in.Count
	if count == 0 {
		count = DefaultCount
	}
	if count < 1 || count > MaxCount {
		return WorkbenchJob{}, fmt.Errorf("生成篇数须为1至%d篇", MaxCount)
	}
	mode := strings.TrimSpace(in.Mode)
	if mode != "wash" {
		mode = "variant"
	}
	text := strings.TrimSpace(in.Text)
	if len([]rune(text)) < 10 || len([]rune(text)) > 20000 {
		return WorkbenchJob{}, errors.New("原始文案须为10至20000字")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, e := s.Production.IP(ip); e != nil {
		return WorkbenchJob{}, e
	}
	if in.CopyID != 0 {
		var source dao.ProductionCopy
		if e := s.Production.DB.First(&source, in.CopyID).Error; e != nil || strings.TrimSpace(source.Body) != text {
			return WorkbenchJob{}, errors.New("原文案不存在或内容已更新，请重新选择")
		}
	}
	key := s.workbenchPath(ip)
	if s.active[key] {
		return s.readWorkbench(ip)
	}
	for _, active := range s.active {
		if active {
			return WorkbenchJob{}, errors.New("正在处理另一条文案，请稍后再试")
		}
	}
	if s.Ctx == nil || s.Ctx.Err() != nil {
		return WorkbenchJob{}, errors.New("文案裂变服务未启动")
	}
	dirs := make([]string, 0, len(in.Directions))
	for _, d := range in.Directions {
		if d = strings.TrimSpace(d); d != "" {
			dirs = append(dirs, d)
		}
	}
	j := WorkbenchJob{
		IPID:         ip,
		SourceCopyID: in.CopyID,
		SourceTitle:  strings.TrimSpace(in.Title),
		SourceText:   text,
		Mode:         mode,
		Directions:   dirs,
		Persona:      strings.TrimSpace(in.Persona),
		Count:        count,
		Status:       "generating",
		Engine:       "WorkBuddy CLI",
	}
	if e := s.saveWorkbench(j); e != nil {
		return WorkbenchJob{}, e
	}
	if s.active == nil {
		s.active = map[string]bool{}
	}
	s.active[key] = true
	s.wg.Add(1)
	go s.runWorkbench(j, WorkbenchInput{
		CopyID:     in.CopyID,
		Title:      j.SourceTitle,
		Text:       text,
		Mode:       mode,
		Directions: dirs,
		Persona:    j.Persona,
		Count:      count,
	})
	return j, nil
}

func (s *Service) runWorkbench(j WorkbenchJob, in WorkbenchInput) {
	defer s.wg.Done()
	key := s.workbenchPath(j.IPID)
	defer func() { s.mu.Lock(); delete(s.active, key); s.mu.Unlock() }()
	ctx, cancel := context.WithTimeout(s.Ctx, 10*time.Minute)
	defer cancel()
	update := func() { s.mu.Lock(); defer s.mu.Unlock(); _ = s.saveWorkbench(j) }
	fail := func(e error) { j.Status = "error"; j.Error = e.Error(); update() }
	var raw string
	var e error
	if s.GenerateWorkbench != nil {
		raw, e = s.GenerateWorkbench(ctx, in)
	} else {
		raw, e = RunCLIWorkbench(ctx, in.Text, in.Mode, in.Directions, in.Persona, in.Count)
	}
	if e != nil {
		fail(e)
		return
	}
	j.Framework, j.Variants, e = ParseCount(raw, j.Count)
	if e != nil {
		fail(e)
		return
	}
	j.Status = "success"
	update()
}

func (s *Service) SaveWorkbenchCopy(ip uint64, index int, category string) (WorkbenchJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	j, e := s.readWorkbench(ip)
	if e != nil {
		return j, e
	}
	if j.Status != "success" || index < 0 || index >= len(j.Variants) {
		return j, errors.New("文案尚未完成或编号无效")
	}
	v := &j.Variants[index]
	if v.CopyID != 0 {
		return j, nil
	}
	cat := strings.TrimSpace(category)
	if cat == "" {
		if j.Mode == "wash" {
			cat = "AI洗稿"
		} else {
			cat = "文案裂变"
		}
	}
	c, e := s.Production.AddCopy(ip, dao.ProductionCopy{Title: v.Title, Body: v.Body, Category: cat, SourceCopyID: j.SourceCopyID})
	if e != nil {
		return j, e
	}
	v.CopyID = c.ID
	e = s.saveWorkbench(j)
	return j, e
}
