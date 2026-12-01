package production

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"os"
	"path"
	"path/filepath"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"automoney/dao"
)

// 超级编导 avatar types seen in model/page and model/info: create_fast returns
// 3 (legacy fast models 2) and create_photo returns 5. Others stay unclassified.
func AvatarCategory(t int) string {
	switch t {
	case 2, 3:
		return "video"
	case 5:
		return "photo"
	}
	return ""
}

// SuperdirVideo is one already-trained 超级编导 video avatar of the IP. Using it
// skips the local upload and create_fast training; only TTS and compose remain.
type SuperdirVideo struct {
	AssetID    uint64 `json:"asset_id"`
	RemoteID   uint64 `json:"remote_id"`
	Name       string `json:"name"`
	CoverURL   string `json:"cover_url"`
	PreviewURL string `json:"preview_url"`
	KindSource string `json:"kind_source"` // catalog: model type from sync; preview: preview media file type
}

type SuperdirVideoList struct {
	Items    []SuperdirVideo `json:"items"`
	Photos   int             `json:"photos"`
	Unknown  int             `json:"unknown"`
	TeamNo   string          `json:"team_no"`
	SyncedAt *time.Time      `json:"synced_at"`
}

var superdirObject = regexp.MustCompile(`^/oss/object/[a-f0-9]{32}$`)
var previewKinds sync.Map // preview URL -> "video" | "photo" | "unknown"

// classifyPreview reads only the redirect target of a public, credential-free
// preview object (no token is sent and the media body is not downloaded).
func classifyPreview(ctx context.Context, raw string) string {
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.Host != "api.superdir.cn" || u.User != nil || u.RawQuery != "" || !superdirObject.MatchString(u.Path) {
		return "unknown"
	}
	if v, ok := previewKinds.Load(raw); ok {
		return v.(string)
	}
	task, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(task, http.MethodGet, raw, nil)
	if err != nil {
		return "unknown"
	}
	req.Header.Set("Range", "bytes=0-0")
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Do(req)
	if err != nil {
		return "unknown" // transient: not cached
	}
	res.Body.Close()
	kind := "unknown"
	if loc, e := url.Parse(res.Header.Get("Location")); e == nil && res.StatusCode >= 300 && res.StatusCode < 400 {
		switch strings.ToLower(path.Ext(loc.Path)) {
		case ".mp4", ".mov", ".m4v", ".webm":
			kind = "video"
		case ".png", ".jpg", ".jpeg", ".webp":
			kind = "photo"
		}
	}
	previewKinds.Store(raw, kind)
	return kind
}

// SuperdirVideos lists the IP's synced, available video avatars. It reads only
// the local sync snapshot plus public preview redirects; nothing is submitted.
func (s *Service) SuperdirVideos(ctx context.Context, ip uint64) (SuperdirVideoList, error) {
	out := SuperdirVideoList{Items: []SuperdirVideo{}}
	owner, err := s.IP(ip)
	if err != nil {
		return out, err
	}
	out.TeamNo, out.SyncedAt = owner.TeamNo, owner.SyncedAt
	var assets []dao.ProductionAsset
	if err = s.DB.Where("ip_id = ? AND kind = ? AND available = ?", ip, "avatar", true).Order("remote_id desc").Find(&assets).Error; err != nil {
		return out, err
	}
	classify := s.ClassifyPreview
	if classify == nil {
		classify = classifyPreview
	}
	kinds := make([]string, len(assets))
	var wg sync.WaitGroup
	gate := make(chan struct{}, 6)
	for i, a := range assets {
		kinds[i] = a.Category
		if kinds[i] == "" && a.PreviewURL != "" {
			wg.Add(1)
			go func(i int, preview string) {
				defer wg.Done()
				gate <- struct{}{}
				kinds[i] = classify(ctx, preview)
				<-gate
			}(i, a.PreviewURL)
		}
	}
	wg.Wait()
	for i, a := range assets {
		switch kinds[i] {
		case "video":
			source := "catalog"
			if a.Category == "" {
				source = "preview"
			}
			out.Items = append(out.Items, SuperdirVideo{AssetID: a.ID, RemoteID: a.RemoteID, Name: a.Name, CoverURL: safeURL(a.URL), PreviewURL: safeURL(a.PreviewURL), KindSource: source})
		case "photo":
			out.Photos++
		default:
			out.Unknown++
		}
	}
	return out, nil
}

// SuperdirAvatarMedia returns the stored public cover or preview URL of an avatar.
func (s *Service) SuperdirAvatarMedia(asset uint64, preview bool) (string, error) {
	var a dao.ProductionAsset
	if err := s.DB.Where("id = ? AND kind = ?", asset, "avatar").First(&a).Error; err != nil {
		return "", invalid("超级编导形象不存在")
	}
	v := a.URL
	if preview {
		v = a.PreviewURL
	}
	if v = safeURL(v); v == "" {
		return "", invalid("该形象没有可用的封面或预览")
	}
	return v, nil
}

type AvatarBatchItem struct {
	AvatarID uint64 `json:"avatar_id"` // local avatar asset id (kind=avatar)
	CopyID   uint64 `json:"copy_id"`
	Text     string `json:"text"`
}

type AvatarBatchInput struct {
	ID      string            `json:"batch_id"`
	VoiceID uint64            `json:"voice_id"`
	Speed   float64           `json:"speed"`
	Items   []AvatarBatchItem `json:"items"`
}

type avatarBatchRecord struct {
	Input AvatarBatchInput `json:"avatar_input"`
	Jobs  []GenerationJob  `json:"jobs"`
}

// GenerateAvatarBatch creates jobs that reuse existing 超级编导 video avatars:
// no source snapshot, no upload and no create_fast, so the adapter goes straight
// to TTS and compose. The manifest makes an uncertain HTTP retry return the same jobs.
func (s *Service) GenerateAvatarBatch(ip uint64, in AvatarBatchInput) ([]GenerationJob, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !jobIDPattern.MatchString(in.ID) || len(in.Items) == 0 || len(in.Items) > MaxBatchPairs {
		return nil, invalid("每批需要1至30条形象×文案组合，批次标识须有效")
	}
	if in.VoiceID == 0 || in.Speed < 0.5 || in.Speed > 2 {
		return nil, invalid("请选择声音，语速范围0.5至2倍")
	}
	manifest := filepath.Join(s.jobRoot(ip), ".batch-"+in.ID+".json")
	if raw, e := os.ReadFile(manifest); e == nil {
		var old avatarBatchRecord
		if json.Unmarshal(raw, &old) != nil || !reflect.DeepEqual(old.Input, in) {
			return nil, ErrConflict
		}
		return old.Jobs, nil
	} else if !os.IsNotExist(e) {
		return nil, e
	}
	owner, err := s.IP(ip)
	if err != nil {
		return nil, err
	}
	classify := s.ClassifyPreview
	if classify == nil {
		classify = classifyPreview
	}
	drafts := make([]dao.ProductionDraft, 0, len(in.Items))
	seen := map[[2]uint64]bool{}
	for k, it := range in.Items {
		key := [2]uint64{it.AvatarID, it.CopyID}
		if it.AvatarID == 0 || it.CopyID == 0 || seen[key] {
			return nil, invalid("形象×文案组合无效或重复")
		}
		seen[key] = true
		var a dao.ProductionAsset
		if err = s.DB.Where("id = ? AND ip_id = ? AND kind = ? AND available = ?", it.AvatarID, ip, "avatar", true).First(&a).Error; err != nil || a.RemoteID == 0 {
			return nil, invalid("所选超级编导形象不属于当前IP或已不可用，请重新同步")
		}
		kind := a.Category
		if kind == "" && a.PreviewURL != "" {
			kind = classify(context.Background(), a.PreviewURL)
		}
		if kind != "video" {
			return nil, invalid("「" + a.Name + "」不是可确认的视频形象，不能用于视频数字人")
		}
		var cp dao.ProductionCopy
		if err = s.DB.Where("id = ? AND ip_id = ?", it.CopyID, ip).First(&cp).Error; err != nil {
			return nil, invalid("文案不属于当前IP或已不存在")
		}
		if cp.Body != it.Text {
			return nil, invalid("第 " + strconv.Itoa(k+1) + " 条文案已更新，请重新核对后生成")
		}
		drafts = append(drafts, dao.ProductionDraft{IPID: ip, CopyID: cp.ID, Title: cp.Title, Text: cp.Body, VoiceID: in.VoiceID, AvatarID: a.ID, Speed: in.Speed, Subtitle: "classic", Ratio: "9:16"})
	}
	created := []GenerationJob{}
	committed := false
	defer func() {
		if !committed {
			for _, j := range created {
				_ = os.RemoveAll(filepath.Join(s.jobRoot(ip), j.ID))
			}
			_ = os.Remove(manifest + ".new")
		}
	}()
	for _, d := range drafts {
		j, e := s.generateDraft(owner, d, in.ID)
		if e != nil {
			if errors.Is(e, ErrInvalid) {
				return nil, invalid("声音与形象须是当前IP同一超级编导团队的可用资源")
			}
			return nil, e
		}
		created = append(created, j)
	}
	raw, err := json.Marshal(avatarBatchRecord{Input: in, Jobs: created})
	if err != nil {
		return nil, err
	}
	if err = os.WriteFile(manifest+".new", raw, 0600); err != nil {
		return nil, err
	}
	if err = os.Rename(manifest+".new", manifest); err != nil {
		return nil, err
	}
	committed = true
	return created, nil
}
