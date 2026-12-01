package dao

import "time"

// One selected source can be assigned independently of its source account.
// Keep the assignment after download so it remains available to later workflows.
type CartEntry struct {
	VideoID   uint64    `gorm:"primaryKey;autoIncrement:false" json:"video_id"`
	IPID      uint64    `gorm:"index" json:"ip_id"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}
