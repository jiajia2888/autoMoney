package keywordpool

import (
	"errors"
	"path/filepath"
	"testing"

	"automoney/dao"
)

type fakeIP struct {
	next uint64
	byID map[uint64]dao.ProductionIP
}

func (f *fakeIP) CreateIP(name string) (dao.ProductionIP, error) {
	f.next++
	ip := dao.ProductionIP{ID: f.next, Name: name}
	if f.byID == nil {
		f.byID = map[uint64]dao.ProductionIP{}
	}
	f.byID[ip.ID] = ip
	return ip, nil
}
func (f *fakeIP) IP(id uint64) (dao.ProductionIP, error) {
	ip, ok := f.byID[id]
	if !ok {
		return dao.ProductionIP{}, errors.New("not found")
	}
	return ip, nil
}

func TestCreateSubscriptionDefaultsAndBounds(t *testing.T) {
	dir := t.TempDir()
	ips := &fakeIP{}
	s := New(filepath.Join(dir, "pools.json"), nil, ips)
	row, err := s.Create(CreateInput{Keyword: "美食"})
	if err != nil || row.MinLikes != DefaultMinLikes || row.IPID == 0 || !row.Enabled || row.PagesPerRun != 1 {
		t.Fatalf("%+v %v", row, err)
	}
	if ips.byID[row.IPID].Name != "关键词-美食" {
		t.Fatal(ips.byID[row.IPID].Name)
	}
	_, err = s.Create(CreateInput{Keyword: "美食", IPID: row.IPID})
	if err == nil {
		t.Fatal("expected duplicate")
	}
	_, err = NormalizeMinLikes(-1)
	if err == nil {
		t.Fatal("expected min likes error")
	}
	n, err := NormalizeMinLikes(5000)
	if err != nil || n != 5000 {
		t.Fatal(n, err)
	}
	off := false
	row2, err := s.Create(CreateInput{Keyword: "副业", MinLikes: 8000, Enabled: &off})
	if err != nil || row2.Enabled || row2.MinLikes != 8000 {
		t.Fatalf("%+v %v", row2, err)
	}
	list, err := s.List()
	if err != nil || len(list) != 2 {
		t.Fatal(list, err)
	}
}

func TestPatchAndDelete(t *testing.T) {
	dir := t.TempDir()
	ips := &fakeIP{}
	s := New(filepath.Join(dir, "pools.json"), nil, ips)
	row, err := s.Create(CreateInput{Keyword: "理财"})
	if err != nil {
		t.Fatal(err)
	}
	likes := int64(12000)
	got, err := s.Patch(row.ID, PatchInput{MinLikes: &likes})
	if err != nil || got.MinLikes != 12000 {
		t.Fatal(got, err)
	}
	if err := s.Delete(row.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Get(row.ID); err == nil {
		t.Fatal("expected missing")
	}
}
