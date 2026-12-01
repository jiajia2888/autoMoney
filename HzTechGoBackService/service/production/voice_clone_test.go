package production

import (
	"context"
	"os"
	"strings"
	"testing"
)

func TestVoiceCloneJobIsIPScopedAndUsesInjectedRunner(t *testing.T) {
	s, ip, other := fixture(t)
	if err := s.DB.Exec("UPDATE production_ips SET team_no = ? WHERE id = ?", "10805876", ip).Error; err != nil {
		t.Fatal(err)
	}
	s.RunVoiceClone = func(_ context.Context, sourcePath, statePath, teamNo, name, id string) error {
		raw, err := os.ReadFile(sourcePath)
		if err != nil || string(raw) != "voice sample" || teamNo != "10805876" || name != "徐晶说声音" {
			t.Fatalf("unexpected runner input: %q %q %q %v", raw, teamNo, name, err)
		}
		job, err := readVoiceCloneJob(statePath)
		if err != nil || job.ID != id || job.IPID != ip {
			t.Fatalf("unexpected job: %#v %v", job, err)
		}
		job.State = "success"
		job.RemoteID = 456
		return saveVoiceCloneJob(statePath, job)
	}
	const requestID = "0123456789abcdef0123456789abcdef"
	job, err := s.CreateVoiceClone(ip, "徐晶说声音", requestID, strings.NewReader("voice sample"))
	if err != nil {
		t.Fatal(err)
	}
	s.WaitVoiceClones()
	got, err := s.VoiceClone(ip, job.ID)
	if err != nil || got.State != "success" || got.RemoteID != 456 {
		t.Fatal(got, err)
	}
	if _, err = s.VoiceClone(other, job.ID); err == nil {
		t.Fatal("cross-IP clone task was readable")
	}
	replayed, err := s.CreateVoiceClone(ip, "徐晶说声音", requestID, strings.NewReader("must not be submitted"))
	if err != nil || replayed.ID != job.ID || replayed.RemoteID != 456 {
		t.Fatal("idempotent replay did not return existing job", replayed, err)
	}
}

func TestVoiceCloneRequiresBoundTeamAndValidInput(t *testing.T) {
	s, ip, _ := fixture(t)
	if _, err := s.CreateVoiceClone(ip, "声音", "", strings.NewReader("sample")); err == nil {
		t.Fatal("clone accepted without a verified team")
	}
	if err := s.DB.Exec("UPDATE production_ips SET team_no = ? WHERE id = ?", "10805876", ip).Error; err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name string
		body string
	}{{"", "sample"}, {"声音", ""}} {
		if _, err := s.CreateVoiceClone(ip, tc.name, "", strings.NewReader(tc.body)); err == nil {
			t.Fatalf("invalid clone accepted: %#v", tc)
		}
	}
}
