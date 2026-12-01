package web

import (
	"automoney/dao"
	"automoney/service/production"
	"errors"
	"net/http"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
)

func productionError(c *gin.Context, err error) {
	var input production.InputError
	switch {
	case errors.Is(err, gorm.ErrRecordNotFound):
		fail(c, 404, "IP或素材不存在")
	case errors.Is(err, production.ErrConflict):
		fail(c, 409, err.Error())
	case errors.Is(err, production.ErrInvalid):
		fail(c, 400, err.Error())
	case errors.As(err, &input):
		fail(c, 400, input.Error())
	default:
		fail(c, 500, "生产工作区操作失败，请稍后重试")
	}
}

// productionCopyOrigin 按来源区分文案：variant=裂变/洗稿稿（有源文案或分类为文案裂变、AI洗稿），original=其余原文案。
func productionCopyOrigin(c *gin.Context, q *gorm.DB) (*gorm.DB, bool) {
	const variant = "(COALESCE(production_copies.source_copy_id, 0) > 0 OR COALESCE(production_copies.category, '') IN ('文案裂变','AI洗稿'))"
	switch c.Query("origin") {
	case "", "all":
		return q, true
	case "variant":
		return q.Where(variant), true
	case "original":
		return q.Where("NOT " + variant), true
	}
	fail(c, 400, "文案来源筛选无效")
	return nil, false
}

func productionPage(c *gin.Context) (int, bool) {
	page := 1
	if raw := c.Query("page"); raw != "" {
		n, e := strconv.Atoi(raw)
		if e != nil || n < 1 || n > 100000 {
			fail(c, 400, "页码无效")
			return 0, false
		}
		page = n
	}
	return page, true
}

func productionLibraryScope(c *gin.Context, q *gorm.DB) (*gorm.DB, bool) {
	switch c.Query("scope") {
	case "", "all":
		return q, true
	case "unbound":
		return q.Where("ip_id = 0"), true
	case "bound":
		return q.Where("ip_id <> 0"), true
	case "ip":
		n, err := strconv.ParseUint(c.Query("ip_id"), 10, 64)
		if err != nil || n == 0 {
			fail(c, 400, "请选择有效的IP归属")
			return nil, false
		}
		return q.Where("ip_id = ?", n), true
	default:
		fail(c, 400, "素材归属筛选无效")
		return nil, false
	}
}

func RegisterProductionRoutes(r *gin.Engine, s *production.Service) {
	g := r.Group("/api/v1/production")
	g.Use(func(c *gin.Context) {
		c.Header("Cache-Control", "no-store")
		if s == nil || s.DB == nil {
			fail(c, 503, "生产工作区尚未初始化")
			c.Abort()
			return
		}
		c.Next()
	})
	g.GET("/ips", func(c *gin.Context) {
		var rows []dao.ProductionIP
		if err := s.DB.Order("id ASC").Find(&rows).Error; err != nil {
			productionError(c, err)
			return
		}
		ok(c, rows)
	})
	g.POST("/ips", func(c *gin.Context) {
		var in struct {
			Name string `json:"name"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "请输入IP名称")
			return
		}
		v, e := s.CreateIP(in.Name)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	g.DELETE("/ips/:id", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		result, err := s.DeleteIP(n)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{
			"deleted": true, "id": result.ID, "name": result.Name,
			"copies": result.Copies, "assets": result.Assets,
			"accounts": result.Accounts, "cart_entries": result.CartEntries,
			"drafts": result.Drafts,
		})
	})
	library := g.Group("/library")
	library.GET("/copy-intake", func(c *gin.Context) {
		n := uint64(0)
		if raw := c.Query("ip_id"); raw != "" {
			var err error
			n, err = strconv.ParseUint(raw, 10, 64)
			if err != nil {
				fail(c, 400, "文案归属参数无效")
				return
			}
		}
		ok(c, s.CopyIntakeStatus(n))
	})
	library.GET("/copies", func(c *gin.Context) {
		page, yes := productionPage(c)
		if !yes {
			return
		}
		q, yes := productionLibraryScope(c, s.DB.Model(&dao.ProductionCopy{}))
		if !yes {
			return
		}
		if v := c.Query("q"); v != "" {
			q = q.Where("title LIKE ? OR body LIKE ?", "%"+v+"%", "%"+v+"%")
		}
		if v := c.Query("category"); v != "" {
			q = q.Where("category = ?", v)
		}
		if v := c.Query("platform"); v != "" {
			q = q.Where("platform = ?", v)
		}
		if v := c.Query("account_id"); v != "" {
			q = q.Where("source_account_id = ?", v)
		}
		if q, yes = productionCopyOrigin(c, q); !yes {
			return
		}
		var total int64
		type copyListItem struct {
			dao.ProductionCopy
			DerivedCount int64 `json:"derived_count"`
		}
		var rows []copyListItem
		if err := q.Count(&total).Error; err != nil {
			productionError(c, err)
			return
		}
		q = q.Select("production_copies.*, (SELECT COUNT(*) FROM production_copies AS derived WHERE derived.source_copy_id = production_copies.id) AS derived_count")
		if err := q.Order("production_copies.id DESC").Limit(production.MaterialPageSize).Offset((page - 1) * production.MaterialPageSize).Scan(&rows).Error; err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": production.MaterialPageSize})
	})
	library.GET("/copies/:copy/relations", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("copy"), 10, 64)
		if err != nil || n == 0 {
			fail(c, 400, "文案ID无效")
			return
		}
		var source dao.ProductionCopy
		if err = s.DB.First(&source, n).Error; err != nil {
			productionError(c, err)
			return
		}
		var derived []dao.ProductionCopy
		if err = s.DB.Where("source_copy_id = ?", n).Order("id DESC").Find(&derived).Error; err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"source": source, "derived": derived})
	})
	library.POST("/copies", func(c *gin.Context) {
		var in dao.ProductionCopy
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "文案格式无效")
			return
		}
		v, err := s.AddCopy(in.IPID, in)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, v)
	})
	library.PATCH("/copies/:copy", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("copy"), 10, 64)
		if err != nil || n == 0 {
			fail(c, 400, "文案ID无效")
			return
		}
		var current dao.ProductionCopy
		if err = s.DB.First(&current, n).Error; err != nil {
			productionError(c, err)
			return
		}
		var in dao.ProductionCopy
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "文案格式无效")
			return
		}
		if err = s.UpdateCopy(current.IPID, n, in.Title, in.Body, in.Category); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	library.DELETE("/copies/:copy", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("copy"), 10, 64)
		if err != nil || n == 0 {
			fail(c, 400, "文案ID无效")
			return
		}
		if err = s.DeleteCopy(n); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"deleted": true, "id": n})
	})
	library.PATCH("/copies/:copy/binding", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("copy"), 10, 64)
		var in struct {
			IPID uint64 `json:"ip_id"`
		}
		if err != nil || n == 0 || c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "文案归属参数无效")
			return
		}
		if err = s.BindCopy(n, in.IPID); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"saved": true, "ip_id": in.IPID})
	})
	library.GET("/assets", func(c *gin.Context) {
		page, yes := productionPage(c)
		if !yes {
			return
		}
		kind := c.Query("kind")
		if kind != "image" && kind != "voice" {
			fail(c, 400, "素材类型无效")
			return
		}
		q, yes := productionLibraryScope(c, s.DB.Model(&dao.ProductionAsset{}).Where("kind = ?", kind))
		if !yes {
			return
		}
		if v := c.Query("q"); v != "" {
			q = q.Where("name LIKE ?", "%"+v+"%")
		}
		if v := c.Query("category"); v != "" {
			q = q.Where("category = ?", v)
		}
		var total int64
		var rows []dao.ProductionAsset
		if err := q.Count(&total).Error; err != nil {
			productionError(c, err)
			return
		}
		if err := q.Order("id DESC").Limit(production.MaterialPageSize).Offset((page - 1) * production.MaterialPageSize).Find(&rows).Error; err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": production.MaterialPageSize})
	})
	library.POST("/images", func(c *gin.Context) {
		if err := c.Request.ParseMultipartForm(13 << 20); err != nil {
			fail(c, 400, "图片上传无效或超过12MB")
			return
		}
		if c.Request.MultipartForm != nil {
			defer c.Request.MultipartForm.RemoveAll()
		}
		f, _, err := c.Request.FormFile("file")
		if err != nil {
			fail(c, 400, "请选择PNG/JPEG图片")
			return
		}
		defer f.Close()
		ipID, err := strconv.ParseUint(c.PostForm("ip_id"), 10, 64)
		if err != nil && c.PostForm("ip_id") != "" {
			fail(c, 400, "图片归属参数无效")
			return
		}
		v, err := s.SaveImage(ipID, c.PostForm("name"), c.PostForm("category"), f)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, v)
	})
	library.POST("/images/delete", func(c *gin.Context) {
		var in struct {
			IPID *uint64  `json:"ip_id"`
			IDs  []uint64 `json:"ids"`
		}
		if c.ShouldBindJSON(&in) != nil || in.IPID == nil {
			fail(c, 400, "请选择图片归属和待删除图片")
			return
		}
		n, err := s.DeleteImages(*in.IPID, in.IDs)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"deleted": n})
	})
	library.PATCH("/assets/:asset", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("asset"), 10, 64)
		if err != nil || n == 0 {
			fail(c, 400, "图片ID无效")
			return
		}
		var current dao.ProductionAsset
		if err = s.DB.Where("id = ? AND kind = ?", n, "image").First(&current).Error; err != nil {
			productionError(c, err)
			return
		}
		var in dao.ProductionAsset
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "图片格式无效")
			return
		}
		if err = s.UpdateImage(current.IPID, n, in.Name, in.Category); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	library.PATCH("/assets/:asset/binding", func(c *gin.Context) {
		n, err := strconv.ParseUint(c.Param("asset"), 10, 64)
		var in struct {
			IPID uint64 `json:"ip_id"`
		}
		if err != nil || n == 0 || c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "素材归属参数无效")
			return
		}
		if err = s.BindAsset(n, in.IPID); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"saved": true, "ip_id": in.IPID})
	})
	ips := g.Group("/ips/:id")
	ips.Use(func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			c.Abort()
			return
		}
		if _, e := s.IP(n); e != nil {
			productionError(c, e)
			c.Abort()
			return
		}
		c.Set("production_ip", n)
		c.Next()
	})
	ipID := func(c *gin.Context) uint64 { return c.MustGet("production_ip").(uint64) }
	ips.POST("/voice-clones", func(c *gin.Context) {
		if err := c.Request.ParseMultipartForm(32 << 20); err != nil {
			fail(c, 400, "声音素材上传无效")
			return
		}
		if c.Request.MultipartForm != nil {
			defer c.Request.MultipartForm.RemoveAll()
		}
		file, _, err := c.Request.FormFile("file")
		if err != nil {
			fail(c, 400, "请选择包含清晰人声的音频或视频")
			return
		}
		defer file.Close()
		job, err := s.CreateVoiceClone(ipID(c), c.PostForm("name"), c.PostForm("request_id"), file)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, job)
	})
	ips.GET("/voice-clones/:job", func(c *gin.Context) {
		job, err := s.VoiceClone(ipID(c), c.Param("job"))
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, job)
	})
	ips.GET("/jobs", func(c *gin.Context) {
		jobs, err := s.Jobs(ipID(c))
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, jobs)
	})
	ips.POST("/jobs", func(c *gin.Context) {
		var in struct {
			Revision uint64 `json:"revision"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "生成参数无效")
			return
		}
		job, err := s.Generate(ipID(c), in.Revision)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, job)
	})
	ips.POST("/batches", func(c *gin.Context) {
		var in production.BatchInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "批量生成参数无效")
			return
		}
		jobs, err := s.GenerateBatch(ipID(c), in)
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, jobs)
	})
	ips.DELETE("/jobs/:job", func(c *gin.Context) {
		if err := s.DeleteGenerationJob(ipID(c), c.Param("job")); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"deleted": true})
	})
	ips.POST("/jobs/:job/retry-download", func(c *gin.Context) {
		if err := s.RetryDownload(ipID(c), c.Param("job")); err != nil {
			productionError(c, err)
			return
		}
		ok(c, gin.H{"queued": true})
	})
	ips.GET("/jobs/:job/file", func(c *gin.Context) {
		path, err := s.GenerationFile(ipID(c), c.Param("job"))
		if err != nil {
			productionError(c, err)
			return
		}
		if c.Query("download") == "1" {
			c.FileAttachment(path, "digital-person.mp4")
			return
		}
		c.File(path)
	})
	ips.GET("/workspace", func(c *gin.Context) {
		n := ipID(c)
		ip, e := s.IP(n)
		if e != nil {
			productionError(c, e)
			return
		}
		d, e := s.Draft(n)
		if e != nil {
			productionError(c, e)
			return
		}
		var assets []dao.ProductionAsset
		if e = s.DB.Where("ip_id = ? AND kind IN ?", n, []string{"voice", "avatar"}).Order("id ASC").Limit(501).Find(&assets).Error; e != nil {
			productionError(c, e)
			return
		}
		if len(assets) > 500 {
			fail(c, 400, "资源过多，请缩小IP分组")
			return
		}
		category := ""
		if d.CopyID > 0 {
			var cp dao.ProductionCopy
			if err := s.DB.Where("id = ? AND ip_id = ?", d.CopyID, n).First(&cp).Error; err == nil {
				category = cp.Category
			} else if !errors.Is(err, gorm.ErrRecordNotFound) {
				productionError(c, err)
				return
			}
		}
		ok(c, gin.H{"ip": ip, "draft": d, "assets": assets, "copy_category": category})
	})
	ips.PUT("/draft", func(c *gin.Context) {
		var d dao.ProductionDraft
		if c.ShouldBindJSON(&d) != nil {
			fail(c, 400, "草稿格式无效")
			return
		}
		v, e := s.SaveDraft(ipID(c), d)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	ips.POST("/sync", func(c *gin.Context) {
		var in struct {
			TeamNo string `json:"team_no"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "团队号格式无效")
			return
		}
		v, a, e := s.Sync(c.Request.Context(), ipID(c), strings.TrimSpace(in.TeamNo))
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"voices": v, "avatars": a, "authenticated": true})
	})
	g.GET("/superdir/status", func(c *gin.Context) {
		ok(c, s.SessionGuard())
	})
	g.PUT("/superdir/keepalive", func(c *gin.Context) {
		var in struct {
			Enabled bool `json:"enabled"`
		}
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "参数无效")
			return
		}
		ok(c, s.SetKeepalive(in.Enabled))
	})
	g.POST("/superdir/check", func(c *gin.Context) {
		ok(c, s.CheckSessionNow(c.Request.Context()))
	})
	ips.GET("/copy-intake", func(c *gin.Context) { ok(c, s.CopyIntakeStatus(ipID(c))) })
	ips.GET("/copy-source-accounts", func(c *gin.Context) {
		rows, err := s.CopySourceAccounts(ipID(c))
		if err != nil {
			productionError(c, err)
			return
		}
		ok(c, rows)
	})
	ips.GET("/copies", func(c *gin.Context) {
		page, yes := productionPage(c)
		if !yes {
			return
		}
		q, yes := productionCopyOrigin(c, s.DB.Model(&dao.ProductionCopy{}).Where("ip_id = ?", ipID(c)))
		if !yes {
			return
		}
		if v := c.Query("q"); v != "" {
			q = q.Where("title LIKE ? OR body LIKE ?", "%"+v+"%", "%"+v+"%")
		}
		if v := c.Query("category"); v != "" {
			q = q.Where("category = ?", v)
		}
		if v := c.Query("platform"); v != "" {
			q = q.Where("platform = ?", v)
		}
		if v := c.Query("account_id"); v != "" {
			q = q.Where("source_account_id = ?", v)
		}
		var total int64
		var rows []dao.ProductionCopy
		if e := q.Count(&total).Error; e != nil {
			productionError(c, e)
			return
		}
		if e := q.Order("id DESC").Limit(production.MaterialPageSize).Offset((page - 1) * production.MaterialPageSize).Find(&rows).Error; e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": production.MaterialPageSize})
	})
	ips.POST("/copies", func(c *gin.Context) {
		var in dao.ProductionCopy
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "文案格式无效")
			return
		}
		v, e := s.AddCopy(ipID(c), in)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	ips.PATCH("/copies/:copy", func(c *gin.Context) {
		n, e := strconv.ParseUint(c.Param("copy"), 10, 64)
		if e != nil || n == 0 {
			fail(c, 400, "文案ID无效")
			return
		}
		var in dao.ProductionCopy
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "文案格式无效")
			return
		}
		if e = s.UpdateCopy(ipID(c), n, in.Title, in.Body, in.Category); e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	ips.GET("/sources", func(c *gin.Context) {
		page, yes := productionPage(c)
		if !yes {
			return
		}
		rows, total, e := s.CopySources(ipID(c), production.CopySourceFilter{
			Query: c.Query("q"), Platform: c.Query("platform"), AccountID: c.Query("account_id"), Page: page,
		})
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": production.MaterialPageSize})
	})
	ips.GET("/images", func(c *gin.Context) {
		page, yes := productionPage(c)
		if !yes {
			return
		}
		q := s.DB.Model(&dao.ProductionAsset{}).Where("ip_id = ? AND kind = ?", ipID(c), "image")
		if v := c.Query("q"); v != "" {
			q = q.Where("name LIKE ?", "%"+v+"%")
		}
		if v := c.Query("category"); v != "" {
			q = q.Where("category = ?", v)
		}
		var total int64
		var rows []dao.ProductionAsset
		if e := q.Count(&total).Error; e != nil {
			productionError(c, e)
			return
		}
		if e := q.Order("id DESC").Limit(production.MaterialPageSize).Offset((page - 1) * production.MaterialPageSize).Find(&rows).Error; e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"items": rows, "total": total, "page": page, "page_size": production.MaterialPageSize})
	})
	ips.POST("/images", func(c *gin.Context) {
		if e := c.Request.ParseMultipartForm(13 << 20); e != nil {
			fail(c, 400, "图片上传无效或超过12MB")
			return
		}
		if c.Request.MultipartForm != nil {
			defer c.Request.MultipartForm.RemoveAll()
		}
		f, _, e := c.Request.FormFile("file")
		if e != nil {
			fail(c, 400, "请选择PNG/JPEG图片")
			return
		}
		defer f.Close()
		v, e := s.SaveImage(ipID(c), c.PostForm("name"), c.PostForm("category"), f)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	ips.PATCH("/images/:asset", func(c *gin.Context) {
		n, e := strconv.ParseUint(c.Param("asset"), 10, 64)
		if e != nil || n == 0 {
			fail(c, 400, "图片ID无效")
			return
		}
		var in dao.ProductionAsset
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "图片格式无效")
			return
		}
		if e = s.UpdateImage(ipID(c), n, in.Name, in.Category); e != nil {
			productionError(c, e)
			return
		}
		ok(c, gin.H{"saved": true})
	})
	g.GET("/assets/:id/file", func(c *gin.Context) {
		n, yes := id(c)
		if !yes {
			return
		}
		p, e := s.ImageFile(n)
		if e != nil {
			productionError(c, e)
			return
		}
		c.File(p)
	}) // 超级编导 avatar cover / preview: redirect to the stored public HTTPS object.
	for _, m := range []string{"cover", "preview"} {
		preview := m == "preview"
		g.GET("/assets/:id/"+m, func(c *gin.Context) {
			n, yes := id(c)
			if !yes {
				return
			}
			u, e := s.SuperdirAvatarMedia(n, preview)
			if e != nil {
				productionError(c, e)
				return
			}
			c.Header("Cache-Control", "private, max-age=600")
			c.Redirect(http.StatusFound, u)
		})
	}
	ips.GET("/superdir-videos", func(c *gin.Context) {
		v, e := s.SuperdirVideos(c.Request.Context(), ipID(c))
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, v)
	})
	ips.POST("/superdir-batches", func(c *gin.Context) {
		var in production.AvatarBatchInput
		if c.ShouldBindJSON(&in) != nil {
			fail(c, 400, "批量生成参数无效")
			return
		}
		jobs, e := s.GenerateAvatarBatch(ipID(c), in)
		if e != nil {
			productionError(c, e)
			return
		}
		ok(c, jobs)
	})
}
