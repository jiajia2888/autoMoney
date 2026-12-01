package scene

import (
	"testing"
	"time"
)

func TestCanDeleteIPRejectsOnlyActiveSceneWork(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if err := s.save(Job{ID: testJobID, IPID: 1, Status: "success", CreatedAt: time.Now(), Items: []Item{{Index: 1, Status: "success", VideoStatus: "succeeded"}}}); err != nil {
		t.Fatal(err)
	}
	if err := s.CanDeleteIP(1); err != nil {
		t.Fatal("completed scene blocked deletion", err)
	}
	if err := s.save(Job{ID: testJobID, IPID: 1, Status: "success", CreatedAt: time.Now(), Items: []Item{{Index: 1, Status: "success", VideoStatus: "running"}}}); err != nil {
		t.Fatal(err)
	}
	if err := s.CanDeleteIP(1); err == nil {
		t.Fatal("active scene did not block deletion")
	}
}

func TestCanDeleteIPRejectsUnconfirmedSceneSubmissions(t *testing.T) {
	for _, status := range []string{"submitting", "unknown", "pending"} {
		t.Run(status, func(t *testing.T) {
			s := &Service{Root: t.TempDir()}
			job := Job{ID: testJobID, IPID: 1, Status: "success", CreatedAt: time.Now(), Items: []Item{{Index: 1, Status: "success", VideoStatus: status}}}
			if err := s.save(job); err != nil {
				t.Fatal(err)
			}
			if err := s.CanDeleteIP(1); err == nil {
				t.Fatalf("scene video in %q state did not block deletion", status)
			}
		})
	}
}
