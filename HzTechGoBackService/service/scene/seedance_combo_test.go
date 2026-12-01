package scene

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// An ambiguous submission must reuse both the uploaded media and the exact
// idempotent request; a rejected first segment must stop the rest of the batch.
func TestSeedanceResumeKeepsRequestAndWorkBuddyResult(t *testing.T) {
	uploads, submits, polls := 0, 0, 0
	var first map[string]any
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/media/image":
			uploads++
			reply(w, map[string]any{"id": 41})
		case "/video/generate":
			submits++
			var in map[string]any
			if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
				t.Error(err)
			}
			if in["model_id"] != seedanceModel || in["first_frame_media_id"] != float64(41) || in["duration_sec"] != float64(5) || in["gen_audio"] != false {
				t.Errorf("bad request: %+v", in)
			}
			if submits == 1 {
				first = in
				http.Error(w, "ambiguous response", http.StatusGatewayTimeout)
				return
			}
			a, _ := json.Marshal(first)
			b, _ := json.Marshal(in)
			if string(a) != string(b) {
				t.Error("resume changed paid request")
			}
			reply(w, map[string]any{"job_id": 91})
		case "/video/jobs/91":
			polls++
			reply(w, map[string]any{"status": "failed", "error": "PrivacyInformation"})
		default:
			t.Errorf("unexpected request %s", r.URL.Path)
			http.NotFound(w, r)
		}
	})
	if err := os.Mkdir(filepath.Join(s.Root, testJobID), 0700); err != nil {
		t.Fatal(err)
	}
	p := filepath.Join(s.Root, testJobID, "ref.jpg")
	if err := os.WriteFile(p, []byte("test reference"), 0600); err != nil {
		t.Fatal(err)
	}
	c := SeedanceCombo{Combo: Combo{Status: "running", Indices: []int{6, 17, 5}, Seconds: 15}, JobIDs: make([]int64, 3), MediaIDs: make([]int64, 3), Attempt: "stable-attempt"}
	j := Job{ID: testJobID, IPID: 1, Combo: &Combo{Status: "succeeded", URL: "/original-workbuddy.mp4"}, SeedanceCombo: &c}
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	paths := []string{p, p, p}
	err := s.generateSeedanceSegments(context.Background(), 1, testJobID, "test-only-api-key", paths, &c)
	if err == nil || !strings.Contains(err.Error(), "504") {
		t.Fatalf("want ambiguous response, got %v", err)
	}
	// Load from disk, as a restarted service would.
	j, err = s.Get(1, testJobID)
	if err != nil {
		t.Fatal(err)
	}
	c = *j.SeedanceCombo
	err = s.generateSeedanceSegments(context.Background(), 1, testJobID, "test-only-api-key", paths, &c)
	if err == nil || !strings.Contains(err.Error(), "PrivacyInformation") {
		t.Fatalf("want platform rejection, got %v", err)
	}
	// A further resume polls the known task rather than submitting it again.
	err = s.generateSeedanceSegments(context.Background(), 1, testJobID, "test-only-api-key", paths, &c)
	if err == nil {
		t.Fatal("rejected task reported success")
	}
	if uploads != 1 || submits != 2 || polls != 2 {
		t.Fatalf("unexpected requests uploads=%d submits=%d polls=%d", uploads, submits, polls)
	}
	j, err = s.Get(1, testJobID)
	if err != nil || j.Combo.URL != "/original-workbuddy.mp4" || j.SeedanceCombo.JobIDs[0] != 91 {
		t.Fatalf("lost independent results: %+v %v", j, err)
	}
	if _, err = s.SeedanceComboPath(2, testJobID); err == nil {
		t.Fatal("cross-IP result accessible")
	}
}

func TestSeedanceRestartDoesNotSubmit(t *testing.T) {
	s := &Service{Root: t.TempDir()}
	if err := s.save(Job{ID: testJobID, IPID: 1, SeedanceCombo: &SeedanceCombo{Combo: Combo{Status: "running"}, Attempt: "original", JobIDs: []int64{91}, MediaIDs: []int64{41}}}); err != nil {
		t.Fatal(err)
	}
	if err := s.Init(); err != nil {
		t.Fatal(err)
	}
	j, err := s.Get(1, testJobID)
	if err != nil || j.SeedanceCombo.Status != "failed" || j.SeedanceCombo.JobIDs[0] != 91 || j.SeedanceCombo.Attempt != "original" {
		t.Fatalf("lost resumable job %+v %v", j, err)
	}
}

func TestSeedancePortraitWhitelistFlow(t *testing.T) {
	testSeedancePortraitFlow(t, 5)
}

func TestSeedanceSingleVideoIncludesScriptAndAudio(t *testing.T) {
	testSeedancePortraitFlow(t, 10)
}

func TestSingleVideoMissingImageDoesNotSubmitBatch(t *testing.T) {
	s := fixture(t, func(w http.ResponseWriter, r *http.Request) {
		t.Error("invalid image selection must not call a paid endpoint")
		http.Error(w, "unexpected request", 500)
	})
	j := Job{ID: testJobID, IPID: 1, Status: "success", Items: []Item{{Index: 6, Status: "success", AssetID: 1}, {Index: 17, Status: "success", AssetID: 2}}}
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	if _, err := s.StartSeedanceCombo(1, testJobID, 99); err == nil {
		t.Fatal("missing selected image fell back to the whole batch")
	}
	stored, err := s.Get(1, testJobID)
	if err != nil || stored.SeedanceCombo != nil {
		t.Fatalf("unexpected task created: %+v %v", stored.SeedanceCombo, err)
	}
}

func testSeedancePortraitFlow(t *testing.T, seconds int) {
	var arkActions []string
	var relayMeta string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/" && r.URL.Query().Get("Action") != "":
			act := r.URL.Query().Get("Action")
			arkActions = append(arkActions, act)
			if !strings.HasPrefix(r.Header.Get("Authorization"), "HMAC-SHA256 Credential=test-ak/") {
				t.Errorf("missing Ark HMAC signature: %s", r.Header.Get("Authorization"))
			}
			switch act {
			case "CreateAsset":
				var in map[string]string
				_ = json.NewDecoder(r.Body).Decode(&in)
				if in["URL"] != "https://cdn.example.com/person.jpg" || in["AssetType"] != "Image" {
					t.Errorf("unexpected CreateAsset payload: %+v", in)
				}
				_ = json.NewEncoder(w).Encode(map[string]any{"Result": map[string]any{"Id": "asset-20261115-test1"}})
			case "GetAsset":
				_ = json.NewEncoder(w).Encode(map[string]any{"Result": map[string]any{"Id": "asset-20261115-test1", "Status": "Active"}})
			}
		case r.URL.Path == "/v1/videos":
			if r.Header.Get("Authorization") != "Bearer test-relay-key" {
				t.Errorf("unexpected relay auth: %s", r.Header.Get("Authorization"))
			}
			if err := r.ParseMultipartForm(2 << 20); err != nil {
				t.Fatal(err)
			}
			relayMeta = r.FormValue("metadata")
			var metadata map[string]any
			if err := json.Unmarshal([]byte(relayMeta), &metadata); err != nil {
				t.Error(err)
			}
			if metadata["generate_audio"] != true {
				t.Errorf("expected generate_audio=true, got: %s", relayMeta)
			}
			gotPrompt := r.FormValue("prompt")
			if !strings.Contains(gotPrompt, "真正有价值的经验") {
				t.Errorf("expected universal training script in prompt, got: %s", gotPrompt)
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"id": "task_portrait_ok"})
		case r.URL.Path == "/v1/video/generations/task_portrait_ok":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code": "success",
				"data": map[string]any{
					"status":      "FAILED",
					"fail_reason": "mock-stop-after-verify",
				},
			})
		default:
			t.Errorf("unexpected path %s", r.URL.Path)
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	s := &Service{Root: t.TempDir(), Base: srv.URL, Client: srv.Client()}
	if err := s.Init(); err != nil {
		t.Fatal(err)
	}
	if err := s.SetKey("test-only-api-key"); err != nil {
		t.Fatal(err)
	}
	if err := atomicJSON(filepath.Join(s.Root, "portrait_config.json"), PortraitConfig{
		ArkEndpoint:  srv.URL,
		ArkRegion:    "cn-beijing",
		ArkProject:   "default",
		ArkGroupID:   "group-test",
		VolcAK:       "test-ak",
		VolcSK:       "test-sk",
		RelayBaseURL: srv.URL + "/v1",
		RelayAPIKey:  "test-relay-key",
	}); err != nil {
		t.Fatal(err)
	}

	if err := os.Mkdir(filepath.Join(s.Root, testJobID), 0700); err != nil {
		t.Fatal(err)
	}
	p := filepath.Join(s.Root, testJobID, "ref.jpg")
	if err := os.WriteFile(p, []byte("test reference"), 0600); err != nil {
		t.Fatal(err)
	}
	c := SeedanceCombo{
		Combo:      Combo{Status: "running", Indices: []int{6}, Seconds: seconds},
		JobIDs:     make([]int64, 1),
		MediaIDs:   []int64{3873},
		PublicURLs: []string{"https://cdn.example.com/person.jpg"},
		Attempt:    "portrait-attempt",
	}
	j := Job{ID: testJobID, IPID: 1, SeedanceCombo: &c}
	if err := s.save(j); err != nil {
		t.Fatal(err)
	}
	err := s.generateSeedanceSegments(context.Background(), 1, testJobID, "test-only-api-key", []string{p}, &c)
	if err == nil || !strings.Contains(err.Error(), "mock-stop-after-verify") {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(arkActions) != 2 || arkActions[0] != "CreateAsset" || arkActions[1] != "GetAsset" {
		t.Fatalf("expected CreateAsset then GetAsset, got %v", arkActions)
	}
	if !strings.Contains(relayMeta, "asset://asset-20261115-test1") {
		t.Fatalf("expected asset:// URI in relay metadata, got %s", relayMeta)
	}
	if c.AssetURIs[0] != "asset://asset-20261115-test1" || c.TaskIDs[0] != "task_portrait_ok" {
		t.Fatalf("unexpected combo state: %+v", c)
	}
}
