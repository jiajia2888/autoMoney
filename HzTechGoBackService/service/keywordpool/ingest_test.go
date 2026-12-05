package keywordpool

import (
	"fmt"
	"testing"

	"automoney/dao"
)

type memCopies struct {
	next  uint64
	rows  []dao.ProductionCopy
	byVid map[string]dao.ProductionCopy
}

func (m *memCopies) AddCopy(ipID uint64, c dao.ProductionCopy) (dao.ProductionCopy, error) {
	c.IPID = ipID
	if c.SourceVideoID != nil {
		key := fmt.Sprintf("%d:%d", ipID, *c.SourceVideoID)
		if m.byVid == nil {
			m.byVid = map[string]dao.ProductionCopy{}
		}
		if old, ok := m.byVid[key]; ok {
			return old, nil
		}
		if c.Body == "" {
			c.Body = "开场闲聊。真正的美食要看火候。结尾再见。"
			c.OriginalText = c.Body
		}
		m.next++
		c.ID = m.next
		m.byVid[key] = c
		m.rows = append(m.rows, c)
		return c, nil
	}
	m.next++
	c.ID = m.next
	c.Platform = "manual"
	c.OriginalText = c.Body
	m.rows = append(m.rows, c)
	return c, nil
}

func TestIngestKeywordSegmentsCreatesParentAndChildren(t *testing.T) {
	w := &memCopies{}
	v := dao.Video{ID: 9, AccountID: 3, Title: "探店美食日记"}
	text := "开场闲聊。真正的美食要看火候。结尾再见。"
	parent, segs, err := IngestKeywordSegments(w, 1, v, text, "美食")
	if err != nil || parent.ID == 0 || len(segs) != 1 {
		t.Fatalf("parent=%+v segs=%d err=%v", parent, len(segs), err)
	}
	if segs[0].SourceCopyID != parent.ID || segs[0].SourceVideoID != nil {
		t.Fatalf("%+v", segs[0])
	}
	if segs[0].Body != "真正的美食要看火候。" {
		t.Fatal(segs[0].Body)
	}
}
