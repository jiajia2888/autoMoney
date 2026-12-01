package scene

import (
	"automoney/util/workbuddy"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

func findWorkBuddyCLI() (string, string) { return workbuddy.Find() }

func (s *Service) WorkBuddyAvailable() bool {
	if s.WorkBuddyGenerate != nil {
		return true
	}
	n, e := findWorkBuddyCLI()
	return n != "" && e != ""
}

func freeLocalPort() int {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return 54382
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr).Port
}

func cleanWorkBuddyEnv() []string {
	return workbuddy.CleanEnv()
}

type cliRun struct {
	Model        string // empty = CLI default model
	Tools        string
	AllowedTools string
	WorkDir      string
	AddDirs      []string
	MaxTurns     int
	Stream       bool // stream-json output, needed to read tool results (generated file paths)
}

const defaultWorkBuddyModel = "deepseek-v4.1-flash"

func runWorkBuddyCLI(ctx context.Context, opt cliRun, prompt string) (string, error) {
	nodePath, entryPath := findWorkBuddyCLI()
	if nodePath == "" || entryPath == "" {
		return "", errors.New("未找到本机 WorkBuddy CLI 运行环境")
	}
	format := "text"
	if opt.Stream {
		format = "stream-json"
	}
	args := []string{entryPath, "-p", "--port", strconv.Itoa(freeLocalPort())}
	if opt.Model != "" {
		args = append(args, "--model", opt.Model)
	}
	args = append(args,
		"--effort", "low",
		"--output-format", format,
		"--no-session-persistence",
		"--tools", opt.Tools,
	)
	if opt.AllowedTools != "" {
		args = append(args, "--allowedTools", opt.AllowedTools)
	}
	args = append(args,
		"--permission-mode", "dontAsk",
		"--strict-mcp-config",
		"--mcp-config", `{"mcpServers":{}}`,
		"--max-turns", strconv.Itoa(opt.MaxTurns),
	)
	if len(opt.AddDirs) > 0 {
		args = append(args, "--add-dir")
		args = append(args, opt.AddDirs...)
	}
	if opt.Stream {
		args = append(args, "--verbose")
	}
	cmd := exec.CommandContext(ctx, nodePath, args...)
	if opt.WorkDir != "" {
		cmd.Dir = opt.WorkDir
	}
	cmd.Env = append(cleanWorkBuddyEnv(), genToolEnv(opt.Tools)...)
	cmd.Stdin = strings.NewReader(prompt)
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	err := cmd.Run()
	text := strings.TrimSpace(out.String())
	if strings.Contains(text, "Authentication required") {
		return "", errors.New("WorkBuddy CLI 尚未登录，请先在 WorkBuddy 客户端登录")
	}
	if ctx.Err() != nil {
		return text, errors.New("WorkBuddy CLI 执行超时")
	}
	if err != nil && text == "" {
		return "", fmt.Errorf("WorkBuddy CLI 执行失败：%w", err)
	}
	return text, nil
}

// sceneAnalysis is the vision model's understanding of the reference frame.
type sceneAnalysis struct {
	Analysis   string `json:"analysis"`
	Outfit     string `json:"outfit"`
	Background string `json:"background"`
	PromptEN   string `json:"prompt_en"`
}

func analysisPrompt(refPath, mode, style, extra string) string {
	return fmt.Sprintf("你是商业主讲人IP形象造型师。第一步必须调用一次 ViewImage 工具查看人物参考图：%s ，看完后不要再调用任何工具。\n"+
		"请如实描述你看到的内容，不要臆测：人物性别与大致年龄段、发型、气质（如亲和/干练/儒雅/专业）、当前上衣、当前背景、光线方向与色温、镜头景别。\n"+
		"%s\n"+
		"核心原则：\n"+
		"1. 图中人物通常正在演讲、讲课或持麦分享，因此【不同风格主要体现在人物的衣服穿搭上】；\n"+
		"2. 如需更换背景，背景必须是合理匹配的【演讲台、现代讲堂、企业内训厅、沙龙会场、论坛舞台或专业演播空间】，绝对禁止设计成居家客厅、家庭书房、家用书柜配小台灯、居家木地板、咖啡馆一角、小店或街头等居家生活场景！\n"+
		"3. 严格保持原图的镜头景别（如半身或膝盖以上中景），outfit 中只写上衣与裤装/裙装，绝对禁止描写鞋子（如帆布鞋/皮鞋）或地面材质，防止生图模型把镜头拉远成全身照。\n"+
		"4. 同一任务的多张图会共用这套方案，所以服装和背景都必须是唯一确定的一套——写明具体颜色、款式、材质（例如“浅燕麦色质感立领衬衫，搭配深灰色垂感休闲西裤”），严禁出现“或”、“/”、多个备选或模糊色系。\n"+
		"请为图生图模型写一段英文提示词 prompt_en：开头强调 keep the exact same person and exact same camera framing/shot scale (do not zoom out to show feet or floor)，"+
		"按改动范围具体描述新服装和/或新演讲会场背景（不改的部分要明确写 keep unchanged），光线方向与色温与原图一致，去掉画面上所有字幕、文字、贴纸、水印和前景杂乱人头，真实摄影质感，竖版构图。\n"+
		"只输出一个纯 JSON 对象，不要代码块：{\"analysis\":\"50到90字中文，描述人物与原画面\",\"outfit\":\"中文服装方案（只写上装与下装，不写鞋子；不换则写保持原服装）\",\"background\":\"中文演讲/讲堂背景方案（严禁居家/书架台灯；不换则写保持原背景）\",\"prompt_en\":\"英文提示词\"}",
		refPath, editBrief(mode, style, extra))
}

func parseAnalysis(raw string) (sceneAnalysis, error) {
	start := strings.Index(raw, "{")
	end := strings.LastIndex(raw, "}")
	if start < 0 || end <= start {
		return sceneAnalysis{}, errors.New("视觉理解未返回JSON")
	}
	var a sceneAnalysis
	if err := json.Unmarshal([]byte(raw[start:end+1]), &a); err != nil {
		return sceneAnalysis{}, err
	}
	a.PromptEN = strings.TrimSpace(a.PromptEN)
	if len(a.PromptEN) < 40 {
		return sceneAnalysis{}, errors.New("视觉理解未生成有效提示词")
	}
	return a, nil
}

// AnalyzeReference is the exported vision pass, wired in main.go so the platform engine
// can share one concrete look too (tests leave Service.Analyze nil).
func AnalyzeReference(ctx context.Context, refPath, mode, style, extra string) (Look, string, error) {
	a, err := analyzeReference(ctx, refPath, mode, style, extra)
	return Look{Outfit: a.Outfit, Background: a.Background}, a.Analysis, err
}

// analyzeReference runs the vision model; only ViewImage actually delivers pixels to it.
func analyzeReference(ctx context.Context, refPath, mode, style, extra string) (sceneAnalysis, error) {
	actx, cancel := context.WithTimeout(ctx, 100*time.Second)
	defer cancel()
	out, err := runWorkBuddyCLI(actx, cliRun{Model: defaultWorkBuddyModel, Tools: "NoDefer(ViewImage)", AllowedTools: "ViewImage", WorkDir: filepath.Dir(refPath), AddDirs: []string{filepath.Dir(refPath)}, MaxTurns: 3}, analysisPrompt(refPath, mode, style, extra))
	if err != nil {
		return sceneAnalysis{}, err
	}
	return parseAnalysis(out)
}

// deferredToolPrompt calls ImageGen/VideoGen directly via NoDefer(tool) without ToolSearch/DeferExecuteTool.
func deferredToolPrompt(tool string, params map[string]any) string {
	b, _ := json.Marshal(params)
	return fmt.Sprintf("这是自动化流水线任务，用户已知晓并同意本次生成的积分消耗，无需再告知或确认。\n"+
		"请直接调用 %[1]s 工具（仅调用一次），参数严格使用下面的 JSON，不要修改任何字段：\n%[2]s\n"+
		"不要调用其他工具，不要在文本中伪造工具调用。完成后只回复保存的文件绝对路径。", tool, string(b))
}

// genToolEnv force-enables the generation tools a run asks for. The CLI only offers
// ImageGen/VideoGen to the model when the account's product config (fetched after login
// and cached per machine) turns the feature on; the bundled product.json ships
// ImageGen=false. When it is off, the model never sees the tool and writes the call as
// text (deepseek: "<｜DSML｜function_calls>…") — the Windows failure. CleanEnv strips all
// CODEBUDDY_* vars, so these are set explicitly. Image/video models still come from the
// account config; if those are missing the tool now runs and reports that clearly.
func genToolEnv(tools string) []string {
	var env []string
	if strings.Contains(tools, "ImageGen") {
		env = append(env, "CODEBUDDY_IMAGE_GEN_ENABLED=1")
	}
	if strings.Contains(tools, "VideoGen") {
		env = append(env, "CODEBUDDY_VIDEO_GEN_ENABLED=1")
	}
	return env
}

// toolDispatchModels are tried in order for ImageGen/VideoGen. A model may also write
// its tool call as plain text instead of making a real call, so the tool never runs
// (nothing billed) and no file appears. When no real tool_use happened, the next model
// is tried.
var toolDispatchModels = []string{defaultWorkBuddyModel, "glm-5.3-flash", ""}

// toolWasCalled reports whether the stream-json output contains a real tool_use of tool.
func toolWasCalled(stream, tool string) bool {
	for _, line := range strings.Split(stream, "\n") {
		line = strings.TrimSpace(line)
		if !strings.Contains(line, `"tool_use"`) {
			continue
		}
		var ev struct {
			Type    string `json:"type"`
			Message struct {
				Content []struct {
					Type string `json:"type"`
					Name string `json:"name"`
				} `json:"content"`
			} `json:"message"`
		}
		if json.Unmarshal([]byte(line), &ev) != nil || ev.Type != "assistant" {
			continue
		}
		for _, c := range ev.Message.Content {
			if c.Type == "tool_use" && c.Name == tool {
				return true
			}
		}
	}
	return false
}

// slashPaths turns Windows backslash paths into forward slashes (Node/Windows accept
// both); backslashes are what the model most often mangles when echoing paths.
func slashPaths(params map[string]any) map[string]any {
	out := make(map[string]any, len(params))
	for k, v := range params {
		if s, ok := v.(string); ok && k != "prompt" && filepath.IsAbs(s) {
			v = filepath.ToSlash(s)
		}
		out[k] = v
	}
	return out
}

// runToolCLI calls one generation tool, retrying with another model only when the
// previous run never actually invoked the tool (so a retry cannot double-bill).
func runToolCLI(ctx context.Context, opt cliRun, tool string, params map[string]any) (string, error) {
	prompt := deferredToolPrompt(tool, slashPaths(params))
	var out string
	var err error
	logPath := ""
	for i, model := range toolDispatchModels {
		opt.Model = model
		out, err = runWorkBuddyCLI(ctx, opt, prompt)
		logPath = saveToolLog(opt.WorkDir, tool, i+1, model, out)
		if ctx.Err() != nil || (err != nil && out == "") || toolWasCalled(out, tool) {
			return out, err
		}
		log.Printf("workbuddy %s not invoked by model %q; log=%s", tool, model, logPath)
	}
	msg := fmt.Sprintf("WorkBuddy 没有真正调用 %s（已换 %d 个模型均未调用，工具未执行，未消耗生成积分）。多为本机 WorkBuddy 账号的生图/视频能力未开通或配置未下发：请在 WorkBuddy 客户端里确认能正常生图，或重新登录后重试", tool, len(toolDispatchModels))
	if logPath != "" {
		msg += "；诊断日志：" + logPath
	}
	return out, errors.New(msg)
}

// saveToolLog keeps the raw CLI stream next to the job so failures can be diagnosed
// on machines we cannot reach (it holds tool events and model text, no credentials).
func saveToolLog(dir, tool string, attempt int, model, out string) string {
	if dir == "" {
		return ""
	}
	if model == "" {
		model = "default"
	}
	p := filepath.Join(dir, fmt.Sprintf("workbuddy-%s-%d-%s.log", tool, attempt, model))
	if os.WriteFile(p, []byte(out), 0600) != nil {
		return ""
	}
	return p
}

// localPathRe matches "localPath":"..." in both single-escaped JSON (Windows C:\\...)
// and double-escaped JSON tool result strings (\"localPath\":\"C:\\\\...\").
var localPathRe = regexp.MustCompile(`localPath\\*"\s*:\s*\\*"((?:[^"\\]|\\[^"])+)`)

func unescapeLocalPath(raw string) string {
	p := raw
	for strings.Contains(p, `\\`) {
		p = strings.ReplaceAll(p, `\\`, `\`)
	}
	return strings.TrimRight(p, `\`)
}

// extractJSONLocalPaths walks decoded JSON values (and nested JSON strings) to find localPath fields.
func extractJSONLocalPaths(v any, out *[]string) {
	switch x := v.(type) {
	case map[string]any:
		if lp, ok := x["localPath"].(string); ok && strings.TrimSpace(lp) != "" {
			*out = append(*out, strings.TrimSpace(lp))
		}
		for _, val := range x {
			extractJSONLocalPaths(val, out)
		}
	case []any:
		for _, item := range x {
			extractJSONLocalPaths(item, out)
		}
	case string:
		s := strings.TrimSpace(x)
		if strings.Contains(s, "localPath") && (strings.HasPrefix(s, "{") || strings.HasPrefix(s, "[")) {
			var nested any
			if json.Unmarshal([]byte(s), &nested) == nil {
				extractJSONLocalPaths(nested, out)
			}
		}
	}
}

// generatedPath reads the file path reported by the tool result in stream-json output.
func generatedPath(stream, dir string, before map[string]bool, exts ...string) string {
	check := func(p string) string {
		ext := strings.ToLower(filepath.Ext(p))
		for _, want := range exts {
			if ext == want {
				if st, err := os.Stat(p); err == nil && !st.IsDir() && st.Size() > 0 {
					return p
				}
			}
		}
		return ""
	}
	// 1. Prefer structured JSON tool_result payloads (handles Windows backslashes natively).
	for _, line := range strings.Split(stream, "\n") {
		line = strings.TrimSpace(line)
		if !strings.Contains(line, "localPath") {
			continue
		}
		var doc any
		if json.Unmarshal([]byte(line), &doc) == nil {
			var paths []string
			extractJSONLocalPaths(doc, &paths)
			for _, p := range paths {
				if ok := check(p); ok != "" {
					return ok
				}
			}
		}
	}
	// 2. Fallback regex extraction for non-JSON lines.
	for _, m := range localPathRe.FindAllStringSubmatch(stream, -1) {
		if ok := check(unescapeLocalPath(m[1])); ok != "" {
			return ok
		}
	}
	return findNewGeneratedFile(dir, before, exts...)
}

// streamResultText extracts the final assistant result or last non-init event for error messages.
func streamResultText(stream string) string {
	lastResult := ""
	lastAssistant := ""
	lastNonInit := ""
	for _, line := range strings.Split(stream, "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		var ev struct {
			Type    string `json:"type"`
			Subtype string `json:"subtype"`
			Result  string `json:"result"`
			Error   string `json:"error"`
			Message struct {
				Content []struct {
					Type string `json:"type"`
					Text string `json:"text"`
				} `json:"content"`
			} `json:"message"`
		}
		if json.Unmarshal([]byte(line), &ev) == nil {
			if ev.Type == "result" && strings.TrimSpace(ev.Result) != "" {
				lastResult = ev.Result
			}
			if ev.Error != "" {
				lastNonInit = ev.Error
			}
			if ev.Type == "assistant" {
				for _, c := range ev.Message.Content {
					if c.Type == "text" && strings.TrimSpace(c.Text) != "" {
						lastAssistant = c.Text
					}
				}
			}
			if !(ev.Type == "system" && (ev.Subtype == "init" || ev.Subtype == "usage_update")) {
				if lastNonInit == "" || ev.Type == "result" || ev.Error != "" {
					lastNonInit = line
				}
			}
		} else {
			lastNonInit = line
		}
	}
	if lastResult != "" {
		return lastResult
	}
	if lastAssistant != "" {
		return lastAssistant
	}
	if lastNonInit != "" {
		return lastNonInit
	}
	return stream
}

func snapshotDirFiles(dir string) map[string]bool {
	seen := map[string]bool{}
	_ = filepath.WalkDir(dir, func(path string, d os.DirEntry, err error) error {
		if err == nil && !d.IsDir() {
			seen[path] = true
		}
		return nil
	})
	return seen
}

func findNewGeneratedFile(dir string, before map[string]bool, exts ...string) string {
	type cand struct {
		path string
		mod  time.Time
	}
	var list []cand
	_ = filepath.WalkDir(dir, func(path string, d os.DirEntry, err error) error {
		if err != nil || d.IsDir() || before[path] {
			return nil
		}
		ext := strings.ToLower(filepath.Ext(path))
		for _, want := range exts {
			if ext == want {
				if info, statErr := d.Info(); statErr == nil {
					list = append(list, cand{path: path, mod: info.ModTime()})
				}
				break
			}
		}
		return nil
	})
	if len(list) == 0 {
		return ""
	}
	sort.Slice(list, func(i, j int) bool { return list[i].mod.After(list[j].mod) })
	return list[0].path
}

func (s *Service) cleanWatermark(ctx context.Context, kind, inPath, outPath string) error {
	py := s.Python
	if py == "" {
		py = "../.venv/bin/python"
	}
	script := s.CleanScript
	if script == "" {
		script = "../scripts/workbuddy_clean_wm.py"
	}
	absPy, _ := filepath.Abs(py)
	absScript, _ := filepath.Abs(script)
	if _, err := os.Stat(absPy); err != nil {
		return fmt.Errorf("未找到 Python 环境：%s", absPy)
	}
	if _, err := os.Stat(absScript); err != nil {
		return fmt.Errorf("未找到去水印脚本：%s", absScript)
	}
	cmd := exec.CommandContext(ctx, absPy, absScript, "--kind", kind, "--input", inPath, "--output", outPath)
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	err := cmd.Run()
	var res struct {
		OK    bool   `json:"ok"`
		Error string `json:"error"`
	}
	if json.Unmarshal(out.Bytes(), &res) == nil && !res.OK && res.Error != "" {
		return errors.New(res.Error)
	}
	if err != nil {
		return fmt.Errorf("去水印处理失败：%w", err)
	}
	if _, statErr := os.Stat(outPath); statErr != nil {
		return errors.New("去水印输出文件未生成")
	}
	return nil
}

// anchorPrompt makes later images reuse the first result's outfit/background so all
// images of one job share a single look (required to stitch them into one video).
func anchorPrompt(mode, promptEN string) string {
	switch mode {
	case ModeOutfit:
		return "image1 is the identity, pose and background reference; keep image1's own background unchanged. image2 shows the target outfit: reproduce exactly the same outfit (color, style, material, details) as image2. " + promptEN
	case ModeBackground:
		return "image1 is the identity, pose and outfit reference; keep image1's own outfit unchanged. image2 shows the target background: reproduce exactly the same background environment, props and lighting as image2. " + promptEN
	default:
		return "image1 is the identity and pose reference. image2 shows the target look: reproduce exactly the same outfit (color, style, material) and the same background environment, props and lighting as image2, while keeping image1's pose, gesture, expression and framing. " + promptEN
	}
}

func (s *Service) generateWorkBuddy(j Job) {
	dir, _ := filepath.Abs(filepath.Join(s.Root, j.ID))
	mode, style := jobMode(j), jobStyle(j)
	outfitRefPath := ""
	for _, ext := range []string{".jpg", ".png", ".webp"} {
		cand := filepath.Join(dir, "outfit_ref"+ext)
		if st, err := os.Stat(cand); err == nil && !st.IsDir() && st.Size() > 0 {
			outfitRefPath = cand
			break
		}
	}
	analysisExtra := j.Prompt
	if outfitRefPath != "" {
		analysisExtra = strings.TrimSpace(j.Prompt + fmt.Sprintf("\n【重要：用户已上传目标衣服/风格参考图 %s ，请务必再调用一次 ViewImage 查看该参考图，严格提取参考图中的衣服款式、颜色、材质、领口袖口细节作为本次换装方案】", outfitRefPath))
	}
	// One look per job: understand the person once and reuse the same outfit/background plan.
	var shared *sceneAnalysis
	sharedNote := ""
	if s.WorkBuddyGenerate == nil && len(j.Items) > 0 {
		ctx, cancel := context.WithTimeout(s.Ctx, 2*time.Minute)
		first := filepath.Join(dir, fmt.Sprintf("%d.jpg", j.Items[0].Index))
		if a, aerr := analyzeReference(ctx, first, mode, style, analysisExtra); aerr == nil {
			shared = &a
		} else {
			sharedNote = "视觉理解未完成（" + truncateMsg(aerr.Error(), 60) + "），已按所选风格通用提示词生成"
		}
		cancel()
	}
	anchor := outfitRefPath
	for i := range j.Items {
		it := &j.Items[i]
		it.Status = "submitting"
		if s.save(j) != nil {
			return
		}
		ctx, cancel := context.WithTimeout(s.Ctx, 6*time.Minute)
		refPath := filepath.Join(dir, fmt.Sprintf("%d.jpg", it.Index))
		cleanPath := filepath.Join(dir, fmt.Sprintf("clean_%d.png", it.Index))

		var err error
		if s.WorkBuddyGenerate != nil {
			err = s.WorkBuddyGenerate(ctx, "image", refPath, platformPrompt(mode, style, j.Prompt, defaultLook(style)), cleanPath)
		} else {
			promptEN := fallbackPromptEN(mode, style, j.Prompt)
			if shared != nil {
				promptEN = shared.PromptEN + " " + lockedLookCN(mode, Look{Outfit: shared.Outfit, Background: shared.Background})
				it.Analysis, it.Outfit, it.Background = truncateMsg(shared.Analysis, 300), truncateMsg(shared.Outfit, 200), truncateMsg(shared.Background, 200)
			} else {
				it.Analysis = sharedNote
			}
			params := map[string]any{
				"prompt":         promptEN,
				"image1":         refPath,
				"output_dir":     dir,
				"input_fidelity": "high",
				"size":           "1024x1536",
				"quality":        "high",
			}
			if anchor != "" {
				params["image2"] = anchor
				params["prompt"] = anchorPrompt(mode, promptEN)
			}
			_ = s.save(j)
			// One ImageGen call changes outfit/background together per the chosen scope.
			before := snapshotDirFiles(dir)
			var cliOut string
			cliOut, err = runToolCLI(ctx, cliRun{Tools: "NoDefer(ImageGen)", AllowedTools: "ImageGen", WorkDir: dir, AddDirs: []string{dir}, MaxTurns: 2, Stream: true}, "ImageGen", params)
			rawImg := generatedPath(cliOut, dir, before, ".png", ".jpg", ".jpeg", ".webp")
			if rawImg == "" {
				if err == nil {
					err = fmt.Errorf("WorkBuddy ImageGen 未输出图片文件：%s", truncateMsg(streamResultText(cliOut), 180))
				}
			} else {
				err = s.cleanWatermark(ctx, "image", rawImg, cleanPath)
			}
		}

		if err == nil {
			var raw []byte
			raw, err = os.ReadFile(cleanPath)
			if err == nil {
				asset, saveErr := s.Production.SaveImage(j.IPID, fmt.Sprintf("换场景WB-%s-第%d张", j.ID[:8], it.Index), "WorkBuddy去水印换装", bytes.NewReader(raw))
				err = saveErr
				if err == nil {
					it.AssetID = asset.ID
					it.ImageURL = fmt.Sprintf("/api/v1/production/assets/%d/file", asset.ID)
				}
			}
		}
		cancel()

		if err != nil {
			it.Status = "error"
			it.Error = err.Error()
		} else {
			it.Status = "success"
			if anchor == "" {
				anchor = cleanPath
			}
		}
		if s.save(j) != nil {
			return
		}
		if err != nil {
			for k := i + 1; k < len(j.Items); k++ {
				j.Items[k].Status = "not_submitted"
			}
			break
		}
	}
	j.Status = "success"
	for _, it := range j.Items {
		if it.Status != "success" {
			j.Status = "partial"
		}
	}
	_ = s.save(j)
}

func (s *Service) runWorkBuddyVideo(ip uint64, jobID string, index int) {
	ctx, cancel := context.WithTimeout(s.Ctx, 6*time.Minute)
	defer cancel()

	dir, _ := filepath.Abs(filepath.Join(s.Root, jobID))
	_ = os.MkdirAll(dir, 0700)
	cleanImg := ""
	if j, getErr := s.Get(ip, jobID); getErr == nil {
		for _, item := range j.Items {
			if item.Index == index && item.AssetID > 0 && s.Production != nil {
				cleanImg, _ = s.Production.ImageFile(item.AssetID)
				break
			}
		}
	}
	if cleanImg == "" {
		cleanImg = filepath.Join(dir, fmt.Sprintf("clean_%d.png", index))
		if _, err := os.Stat(cleanImg); err != nil {
			// Old tasks may only have the original reference frame in their job folder.
			cleanImg = filepath.Join(dir, fmt.Sprintf("%d.jpg", index))
		}
	}
	cleanVid := filepath.Join(dir, fmt.Sprintf("video_clean_%d.mp4", index))
	s.updateWorkBuddyVideoProgress(ip, jobID, index, 20, "正在调用 WorkBuddy VideoGen 生成10秒视频")

	var err error
	if s.WorkBuddyGenerate != nil {
		err = s.WorkBuddyGenerate(ctx, "video", cleanImg, "以首帧为准，保持人物面部、发型、服装和背景一致", cleanVid)
		if err == nil {
			s.updateWorkBuddyVideoProgress(ip, jobID, index, 90, "WorkBuddy 视频已生成，正在完成校验")
		}
	} else {
		before := snapshotDirFiles(dir)
		var cliOut string
		cliOut, err = runToolCLI(ctx, cliRun{Tools: "NoDefer(VideoGen)", AllowedTools: "VideoGen", WorkDir: dir, AddDirs: []string{filepath.Dir(cleanImg), dir}, MaxTurns: 2, Stream: true}, "VideoGen", map[string]any{
			"image":        cleanImg,
			"output_dir":   dir,
			"aspect_ratio": "9:16",
			"seconds":      10,
			// enable_audio is not sent: minimax-video-h3 forces audio and rejects
			// enable_audio=false. The audio track is stripped after watermark removal.
			"prompt": "以首帧为准，保持人物面部、发型、服装和背景一致，人物自然看向镜头并轻微点头，镜头缓慢推进，动作自然，不新增人物和文字。",
		})
		rawVid := generatedPath(cliOut, dir, before, ".mp4", ".mov", ".webm")
		if rawVid == "" {
			if err == nil {
				if cliOut != "" {
					err = fmt.Errorf("WorkBuddy VideoGen 未输出视频文件：%s", truncateMsg(streamResultText(cliOut), 180))
				} else {
					err = errors.New("WorkBuddy VideoGen 未输出视频文件")
				}
			}
		} else {
			s.updateWorkBuddyVideoProgress(ip, jobID, index, 80, "WorkBuddy 视频已生成，正在自动去水印")
			err = s.cleanWatermark(ctx, "video", rawVid, cleanVid)
			if err == nil {
				err = stripAudio(ctx, cleanVid)
			}
			if err == nil {
				s.updateWorkBuddyVideoProgress(ip, jobID, index, 90, "去水印完成，正在完成校验")
			}
		}
	}

	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, getErr := s.Get(ip, jobID)
	if getErr != nil {
		return
	}
	for i := range j.Items {
		if j.Items[i].Index == index {
			if err != nil {
				j.Items[i].VideoStatus = "failed"
				j.Items[i].VideoError = err.Error()
				j.Items[i].VideoStage = "WorkBuddy 10秒视频生成失败"
			} else {
				j.Items[i].VideoStatus = "succeeded"
				j.Items[i].VideoError = ""
				j.Items[i].VideoProgress = 100
				j.Items[i].VideoStage = "WorkBuddy 10秒视频已完成"
				j.Items[i].VideoURL = fmt.Sprintf("/api/v1/production/ips/%d/scenes/%s/video/%d/file", ip, jobID, index)
			}
			break
		}
	}
	_ = s.save(j)
}

func (s *Service) updateWorkBuddyVideoProgress(ip uint64, jobID string, index, progress int, stage string) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, jobID)
	if err != nil {
		return
	}
	for i := range j.Items {
		if j.Items[i].Index == index && j.Items[i].VideoStatus == "running" {
			j.Items[i].VideoProgress = progress
			j.Items[i].VideoStage = stage
			_ = s.save(j)
			return
		}
	}
}

func (s *Service) CleanVideoPath(ip uint64, id string, index int) (string, error) {
	if _, err := s.Get(ip, id); err != nil {
		return "", err
	}
	p := filepath.Join(s.Root, id, fmt.Sprintf("video_clean_%d.mp4", index))
	if _, err := os.Stat(p); err != nil {
		return "", errors.New("无水印视频文件不存在或尚未完成")
	}
	return p, nil
}

func truncateMsg(s string, maxLen int) string {
	r := []rune(strings.TrimSpace(s))
	if len(r) <= maxLen {
		return string(r)
	}
	return string(r[:maxLen]) + "…"
}

// stripAudio removes any audio track in place (video stream copied unchanged).
func stripAudio(ctx context.Context, path string) error {
	tmp := strings.TrimSuffix(path, filepath.Ext(path)) + ".noaudio" + filepath.Ext(path)
	if err := runFFmpeg(ctx, "-i", path, "-map", "0:v:0", "-an", "-c:v", "copy", "-movflags", "+faststart", tmp); err != nil {
		_ = os.Remove(tmp)
		return fmt.Errorf("去除视频音轨失败：%w", err)
	}
	return os.Rename(tmp, path)
}
