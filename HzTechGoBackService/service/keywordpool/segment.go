package keywordpool

import (
	"strings"
	"unicode"
	"unicode/utf8"
)

// KeywordSegments keeps paragraphs/clauses that contain the keyword.
// Empty keyword or text yields nil. Segments are trimmed; order preserved; de-duplicated.
func KeywordSegments(text, keyword string) []string {
	text = strings.TrimSpace(text)
	keyword = strings.TrimSpace(keyword)
	if text == "" || keyword == "" {
		return nil
	}
	parts := splitSegments(text)
	out := make([]string, 0, len(parts))
	seen := map[string]bool{}
	for _, p := range parts {
		p = strings.TrimSpace(p)
		if p == "" || !containsKeyword(p, keyword) {
			continue
		}
		if seen[p] {
			continue
		}
		seen[p] = true
		out = append(out, p)
	}
	return out
}

func splitSegments(text string) []string {
	var parts []string
	var b strings.Builder
	flush := func() {
		s := strings.TrimSpace(b.String())
		b.Reset()
		if s != "" {
			parts = append(parts, s)
		}
	}
	for _, r := range text {
		b.WriteRune(r)
		if r == '\n' || r == '\r' || r == '。' || r == '！' || r == '？' || r == '；' || r == '!' || r == '?' || r == ';' {
			flush()
		}
	}
	flush()
	if len(parts) == 0 && strings.TrimSpace(text) != "" {
		return []string{strings.TrimSpace(text)}
	}
	return parts
}

func containsKeyword(text, keyword string) bool {
	if keyword == "" {
		return false
	}
	if isASCIIWord(keyword) {
		return strings.Contains(strings.ToLower(text), strings.ToLower(keyword))
	}
	return strings.Contains(text, keyword)
}

func isASCIIWord(s string) bool {
	for _, r := range s {
		if r > unicode.MaxASCII || (!unicode.IsLetter(r) && !unicode.IsDigit(r) && r != ' ' && r != '-' && r != '_') {
			return false
		}
		_ = utf8.RuneLen(r)
	}
	return true
}
