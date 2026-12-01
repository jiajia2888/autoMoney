package web

import (
	"automoney/service/production"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSceneResultDeleteRoute(t *testing.T) {
	r, s, ip, other := productionRouter(t)
	id := strings.Repeat("a", 32)
	dir := filepath.Join(filepath.Dir(s.Root), "jobs", fmt.Sprint(ip), id)
	os.MkdirAll(dir, 0700)
	write := func(state string) {
		raw, _ := json.Marshal(production.GenerationJob{ID: id, IPID: ip, State: state, SourceSceneID: strings.Repeat("b", 32)})
		if err := os.WriteFile(filepath.Join(dir, "job.json"), raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	path := fmt.Sprintf("/ips/%d/jobs/%s", ip, id)
	write("composing")
	productionRequest(t, r, "DELETE", path, nil, "", "", 400)
	write("success")
	productionRequest(t, r, "DELETE", fmt.Sprintf("/ips/%d/jobs/%s", other, id), nil, "", "", 400)
	data := productionRequest(t, r, "DELETE", path, nil, "", "", 200)
	if data["code"] != float64(0) || data["data"].(map[string]any)["deleted"] != true {
		t.Fatal(data)
	}
	data = productionRequest(t, r, "GET", fmt.Sprintf("/ips/%d/jobs", ip), nil, "", "", 200)
	if len(data["data"].([]any)) != 0 {
		t.Fatal(data)
	}
	productionRequest(t, r, "GET", path+"/file", nil, "", "", 400)
}

func TestPhotoBatchResultDeleteRoute(t *testing.T) {
	for _, state := range []string{"success", "failed"} {
		t.Run(state, func(t *testing.T) {
			r, s, ip, _ := productionRouter(t)
			id, batch := strings.Repeat("c", 32), strings.Repeat("d", 32)
			root := filepath.Join(filepath.Dir(s.Root), "jobs", fmt.Sprint(ip))
			dir := filepath.Join(root, id)
			if err := os.MkdirAll(dir, 0700); err != nil {
				t.Fatal(err)
			}
			raw, _ := json.Marshal(production.GenerationJob{ID: id, IPID: ip, State: state, ImageID: 1, BatchID: batch})
			if err := os.WriteFile(filepath.Join(dir, "job.json"), raw, 0600); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(root, ".batch-"+batch+".json"), []byte(`{}`), 0600); err != nil {
				t.Fatal(err)
			}
			list := fmt.Sprintf("/ips/%d/jobs", ip)
			before := productionRequest(t, r, "GET", list, nil, "", "", 200)
			if len(before["data"].([]any)) != 1 {
				t.Fatal(before)
			}
			path := list + "/" + id
			productionRequest(t, r, "DELETE", path, nil, "", "", 200)
			productionRequest(t, r, "DELETE", path, nil, "", "", 200)
			after := productionRequest(t, r, "GET", list, nil, "", "", 200)
			if len(after["data"].([]any)) != 0 {
				t.Fatal(after)
			}
			productionRequest(t, r, "GET", path+"/file", nil, "", "", 400)
			if _, err := os.Stat(filepath.Join(dir, "job.json")); err != nil {
				t.Fatal("audit snapshot removed", err)
			}
		})
	}
}
