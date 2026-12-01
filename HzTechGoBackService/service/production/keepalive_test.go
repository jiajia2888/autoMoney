package production

import (
	"automoney/dao"
	"context"
	"encoding/json"
	"errors"
	"testing"
)

func TestSessionGuardTimeoutIsNotOffline(t *testing.T) {
	s, a, _ := fixture(t)
	if e := s.DB.Model(&dao.ProductionIP{}).Where("id = ?", a).Update("team_no", "123").Error; e != nil {
		t.Fatal(e)
	}
	s.ReadCatalog = func(context.Context, string, string) (Catalog, error) {
		return Catalog{Authenticated: true, TeamNo: json.Number("123"), TeamID: 9}, nil
	}
	if s.CheckSessionNow(context.Background()).Status != "online" {
		t.Fatal("valid identity rejected")
	}
	for _, err := range []error{context.DeadlineExceeded, context.Canceled, errors.New("signal: killed")} {
		s.ReadCatalog = func(context.Context, string, string) (Catalog, error) { return Catalog{}, err }
		st := s.CheckSessionNow(context.Background())
		if st.Status != "unknown" {
			t.Fatalf("temporary check error became %s: %s", st.Status, st.Message)
		}
	}
	s.ReadCatalog = func(context.Context, string, string) (Catalog, error) {
		return Catalog{Error: "账号已在别处登录（code=4017）"}, nil
	}
	if s.CheckSessionNow(context.Background()).Status != "kicked_4017" {
		t.Fatal("explicit kick must remain distinct")
	}
	s.ReadCatalog = func(context.Context, string, string) (Catalog, error) {
		return Catalog{Authenticated: true, TeamNo: json.Number("123"), TeamID: 9}, nil
	}
	if s.CheckSessionNow(context.Background()).Status != "online" {
		t.Fatal("recovery did not clear warning")
	}
}
