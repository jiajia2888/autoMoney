package production

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDeleteSceneJobPersistsAndPreservesInputs(t *testing.T) {
	s, ip, other := fixture(t)
	id := strings.Repeat("a", 32)
	path, _ := s.jobPath(ip, id)
	dir := filepath.Dir(path)
	os.MkdirAll(dir, 0700)
	raw, _ := json.Marshal(GenerationJob{ID: id, IPID: ip, State: "success", SourceSceneID: strings.Repeat("b", 32), Text: "原文案"})
	os.WriteFile(path, raw, 0600)
	for _, name := range []string{"output.mp4", "source-video.mp4"} {
		os.WriteFile(filepath.Join(dir, name), []byte("preserved"), 0600)
	}
	if err := s.DeleteSceneJob(other, id); err == nil {
		t.Fatal("cross-IP deletion accepted")
	}
	if err := s.DeleteSceneJob(ip, "../outside"); err == nil {
		t.Fatal("unsafe ID accepted")
	}
	if _, err := s.GenerationFile(ip, id); err != nil {
		t.Fatal(err)
	}
	if err := s.DeleteSceneJob(ip, id); err != nil {
		t.Fatal(err)
	}
	if err := s.DeleteSceneJob(ip, id); err != nil {
		t.Fatal("delete not idempotent", err)
	}
	restarted := &Service{Root: s.Root, DB: s.DB}
	jobs, err := restarted.Jobs(ip)
	if err != nil || len(jobs) != 0 {
		t.Fatal("deleted job returned after restart", jobs, err)
	}
	if _, err = restarted.GenerationFile(ip, id); err == nil {
		t.Fatal("deleted output still served")
	}
	job, err := restarted.Job(ip, id)
	if err != nil || !job.Deleted || job.Text != "原文案" {
		t.Fatal("audit snapshot lost", job, err)
	}
	for _, name := range []string{"output.mp4", "source-video.mp4"} {
		if b, e := os.ReadFile(filepath.Join(dir, name)); e != nil || string(b) != "preserved" {
			t.Fatal("artifact modified", name, e)
		}
	}
	_, err = restarted.GenerateFromVideo(ip, strings.Repeat("b", 32), 1, "unused", VideoGenerationInput{ID: id, Engine: "seedance", CopyID: 1, VoiceID: 1, Speed: 1})
	if err == nil || !strings.Contains(err.Error(), "已删除") {
		t.Fatal("retry could recreate deleted job", err)
	}
}

func TestDeleteSceneJobRejectsActiveAndAllowsTerminalKinds(t *testing.T) {
	s, ip, _ := fixture(t)
	id := strings.Repeat("a", 32)
	path, _ := s.jobPath(ip, id)
	os.MkdirAll(filepath.Dir(path), 0700)
	for _, state := range []string{"new", "video_model_waiting", "compose_submitting", "composing", "video_ready", "unknown"} {
		raw, _ := json.Marshal(GenerationJob{ID: id, IPID: ip, State: state, SourceSceneID: strings.Repeat("b", 32)})
		os.WriteFile(path, raw, 0600)
		if err := s.DeleteSceneJob(ip, id); err == nil {
			t.Fatal("active job deleted", state)
		}
	}
	for _, job := range []GenerationJob{{ID: id, IPID: ip, State: "success"}, {ID: id, IPID: ip, State: "success", SourceSceneID: strings.Repeat("b", 32), BatchID: strings.Repeat("c", 32)}} {
		os.Remove(filepath.Join(filepath.Dir(path), ".deleted"))
		raw, _ := json.Marshal(job)
		os.WriteFile(path, raw, 0600)
		if err := s.DeleteSceneJob(ip, id); err != nil {
			t.Fatal("terminal generation could not be removed", err)
		}
	}
	os.Remove(filepath.Join(filepath.Dir(path), ".deleted"))
	raw, _ := json.Marshal(GenerationJob{ID: id, IPID: ip, State: "failed", SourceSceneID: strings.Repeat("b", 32)})
	os.WriteFile(path, raw, 0600)
	if err := s.DeleteSceneJob(ip, id); err != nil {
		t.Fatal("failed job cannot be removed", err)
	}
}
