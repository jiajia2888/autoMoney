package keywordpool

import (
	"errors"
	"fmt"
	"strings"

	"automoney/dao"
)

type CopyWriter interface {
	AddCopy(ipID uint64, c dao.ProductionCopy) (dao.ProductionCopy, error)
}

// IngestKeywordSegments ensures one parent copy per video/IP (full transcript via AddCopy),
// then writes child copies for each keyword-bearing segment. Children omit SourceVideoID
// (unique ip+video constraint) and link via SourceCopyID.
func IngestKeywordSegments(w CopyWriter, ipID uint64, video dao.Video, fullText, keyword string) (parent dao.ProductionCopy, segments []dao.ProductionCopy, err error) {
	fullText = strings.TrimSpace(fullText)
	keyword = strings.TrimSpace(keyword)
	if ipID == 0 || video.ID == 0 || fullText == "" || keyword == "" {
		return parent, nil, errors.New("金句入库参数不完整")
	}
	parts := KeywordSegments(fullText, keyword)
	if len(parts) == 0 {
		return parent, nil, errors.New("口播中未找到含关键词的段落")
	}
	vid := video.ID
	parent, err = w.AddCopy(ipID, dao.ProductionCopy{SourceVideoID: &vid, Category: "金句·" + keyword})
	if err != nil {
		return parent, nil, err
	}
	for i, part := range parts {
		title := fmt.Sprintf("%s · 段%d", trimTitle(video.Title, keyword), i+1)
		if len([]rune(part)) > 20000 {
			rs := []rune(part)
			part = string(rs[:20000])
		}
		seg, e := w.AddCopy(ipID, dao.ProductionCopy{
			SourceCopyID: parent.ID,
			Title:        title,
			Body:         part,
			Category:     "金句·" + keyword,
		})
		if e != nil {
			return parent, segments, e
		}
		segments = append(segments, seg)
	}
	return parent, segments, nil
}

func trimTitle(title, keyword string) string {
	title = strings.TrimSpace(title)
	if title == "" {
		return keyword
	}
	rs := []rune(title)
	if len(rs) > 40 {
		return string(rs[:40])
	}
	return title
}
