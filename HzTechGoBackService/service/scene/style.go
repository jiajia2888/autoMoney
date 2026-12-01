package scene

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// Edit scope: what may change relative to the reference frame.
const (
	ModeBoth       = "both"       // change outfit and background together
	ModeOutfit     = "outfit"     // change outfit only, keep original background
	ModeBackground = "background" // change background only, keep original outfit
)

// StyleOption describes one selectable direction for outfit/background.
type StyleOption struct {
	Key        string `json:"key"`
	Label      string `json:"label"`
	Outfit     string `json:"outfit"`
	Background string `json:"background"`
}

// Styles is ordered for display; "auto" lets the vision model decide from the person.
// Because the subject is typically giving a speech/lecture (often holding a mic),
// style differences focus on speaker outfits while backgrounds are always credible
// speaking/lecture/seminar/studio venues (never domestic/home rooms).
var Styles = []StyleOption{
	{"auto", "自动匹配（主讲人得体穿搭）", "根据人物性别、年龄与主讲气质，选择最得体大方的主讲人上台穿搭（剪裁利落的西装外套配纯色内搭、质感衬衫或干练针织衫，不描写鞋子）", "现代简约的商业讲堂或企业内训会场，柔和均匀的舞台面光，极简会场背板/大屏适度景深虚化，非居家场景"},
	{"grounded", "亲和松弛装（接地气讲师穿搭）", "干净利落、亲和接地气的讲师轻休闲穿搭（高质感棉麻立领衬衫、修身针织衫或Polo衫配垂感休闲西裤，亲切不端着但得体适合上台讲课，不穿家居服，不描写鞋子）", "明亮整洁的线下沙龙会场、公开课讲堂或现代多媒体分享室，背景干净克制并适度虚化，严禁居家客厅、家用书柜、台灯或木地板"},
	{"speech", "气场正装（峰会演讲穿搭）", "挺括合身的定制感正装或修身西装套装，内搭纯色挺括衬衫，沉稳权威的峰会主讲人穿搭（不描写鞋子）", "大气专业的商业峰会或行业论坛演讲舞台，背后深色科技感大屏光晕与均匀舞台面光，台下景深虚化"},
	{"business", "干练轻商务（高管内训穿搭）", "干练精英轻商务穿搭（质感单西外套搭配高支纯色打底或浅色衬衫、垂感西裤，干练有气场，不描写鞋子）", "现代大型企业培训报告厅、高管路演厅或高端商业会议厅，空间开阔、大面积柔光，背景适度虚化，非私人居家环境"},
	{"study", "新中式儒雅装（商道/国学讲师）", "儒雅大气的新中式讲师穿搭（质感新中式立领衬衫、暗纹中式外套或国风立领开衫，商道导师与学者气质，不描写鞋子）", "端庄大气的商学院文化讲堂、国学论坛舞台或极简东方美学演播空间（留白肌理展墙与柔和漫射光），严禁家庭书房、杂乱书架或床头台灯"},
	{"live", "明快高能量装（公开课主讲穿搭）", "色调明快提气色、剪裁利落的上镜主讲上装（如米白、藏蓝或暖色调质感西装/挺括衬衫），精神饱满有感染力（不描写鞋子）", "现代化专业公开课演播厅或明亮路演讲堂，专业柔光灯均匀补光，背景通透简洁、适度虚化"},
	{"outdoor", "极简智感装（TED式主讲穿搭）", "TED演讲风格的极简智感穿搭（高支修身羊毛针织衫、叠穿衬衫或极简廓形外套配直筒西裤，现代知性，不描写鞋子）", "TED式极简现代演讲舞台或挑高学术报告厅，柔和聚光照明与纯净中性色舞台背景虚化，严禁户外街头或居家环境"},
}

// Look is the single concrete outfit/background shared by every image of one job.
type Look struct {
	Outfit     string
	Background string
}

// defaultLooks are fixed, single-choice looks used when the vision pass is unavailable,
// so a job never lets the image model pick a different colour/cut per image.
var defaultLooks = map[string]Look{
	"auto":     {"藏青色合身西装外套，内搭白色圆领打底衫，深灰色西裤", "现代简约的商业讲堂，背后柔和的浅灰蓝会场展墙与均匀舞台灯光，背景适度虚化"},
	"grounded": {"浅燕麦色质感立领衬衫，袖口自然利落，搭配深灰色垂感休闲西裤", "明亮整洁的线下沙龙分享会场，背后简洁的暖灰会场背板与柔和均匀面光，背景适度虚化"},
	"speech":   {"深灰色修身西装套装（外套与西裤同色同面料），内搭白色挺括衬衫", "商业峰会演讲舞台，背后深蓝色大屏幕光晕与暖白舞台灯光，台下观众景深虚化"},
	"business": {"深藏青色西装外套，内搭浅蓝色衬衫，深灰色西裤", "现代大型企业内训报告厅，开阔简洁的会场背景与柔和灯光，背景适度虚化"},
	"live":     {"米白色修身西装外套，内搭纯黑色圆领打底衫，黑色垂感西裤", "现代化专业公开课演播讲堂，柔和均匀的舞台补光，浅色极简背景适度虚化"},
	"study":    {"深墨玉色新中式立领暗纹衬衫，外搭同色系简约中式开衫，深色长裤", "端庄大气的商学院文化讲堂，背后极简浅米色肌理展墙与柔和舞台灯光，背景适度虚化"},
	"outdoor":  {"深炭灰色高支羊毛圆领针织衫，内露白色衬衫领口，黑色直筒西裤", "TED式极简现代演讲舞台，纯净深灰蓝舞台背景与柔和聚光照明，景深适度虚化"},
}

func defaultLook(style string) Look {
	if l, ok := defaultLooks[style]; ok {
		return l
	}
	return defaultLooks["auto"]
}

// lockedLookCN states the shared look as a hard constraint for the image model.
func lockedLookCN(mode string, l Look) string {
	var b strings.Builder
	b.WriteString("\n【统一造型约束，本任务所有图片必须完全一致，不得更换颜色、款式或材质】")
	if mode != ModeBackground && l.Outfit != "" {
		fmt.Fprintf(&b, "服装唯一指定为：%s。", l.Outfit)
	}
	if mode != ModeOutfit && l.Background != "" {
		fmt.Fprintf(&b, "背景唯一指定为：%s。", l.Background)
	}
	return b.String()
}

// Preferences are the page defaults; they stay until the user changes them.
type Preferences struct {
	Engines []string `json:"engines,omitempty"`
	Styles  []string `json:"styles,omitempty"`
	Engine  string   `json:"engine"`
	Mode    string   `json:"mode"`
	Style   string   `json:"style"`
	Prompt  string   `json:"prompt"`
}

func DefaultPreferences() Preferences {
	return Preferences{Engine: "workbuddy", Mode: ModeBoth, Style: "auto"}
}

func styleByKey(key string) (StyleOption, bool) {
	for _, s := range Styles {
		if s.Key == key {
			return s, true
		}
	}
	return StyleOption{}, false
}

// normalizeStyle fills defaults for old clients and validates new values.
func normalizeStyle(mode, style string) (string, string, error) {
	mode = strings.TrimSpace(mode)
	style = strings.TrimSpace(style)
	if mode == "" {
		mode = ModeBoth
	}
	if style == "" {
		style = "auto"
	}
	if mode != ModeBoth && mode != ModeOutfit && mode != ModeBackground {
		return "", "", errors.New("无效改动范围，仅支持换衣服+换背景、只换衣服、只换背景")
	}
	if _, ok := styleByKey(style); !ok {
		return "", "", errors.New("无效风格选项")
	}
	return mode, style, nil
}

func modeLabel(mode string) string {
	switch mode {
	case ModeOutfit:
		return "只换衣服（背景保持原样）"
	case ModeBackground:
		return "只换背景（衣服保持原样）"
	default:
		return "同时换衣服和背景"
	}
}

// editBrief is the Chinese task description shared by the vision pass and platform prompt.
func editBrief(mode, style, extra string) string {
	st, _ := styleByKey(style)
	var b strings.Builder
	fmt.Fprintf(&b, "改动范围：%s。\n", modeLabel(mode))
	fmt.Fprintf(&b, "风格方向：%s（人物正在演讲/讲课/分享，不同风格主要体现在人物服装穿搭上）。", st.Label)
	if mode != ModeBackground {
		fmt.Fprintf(&b, "服装方向：%s。", st.Outfit)
	} else {
		b.WriteString("服装：严格保持原图服装的颜色、款式和材质不变。")
	}
	if mode != ModeOutfit {
		fmt.Fprintf(&b, "背景方向：%s。背景必须符合“人物正在台上或会场演讲/讲课”的真实空间逻辑，严禁出现居家客厅、家庭书房、家用书柜、床头小台灯、居家木地板、沙发或小店等居家生活化场景。", st.Background)
	} else {
		b.WriteString("背景：严格保持原图背景、环境与机位不变。")
	}
	b.WriteString("\n构图约束：严格保持原图的人物取景范围（如半身/七分身中景）与镜头焦段，严禁擅自拉远镜头变成露脚的全身照，不要描写或新增鞋子。")
	if extra = strings.TrimSpace(extra); extra != "" {
		fmt.Fprintf(&b, "\n用户补充要求（优先满足）：%s", extra)
	}
	return b.String()
}

// platformPrompt is used when the vision analysis is unavailable (platform engine or fallback).
func platformPrompt(mode, style, extra string, look Look) string {
	return "以参考图中主讲人物为唯一身份参考，严格保留脸型、五官、发型、肤色、年龄、体型、手势姿态及原图景别比例（禁止拉远成露脚全身照）。" + editBrief(mode, style, extra) + lockedLookCN(mode, look) +
		"\n光线方向与色温与原图一致。移除字幕、文字、贴纸、水印与前景遮挡人头。真实摄影质感，竖版构图。"
}

// fallbackPromptEN is the English ImageGen prompt when the vision pass fails.
func fallbackPromptEN(mode, style, extra string) string {
	st, _ := styleByKey(style)
	var b strings.Builder
	b.WriteString("Keep the exact same person from the reference image: identical face shape, facial features, hairstyle, skin tone, age, body build, expression, speaking gesture and exact camera framing (do not zoom out to show feet or full body). ")
	switch mode {
	case ModeOutfit:
		b.WriteString("Change only the outfit; keep the original background, environment and camera angle unchanged. ")
	case ModeBackground:
		b.WriteString("Change only the background; keep the original outfit exactly unchanged. ")
	default:
		b.WriteString("Change both the outfit and the background. ")
	}
	look := defaultLook(style)
	fmt.Fprintf(&b, "Style direction (Chinese): %s", st.Label)
	if mode != ModeBackground {
		fmt.Fprintf(&b, "; the one and only speaker outfit (exact colour and cut, no shoes description, no variation): %s", look.Outfit)
	}
	if mode != ModeOutfit {
		fmt.Fprintf(&b, "; the one and only professional speaking/lecture venue background (strictly NO home living room, NO domestic bookshelf, NO bedside lamp): %s", look.Background)
	}
	if extra = strings.TrimSpace(extra); extra != "" {
		fmt.Fprintf(&b, "; user requirement: %s", extra)
	}
	b.WriteString(". Match the original lighting direction and color temperature. Remove all subtitles, text, stickers, watermarks and bystanders. Photorealistic, natural, vertical portrait.")
	return b.String()
}

func (s *Service) prefsPath() string { return filepath.Join(s.Root, "preferences.json") }

// Preferences returns saved defaults, or built-in defaults when nothing was saved.
func (s *Service) Preferences() Preferences {
	p := DefaultPreferences()
	b, err := os.ReadFile(s.prefsPath())
	if err != nil {
		return p
	}
	var saved Preferences
	if json.Unmarshal(b, &saved) != nil {
		return p
	}
	if saved.Engine == "workbuddy" || saved.Engine == "platform" {
		p.Engine = saved.Engine
	}
	if m, st, err := normalizeStyle(saved.Mode, saved.Style); err == nil {
		p.Mode, p.Style = m, st
	}
	if len([]rune(saved.Prompt)) <= 1000 {
		p.Prompt = saved.Prompt
	}
	if normalized, err := normalizeSelections(saved); err == nil {
		p.Engines, p.Styles = normalized.Engines, normalized.Styles
		p.Engine, p.Style = normalized.Engine, normalized.Style
	}
	return p
}

func normalizeSelections(p Preferences) (Preferences, error) {
	if p.Engine == "" {
		p.Engine = "workbuddy"
	}
	if p.Style == "" {
		p.Style = "auto"
	}
	if p.Engines == nil {
		p.Engines = []string{p.Engine}
	}
	if p.Styles == nil {
		p.Styles = []string{p.Style}
	}
	if len(p.Engines) == 0 || len(p.Engines) > 2 || len(p.Styles) == 0 || len(p.Styles) > len(Styles) {
		return p, errors.New("请至少选择一个引擎和一种风格")
	}
	engines, styles := []string{}, []string{}
	seen := map[string]bool{}
	for _, e := range p.Engines {
		if e != "workbuddy" && e != "platform" {
			return p, errors.New("无效生成引擎")
		}
		if !seen[e] {
			engines = append(engines, e)
			seen[e] = true
		}
	}
	seen = map[string]bool{}
	for _, st := range p.Styles {
		if _, ok := styleByKey(st); !ok {
			return p, errors.New("无效风格选项")
		}
		if !seen[st] {
			styles = append(styles, st)
			seen[st] = true
		}
	}
	p.Engines, p.Styles = engines, styles
	p.Engine, p.Style = engines[0], styles[0]
	return p, nil
}

func (s *Service) SetPreferences(p Preferences) (Preferences, error) {
	var selectionErr error
	p, selectionErr = normalizeSelections(p)
	if selectionErr != nil {
		return Preferences{}, selectionErr
	}
	if p.Engine == "" {
		p.Engine = "workbuddy"
	}
	if p.Engine != "workbuddy" && p.Engine != "platform" {
		return Preferences{}, errors.New("无效生成引擎")
	}
	m, st, err := normalizeStyle(p.Mode, p.Style)
	if err != nil {
		return Preferences{}, err
	}
	p.Mode, p.Style = m, st
	p.Prompt = strings.TrimSpace(p.Prompt)
	if len([]rune(p.Prompt)) > 1000 {
		return Preferences{}, errors.New("补充要求不能超过1000字")
	}
	if err := atomicJSON(s.prefsPath(), p); err != nil {
		return Preferences{}, errors.New("保存默认设置失败")
	}
	return p, nil
}
