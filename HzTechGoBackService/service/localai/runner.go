package localai

import (
	"automoney/util/proctree"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"time"
)

func PythonVideoRunner(python, script string) JobRunner {
	return func(parent context.Context, job VideoJob, dir string) error {
		ctx, cancel := context.WithTimeout(parent, 3*time.Hour)
		defer cancel()
		config := filepath.Join(dir, "job.json")
		data, err := json.MarshalIndent(job, "", "  ")
		if err != nil {
			return err
		}
		if err = os.WriteFile(config, data, 0600); err != nil {
			return err
		}
		log, err := os.OpenFile(filepath.Join(dir, "run.log"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
		if err != nil {
			return err
		}
		defer log.Close()
		cmd := exec.CommandContext(ctx, python, "-X", "utf8", script, "--job", config)
		cmd.Stdout = log
		cmd.Stderr = log
		cmd.WaitDelay = 5 * time.Second
		proctree.Group(cmd)
		if err = cmd.Run(); err != nil {
			if ctx.Err() != nil {
				return errors.New("任务超时或服务停止，请检查进度后重试")
			}
			var status struct {
				Message string `json:"message"`
			}
			if b, e := os.ReadFile(filepath.Join(dir, "progress.json")); e == nil && json.Unmarshal(b, &status) == nil && status.Message != "" {
				return fmt.Errorf("生成失败：%s", status.Message)
			}
			return errors.New("生成失败，请查看任务日志")
		}
		output := "final.mp4"
		if job.Style == "voice_test" {
			output = "speech.wav"
		}
		f, err := os.Stat(filepath.Join(dir, output))
		if err != nil || f.Size() == 0 {
			return errors.New("生成器未返回成片")
		}
		return nil
	}
}
