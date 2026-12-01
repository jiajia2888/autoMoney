package batch

import (
	"automoney/service/kaipai"
	"automoney/service/production"
	"automoney/service/scene"
	"context"
	"errors"
	"strings"
	"testing"
)

type fake struct {
	clips    map[string]scene.LibraryVideo
	talks    []production.VideoGenerationInput
	failClip string
	states   map[string]string
	subs     []kaipai.Job
	created  []string
}

func (f *fake) LibraryVideo(ip uint64, id string) (scene.LibraryVideo, string, error) {
	v, ok := f.clips[id]
	if !ok {
		return v, "", errors.New("场景视频不存在")
	}
	return v, "/x.mp4", nil
}
func (f *fake) SaveLibraryVideo(ip uint64, id string) (scene.LibraryVideo, error) {
	return f.clips[id], nil
}
func (f *fake) GenerateLibraryTalk(ip uint64, id string, in production.VideoGenerationInput) (production.GenerationJob, error) {
	if id == f.failClip {
		return production.GenerationJob{}, errors.New("请先核验并同步当前IP的超级编导资源")
	}
	f.talks = append(f.talks, in)
	f.states[in.ID] = "composing"
	return production.GenerationJob{ID: in.ID, State: "composing"}, nil
}
func (f *fake) Job(ip uint64, id string) (production.GenerationJob, error) {
	st, ok := f.states[id]
	if !ok {
		return production.GenerationJob{}, errors.New("not found")
	}
	return production.GenerationJob{ID: id, State: st}, nil
}
func (f *fake) CreateLocalJob(ctx context.Context, src, tpl, top string, bgm *kaipai.BGMChoice) (kaipai.Job, error) {
	f.created = append(f.created, src+"|"+tpl)
	j := kaipai.Job{ID: "loc-" + src[len(src)-4:], Status: "running"}
	f.subs = append(f.subs, j)
	return j, nil
}
func (f *fake) CreateJob(ctx context.Context, src, task string, p map[string]any, bgm *kaipai.BGMChoice) (kaipai.Job, error) {
	f.created = append(f.created, src+"|"+task)
	return kaipai.Job{ID: "kp-1", Status: "running"}, nil
}
func (f *fake) ListJobs() []kaipai.Job { return f.subs }

func setup(t *testing.T) (*Service, *fake) {
	f := &fake{states: map[string]string{}, clips: map[string]scene.LibraryVideo{
		"aaaa": {ID: "aaaa", SourceVideoID: 7, Engine: "workbuddy"},
		"bbbb": {ID: "bbbb", SourceVideoID: 7, Engine: "seedance"},
		"cccc": {ID: "cccc", SourceVideoID: 9, Engine: "workbuddy"},
	}}
	return &Service{Root: t.TempDir(), Scene: f, Jobs: f, Subtitles: f}, f
}

const bid = "0123456789abcdef0123456789abcdef"

func input(clips ...string) Input {
	in := Input{ID: bid, VideoID: 7, VoiceID: 3, Speed: 1, Subtitle: Subtitle{Kind: "local", TemplateID: "jianjie_huangbai"}}
	for i, c := range clips {
		in.Items = append(in.Items, ItemInput{ClipID: c, CopyID: uint64(i + 1), Title: "t", Text: "文案正文"})
	}
	return in
}

func TestCreateSubmitsOneJobPerItemAndIsIdempotent(t *testing.T) {
	s, f := setup(t)
	b, err := s.Create(1, input("aaaa", "bbbb"))
	if err != nil {
		t.Fatal(err)
	}
	if len(f.talks) != 2 || b.Items[0].JobID == b.Items[1].JobID || f.talks[1].Engine != "seedance" {
		t.Fatalf("talks=%+v items=%+v", f.talks, b.Items)
	}
	again, err := s.Create(1, input("aaaa", "bbbb"))
	if err != nil || len(f.talks) != 2 || again.Items[0].JobID != b.Items[0].JobID {
		t.Fatalf("retry resubmitted: %d %v", len(f.talks), err)
	}
}

func TestCreateRejectsForeignClipAndBadSubtitle(t *testing.T) {
	s, f := setup(t)
	if _, err := s.Create(1, input("aaaa", "cccc")); err == nil || !strings.Contains(err.Error(), "不属于当前原片") {
		t.Fatalf("err=%v", err)
	}
	in := input("aaaa")
	in.Subtitle = Subtitle{Kind: "local", TemplateID: "../x"}
	if _, err := s.Create(1, in); err == nil {
		t.Fatal("bad template accepted")
	}
	if len(f.talks) != 0 {
		t.Fatal("submitted despite invalid input")
	}
}

func TestSubmitFailureIsRecordedPerItem(t *testing.T) {
	s, f := setup(t)
	f.failClip = "aaaa"
	b, err := s.Create(1, input("aaaa", "bbbb"))
	if err != nil {
		t.Fatal(err)
	}
	if b.Items[0].SubmitError == "" || b.Items[1].JobID == "" {
		t.Fatalf("items=%+v", b.Items)
	}
}

func TestAdvanceAddsSubtitleOnceAfterSuccess(t *testing.T) {
	s, f := setup(t)
	b, _ := s.Create(1, input("aaaa", "bbbb"))
	s.Advance(context.Background())
	if len(f.created) != 0 {
		t.Fatal("subtitle started before digital human finished")
	}
	f.states[b.Items[0].JobID] = "success"
	f.states[b.Items[1].JobID] = "failed"
	s.Advance(context.Background())
	s.Advance(context.Background())
	if len(f.created) != 1 || !strings.HasPrefix(f.created[0], "prod:1/"+b.Items[0].JobID) {
		t.Fatalf("created=%v", f.created)
	}
	list, _ := s.List(1, 7)
	it := list[0].Items[0]
	if !list[0].Done || it.SubtitleJobID == "" || it.VideoURL == "" || it.SubtitleStatus != "running" || list[0].Items[1].JobState != "failed" {
		t.Fatalf("view=%+v", list[0])
	}
	if other, _ := s.List(1, 9); len(other) != 0 {
		t.Fatal("video filter ignored")
	}
}

func TestDirectBatchUsesSourceVideoForEveryItem(t *testing.T) {
	s, f := setup(t)
	var got []production.VideoGenerationInput
	s.Direct = func(ip, video uint64, in production.VideoGenerationInput) (production.GenerationJob, error) {
		if video != 7 {
			t.Fatalf("video %d", video)
		}
		got = append(got, in)
		f.states[in.ID] = "new"
		return production.GenerationJob{ID: in.ID}, nil
	}
	in := input("", "")
	in.Direct = true
	b, err := s.Create(1, in)
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 2 || len(f.talks) != 0 || got[0].Engine != production.DirectEngine || got[0].ID == got[1].ID {
		t.Fatalf("direct submissions %+v talks %d", got, len(f.talks))
	}
	if !b.Direct || b.Items[0].ClipID != "" || b.Items[1].JobID == "" {
		t.Fatalf("batch %+v", b)
	}
	f.states[got[0].ID] = "success"
	s.Advance(context.Background())
	if len(f.created) != 1 || !strings.HasPrefix(f.created[0], "prod:1/"+got[0].ID) {
		t.Fatalf("subtitle %v", f.created)
	}
}

func TestDirectRejectsForeignOrMissingVideo(t *testing.T) {
	gen := func(ip uint64, scene string, v uint64, src string, in production.VideoGenerationInput) (production.GenerationJob, error) {
		if scene != DirectSceneID(v) || src != "/v.mp4" {
			t.Fatalf("scene %s src %s", scene, src)
		}
		return production.GenerationJob{ID: in.ID}, nil
	}
	file := func(v uint64) (string, string, error) {
		if v == 8 {
			return "", "", errors.New("视频尚未下载完成")
		}
		return "/v.mp4", "v.mp4", nil
	}
	d := NewDirect(func(ip, v uint64) bool { return ip == 1 }, file, gen)
	in := production.VideoGenerationInput{ID: bid, Engine: production.DirectEngine}
	if _, err := d(2, 7, in); err == nil {
		t.Fatal("foreign IP accepted")
	}
	if _, err := d(1, 8, in); err == nil {
		t.Fatal("missing file accepted")
	}
	if j, err := d(1, 7, in); err != nil || j.ID != bid {
		t.Fatal(j, err)
	}
	if DirectSceneID(7) == DirectSceneID(8) || len(DirectSceneID(7)) != 32 {
		t.Fatal("scene id")
	}
}
