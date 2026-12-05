package keywordpool

import "automoney/service/wechatsearch"

// PassesLikeThreshold requires an exact like_count at or above min.
// Missing like_count never passes (unknown must not be treated as qualified).
func PassesLikeThreshold(r wechatsearch.Result, min int64) bool {
	if min < 1 {
		min = DefaultMinLikes
	}
	return r.LikeCount != nil && *r.LikeCount >= min
}
