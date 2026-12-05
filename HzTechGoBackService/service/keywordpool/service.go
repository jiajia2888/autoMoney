package keywordpool

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"

	"automoney/dao"
	"gorm.io/gorm"
)

type IPAPI interface {
	CreateIP(name string) (dao.ProductionIP, error)
	IP(id uint64) (dao.ProductionIP, error)
}

type Service struct {
	store *Store
	db    *gorm.DB
	ips   IPAPI
	deps  Deps

	mu      sync.Mutex
	wg      sync.WaitGroup
	running bool
}

func New(path string, db *gorm.DB, ips IPAPI) *Service {
	return &Service{store: NewStore(path), db: db, ips: ips}
}

type CreateInput struct {
	Keyword         string `json:"keyword"`
	MinLikes        int64  `json:"min_likes"`
	IPID            uint64 `json:"ip_id"`
	IntervalMinutes int    `json:"interval_minutes"`
	PagesPerRun     int    `json:"pages_per_run"`
	Enabled         *bool  `json:"enabled"`
}

func (s *Service) List() ([]Subscription, error) {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return nil, err
	}
	out := append([]Subscription{}, d.Subscriptions...)
	for i := range out {
		s.fillIPName(&out[i])
	}
	return out, nil
}

func (s *Service) Get(id string) (Subscription, error) {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return Subscription{}, err
	}
	for _, row := range d.Subscriptions {
		if row.ID == id {
			s.fillIPName(&row)
			return row, nil
		}
	}
	return Subscription{}, errors.New("关键词订阅不存在")
}

func (s *Service) Create(in CreateInput) (Subscription, error) {
	keyword := strings.TrimSpace(in.Keyword)
	if keyword == "" || len([]rune(keyword)) > 40 {
		return Subscription{}, errors.New("关键词需为1至40字")
	}
	minLikes, err := NormalizeMinLikes(in.MinLikes)
	if err != nil {
		return Subscription{}, err
	}
	interval := in.IntervalMinutes
	if interval == 0 {
		interval = 10
	}
	if interval < 10 || interval > 10080 {
		return Subscription{}, errors.New("巡检间隔需为10至10080分钟")
	}
	pages := in.PagesPerRun
	if pages == 0 {
		pages = 1
	}
	if pages < 1 || pages > 3 {
		return Subscription{}, errors.New("每轮页数需为1至3")
	}

	ipID := in.IPID
	if ipID == 0 {
		if s.ips == nil {
			return Subscription{}, errors.New("无法自动创建生产 IP")
		}
		name := "关键词-" + keyword
		ip, e := s.ips.CreateIP(name)
		if e != nil {
			var existing dao.ProductionIP
			if s.db != nil && s.db.Where("name = ?", name).First(&existing).Error == nil {
				ipID = existing.ID
			} else {
				return Subscription{}, errors.New("创建关键词内容池 IP 失败：" + e.Error())
			}
		} else {
			ipID = ip.ID
		}
	} else if s.ips != nil {
		if _, e := s.ips.IP(ipID); e != nil {
			return Subscription{}, errors.New("绑定的生产 IP 不存在")
		}
	}

	enabled := true
	if in.Enabled != nil {
		enabled = *in.Enabled
	}

	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return Subscription{}, err
	}
	for _, row := range d.Subscriptions {
		if strings.EqualFold(row.Keyword, keyword) && row.IPID == ipID {
			return Subscription{}, errors.New("同一生产 IP 下该关键词已订阅")
		}
	}
	if len(d.Subscriptions) >= 20 {
		return Subscription{}, errors.New("最多同时关注20个关键词订阅")
	}
	id, err := newID()
	if err != nil {
		return Subscription{}, err
	}
	now := time.Now().UTC()
	row := Subscription{
		ID:              id,
		Keyword:         keyword,
		MinLikes:        minLikes,
		IPID:            ipID,
		Enabled:         enabled,
		IntervalMinutes: interval,
		PagesPerRun:     pages,
		State:           "idle",
		Message:         "已创建，等待后台巡检",
		CreatedAt:       now,
		UpdatedAt:       now,
	}
	d.Subscriptions = append(d.Subscriptions, row)
	if err := s.store.save(d); err != nil {
		return Subscription{}, err
	}
	s.fillIPName(&row)
	return row, nil
}

type PatchInput struct {
	MinLikes        *int64  `json:"min_likes"`
	IPID            *uint64 `json:"ip_id"`
	Enabled         *bool   `json:"enabled"`
	IntervalMinutes *int    `json:"interval_minutes"`
	PagesPerRun     *int    `json:"pages_per_run"`
}

func (s *Service) Patch(id string, in PatchInput) (Subscription, error) {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return Subscription{}, err
	}
	idx := -1
	for i := range d.Subscriptions {
		if d.Subscriptions[i].ID == id {
			idx = i
			break
		}
	}
	if idx < 0 {
		return Subscription{}, errors.New("关键词订阅不存在")
	}
	row := d.Subscriptions[idx]
	if in.MinLikes != nil {
		n, e := NormalizeMinLikes(*in.MinLikes)
		if e != nil {
			return Subscription{}, e
		}
		row.MinLikes = n
	}
	if in.IPID != nil {
		if *in.IPID == 0 {
			return Subscription{}, errors.New("生产 IP 不能为空")
		}
		if s.ips != nil {
			if _, e := s.ips.IP(*in.IPID); e != nil {
				return Subscription{}, errors.New("绑定的生产 IP 不存在")
			}
		}
		row.IPID = *in.IPID
	}
	if in.Enabled != nil {
		row.Enabled = *in.Enabled
	}
	if in.IntervalMinutes != nil {
		if *in.IntervalMinutes < 10 || *in.IntervalMinutes > 10080 {
			return Subscription{}, errors.New("巡检间隔需为10至10080分钟")
		}
		row.IntervalMinutes = *in.IntervalMinutes
		// Changing pace should not wait out the previous long interval.
		row.LastRunAt = nil
	}
	if in.PagesPerRun != nil {
		if *in.PagesPerRun < 1 || *in.PagesPerRun > 3 {
			return Subscription{}, errors.New("每轮页数需为1至3")
		}
		row.PagesPerRun = *in.PagesPerRun
	}
	row.UpdatedAt = time.Now().UTC()
	d.Subscriptions[idx] = row
	if err := s.store.save(d); err != nil {
		return Subscription{}, err
	}
	s.fillIPName(&row)
	return row, nil
}

func (s *Service) Delete(id string) error {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return err
	}
	next := d.Subscriptions[:0]
	found := false
	for _, row := range d.Subscriptions {
		if row.ID == id {
			found = true
			continue
		}
		next = append(next, row)
	}
	if !found {
		return errors.New("关键词订阅不存在")
	}
	d.Subscriptions = next
	delete(d.Seen, id)
	return s.store.save(d)
}

func (s *Service) fillIPName(row *Subscription) {
	if s.db == nil || row.IPID == 0 {
		return
	}
	var ip dao.ProductionIP
	if s.db.First(&ip, row.IPID).Error == nil {
		row.IPName = ip.Name
	}
}

func newID() (string, error) {
	var b [8]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "", err
	}
	return hex.EncodeToString(b[:]), nil
}

func (s *Service) updateStatus(id, state, message string, mutate func(*Subscription)) error {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return err
	}
	for i := range d.Subscriptions {
		if d.Subscriptions[i].ID != id {
			continue
		}
		if mutate != nil {
			mutate(&d.Subscriptions[i])
		}
		d.Subscriptions[i].State = state
		d.Subscriptions[i].Message = message
		d.Subscriptions[i].UpdatedAt = time.Now().UTC()
		return s.store.save(d)
	}
	return fmt.Errorf("关键词订阅不存在")
}

func (s *Service) markSeen(id, objectID string) error {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return err
	}
	list := d.Seen[id]
	for _, x := range list {
		if x == objectID {
			return nil
		}
	}
	list = append(list, objectID)
	if len(list) > 2000 {
		list = list[len(list)-2000:]
	}
	d.Seen[id] = list
	return s.store.save(d)
}

func (s *Service) hasSeen(id, objectID string) bool {
	s.store.mu.Lock()
	defer s.store.mu.Unlock()
	d, err := s.store.load()
	if err != nil {
		return false
	}
	for _, x := range d.Seen[id] {
		if x == objectID {
			return true
		}
	}
	return false
}
