#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Remove 'AI生成 WorkBuddy' watermark from WorkBuddy CLI generated images and videos.

- Image mode: Adaptive local-median + low-saturation detection in bottom-right ROI + cv2.inpaint (NS/TELEA) with feathered edge blend.
- Video mode: Multi-frame temporal median static-watermark mask in bottom-right ROI + per-frame feathered cv2.inpaint + H.264 ffmpeg encoding.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import cv2
import numpy as np


def _expected_wm_box(w: int, h: int) -> tuple[int, int, int, int]:
    # Bottom-right watermark box
    bw = max(126, int(round(w * 0.175)))
    bh = max(64, int(round(h * 0.085)))
    pad_x = max(2, int(round(w * 0.004)))
    pad_y = max(2, int(round(h * 0.005)))
    return max(0, w - bw), max(0, h - bh), max(1, w - pad_x), max(1, h - pad_y)


def _expected_topleft_box(w: int, h: int) -> tuple[int, int, int, int]:
    # Top-left "AI生成" rounded-rect pill on WorkBuddy generated videos
    x0 = max(0, int(round(w * 0.02)))
    y0 = max(0, int(round(h * 0.015)))
    x1 = min(w, max(160, int(round(w * 0.27))))
    y1 = min(h, max(76, int(round(h * 0.11))))
    return x0, y0, x1, y1


def build_image_mask(img: np.ndarray) -> tuple[np.ndarray, str, tuple[int, int, int, int]]:
    h, w = img.shape[:2]
    x0 = int(w * 0.78)
    y0 = int(h * 0.88)
    roi = img[y0:h, x0:w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    ksize = 25 if min(roi.shape[:2]) >= 25 else max(3, (min(roi.shape[:2]) // 2) * 2 - 1)
    bg = cv2.medianBlur(gray, ksize)
    diff = cv2.absdiff(gray, bg)
    thresh = max(10, int(np.percentile(diff, 91)))

    sat = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)[:, :, 1]
    s_th = max(48, int(np.percentile(sat, 72)))
    cand = (((diff > thresh) & (sat < s_th)).astype(np.uint8)) * 255

    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 5)))
    cand = cv2.dilate(cand, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)

    exp = _expected_wm_box(w, h)
    mask_roi = np.zeros_like(gray)
    cnts, _ = cv2.findContours(cand, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in cnts:
        if cv2.contourArea(c) < 28:
            continue
        bx, by, bw, bh = cv2.boundingRect(c)
        ax, ay = bx + x0, by + y0
        ix0, iy0 = max(ax, exp[0]), max(ay, exp[1])
        ix1, iy1 = min(ax + bw, exp[2]), min(ay + bh, exp[3])
        ov = max(0, ix1 - ix0) * max(0, iy1 - iy0)
        if ov / max(1, bw * bh) < 0.45:
            continue
        boxes.append((ax, ay, bw, bh))
        cv2.drawContours(mask_roi, [c], -1, 255, -1)

    mask = np.zeros((h, w), np.uint8)
    mask[y0:h, x0:w] = mask_roi
    mode = "adaptive"

    n_pix = int((mask > 0).sum())
    if boxes:
        bx0 = min(b[0] for b in boxes)
        by0 = min(b[1] for b in boxes)
        bx1 = max(b[0] + b[2] for b in boxes)
        by1 = max(b[1] + b[3] for b in boxes)
        if (bx1 - bx0) >= (w - x0) * 0.92 and (by1 - by0) >= (h - y0) * 0.92:
            n_pix = 0

    if n_pix < 40:
        # Fallback: targeted threshold inside expected watermark box
        ex0, ey0, ex1, ey1 = exp
        sub = img[ey0:ey1, ex0:ex1]
        if sub.size > 0:
            sg = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
            sk = 21 if min(sg.shape[:2]) >= 21 else max(3, (min(sg.shape[:2]) // 2) * 2 - 1)
            sbg = cv2.medianBlur(sg, sk)
            sdiff = cv2.absdiff(sg, sbg)
            sth = max(8, int(np.percentile(sdiff, 85)))
            smask = ((sdiff > sth).astype(np.uint8)) * 255
            smask = cv2.dilate(smask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)
            mask = np.zeros((h, w), np.uint8)
            mask[ey0:ey1, ex0:ex1] = smask
            mode = "box_adaptive"
            if int((mask > 0).sum()) < 30:
                mask[ey0:ey1, ex0:ex1] = 255
                mode = "fixed_box"

    return mask, mode, exp


def _grad_energy(img: np.ndarray, box: tuple[int, int, int, int]) -> float:
    x0, y0, x1, y1 = box
    patch = img[y0:y1, x0:x1]
    if patch.size == 0:
        return 0.0
    g = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    sx = cv2.Sobel(g, cv2.CV_64F, 1, 0, ksize=3)
    sy = cv2.Sobel(g, cv2.CV_64F, 0, 1, ksize=3)
    return float(np.sqrt(sx ** 2 + sy ** 2).mean())


def clean_image(in_path: str, out_path: str) -> dict:
    img = cv2.imread(in_path, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"无法读取图片文件: {in_path}")
    h, w = img.shape[:2]
    mask, mode, exp = build_image_mask(img)
    before_grad = _grad_energy(img, exp)

    inpainted = cv2.inpaint(img, mask, 6, cv2.INPAINT_NS)
    # Soft feather blend on mask edge to avoid any hard boundary
    alpha = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (5, 5), 0)[..., None]
    cleaned = np.clip(inpainted.astype(np.float32) * alpha + img.astype(np.float32) * (1.0 - alpha), 0, 255).astype(np.uint8)
    after_grad = _grad_energy(cleaned, exp)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    ext = Path(out_path).suffix.lower()
    if ext in (".jpg", ".jpeg"):
        ok = cv2.imwrite(out_path, cleaned, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    else:
        ok = cv2.imwrite(out_path, cleaned)
    if not ok:
        raise ValueError(f"保存去水印图片失败: {out_path}")

    drop_pct = 0.0
    if before_grad > 0.01:
        drop_pct = round((1.0 - after_grad / before_grad) * 100.0, 1)

    return {
        "ok": True,
        "kind": "image",
        "mode": mode,
        "width": w,
        "height": h,
        "mask_pixels": int((mask > 0).sum()),
        "grad_before": round(before_grad, 2),
        "grad_after": round(after_grad, 2),
        "grad_drop_pct": drop_pct,
        "output": str(Path(out_path).resolve()),
    }


def _find_ffmpeg() -> str:
    for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", shutil.which("ffmpeg") or ""):
        if cand and os.path.exists(cand):
            return cand
    raise ValueError("未找到 ffmpeg，无法封装去水印视频")


def _detect_static_roi_mask(sampled: list[np.ndarray], roi_box: tuple[int, int, int, int], exp: tuple[int, int, int, int], pct: int = 88) -> np.ndarray:
    rx0, ry0, rx1, ry1 = roi_box
    diffs = []
    sats = []
    for f in sampled:
        roi = f[ry0:ry1, rx0:rx1]
        g = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        ksize = 25 if min(g.shape[:2]) >= 25 else max(3, (min(g.shape[:2]) // 2) * 2 - 1)
        bg = cv2.medianBlur(g, ksize)
        diffs.append(cv2.absdiff(g, bg))
        sats.append(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)[:, :, 1])

    med_diff = np.median(np.stack(diffs, axis=0), axis=0).astype(np.uint8)
    med_sat = np.median(np.stack(sats, axis=0), axis=0).astype(np.uint8)
    th = max(8, int(np.percentile(med_diff, pct)))
    cand = (((med_diff > th) & (med_sat < 85)).astype(np.uint8)) * 255
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 5)))
    cand = cv2.dilate(cand, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)

    mask_roi = np.zeros_like(med_diff)
    cnts, _ = cv2.findContours(cand, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        if cv2.contourArea(c) < 20:
            continue
        bx, by, bw, bh = cv2.boundingRect(c)
        ax, ay = bx + rx0, by + ry0
        ix0, iy0 = max(ax, exp[0]), max(ay, exp[1])
        ix1, iy1 = min(ax + bw, exp[2]), min(ay + bh, exp[3])
        ov = max(0, ix1 - ix0) * max(0, iy1 - iy0)
        if ov / max(1, bw * bh) >= 0.35:
            cv2.drawContours(mask_roi, [c], -1, 255, -1)
    return mask_roi


def clean_video(in_path: str, out_path: str) -> dict:
    cap = cv2.VideoCapture(in_path)
    if not cap.isOpened():
        raise ValueError(f"无法打开视频文件: {in_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()

    if not frames:
        raise ValueError("视频不包含有效帧")

    h, w = frames[0].shape[:2]
    step = max(1, len(frames) // 24)
    sampled = frames[::step]

    # 1. Bottom-right watermark ROI
    br_roi = (int(w * 0.74), int(h * 0.86), w, h)
    exp = _expected_wm_box(w, h)
    mask_br = _detect_static_roi_mask(sampled, br_roi, exp, pct=89)
    mode = "temporal_adaptive"
    if int((mask_br > 0).sum()) < 35:
        union_full = np.zeros((h, w), np.uint8)
        for sample_f in (frames[0], frames[len(frames) // 2], frames[-1]):
            m_i, _, _ = build_image_mask(sample_f)
            union_full = cv2.bitwise_or(union_full, m_i)
        mask_br = union_full[br_roi[1]:br_roi[3], br_roi[0]:br_roi[2]]
        mode = "frame_union_fallback"
    alpha_br = cv2.GaussianBlur(mask_br.astype(np.float32) / 255.0, (5, 5), 0)[..., None]

    # 2. Top-left "AI生成" badge ROI
    tl_roi = (0, 0, int(w * 0.30), int(h * 0.14))
    exp_tl = _expected_topleft_box(w, h)
    mask_tl = _detect_static_roi_mask(sampled, tl_roi, exp_tl, pct=86)
    has_tl = int((mask_tl > 0).sum()) >= 35
    alpha_tl = cv2.GaussianBlur(mask_tl.astype(np.float32) / 255.0, (5, 5), 0)[..., None] if has_tl else None

    before_grad = _grad_energy(frames[0], exp)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = _find_ffmpeg()

    with tempfile.TemporaryDirectory(prefix="wb_clean_vid_") as tmpdir:
        tmp_out = os.path.join(tmpdir, "clean.mp4")
        cmd = [
            ffmpeg_bin, "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", f"{w}x{h}",
            "-r", f"{fps:.6f}",
            "-i", "-",
            "-i", in_path,
            "-map", "0:v:0",
            "-map", "1:a?",
            "-c:v", "libx264",
            "-crf", "18",
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            tmp_out,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        first_cleaned = None
        for idx, f in enumerate(frames):
            out_f = f.copy()
            # Clean bottom-right
            roi = f[br_roi[1]:br_roi[3], br_roi[0]:br_roi[2]]
            inp = cv2.inpaint(roi, mask_br, 5, cv2.INPAINT_TELEA)
            out_f[br_roi[1]:br_roi[3], br_roi[0]:br_roi[2]] = np.clip(
                inp.astype(np.float32) * alpha_br + roi.astype(np.float32) * (1.0 - alpha_br), 0, 255
            ).astype(np.uint8)
            # Clean top-left if detected
            if has_tl and alpha_tl is not None:
                roi_tl = f[tl_roi[1]:tl_roi[3], tl_roi[0]:tl_roi[2]]
                inp_tl = cv2.inpaint(roi_tl, mask_tl, 5, cv2.INPAINT_TELEA)
                out_f[tl_roi[1]:tl_roi[3], tl_roi[0]:tl_roi[2]] = np.clip(
                    inp_tl.astype(np.float32) * alpha_tl + roi_tl.astype(np.float32) * (1.0 - alpha_tl), 0, 255
                ).astype(np.uint8)
            if idx == 0:
                first_cleaned = out_f
            if proc.stdin:
                proc.stdin.write(out_f.tobytes())
        if proc.stdin:
            proc.stdin.flush()
            proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        proc.wait(timeout=180)
        if proc.returncode != 0 or not os.path.exists(tmp_out):
            raise ValueError(f"FFmpeg 合成无水印视频失败: {stderr_bytes.decode('utf-8', 'ignore')[-300:]}")
        shutil.move(tmp_out, out_path)
        after_grad = _grad_energy(first_cleaned if first_cleaned is not None else frames[0], exp)

    drop_pct = 0.0
    if before_grad > 0.01:
        drop_pct = round((1.0 - after_grad / before_grad) * 100.0, 1)

    return {
        "ok": True,
        "kind": "video",
        "mode": mode,
        "width": w,
        "height": h,
        "frames": len(frames),
        "mask_pixels": int((mask_br > 0).sum()) + int((mask_tl > 0).sum()),
        "topleft_cleaned": bool(has_tl),
        "grad_before": round(before_grad, 2),
        "grad_after": round(after_grad, 2),
        "grad_drop_pct": drop_pct,
        "output": str(Path(out_path).resolve()),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kind", choices=["image", "video"], required=True)
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    try:
        if args.kind == "image":
            res = clean_image(args.input, args.output)
        else:
            res = clean_video(args.input, args.output)
        print(json.dumps(res, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
