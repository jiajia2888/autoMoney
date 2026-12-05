package cart

import (
	"context"
	"errors"
	"sync"

	"automoney/dao"
	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

var ErrInput = errors.New("购物车参数无效、视频/IP不存在，或待下载片源超过1000条")

type Service struct {
	DB         *gorm.DB
	Downloaded func(context.Context) ([]uint64, error)
	mu         sync.Mutex
}
type Item struct {
	dao.CartEntry
	Title       string `json:"title"`
	Platform    string `json:"platform"`
	Source      string `json:"source"`
	AccountID   uint64 `json:"account_id"`
	AccountName string `json:"account_name"`
	IPName      string `json:"ip_name"`
}

func (s *Service) Pending(ctx context.Context) ([]Item, error) {
	ids, e := s.Downloaded(ctx)
	if e != nil {
		return nil, e
	}
	q := s.DB.WithContext(ctx).Table("cart_entries AS c").Select("c.*, v.title, v.source, v.account_id, a.platform, a.display_name AS account_name, COALESCE(p.name,'') AS ip_name").Joins("JOIN videos v ON v.id=c.video_id").Joins("JOIN benchmark_accounts a ON a.id=v.account_id").Joins("LEFT JOIN production_ips p ON p.id=c.ip_id")
	if len(ids) > 0 {
		q = q.Where("c.video_id NOT IN ?", ids)
	}
	items := []Item{}
	e = q.Order("c.created_at DESC, c.video_id DESC").Limit(1001).Scan(&items).Error
	if e == nil {
		for i := range items {
			if items[i].Platform == "local" && items[i].Source == "wx_search_import" {
				items[i].Platform = "wx"
			}
		}
	}
	if len(items) > 1000 {
		return nil, ErrInput
	}
	return items, e
}
func validIP(tx *gorm.DB, id uint64) error {
	if id == 0 {
		return nil
	}
	var n int64
	if e := tx.Model(&dao.ProductionIP{}).Where("id = ?", id).Count(&n).Error; e != nil {
		return e
	}
	if n != 1 {
		return ErrInput
	}
	return nil
}
func (s *Service) Add(ctx context.Context, ids []uint64, ip *uint64) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(ids) == 0 || len(ids) > 200 {
		return ErrInput
	}
	done, e := s.Downloaded(ctx)
	if e != nil {
		return e
	}
	completed := map[uint64]bool{}
	for _, id := range done {
		completed[id] = true
	}
	return s.DB.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		if ip != nil {
			if e := validIP(tx, *ip); e != nil {
				return e
			}
		}
		seen := map[uint64]bool{}
		for _, id := range ids {
			if id == 0 || seen[id] {
				return ErrInput
			}
			seen[id] = true
			var v dao.Video
			if tx.First(&v, id).Error != nil {
				return ErrInput
			}
			var a dao.BenchmarkAccount
			if tx.First(&a, v.AccountID).Error != nil {
				return ErrInput
			}
			if a.Platform == "xhs" && v.Nonce == "normal" {
				return ErrInput
			}
			if completed[id] {
				continue
			}
			target := a.IPID
			if ip != nil {
				target = *ip
			}
			if e := validIP(tx, target); e != nil {
				return e
			}
			entry := dao.CartEntry{VideoID: id, IPID: target}
			if e := tx.Clauses(clause.OnConflict{DoNothing: true}).Create(&entry).Error; e != nil {
				return e
			}
		}
		q := tx.Model(&dao.CartEntry{}).Where("video_id IN (SELECT id FROM videos)")
		if len(done) > 0 {
			q = q.Where("video_id NOT IN ?", done)
		}
		var count int64
		if e := q.Count(&count).Error; e != nil {
			return e
		}
		if count > 1000 {
			return ErrInput
		}
		return nil
	})
}
func (s *Service) Assign(ctx context.Context, ids []uint64, ip uint64) error {
	if len(ids) == 0 || len(ids) > 200 {
		return ErrInput
	}
	return s.DB.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		if e := validIP(tx, ip); e != nil {
			return e
		}
		seen := map[uint64]bool{}
		for _, id := range ids {
			if id == 0 || seen[id] {
				return ErrInput
			}
			seen[id] = true
		}
		var n int64
		if e := tx.Model(&dao.CartEntry{}).Where("video_id IN ?", ids).Count(&n).Error; e != nil {
			return e
		}
		if n != int64(len(ids)) {
			return ErrInput
		}
		return tx.Model(&dao.CartEntry{}).Where("video_id IN ?", ids).Update("ip_id", ip).Error
	})
}
func (s *Service) Remove(ctx context.Context, ids []uint64) error {
	if len(ids) == 0 || len(ids) > 1000 {
		return ErrInput
	}
	return s.DB.WithContext(ctx).Where("video_id IN ?", ids).Delete(&dao.CartEntry{}).Error
}
func (s *Service) AssignAccount(ctx context.Context, id, ip uint64) error {
	return s.DB.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		if e := validIP(tx, ip); e != nil {
			return e
		}
		var a dao.BenchmarkAccount
		if e := tx.First(&a, id).Error; e != nil {
			return e
		}
		return tx.Model(&a).Update("ip_id", ip).Error
	})
}
