package keywordpool

import "testing"

func TestKeywordSegmentsKeepsClausesWithKeyword(t *testing.T) {
	text := "今天天气不错。真正的美食要看火候。明天再聊别的。"
	got := KeywordSegments(text, "美食")
	if len(got) != 1 || got[0] != "真正的美食要看火候。" {
		t.Fatalf("%#v", got)
	}
}

func TestKeywordSegmentsSplitsNewlinesAndDedups(t *testing.T) {
	text := "第一段没有\n关键词在这里：副业思路\n关键词在这里：副业思路\n收尾"
	got := KeywordSegments(text, "副业")
	if len(got) != 1 || got[0] != "关键词在这里：副业思路" {
		t.Fatalf("%#v", got)
	}
}

func TestKeywordSegmentsASCIICaseInsensitive(t *testing.T) {
	got := KeywordSegments("Love AI tools. Skip this.", "ai")
	if len(got) != 1 {
		t.Fatalf("%#v", got)
	}
}

func TestKeywordSegmentsEmpty(t *testing.T) {
	if KeywordSegments("", "a") != nil || KeywordSegments("x", "") != nil {
		t.Fatal("expected nil")
	}
}
