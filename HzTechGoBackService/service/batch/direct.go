package batch

import (
	"automoney/service/production"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
)

// DirectSceneID is the stable pseudo-scene of "the source video used as-is", so
// retries of the same item resolve to the same immutable 超级编导 job.
func DirectSceneID(video uint64) string {
	h := sha256.Sum256([]byte(fmt.Sprintf("automoney:direct:%d", video)))
	return hex.EncodeToString(h[:16])
}

// NewDirect wires the original-footage path: the video must be assigned to the IP
// and fully downloaded/uploaded; its file then becomes the avatar training footage.
func NewDirect(owned func(ip, video uint64) bool, file func(video uint64) (string, string, error),
	gen func(ip uint64, sceneID string, sourceVideo uint64, source string, in production.VideoGenerationInput) (production.GenerationJob, error)) DirectTalker {
	return func(ip, video uint64, in production.VideoGenerationInput) (production.GenerationJob, error) {
		if !owned(ip, video) {
			return production.GenerationJob{}, production.InputError("原片不属于当前IP")
		}
		path, _, err := file(video)
		if err != nil {
			return production.GenerationJob{}, production.InputError("原片文件不可用：" + err.Error())
		}
		if in.Engine != production.DirectEngine {
			return production.GenerationJob{}, errors.New("原片直合成引擎不符")
		}
		return gen(ip, DirectSceneID(video), video, path, in)
	}
}
