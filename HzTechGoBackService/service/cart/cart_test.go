package cart

import (
	"automoney/dao"
	"context"
	"path/filepath"
	"testing"
)

func TestPersistentCartAssignmentIsolationAndCompletedFilter(t *testing.T) {
	db, e := dao.OpenLocal("", filepath.Join(t.TempDir(), "db"))
	if e != nil {
		t.Fatal(e)
	}
	sql, _ := db.DB()
	defer sql.Close()
	if e = dao.Migrate(db); e != nil {
		t.Fatal(e)
	}
	ip := dao.ProductionIP{Name: "达总"}
	db.Create(&ip)
	a := dao.BenchmarkAccount{Platform: "wx", PlatformAccountID: "wx", IPID: ip.ID}
	db.Create(&a)
	v := dao.Video{AccountID: a.ID, PlatformID: "one", Title: "第一条"}
	db.Create(&v)
	v2 := dao.Video{AccountID: a.ID, PlatformID: "two", Title: "第二条"}
	db.Create(&v2)
	done := []uint64{}
	s := &Service{DB: db, Downloaded: func(context.Context) ([]uint64, error) { return done, nil }}
	ctx := context.Background()
	if e = s.Add(ctx, []uint64{v.ID}, nil); e != nil {
		t.Fatal(e)
	}
	rows, e := s.Pending(ctx)
	if e != nil || len(rows) != 1 || rows[0].IPID != ip.ID || rows[0].Platform != "wx" {
		t.Fatal(rows, e)
	}
	if e = s.Assign(ctx, []uint64{v.ID}, 0); e != nil {
		t.Fatal(e)
	}
	if e = s.Add(ctx, []uint64{v.ID}, nil); e != nil {
		t.Fatal(e)
	}
	rows, _ = s.Pending(ctx)
	if rows[0].IPID != 0 {
		t.Fatal("duplicate overwrote explicit assignment")
	}
	missing := uint64(999)
	if e = s.Add(ctx, []uint64{v2.ID}, &missing); e == nil {
		t.Fatal("invalid IP accepted")
	}
	if e = s.Add(ctx, []uint64{v2.ID, 999}, nil); e == nil {
		t.Fatal("missing video accepted")
	}
	rows, _ = s.Pending(ctx)
	if len(rows) != 1 {
		t.Fatal("partial add leaked", rows)
	}
	if e = s.Assign(ctx, []uint64{v.ID}, 999); e == nil {
		t.Fatal("invalid assignment accepted")
	}
	done = []uint64{v.ID}
	rows, _ = s.Pending(ctx)
	if len(rows) != 0 {
		t.Fatal("completed download still pending")
	}
	var stored dao.CartEntry
	if e = db.First(&stored, "video_id = ?", v.ID).Error; e != nil {
		t.Fatal("assignment lost after download", e)
	}
	s2 := &Service{DB: db, Downloaded: func(context.Context) ([]uint64, error) { return nil, nil }}
	rows, _ = s2.Pending(ctx)
	if len(rows) != 1 {
		t.Fatal("cart not persistent")
	}
	before := a.NextCheckAt
	if e = s.AssignAccount(ctx, a.ID, 0); e != nil {
		t.Fatal(e)
	}
	db.First(&a, a.ID)
	if a.IPID != 0 || !a.NextCheckAt.Equal(before) {
		t.Fatal("account rules changed")
	}
	if e = s.Remove(ctx, []uint64{v.ID}); e != nil {
		t.Fatal(e)
	}
	rows, _ = s2.Pending(ctx)
	if len(rows) != 0 {
		t.Fatal(rows)
	}
}
