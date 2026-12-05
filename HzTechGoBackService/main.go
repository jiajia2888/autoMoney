package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"automoney/configs"
	"automoney/dao"
	"automoney/service/appupdate"
	"automoney/service/batch"
	"automoney/service/benchmark"
	"automoney/service/cart"
	"automoney/service/copyvariant"
	"automoney/service/download"
	"automoney/service/frames"
	"automoney/service/kaipai"
	"automoney/service/keywordpool"
	"automoney/service/localai"
	"automoney/service/monitor"
	"automoney/service/production"
	"automoney/service/scene"
	"automoney/service/transcript"
	"automoney/service/wechat"
	"automoney/service/wechatsearch"
	"automoney/service/workbuddyconnection"
	"automoney/service/yuanbao"
	"automoney/web"

	"github.com/gin-gonic/gin"
)

// alreadyRunning reports whether an autoMoney instance already answers on addr.
func alreadyRunning(addr string) bool {
	c := http.Client{Timeout: time.Second}
	res, err := c.Get("http://" + addr + "/api/v1/app/info")
	if err != nil {
		return false
	}
	res.Body.Close()
	return res.StatusCode == http.StatusOK
}

// version is set at release build time: -ldflags "-X main.version=x.y.z".
var version = "0.0.0-dev"

func main() {
	migrate := flag.Bool("migrate", false, "显式初始化/更新数据库结构后退出")
	doctorOnly := flag.Bool("doctor", false, "打印本机环境自检结果后退出")
	seed := flag.Bool("seed-samples", false, "导入已验证的徐晶说页面样本后退出（非实时数据）")
	flag.Parse()
	// Python on Chinese Windows writes pipes and files in GBK by default, which
	// shows up as garbled text in the page. Every helper inherits this env.
	for k, v := range map[string]string{"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"} {
		if os.Getenv(k) == "" {
			os.Setenv(k, v)
		}
	}
	cfg, err := configs.Load(os.Getenv("AUTOMONEY_CONFIG"))
	if err != nil {
		log.Fatal(err)
	}
	if err = os.MkdirAll(cfg.Layout.DataDir, 0700); err != nil {
		log.Fatal(err)
	}
	if cfg.Layout.Packaged && !*migrate && !*doctorOnly {
		// Installed app: no visible console, log to a file, one instance only.
		if logFile, e := os.OpenFile(filepath.Join(cfg.Layout.DataDir, "autoMoney.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600); e == nil {
			log.SetOutput(logFile)
			gin.DefaultWriter, gin.DefaultErrorWriter = logFile, logFile
		}
		if alreadyRunning(cfg.Address) {
			openBrowser("http://" + cfg.Address + "/")
			return
		}
		hideConsole()
	}
	// Packaged builds ship ffmpeg/ffprobe/whisper-cli; put them first so every
	// helper (Go and Python) finds the bundled copy by bare name.
	if st, e := os.Stat(cfg.Layout.ToolsDir); cfg.Layout.ToolsDir != "" && e == nil && st.IsDir() {
		os.Setenv("PATH", cfg.Layout.ToolsDir+string(os.PathListSeparator)+os.Getenv("PATH"))
	}
	host, _, err := net.SplitHostPort(cfg.Address)
	if err != nil {
		log.Fatal("address must include loopback host and port")
	}
	ip := net.ParseIP(host)
	if ip == nil || !ip.IsLoopback() {
		log.Fatal("本地版只允许监听 127.0.0.1 或 ::1")
	}
	db, err := dao.OpenLocal(cfg.MySQLDSN, cfg.SQLitePath)
	if err != nil {
		log.Fatal("database initialization failed")
	}
	sqlDB, err := db.DB()
	if err != nil {
		log.Fatal(err)
	}
	defer sqlDB.Close()
	doctorInput := appupdate.DoctorInput{AppDir: cfg.Layout.AppDir, DataDir: cfg.Layout.DataDir, Python: cfg.Python, WhisperModel: cfg.WhisperModel, Packaged: cfg.Layout.Packaged}
	if *doctorOnly {
		for _, c := range appupdate.Doctor(context.Background(), doctorInput) {
			mark := "OK  "
			if !c.OK {
				mark = "缺失"
			}
			fmt.Printf("[%s] %s：%s %s\n", mark, c.Name, c.Detail, c.Fix)
		}
		return
	}
	if *migrate {
		if err := dao.Migrate(db); err != nil {
			log.Fatal(err)
		}
		log.Print("数据库迁移完成")
		return
	}
	if err := dao.CheckSchema(db); err != nil {
		log.Fatal(err)
	}
	if *seed {
		if err := monitor.SeedSamples(db, "../docs/samples/xujingshuo-browser-top20.json"); err != nil {
			log.Fatal(err)
		}
		log.Print("已导入 20 条浏览器历史样本，自动监控默认关闭")
		return
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	wxLogin := wechat.NewLoginWithDNS(cfg.WechatSessionFile, cfg.WechatDNSServer)
	m := monitor.New(db, benchmark.PlatformCrawler{
		Douyin: benchmark.PythonCrawler{Python: cfg.Python, Script: cfg.CollectorScript, Profile: cfg.ProfileDir, CredentialsFile: cfg.CredentialsFile},
		Wechat: wechat.Crawler{LoginService: wxLogin},
		Xhs:    benchmark.PythonCrawler{Python: cfg.Python, Script: cfg.XhsCollectorScript, Profile: cfg.XhsProfileDir, CredentialsFile: cfg.XhsCredentialsFile},
	})
	m.ScheduleFile = filepath.Join(cfg.Layout.DataDir, "monitor_schedule.json")
	downloads := &download.Service{
		DB:             db,
		Ctx:            ctx,
		Python:         cfg.Python,
		Script:         filepath.Join(filepath.Dir(cfg.CollectorScript), "download_douyin.py"),
		Root:           filepath.Join(filepath.Dir(cfg.SQLitePath), "downloads", "douyin"),
		Credentials:    cfg.CredentialsFile,
		Profile:        cfg.ProfileDir,
		XhsScript:      filepath.Join(filepath.Dir(cfg.XhsCollectorScript), "download_xhs.py"),
		XhsCredentials: cfg.XhsCredentialsFile,
		XhsProfile:     cfg.XhsProfileDir,
	}
	m.AutoDownload = func(videoID uint64) error {
		_, err := downloads.EnsureQueued(ctx, videoID)
		return err
	}
	m.Start(ctx)
	router := web.NewRouterWithDownloads(db, cfg.PagesDir, downloads, m)
	localAIRoot, _ := filepath.Abs(filepath.Join(filepath.Dir(cfg.SQLitePath), "local-ai"))
	ipRenderScript, _ := filepath.Abs(filepath.Join(filepath.Dir(cfg.CollectorScript), "local_ip_render.py"))
	ipVideoQueue := localai.NewVideoQueue(ctx, filepath.Join(localAIRoot, "video-queue"), localai.PythonVideoRunner(cfg.Python, ipRenderScript))
	defer ipVideoQueue.Wait()
	web.RegisterLocalIPVideoRoutes(router, ipVideoQueue, localAIRoot)
	web.RegisterWechatRoutes(router, wxLogin)
	web.RegisterWorkBuddyRoutes(router, &workbuddyconnection.Service{File: filepath.Join(cfg.Layout.DataDir, "workbuddy_connection.json")})
	web.RegisterWechatCollectionRoutes(router, db, wxLogin)
	wxSearch := wechatsearch.New(ctx, filepath.Join(filepath.Dir(cfg.SQLitePath), "wechat-search", "tasks.json"), wechatsearch.NewClient(filepath.Join(filepath.Dir(cfg.SQLitePath), "wx-bridge", "token")))
	defer wxSearch.Wait()
	web.RegisterWechatSearchRoutes(router, wxSearch)
	web.RegisterConnectionRoutes(router,
		benchmark.CredentialStore{Path: cfg.CredentialsFile, Platform: "dy"},
		benchmark.CredentialStore{Path: cfg.XhsCredentialsFile, Platform: "xhs"},
	)
	transcripts := transcript.New(db, transcript.PythonExtractor{Python: cfg.Python, Script: cfg.TranscriptScript, Model: cfg.WhisperModel, CredentialsFile: cfg.CredentialsFile, ProfileDir: cfg.ProfileDir})
	transcripts.ExtractNote = downloads.ExtractXhsNote
	transcripts.Start(ctx)
	defer transcripts.Wait()
	web.RegisterTranscriptRoutes(router, transcripts)
	defer downloads.Wait()
	yb := &yuanbao.Service{Ctx: ctx, Python: cfg.Python, Script: filepath.Join(filepath.Dir(cfg.CollectorScript), "yuanbao_login.py"), Credentials: filepath.Join(filepath.Dir(cfg.SQLitePath), "yuanbao-credentials.json"), DNS: cfg.WechatDNSServer}
	defer yb.Wait()
	web.RegisterYuanbaoRoutes(router, yb)
	downloads.WechatRun = func(ctx context.Context, v dao.Video, path string) error {
		if !yb.Status().Configured {
			return yuanbao.ErrLogin
		}
		share, err := wxLogin.Share(ctx, v.PlatformID, v.Nonce)
		if err != nil {
			return err
		}
		var account dao.BenchmarkAccount
		if v.PublishedAt == nil || db.First(&account, v.AccountID).Error != nil {
			return errors.New("作品缺少作者或发布时间，无法核验下载身份")
		}
		return yb.Download(ctx, share, yuanbao.SourceVideo{ExportID: v.PlatformID, Title: v.Title, Author: account.DisplayName, PublishedAt: v.PublishedAt.Unix()}, path)
	}
	transcripts.Prepare = func(ctx context.Context, v dao.Video) (string, error) { return downloads.Ensure(ctx, v.ID) }
	web.RegisterDownloadRoutes(router, downloads)
	cartService := &cart.Service{DB: db, Downloaded: downloads.DownloadedIDs}
	web.RegisterCartRoutes(router, cartService)
	wxSearch.SetCartImporter(wechatsearch.CartImporter{
		DB:         db,
		LocalDir:   filepath.Join(filepath.Dir(cfg.SQLitePath), "downloads", "local"),
		Add:        cartService.Add,
		Downloaded: downloads.DownloadedIDs,
	})
	downloads.SearchRun = wxSearch.DownloadCartVideo
	productionService := &production.Service{DB: db, Root: filepath.Join(filepath.Dir(cfg.SQLitePath), "production", "images"), Python: cfg.Python, Script: filepath.Join(filepath.Dir(cfg.CollectorScript), "superdir_auth_check.py"), CloneScript: filepath.Join(filepath.Dir(cfg.CollectorScript), "superdir_voice_clone.py"), Ctx: ctx}
	productionService.DownloadedIDs = downloads.DownloadedIDs
	productionService.EnqueueTranscript = func(id uint64) error { _, err := transcripts.Enqueue(id); return err }
	productionService.Pipeline = &production.PipelineVideos{Path: filepath.Join(filepath.Dir(cfg.SQLitePath), "production", "pipeline-videos.json")}
	productionService.StartCopyIntake(ctx)
	defer productionService.WaitCopyIntake()
	productionService.StartGeneration(ctx)
	productionService.StartKeepalive(ctx)
	defer productionService.WaitVoiceClones()
	web.RegisterProductionRoutes(router, productionService)
	keywordPools := keywordpool.New(filepath.Join(filepath.Dir(cfg.SQLitePath), "keyword-pools", "subscriptions.json"), db, productionService)
	keywordPools.Configure(keywordpool.Deps{
		Bridge: wechatsearch.NewClient(filepath.Join(filepath.Dir(cfg.SQLitePath), "wx-bridge", "token")),
		ImportDirect: func(ctx context.Context, items []wechatsearch.DirectItem, ipID uint64) (wechatsearch.ImportCartResult, error) {
			return wxSearch.ImportDirect(ctx, items, ipID)
		},
		EnqueueTranscript: func(videoID uint64) error {
			_, err := transcripts.Enqueue(videoID)
			return err
		},
		Copies:          productionService,
		MaxImportPerRun: 1,
		Tick:            45 * time.Second,
	})
	keywordPools.Start(ctx)
	defer keywordPools.Wait()
	web.RegisterKeywordPoolRoutes(router, keywordPools)
	frameService := &frames.Service{Ctx: ctx, Root: filepath.Join(filepath.Dir(cfg.SQLitePath), "frames"), Prepare: downloads.Ensure}
	defer frameService.Wait()
	web.RegisterFrameRoutes(router, db, frameService)
	web.RegisterPipelineSliceRoutes(router, db, frameService, downloads, productionService)
	sceneService := &scene.Service{
		Root:        filepath.Join(filepath.Dir(cfg.SQLitePath), "scene"),
		Python:      cfg.Python,
		CleanScript: filepath.Join(filepath.Dir(cfg.CollectorScript), "workbuddy_clean_wm.py"),
		Frames:      frameService,
		Production:  productionService,
		Ctx:         ctx,
		Analyze:     scene.AnalyzeReference,
	}
	if err := sceneService.Init(); err != nil {
		log.Fatal(err)
	}
	productionService.DeleteGuard = sceneService.CanDeleteIP
	web.RegisterSceneRoutes(router, sceneService)
	copyVariants := &copyvariant.Service{Root: filepath.Join(filepath.Dir(cfg.SQLitePath), "copy-variants"), Ctx: ctx, Transcripts: transcripts, Production: productionService}
	defer copyVariants.Wait()
	web.RegisterCopyVariantRoutes(router, copyVariants)
	kaipaiService := &kaipai.Service{
		DB:          db,
		Downloads:   downloads,
		Root:        filepath.Join(filepath.Dir(cfg.SQLitePath), "kaipai"),
		ProdRoot:    productionService.Root,
		CredsPath:   filepath.Join(filepath.Dir(cfg.SQLitePath), "kaipai-credentials.json"),
		Python:      cfg.Python,
		Script:      filepath.Join(filepath.Dir(cfg.CollectorScript), "kaipai_adapter.py"),
		LocalScript: filepath.Join(filepath.Dir(cfg.CollectorScript), "local_subtitle_render.py"),
		Ctx:         ctx,
	}
	defer kaipaiService.Wait()
	web.RegisterKaipaiRoutes(router, kaipaiService)
	batches := &batch.Service{Root: filepath.Join(filepath.Dir(cfg.SQLitePath), "batches"), Ctx: ctx, Scene: sceneService, Jobs: productionService, Subtitles: kaipaiService}
	batches.Direct = batch.NewDirect(func(ip, video uint64) bool {
		var n int64
		return db.Model(&dao.CartEntry{}).Where("video_id = ? AND ip_id = ?", video, ip).Count(&n).Error == nil && n == 1
	}, downloads.File, productionService.GenerateFromVideo)
	go batches.Run(ctx, 15*time.Second)
	web.RegisterBatchRoutes(router, batches)
	// The local UI accepts large source media. Keep the header deadline tight,
	// while allowing a bounded 500 MiB upload to finish on slower local disks.
	updater := &appupdate.Service{Version: version, Packaged: cfg.Layout.Packaged, ManifestURL: cfg.UpdateURL, DataDir: cfg.Layout.DataDir, PublicKey: appupdate.ReleasePublicKey(),
		Busy: func() string {
			var ips []dao.ProductionIP
			db.Find(&ips)
			n := 0
			for _, p := range ips {
				jobs, _ := productionService.Jobs(p.ID)
				for _, j := range jobs {
					if j.State != "success" && j.State != "failed" {
						n++
					}
				}
			}
			for _, j := range kaipaiService.ListJobs() {
				if j.Status == "queued" || j.Status == "running" {
					n++
				}
			}
			if n > 0 {
				return fmt.Sprintf("%d 个生成/字幕任务", n)
			}
			return ""
		},
		Backup: func(dst string) error { return db.Exec("VACUUM INTO ?", dst).Error },
		Launch: launchInstaller,
		Quit:   stop,
	}
	web.RegisterAppRoutes(router, updater, func(c context.Context) []appupdate.Check { return appupdate.Doctor(c, doctorInput) }, stop)
	// WriteTimeout must cover bridge play import (search → cart), not only short JSON APIs.
	srv := &http.Server{Addr: cfg.Address, Handler: router, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Minute, WriteTimeout: 10 * time.Minute, IdleTimeout: 60 * time.Second}
	go func() {
		log.Printf("autoMoney %s: http://%s", version, cfg.Address)
		if cfg.Layout.Packaged {
			time.AfterFunc(800*time.Millisecond, func() { openBrowser("http://" + cfg.Address + "/") })
		}
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatal(err)
		}
	}()
	<-ctx.Done()
	shutdown, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdown); err != nil {
		log.Print(err)
	}
}
