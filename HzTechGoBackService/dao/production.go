package dao

import "time"

type ProductionIP struct {
	ID        uint64     `gorm:"primaryKey" json:"id"`
	Name      string     `gorm:"size:80;uniqueIndex" json:"name"`
	TeamNo    string     `gorm:"size:32" json:"team_no"`
	SyncedAt  *time.Time `json:"synced_at"`
	CreatedAt time.Time  `json:"created_at"`
	UpdatedAt time.Time  `json:"updated_at"`
}
type ProductionCopy struct {
	ID              uint64    `gorm:"primaryKey" json:"id"`
	IPID            uint64    `gorm:"index;uniqueIndex:ip_source" json:"ip_id"`
	SourceVideoID   *uint64   `gorm:"uniqueIndex:ip_source" json:"source_video_id"`
	SourceCopyID    uint64    `gorm:"index" json:"source_copy_id,omitempty"`
	SourceAccountID uint64    `json:"source_account_id"`
	Platform        string    `gorm:"size:32" json:"platform"`
	Title           string    `gorm:"size:255" json:"title"`
	Body            string    `gorm:"type:text" json:"body"`
	OriginalText    string    `gorm:"type:text" json:"original_text"`
	Category        string    `gorm:"size:80" json:"category"`
	CreatedAt       time.Time `json:"created_at"`
	UpdatedAt       time.Time `json:"updated_at"`
}
type ProductionAsset struct {
	ID         uint64    `gorm:"primaryKey" json:"id"`
	IPID       uint64    `gorm:"index" json:"ip_id"`
	Kind       string    `gorm:"size:16;index" json:"kind"`
	RemoteID   uint64    `gorm:"index" json:"remote_id"`
	TeamID     uint64    `json:"team_id"`
	Name       string    `gorm:"size:255" json:"name"`
	Category   string    `gorm:"size:80" json:"category"`
	URL        string    `gorm:"size:2048" json:"url"`
	PreviewURL string    `gorm:"size:2048" json:"preview_url"`
	Filename   string    `json:"-"`
	Available  bool      `json:"available"`
	CreatedAt  time.Time `json:"created_at"`
	UpdatedAt  time.Time `json:"updated_at"`
}
type ProductionDraft struct {
	ID        uint64    `gorm:"primaryKey" json:"id"`
	IPID      uint64    `gorm:"uniqueIndex" json:"ip_id"`
	CopyID    uint64    `json:"copy_id"`
	Title     string    `gorm:"size:255" json:"title"`
	Text      string    `gorm:"type:text" json:"text"`
	VoiceID   uint64    `json:"voice_id"`
	AvatarID  uint64    `json:"avatar_id"`
	ImageID   uint64    `json:"image_id"`
	Speed     float64   `json:"speed"`
	Subtitle  string    `gorm:"size:32" json:"subtitle"`
	Ratio     string    `gorm:"size:16" json:"ratio"`
	Revision  uint64    `json:"revision"`
	UpdatedAt time.Time `json:"updated_at"`
}
