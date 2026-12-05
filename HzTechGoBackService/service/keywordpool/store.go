package keywordpool

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sync"
	"time"
)

const (
	DefaultMinLikes = int64(10000)
	MinLikesFloor   = int64(1)
	MinLikesCap     = int64(10_000_000)
)

type Subscription struct {
	ID              string     `json:"id"`
	Keyword         string     `json:"keyword"`
	MinLikes        int64      `json:"min_likes"`
	IPID            uint64     `json:"ip_id"`
	IPName          string     `json:"ip_name,omitempty"`
	Enabled         bool       `json:"enabled"`
	IntervalMinutes int        `json:"interval_minutes"`
	State           string     `json:"state"`
	Message         string     `json:"message"`
	PagesPerRun     int        `json:"pages_per_run"`
	Processed       int        `json:"processed"`
	Imported        int        `json:"imported"`
	Segments        int        `json:"segments"`
	LastRunAt       *time.Time `json:"last_run_at,omitempty"`
	CreatedAt       time.Time  `json:"created_at"`
	UpdatedAt       time.Time  `json:"updated_at"`
}

type PendingIngest struct {
	SubscriptionID string `json:"subscription_id"`
	VideoID        uint64 `json:"video_id"`
	Keyword        string `json:"keyword"`
	IPID           uint64 `json:"ip_id"`
}

type fileData struct {
	Subscriptions []Subscription      `json:"subscriptions"`
	Seen          map[string][]string `json:"seen"` // subscription id -> object ids
	Pending       []PendingIngest     `json:"pending"`
}

type Store struct {
	path string
	mu   sync.Mutex
}

func NewStore(path string) *Store {
	return &Store{path: path}
}

func (s *Store) load() (fileData, error) {
	raw, err := os.ReadFile(s.path)
	if errors.Is(err, os.ErrNotExist) {
		return fileData{Subscriptions: []Subscription{}, Seen: map[string][]string{}}, nil
	}
	if err != nil {
		return fileData{}, err
	}
	var d fileData
	if err := json.Unmarshal(raw, &d); err != nil {
		return fileData{}, errors.New("关键词池数据损坏，请检查本地文件")
	}
	if d.Subscriptions == nil {
		d.Subscriptions = []Subscription{}
	}
	if d.Seen == nil {
		d.Seen = map[string][]string{}
	}
	if d.Pending == nil {
		d.Pending = []PendingIngest{}
	}
	return d, nil
}

func (s *Store) save(d fileData) error {
	if err := os.MkdirAll(filepath.Dir(s.path), 0700); err != nil {
		return errors.New("无法创建关键词池目录")
	}
	tmp := s.path + ".tmp"
	b, err := json.MarshalIndent(d, "", "  ")
	if err != nil {
		return err
	}
	if err := os.WriteFile(tmp, b, 0600); err != nil {
		return errors.New("写入关键词池失败")
	}
	return os.Rename(tmp, s.path)
}

func NormalizeMinLikes(n int64) (int64, error) {
	if n == 0 {
		return DefaultMinLikes, nil
	}
	if n < MinLikesFloor || n > MinLikesCap {
		return 0, errors.New("点赞阈值需在 1 至 10000000 之间")
	}
	return n, nil
}
