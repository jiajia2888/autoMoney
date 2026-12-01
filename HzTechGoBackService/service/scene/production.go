package scene

import (
	"automoney/service/production"
	"errors"
)

func (s *Service) GenerateTalk(ip uint64, id string, in production.VideoGenerationInput) (production.GenerationJob, error) {
	s.videoMu.Lock()
	defer s.videoMu.Unlock()
	j, err := s.Get(ip, id)
	if err != nil {
		return production.GenerationJob{}, err
	}
	var source string
	switch in.Engine {
	case "workbuddy":
		source, err = s.ComboPath(ip, id)
	case "seedance":
		source, err = s.SeedanceComboPath(ip, id)
	case "motion":
		source, err = s.MotionPath(ip, id)
	default:
		return production.GenerationJob{}, errors.New("请选择WorkBuddy或Seedance已完成的视频")
	}
	if err != nil {
		return production.GenerationJob{}, err
	}
	return s.Production.GenerateFromVideo(ip, id, j.VideoID, source, in)
}
