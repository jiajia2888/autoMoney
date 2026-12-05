package web

import (
	"automoney/service/localai"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/gin-gonic/gin"
)

// The material set is deliberately explicit: unrelated products are never
// randomly mixed from a folder based only on file names.
func RegisterLocalIPVideoRoutes(r *gin.Engine, q *localai.VideoQueue, root string) {
	type profileFile struct {
		ID     string `json:"id"`
		Name   string `json:"name"`
		Assets map[string]struct {
			Path string `json:"path"`
		} `json:"assets"`
	}
	loadProfile := func(id string) (localai.IPProfile, error) {
		if id != "food-presenter-01" {
			return localai.IPProfile{}, os.ErrNotExist
		}
		var p profileFile
		b, e := os.ReadFile(filepath.Join(root, "ip-profiles", id, "profile.json"))
		if e == nil {
			e = json.Unmarshal(b, &p)
		}
		out := localai.IPProfile{ID: p.ID, Name: "康英", Portrait: p.Assets["portrait"].Path, Reference: p.Assets["voice"].Path, Voice: localai.VoiceSettings{Mode: "instruct2", Seed: 20261204, Speed: 1.12}, Presenter: localai.PresenterSettings{Seed: 43, Steps: 5, Stability: "reanchor8"}}
		if e != nil {
			return out, e
		}
		profileData, err := os.ReadFile(filepath.Join(root, "ip-profiles", id, "settings.json"))
		if err == nil {
			if err = json.Unmarshal(profileData, &out); err != nil {
				return out, err
			}
		} else if !os.IsNotExist(err) {
			return out, err
		}
		return out, localai.ValidateProfile(&out)
	}
	materials := func() ([]string, error) {
		var data struct {
			Sources []string `json:"sources"`
		}
		b, e := os.ReadFile(filepath.Join(root, "output", "food-ip-demo", "result.json"))
		if e == nil {
			e = json.Unmarshal(b, &data)
		}
		if e == nil && len(data.Sources) == 0 {
			e = os.ErrNotExist
		}
		return data.Sources, e
	}
	g := r.Group("/api/v1/local-ai")
	g.POST("/video/voice-preview", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 4<<10)
		var in struct {
			Text string `json:"text"`
		}
		if c.ShouldBindJSON(&in) != nil || strings.TrimSpace(in.Text) == "" || utf8.RuneCountInString(in.Text) > 120 {
			fail(c, 400, "试听文本需为1至120字")
			return
		}
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "IP配置读取失败")
			return
		}
		jobs, e := q.Add(p, nil, "voice_test", []localai.CopyInput{{Title: "声音微调试听", Text: in.Text}})
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, jobs)
	})
	g.GET("/video/profile", func(c *gin.Context) {
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "IP配置读取失败")
			return
		}
		ok(c, p)
	})
	g.PUT("/video/profile", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 16<<10)
		var in localai.IPProfile
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "IP配置无效")
			return
		}
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "IP配置读取失败")
			return
		}
		p.Name = strings.TrimSpace(in.Name)
		p.Voice = in.Voice
		p.Presenter = in.Presenter
		if e = localai.SaveProfile(root, p); e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, p)
	})
	g.GET("/video/profile/file/:kind", func(c *gin.Context) {
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "IP配置读取失败")
			return
		}
		path := map[string]string{"portrait": p.Portrait, "reference": p.Reference}[c.Param("kind")]
		if path == "" {
			fail(c, 404, "文件不存在")
			return
		}
		c.File(path)
	})
	g.POST("/video/profile/assets/:kind", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 20<<20)
		kind := c.Param("kind")
		if kind != "portrait" && kind != "reference" {
			fail(c, 400, "素材类型无效")
			return
		}
		f, e := c.FormFile("file")
		if e != nil || f.Size == 0 {
			fail(c, 400, "请选择图片或参考人声文件，最大20MB")
			return
		}
		src, e := f.Open()
		if e != nil {
			fail(c, 400, "文件读取失败")
			return
		}
		defer src.Close()
		header := make([]byte, 512)
		n, _ := src.Read(header)
		header = header[:n]
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "IP配置读取失败")
			return
		}
		if kind == "portrait" {
			mime := http.DetectContentType(header)
			ext := ""
			if mime == "image/png" {
				ext = ".png"
			}
			if mime == "image/jpeg" {
				ext = ".jpg"
			}
			if ext == "" {
				fail(c, 400, "人物请选择PNG/JPG")
				return
			}
			path := filepath.Join(root, "ip-profiles", p.ID, fmt.Sprintf("%s-%d%s", kind, time.Now().UnixNano(), ext))
			if e = c.SaveUploadedFile(f, path); e != nil {
				fail(c, 500, "素材保存失败")
				return
			}
			p.Portrait = path
		} else {
			path, err := localai.PrepareReferenceAudio(src, header, f.Filename, filepath.Join(root, "ip-profiles", p.ID), filepath.Join(root, "input"))
			if err != nil {
				fail(c, 400, err.Error())
				return
			}
			p.Reference = path
			// Fresh audio starts as reference cloning; user can switch mode/params before generate.
			p.Voice.ReferenceText = ""
			p.Voice.Mode = "cross_lingual"
		}
		if e = localai.SaveProfile(root, p); e != nil {
			fail(c, 500, e.Error())
			return
		}
		ok(c, gin.H{"id": p.ID, "name": p.Name, "portrait": p.Portrait, "reference": p.Reference, "voice": p.Voice, "presenter": p.Presenter, "comfy_reference": localai.ComfyCloneReferenceName})
	})
	g.GET("/video/options", func(c *gin.Context) {
		p, e := loadProfile("food-presenter-01")
		if e != nil {
			fail(c, 503, "固定IP尚未准备好")
			return
		}
		clips, _ := materials()
		for _, f := range []string{p.Portrait, p.Reference} {
			if _, e = os.Stat(f); e != nil {
				fail(c, 503, "固定IP或商品素材文件缺失")
				return
			}
		}
		sets := []gin.H{{"id": "none", "name": "纯语义动画 · 无需镜头", "count": 0}}
		if len(clips) > 0 {
			sets = append(sets, gin.H{"id": "food-100", "name": "100分造型面点 · 已核验4镜头", "count": len(clips)})
		}
		ok(c, gin.H{"profiles": []gin.H{{"id": p.ID, "name": p.Name}}, "material_sets": sets, "voice_preview": true, "planner_modes": []string{"local", "workbuddy"}, "max_copies": 10, "max_text_length": 3000, "voice_auditions": []gin.H{{"id": "reference", "name": "康英原参考人声"}, {"id": "a", "name": "A 固定种子参考版"}, {"id": "d", "name": "D 原文克隆测试"}, {"id": "e", "name": "E 原文克隆·种子43"}}})
	})
	g.GET("/video/jobs", func(c *gin.Context) {
		jobs, e := q.List()
		if e != nil {
			fail(c, 500, e.Error())
			return
		}
		out := []gin.H{}
		for _, j := range jobs {
			var progress any
			if j.State == "running" {
				if b, e := os.ReadFile(filepath.Join(root, "video-queue", j.ID, "progress.json")); e == nil {
					_ = json.Unmarshal(b, &progress)
				}
			}
			out = append(out, gin.H{"job": j, "progress": progress})
		}
		ok(c, out)
	})
	g.POST("/video/batches", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 1<<20)
		var in struct {
			ProfileID       string              `json:"profile_id"`
			MaterialSet     string              `json:"material_set"`
			Style           string              `json:"style"`
			VoiceMode       string              `json:"voice_mode"`
			ReferenceText   string              `json:"reference_text"`
			VoiceConfirmed  bool                `json:"voice_confirmed"`
			UseSavedProfile bool                `json:"use_saved_profile"`
			Copies          []localai.CopyInput `json:"copies"`
		}
		if c.ShouldBindJSON(&in) != nil || in.Style == "voice_test" || (!in.VoiceConfirmed && !in.UseSavedProfile) || (in.Style != "animation" && in.MaterialSet != "food-100") || utf8.RuneCountInString(in.ReferenceText) > 1000 {
			fail(c, 400, "请先试听确认声音，并选择IP、商品素材和1至10篇文案")
			return
		}
		p, e := loadProfile(in.ProfileID)
		if e != nil {
			fail(c, 400, "IP不存在")
			return
		}
		if !in.UseSavedProfile {
			p.Voice = localai.VoiceSettings{Mode: in.VoiceMode, ReferenceText: strings.TrimSpace(in.ReferenceText), Seed: 20261204, Speed: 1}
		}
		var clips []string
		if in.Style != "animation" {
			clips, e = materials()
		}
		if e != nil {
			fail(c, 400, "商品素材未准备好")
			return
		}
		jobs, e := q.Add(p, clips, in.Style, in.Copies)
		if e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, jobs)
	})
	g.POST("/video/jobs/:id/:action", func(c *gin.Context) {
		if e := q.Action(c.Param("id"), c.Param("action")); e != nil {
			fail(c, 400, e.Error())
			return
		}
		ok(c, gin.H{"saved": true})
	})
	g.GET("/video/jobs/:id/file/:kind", func(c *gin.Context) {
		jobs, e := q.List()
		if e != nil {
			fail(c, 500, e.Error())
			return
		}
		var found *localai.VideoJob
		for _, j := range jobs {
			if j.ID == c.Param("id") {
				copy := j
				found = &copy
				break
			}
		}
		if found == nil {
			fail(c, 404, "任务不存在")
			return
		}
		name := map[string]string{"video": "final.mp4", "audio": "speech.wav", "log": "run.log"}[c.Param("kind")]
		if name == "" || (name == "final.mp4" && found.State != "success") {
			fail(c, 404, "结果未就绪")
			return
		}
		path := filepath.Join(root, "video-queue", found.ID, name)
		if _, e = os.Stat(path); e != nil {
			fail(c, 404, "文件未生成")
			return
		}
		if c.Query("download") == "1" {
			c.FileAttachment(path, found.ID+filepath.Ext(name))
			return
		}
		c.File(path)
	})
	g.GET("/voice-auditions/:name", func(c *gin.Context) {
		files := map[string]string{"reference": filepath.Join("ip-profiles", "food-presenter-01", "food-user-reference.wav"), "a": filepath.Join("output", "voice-refinement", "a-original-seeded.wav"), "b": filepath.Join("output", "voice-refinement", "b-mandarin.wav"), "c": filepath.Join("output", "voice-refinement", "c-natural-mandarin.wav"), "d": filepath.Join("output", "voice-aligned", "d-zero-shot.wav"), "e": filepath.Join("output", "voice-aligned", "e-zero-shot-seed43.wav")}
		name, yes := files[c.Param("name")]
		if !yes {
			fail(c, 404, "试听不存在")
			return
		}
		path := filepath.Join(root, name)
		if _, e := os.Stat(path); e != nil {
			fail(c, 404, "试听尚未生成")
			return
		}
		c.File(path)
	})
}
