package localai

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAnimationQueueSnapshotsWithoutFootage(t *testing.T) {
	root := t.TempDir()
	portrait := filepath.Join(root, "portrait.png")
	reference := filepath.Join(root, "reference.wav")
	os.WriteFile(portrait, []byte("original portrait"), 0600)
	os.WriteFile(reference, []byte("original voice"), 0600)
	ctx, cancel := context.WithCancel(context.Background())
	seen := make(chan VideoJob, 1)
	release := make(chan struct{})
	q := NewVideoQueue(ctx, filepath.Join(root, "queue"), func(_ context.Context, j VideoJob, _ string) error { seen <- j; <-release; return nil })
	defer func() { close(release); cancel(); q.Wait() }()
	profile := IPProfile{ID: "test", Name: "Test", Portrait: portrait, Reference: reference, Voice: VoiceSettings{Mode: "cross_lingual", Seed: 43, Speed: 1.1}}
	jobs, err := q.Add(profile, nil, "animation", []CopyInput{{Text: strings.Repeat("长文案", 200)}})
	if err != nil {
		t.Fatal(err)
	}
	j := <-seen
	os.WriteFile(reference, []byte("changed"), 0600)
	data, _ := os.ReadFile(j.Profile.Reference)
	if string(data) != "original voice" || j.Profile.Voice.Seed != 43 || j.Profile.Voice.Speed != 1.1 {
		t.Fatal("snapshot changed", j)
	}
	jobs[0].Profile.Voice.Seed = 99
	list, _ := q.List()
	if list[0].Profile.Voice.Seed != 43 {
		t.Fatal("caller mutated snapshot")
	}
	if _, err = q.Add(profile, nil, "pip", []CopyInput{{Text: "test"}}); err == nil {
		t.Fatal("product mode accepted missing footage")
	}
	profile.Voice.Speed = 2
	if _, err = q.Add(profile, nil, "animation", []CopyInput{{Text: "test"}}); err == nil {
		t.Fatal("invalid speed accepted")
	}
}
