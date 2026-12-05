package keywordpool

import (
	"testing"

	"automoney/service/wechatsearch"
)

func TestPassesLikeThreshold(t *testing.T) {
	n := int64(10000)
	low := int64(9999)
	if PassesLikeThreshold(wechatsearch.Result{}, 10000) {
		t.Fatal("nil like must fail")
	}
	if !PassesLikeThreshold(wechatsearch.Result{LikeCount: &n}, 10000) {
		t.Fatal("exact threshold")
	}
	if PassesLikeThreshold(wechatsearch.Result{LikeCount: &low}, 10000) {
		t.Fatal("below")
	}
	if !PassesLikeThreshold(wechatsearch.Result{LikeCount: &n}, 0) {
		t.Fatal("default min")
	}
}
