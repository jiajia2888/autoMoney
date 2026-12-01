package production

import (
	"automoney/dao"
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

var ErrConflict = errors.New("草稿已在其他页面更新，请重新读取后保存")
var ErrInvalid = errors.New("选择的素材不属于当前IP、类型不符或已不可用")

const MaxGenerationTextLength = 5000

type InputError string

func (e InputError) Error() string { return string(e) }
func invalid(s string) error       { return InputError(s) }

var teamNumber = regexp.MustCompile(`^[0-9]{1,20}$`)

type RemoteAsset struct {
	ID          uint64 `json:"id"`
	Name        string `json:"name"`
	Status      int    `json:"status"`
	AuditStatus int    `json:"audit_status"`
	Type        int    `json:"type"`
	Avatar      string `json:"avatar"`
	PreviewURL  string `json:"preview_url"`
	DemoURL     string `json:"demo_url"`
}
type Catalog struct {
	Authenticated bool          `json:"authenticated"`
	TeamNo        json.Number   `json:"team_no"`
	TeamID        uint64        `json:"team_id"`
	Voices        []RemoteAsset `json:"voices"`
	Avatars       []RemoteAsset `json:"ip_models"`
	Error         string        `json:"error"`
}
type Service struct {
	DownloadedIDs     func(context.Context) ([]uint64, error)
	EnqueueTranscript func(uint64) error
	DeleteGuard       func(uint64) error
	// Pipeline lists videos explicitly added to each IP's 视频二创; nil keeps the old show-all behaviour.
	Pipeline     *PipelineVideos
	intakeMu     sync.Mutex
	intakeRunMu  sync.Mutex
	intakeWG     sync.WaitGroup
	intakeStatus map[uint64]CopyIntakeStatus
	intakeError  string

	DB                                *gorm.DB
	Root, Python, Script, CloneScript string
	Ctx                               context.Context
	mu                                sync.Mutex
	voiceCloneWG                      sync.WaitGroup
	ReadCatalog                       func(context.Context, string, string) (Catalog, error)
	RunVoiceClone                     func(context.Context, string, string, string, string, string) error
	// ClassifyPreview overrides the public preview probe (tests); nil uses HTTPS.
	ClassifyPreview func(context.Context, string) string
}

func clean(v string, max int) bool { return utf8.ValidString(v) && utf8.RuneCountInString(v) <= max }
func (s *Service) IP(id uint64) (dao.ProductionIP, error) {
	var v dao.ProductionIP
	err := s.DB.First(&v, id).Error
	return v, err
}
func (s *Service) CreateIP(name string) (dao.ProductionIP, error) {
	name = strings.TrimSpace(name)
	v := dao.ProductionIP{Name: name}
	if name == "" || !clean(name, 80) {
		return v, invalid("IP名称需为1至80字")
	}
	if err := s.DB.Create(&v).Error; err != nil {
		return v, invalid("保存IP失败，请检查是否重名")
	}
	return v, nil
}
func (s *Service) Draft(id uint64) (dao.ProductionDraft, error) {
	d := dao.ProductionDraft{IPID: id, Speed: 1, Subtitle: "classic", Ratio: "9:16"}
	err := s.DB.Where("ip_id = ?", id).First(&d).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		err = nil
	}
	return d, err
}
func (s *Service) SaveDraft(id uint64, d dao.ProductionDraft) (dao.ProductionDraft, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, err := s.IP(id); err != nil {
		return d, err
	}
	if !clean(d.Text, 20000) || !clean(d.Title, 255) || d.Speed < 0.5 || d.Speed > 2 || (d.Subtitle != "classic" && d.Subtitle != "focus" && d.Subtitle != "clean") || (d.Ratio != "9:16" && d.Ratio != "16:9") {
		return d, invalid("草稿参数无效：正文最多2万字，语速0.5至2倍")
	}
	for kind, aid := range map[string]uint64{"voice": d.VoiceID, "avatar": d.AvatarID, "image": d.ImageID} {
		if aid == 0 {
			continue
		}
		var n int64
		if err := s.DB.Model(&dao.ProductionAsset{}).Where("id = ? AND ip_id = ? AND kind = ? AND available = ?", aid, id, kind, true).Count(&n).Error; err != nil {
			return d, err
		}
		if n != 1 {
			return d, ErrInvalid
		}
	}
	if d.CopyID > 0 {
		var n int64
		if err := s.DB.Model(&dao.ProductionCopy{}).Where("id = ? AND ip_id = ?", d.CopyID, id).Count(&n).Error; err != nil {
			return d, err
		}
		if n != 1 {
			return d, ErrInvalid
		}
	}
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		var old dao.ProductionDraft
		err := tx.Where("ip_id = ?", id).First(&old).Error
		if err != nil && !errors.Is(err, gorm.ErrRecordNotFound) {
			return err
		}
		if d.Revision != old.Revision {
			return ErrConflict
		}
		d.ID = old.ID
		d.IPID = id
		d.Revision = old.Revision + 1
		if old.ID == 0 {
			return tx.Create(&d).Error
		}
		result := tx.Model(&dao.ProductionDraft{}).Where("id = ? AND revision = ?", old.ID, old.Revision).Select("copy_id", "title", "text", "voice_id", "avatar_id", "image_id", "speed", "subtitle", "ratio", "revision", "updated_at").Updates(&d)
		if result.Error != nil {
			return result.Error
		}
		if result.RowsAffected != 1 {
			return ErrConflict
		}
		return nil
	})
	return d, err
}
func (s *Service) AddCopy(id uint64, c dao.ProductionCopy) (dao.ProductionCopy, error) {
	if id != 0 {
		if _, err := s.IP(id); err != nil {
			return c, err
		}
	}
	c.ID = 0
	c.IPID = id
	c.Category = strings.TrimSpace(c.Category)
	if !clean(c.Category, 80) {
		return c, invalid("分类最多80字")
	}
	if c.SourceCopyID != 0 {
		var source dao.ProductionCopy
		if err := s.DB.First(&source, c.SourceCopyID).Error; err != nil {
			return c, invalid("关联的原文案不存在")
		}
	}
	if c.SourceVideoID != nil {
		var old dao.ProductionCopy
		if s.DB.Where("ip_id = ? AND source_video_id = ?", id, *c.SourceVideoID).First(&old).Error == nil {
			return old, nil
		}
		var t dao.VideoTranscript
		if s.DB.Where("video_id = ? AND status = ?", *c.SourceVideoID, "success").First(&t).Error != nil || strings.TrimSpace(t.Text) == "" {
			return c, invalid("该视频尚无提取成功的口播文案，请先提取")
		}
		var v dao.Video
		var a dao.BenchmarkAccount
		if s.DB.First(&v, *c.SourceVideoID).Error != nil || s.DB.First(&a, v.AccountID).Error != nil {
			return c, gorm.ErrRecordNotFound
		}
		c.Body = t.Text
		c.OriginalText = t.Text
		c.Title = v.Title
		c.SourceAccountID = v.AccountID
		c.Platform = a.Platform
	} else {
		c.SourceAccountID = 0
		c.Platform = "manual"
		c.OriginalText = c.Body
	}
	if strings.TrimSpace(c.Body) == "" || !clean(c.Body, 20000) || !clean(c.Title, 255) {
		return c, invalid("文案正文需为1至20000字，标题最多255字")
	}
	if c.SourceVideoID != nil {
		result := s.DB.Clauses(clause.OnConflict{Columns: []clause.Column{{Name: "ip_id"}, {Name: "source_video_id"}}, DoNothing: true}).Create(&c)
		if result.Error != nil {
			return c, result.Error
		}
		if result.RowsAffected == 0 {
			err := s.DB.Where("ip_id = ? AND source_video_id = ?", id, *c.SourceVideoID).First(&c).Error
			return c, err
		}
		return c, nil
	}
	err := s.DB.Create(&c).Error
	return c, err
}
func (s *Service) SaveImage(id uint64, name, category string, r io.Reader) (dao.ProductionAsset, error) {
	a := dao.ProductionAsset{IPID: id, Kind: "image", Name: strings.TrimSpace(name), Category: strings.TrimSpace(category), Available: true}
	if id != 0 {
		if _, err := s.IP(id); err != nil {
			return a, err
		}
	}
	if !clean(a.Name, 255) || !clean(a.Category, 80) {
		return a, invalid("图片名称或分类过长")
	}
	raw, err := io.ReadAll(io.LimitReader(r, 12*1024*1024+1))
	if err != nil || len(raw) > 12*1024*1024 {
		return a, invalid("图片最多12MB")
	}
	cfg, format, err := image.DecodeConfig(bytes.NewReader(raw))
	if err != nil || (format != "png" && format != "jpeg") || cfg.Width <= 0 || cfg.Height <= 0 || int64(cfg.Width)*int64(cfg.Height) > 40000000 {
		return a, invalid("请选择有效的PNG/JPEG图片，最多4000万像素")
	}
	if _, _, err = image.Decode(bytes.NewReader(raw)); err != nil {
		return a, invalid("图片文件不完整或已损坏")
	}
	random := make([]byte, 16)
	if _, err = rand.Read(random); err != nil {
		return a, err
	}
	ext := ".jpg"
	if format == "png" {
		ext = ".png"
	}
	a.Filename = hex.EncodeToString(random) + ext
	if err = os.MkdirAll(s.Root, 0700); err != nil {
		return a, err
	}
	p := filepath.Join(s.Root, a.Filename)
	if err = os.WriteFile(p, raw, 0600); err != nil {
		return a, err
	}
	if err = s.DB.Create(&a).Error; err != nil {
		os.Remove(p)
		return a, err
	}
	return a, nil
}
func (s *Service) ImageFile(id uint64) (string, error) {
	var a dao.ProductionAsset
	if err := s.DB.First(&a, id).Error; err != nil {
		return "", err
	}
	if a.Kind != "image" || a.Filename == "" || filepath.Base(a.Filename) != a.Filename {
		return "", ErrInvalid
	}
	p := filepath.Join(s.Root, a.Filename)
	i, err := os.Lstat(p)
	if err != nil || !i.Mode().IsRegular() {
		return "", errors.New("本地图片文件不存在或无效")
	}
	return p, nil
}
func safeURL(v string) string {
	u, err := url.Parse(v)
	if err != nil || u.Scheme != "https" || u.Host == "" || u.User != nil || len(v) > 2048 {
		return ""
	}
	return v
}
func (s *Service) Sync(ctx context.Context, id uint64, team string) (int, int, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	ip, err := s.IP(id)
	if err != nil {
		return 0, 0, err
	}
	if !teamNumber.MatchString(team) {
		return 0, 0, invalid("请输入正确的超级编导团队号")
	}
	if ip.TeamNo != "" && ip.TeamNo != team {
		return 0, 0, invalid("当前IP已绑定另一团队，请新建IP，避免混用资源")
	}
	var cat Catalog
	if s.ReadCatalog != nil {
		cat, err = s.ReadCatalog(ctx, team, ip.Name)
	} else {
		task, cancel := context.WithTimeout(ctx, 14*time.Second)
		defer cancel()
		cmd := exec.CommandContext(task, s.Python, s.Script, "--team-no", team, "--ip", ip.Name)
		var out bytes.Buffer
		cmd.Stdout = &out
		cmd.Stderr = io.Discard
		runerr := cmd.Run()
		if out.Len() > 2*1024*1024 {
			return 0, 0, invalid("资源列表过大")
		}
		err = json.Unmarshal(out.Bytes(), &cat)
		if runerr != nil && cat.Error == "" {
			return 0, 0, invalid("本机超级编导核验未完成，请确认已登录并稍后重试")
		}
	}
	if err != nil {
		return 0, 0, invalid("无法读取超级编导资源列表")
	}
	if !cat.Authenticated || cat.Error != "" || cat.TeamNo.String() != team || cat.TeamID == 0 {
		return 0, 0, invalid("超级编导连接或团队核验失败，请检查本机登录")
	}
	if len(cat.Voices)+len(cat.Avatars) > 500 {
		return 0, 0, invalid("单个IP资源最多500项")
	}
	for _, list := range [][]RemoteAsset{cat.Voices, cat.Avatars} {
		seen := map[uint64]bool{}
		for _, item := range list {
			if item.ID == 0 || seen[item.ID] || !clean(item.Name, 255) {
				return 0, 0, invalid("资源列表含无效或重复项目")
			}
			seen[item.ID] = true
		}
	}
	err = s.DB.Transaction(func(tx *gorm.DB) error {
		if err := tx.Model(&dao.ProductionAsset{}).Where("ip_id = ? AND kind IN ?", id, []string{"voice", "avatar"}).Update("available", false).Error; err != nil {
			return err
		}
		for kind, list := range map[string][]RemoteAsset{"voice": cat.Voices, "avatar": cat.Avatars} {
			for _, item := range list {
				var a dao.ProductionAsset
				err := tx.Where("ip_id = ? AND kind = ? AND remote_id = ?", id, kind, item.ID).First(&a).Error
				if err != nil && !errors.Is(err, gorm.ErrRecordNotFound) {
					return err
				}
				a.IPID = id
				a.Kind = kind
				a.RemoteID = item.ID
				a.TeamID = cat.TeamID
				a.Name = item.Name
				a.Available = item.Status == 2 && (kind != "avatar" || item.AuditStatus == 2)
				a.URL = safeURL(item.Avatar)
				a.PreviewURL = safeURL(item.PreviewURL)
				if kind == "voice" {
					a.PreviewURL = safeURL(item.DemoURL)
				} else if c := AvatarCategory(item.Type); c != "" {
					a.Category = c
				}
				if err = tx.Save(&a).Error; err != nil {
					return err
				}
			}
		}
		now := time.Now()
		return tx.Model(&dao.ProductionIP{}).Where("id = ?", id).Updates(map[string]any{"team_no": team, "synced_at": now}).Error
	})
	return len(cat.Voices), len(cat.Avatars), err
}

// DeleteCopy permanently removes one library copy. Drafts that still point at
// it lose the copy_id link (text snapshot stays for editing). Derived copies
// keep their body but lose the source_copy_id pointer so the library stays
// consistent without cascading deletes of related drafts.
func (s *Service) DeleteCopy(copyID uint64) error {
	if copyID == 0 {
		return invalid("文案ID无效")
	}
	return s.DB.Transaction(func(tx *gorm.DB) error {
		var cp dao.ProductionCopy
		if err := tx.First(&cp, copyID).Error; err != nil {
			return err
		}
		if err := tx.Model(&dao.ProductionDraft{}).Where("copy_id = ?", copyID).Update("copy_id", 0).Error; err != nil {
			return err
		}
		if err := tx.Model(&dao.ProductionCopy{}).Where("source_copy_id = ?", copyID).Update("source_copy_id", 0).Error; err != nil {
			return err
		}
		r := tx.Delete(&dao.ProductionCopy{}, copyID)
		if r.Error != nil {
			return r.Error
		}
		if r.RowsAffected != 1 {
			return gorm.ErrRecordNotFound
		}
		return nil
	})
}

// UpdateCopy never overwrites the original transcript or its provenance.
func (s *Service) UpdateCopy(id, copyID uint64, title, body, category string) error {
	if strings.TrimSpace(body) == "" || !clean(body, 20000) || !clean(title, 255) || !clean(category, 80) {
		return invalid("文案参数无效")
	}
	r := s.DB.Model(&dao.ProductionCopy{}).Where("id = ? AND ip_id = ?", copyID, id).Updates(map[string]any{"title": title, "body": body, "category": strings.TrimSpace(category)})
	if r.Error != nil {
		return r.Error
	}
	if r.RowsAffected != 1 {
		return gorm.ErrRecordNotFound
	}
	return nil
}
func (s *Service) UpdateImage(id, assetID uint64, name, category string) error {
	if !clean(name, 255) || !clean(category, 80) {
		return invalid("图片名称或分类过长")
	}
	r := s.DB.Model(&dao.ProductionAsset{}).Where("id = ? AND ip_id = ? AND kind = ?", assetID, id, "image").Updates(map[string]any{"name": name, "category": strings.TrimSpace(category)})
	if r.Error != nil {
		return r.Error
	}
	if r.RowsAffected != 1 {
		return gorm.ErrRecordNotFound
	}
	return nil
}

// BindCopy changes library ownership without changing the copy text or source.
// IP 0 is the shared, unbound library. A source video can only appear once in
// each ownership group, so moving into a duplicate group is rejected.
func (s *Service) BindCopy(copyID, ipID uint64) error {
	if ipID != 0 {
		if _, err := s.IP(ipID); err != nil {
			return err
		}
	}
	return s.DB.Transaction(func(tx *gorm.DB) error {
		var cp dao.ProductionCopy
		if err := tx.First(&cp, copyID).Error; err != nil {
			return err
		}
		if cp.IPID == ipID {
			return nil
		}
		if cp.SourceVideoID != nil {
			var count int64
			if err := tx.Model(&dao.ProductionCopy{}).Where("id <> ? AND ip_id = ? AND source_video_id = ?", copyID, ipID, *cp.SourceVideoID).Count(&count).Error; err != nil {
				return err
			}
			if count > 0 {
				return invalid("该视频文案已在目标归属中，无需重复绑定")
			}
		}
		return tx.Model(&dao.ProductionCopy{}).Where("id = ?", copyID).Update("ip_id", ipID).Error
	})
}

// BindAsset changes ownership for user-facing library assets. Avatar records
// remain managed by the per-IP remote sync and cannot be moved here.
func (s *Service) BindAsset(assetID, ipID uint64) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if ipID != 0 {
		if _, err := s.IP(ipID); err != nil {
			return err
		}
	}
	return s.DB.Transaction(func(tx *gorm.DB) error {
		var asset dao.ProductionAsset
		if err := tx.Where("id = ? AND kind IN ?", assetID, []string{"image", "voice"}).First(&asset).Error; err != nil {
			return err
		}
		if asset.IPID == ipID {
			return nil
		}
		if asset.Kind == "voice" && ipID != 0 {
			var teamIDs []uint64
			if err := tx.Model(&dao.ProductionAsset{}).Where("ip_id = ? AND kind IN ? AND team_id <> 0", ipID, []string{"voice", "avatar"}).Distinct().Pluck("team_id", &teamIDs).Error; err != nil {
				return err
			}
			if len(teamIDs) != 1 || teamIDs[0] != asset.TeamID {
				return invalid("声音所属团队与目标IP不一致，请先为目标IP同步对应团队音色")
			}
		}
		return tx.Model(&dao.ProductionAsset{}).Where("id = ?", assetID).Update("ip_id", ipID).Error
	})
}
