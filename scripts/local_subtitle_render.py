#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local extensible viral-subtitle renderer (Whisper.cpp + Pillow + FFmpeg).

First baseline template: `jianjie_huangbai` (简洁黄白):
- Independent full-frame camera mask (top/bottom spotlight darkening)
- Top frosted dark gradient banner + 1-2 line bold white title with crisp dark stroke & shadow
- Bottom short-phrase oral subtitles with white primary text + bright yellow (#FFE866) emphasis
  words, dark stroke & soft shadow.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_WHISPER_MODEL = Path.home() / ".cache/whisper/ggml-large-v3-turbo-q5_0.bin"

TEMPLATES = {
    "jianjie_huangbai": {
        "id": "jianjie_huangbai",
        "name": "简洁黄白",
        "desc": "四角椭圆聚光+粗宋体大标题 + 底部斜体粗宋黄白节奏字幕（仿开拍同款）",
        "supports_top_title": True,
        # 开拍同款的标题与口播字不是同一字面：标题更黑，口播字略窄略轻。
        "title_font_style": "kaipai_title_song",
        "sub_font_style": "kaipai_caption_song",
        "scene_mask": True,
        "scene_mask_fade_seconds": 0.30,
        "title_band": False,
        "title_band_alpha": 132,
        "title_color": (255, 255, 255, 255),
        "title_stroke_color": (20, 20, 20, 255),
        "title_y_ratio": 0.138,
        "title_font_ratio": 0.085,
        "title_stroke_ratio": 0.018,
        "title_line_gap_ratio": -0.040,
        "title_shadow_blur": 2.6,
        "title_shadow_offset": (6, 8),
        "sub_primary_color": (255, 255, 255, 255),
        "sub_highlight_color": (255, 242, 100, 255),
        "sub_stroke_color": (16, 16, 16, 255),
        "sub_italic_shear": 0.075,
        "sub_y_ratio": 0.680,
        "sub_font_ratio": 0.105,
        "sub_stroke_ratio": 0.065,
        "sub_shadow_blur": 2.6,
        "sub_shadow_offset": (3, 4),
        "output_fps": 30,
    },
    # 以下为本项目自研免费模板（不调用开拍，不复制其素材）。
    "jingdian_baizi": {
        "id": "jingdian_baizi",
        "name": "经典白字黑边",
        "desc": "无蒙版，白色黑体粗描边居中下方，关键词黄色强调，耐看百搭",
        "supports_top_title": True,
        "title_font_style": "heiti_bold",
        "sub_font_style": "heiti_bold",
        "scene_mask": False,
        "title_color": (255, 255, 255, 255),
        "title_stroke_color": (0, 0, 0, 255),
        "title_y_ratio": 0.12,
        "title_font_ratio": 0.075,
        "title_stroke_ratio": 0.06,
        "title_line_gap_ratio": 0.02,
        "sub_primary_color": (255, 255, 255, 255),
        "sub_highlight_color": (255, 226, 60, 255),
        "sub_stroke_color": (0, 0, 0, 255),
        "sub_italic_shear": 0.0,
        "sub_y_ratio": 0.76,
        "sub_font_ratio": 0.078,
        "sub_stroke_ratio": 0.10,
        "sub_shadow_blur": 1.6,
        "sub_shadow_offset": (2, 3),
        "alternate_yellow": False,
        "output_fps": 30,
    },
    "zongyi_dahuang": {
        "id": "zongyi_dahuang",
        "name": "综艺大黄字",
        "desc": "超大号黄色粗体 + 厚黑描边，节奏感强，适合观点输出/带货口播",
        "supports_top_title": True,
        "title_font_style": "heiti_bold",
        "sub_font_style": "heiti_bold",
        "scene_mask": False,
        "title_color": (255, 255, 255, 255),
        "title_stroke_color": (200, 30, 30, 255),
        "title_y_ratio": 0.12,
        "title_font_ratio": 0.085,
        "title_stroke_ratio": 0.07,
        "title_line_gap_ratio": 0.0,
        "sub_primary_color": (255, 222, 40, 255),
        "sub_highlight_color": (255, 255, 255, 255),
        "sub_stroke_color": (10, 10, 10, 255),
        "sub_italic_shear": 0.0,
        "sub_y_ratio": 0.72,
        "sub_font_ratio": 0.115,
        "sub_stroke_ratio": 0.12,
        "sub_shadow_blur": 2.4,
        "sub_shadow_offset": (4, 5),
        "alternate_yellow": False,
        "output_fps": 30,
    },
    "heidi_baizi": {
        "id": "heidi_baizi",
        "name": "黑底白字条",
        "desc": "半透明黑色圆角底条 + 白色黑体，干净清晰，适合知识分享/访谈",
        "supports_top_title": True,
        "title_font_style": "heiti_bold",
        "sub_font_style": "heiti_bold",
        "scene_mask": False,
        "title_color": (255, 255, 255, 255),
        "title_stroke_color": (0, 0, 0, 255),
        "title_y_ratio": 0.12,
        "title_font_ratio": 0.07,
        "title_stroke_ratio": 0.05,
        "title_line_gap_ratio": 0.02,
        "sub_primary_color": (255, 255, 255, 255),
        "sub_highlight_color": (255, 214, 64, 255),
        "sub_stroke_color": (0, 0, 0, 0),
        "sub_italic_shear": 0.0,
        "sub_y_ratio": 0.80,
        "sub_font_ratio": 0.062,
        "sub_stroke_ratio": 0.0,
        "sub_shadow_blur": 0.0,
        "sub_shadow_offset": (0, 0),
        "sub_box": (0, 0, 0, 165),
        "alternate_yellow": False,
        "output_fps": 30,
    },
    "hongbai_qiangdiao": {
        "id": "hongbai_qiangdiao",
        "name": "红白强调",
        "desc": "白色粗宋 + 每句首行红色强调，四角轻聚光，适合干货金句",
        "supports_top_title": True,
        "title_font_style": "kaipai_title_song",
        "sub_font_style": "kaipai_caption_song",
        "scene_mask": True,
        "scene_mask_fade_seconds": 0.30,
        "title_color": (255, 255, 255, 255),
        "title_stroke_color": (150, 10, 10, 255),
        "title_y_ratio": 0.138,
        "title_font_ratio": 0.08,
        "title_stroke_ratio": 0.03,
        "title_line_gap_ratio": -0.03,
        "title_shadow_blur": 2.6,
        "title_shadow_offset": (5, 6),
        "sub_primary_color": (255, 255, 255, 255),
        "sub_highlight_color": (255, 70, 60, 255),
        "sub_stroke_color": (16, 16, 16, 255),
        "sub_italic_shear": 0.0,
        "sub_y_ratio": 0.70,
        "sub_font_ratio": 0.095,
        "sub_stroke_ratio": 0.06,
        "sub_shadow_blur": 2.4,
        "sub_shadow_offset": (3, 4),
        "alternate_yellow": True,
        "output_fps": 30,
    },
}


def _find_bin(name: str) -> str:
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
        cand = os.path.join(prefix, name)
        if os.path.exists(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"未找到本机工具: {name}")


def _pick_font(size: int, style: str = "songti_black") -> ImageFont.FreeTypeFont:
    custom_dir = Path(__file__).resolve().parent.parent / ".local/fonts"
    by_style = {
        "kaipai_title_song": [
            ("/System/Library/Fonts/Supplemental/Songti.ttc", 1),  # Songti SC Bold
            (str(custom_dir / "SourceHanSerifCN-Heavy.otf"), 0),
            ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ],
        "kaipai_caption_song": [
            ("/System/Library/Fonts/Supplemental/Songti.ttc", 0),  # Songti SC Black
            (str(custom_dir / "SourceHanSerifCN-Heavy.otf"), 0),
            ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ],
        "songti_black": [
            (str(custom_dir / "SourceHanSerifCN-Heavy.otf"), 0),
            ("/System/Library/Fonts/Supplemental/Songti.ttc", 0),  # Songti SC Black
            ("/System/Library/Fonts/Supplemental/Songti.ttc", 1),  # Songti SC Bold
            ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ],
        "heiti_bold": [
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
            ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ],
    }
    # After the macOS fonts (unchanged order there): fonts shipped with the
    # Windows package (<app>/fonts, open-licensed Source Han), then Windows system fonts.
    bundled = [Path(os.environ["AUTOMONEY_FONTS_DIR"])] if os.environ.get("AUTOMONEY_FONTS_DIR") else []
    bundled.append(Path(__file__).resolve().parent.parent / "fonts")
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    serif = [(str(d / "SourceHanSerifCN-Heavy.otf"), 0) for d in bundled] + [(str(win / "simsun.ttc"), 0)]
    sans = [(str(d / "SourceHanSansCN-Bold.otf"), 0) for d in bundled] + [(str(win / "msyhbd.ttc"), 0), (str(win / "simhei.ttf"), 0)]
    for key in ("kaipai_title_song", "kaipai_caption_song", "songti_black"):
        by_style[key] += serif + sans
    by_style["heiti_bold"] += sans
    candidates = by_style.get(style, by_style["songti_black"])
    for path, idx in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, index=idx)
            except Exception:
                continue
    return ImageFont.load_default()


def _split_chinese_phrases(text: str, start: float, end: float) -> list[dict]:
    """Split a Whisper segment into crisp 6-12 char short-video lines with proportional timing."""
    clean = re.sub(r"\s+", "", text.strip())
    if not clean:
        return []
    parts = [p for p in re.split(r"[，。！？、；：,.!?;:]+", clean) if p]
    if not parts:
        parts = [clean]

    chunks: list[str] = []
    for p in parts:
        while len(p) > 13:
            chunks.append(p[:10])
            p = p[10:]
        if p:
            if chunks and len(chunks[-1]) + len(p) <= 10:
                chunks[-1] += p
            else:
                chunks.append(p)

    total_chars = max(1, sum(len(c) for c in chunks))
    dur = max(0.3, end - start)
    cues: list[dict] = []
    cur = start
    for i, c in enumerate(chunks):
        span = dur * (len(c) / total_chars)
        nxt = end if i == len(chunks) - 1 else min(end, cur + max(0.35, span))
        cues.append({"start": round(cur, 3), "end": round(nxt, 3), "text": c})
        cur = nxt
    return cues


def _auto_highlight_text(text: str) -> str:
    """Heuristically mark 1 punchy keyword/number phrase with **...** if not already marked."""
    if "**" in text:
        return text
    # Prefer numbers/metrics or 2-4 char tail emphasis
    m = re.search(r"([0-9一二三四五六七八九十百千万亿两]+[%个条元块倍次年天小时]*)", text)
    if m and len(m.group(1)) >= 2 and len(text) >= 5:
        s, e = m.span(1)
        return text[:s] + "**" + m.group(1) + "**" + text[e:]
    if len(text) >= 6:
        # Highlight last 2-3 chars for visual punch (matches Kaipai alternating yellow-white rhythm)
        k = 3 if len(text) >= 8 else 2
        return text[:-k] + "**" + text[-k:] + "**"
    return text


def transcribe_cues(video_path: str, model_path: str | None = None) -> list[dict]:
    ffmpeg = _find_bin("ffmpeg")
    whisper = _find_bin("whisper-cli")
    model = Path(model_path or DEFAULT_WHISPER_MODEL).expanduser()
    if not model.exists():
        raise RuntimeError(f"未找到 Whisper 模型文件: {model}")

    with tempfile.TemporaryDirectory(prefix="kp_local_sub_") as tmpdir:
        wav = os.path.join(tmpdir, "audio.wav")
        out_prefix = os.path.join(tmpdir, "sub")
        subprocess.run(
            [ffmpeg, "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        subprocess.run(
            [
                whisper,
                "--model",
                str(model),
                "--file",
                wav,
                "--language",
                "zh",
                "--output-json",
                "--output-file",
                out_prefix,
                "--no-prints",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        json_file = out_prefix + ".json"
        if not os.path.exists(json_file):
            raise RuntimeError("whisper-cli 未生成时间轴 JSON")
        data = json.loads(Path(json_file).read_text(encoding="utf-8"))

    raw_segments = data.get("transcription") or []
    cues: list[dict] = []
    for seg in raw_segments:
        offsets = seg.get("offsets") or {}
        st = float(offsets.get("from", 0)) / 1000.0
        ed = float(offsets.get("to", 0)) / 1000.0
        txt = str(seg.get("text", "") or "").strip()
        if ed <= st or not txt:
            continue
        cues.extend(_split_chinese_phrases(txt, st, ed))

    return cues


def _parse_highlighted_segments(line: str) -> list[tuple[str, bool]]:
    segs: list[tuple[str, bool]] = []
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*", line):
        if m.start() > pos:
            segs.append((line[pos:m.start()], False))
        segs.append((m.group(1), True))
        pos = m.end()
    if pos < len(line):
        segs.append((line[pos:], False))
    return segs or [(line, False)]


def _draw_styled_lines(
    w: int,
    h: int,
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    center_y: int,
    primary_color: tuple[int, int, int, int],
    highlight_color: tuple[int, int, int, int],
    stroke_color: tuple[int, int, int, int],
    stroke_w: int,
    line_gap: int,
    italic_shear: float = 0.0,
    shadow_blur: float = 2.2,
    shadow_offset: tuple[int, int] = (2, 3),
) -> Image.Image:
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    sdraw = ImageDraw.Draw(shadow_layer)

    line_heights = []
    line_widths = []
    parsed_lines = [_parse_highlighted_segments(ln) for ln in lines]
    for segs in parsed_lines:
        tw = sum(float(font.getlength(txt)) for txt, _ in segs)
        th = font.size
        for txt, _ in segs:
            bbox = draw.textbbox((0, 0), txt, font=font, stroke_width=stroke_w)
            th = max(th, bbox[3] - bbox[1])
        line_widths.append(tw)
        line_heights.append(th)

    total_h = sum(line_heights) + max(0, len(lines) - 1) * line_gap
    y = int(center_y - total_h / 2)

    for idx, segs in enumerate(parsed_lines):
        x = (w - line_widths[idx]) / 2.0
        for txt, is_hl in segs:
            fill = highlight_color if is_hl else primary_color
            adv = float(font.getlength(txt))
            sdraw.text(
                (x + shadow_offset[0], y + shadow_offset[1]),
                txt,
                font=font,
                fill=(0, 0, 0, 205),
                stroke_width=stroke_w + 1,
                stroke_fill=(0, 0, 0, 205),
            )
            draw.text((x, y), txt, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_color)
            x += adv
        y += line_heights[idx] + line_gap

    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
    merged = Image.alpha_composite(shadow_layer, overlay)
    if italic_shear > 0.001:
        # Subtle rightward slant around center_y for viral serif subtitle feel
        shift = italic_shear * center_y
        merged = merged.transform(
            (w, h),
            Image.Transform.AFFINE,
            (1.0, italic_shear, -shift, 0.0, 1.0, 0.0),
            resample=Image.Resampling.BICUBIC,
        )
    return merged


def _wrap_for_width(text: str, max_chars: int = 11) -> list[str]:
    plain = text.replace("**", "")
    if len(plain) <= max_chars:
        return [text]
    # Split near middle while preserving ** markers cleanly if possible
    mid = len(plain) // 2
    if "**" not in text:
        return [plain[:mid], plain[mid:]]
    # Simple split outside **
    segs = _parse_highlighted_segments(text)
    l1, l2, count = [], [], 0
    for seg, hl in segs:
        chunk = f"**{seg}**" if hl else seg
        if count + len(seg) <= max_chars or not l1:
            l1.append(chunk)
            count += len(seg)
        else:
            l2.append(chunk)
    res = ["".join(l1)]
    if l2:
        res.append("".join(l2))
    return res


def _natural_caption_split(text: str, max_chars: int = 7) -> list[str]:
    """Split around a grammatical beat, matching Kaipai's compact two-line cadence."""
    plain = text.replace("**", "")
    if len(plain) <= max_chars:
        return [plain]

    lo = max(3, len(plain) - max_chars)
    hi = min(max_chars, len(plain) - 3)
    mid = len(plain) / 2.0
    candidates: list[tuple[float, int]] = []
    for split_at in range(lo, hi + 1):
        prev = plain[split_at - 1]
        score = abs(split_at - mid)
        if prev in "的你为":
            score -= 1.2
        if split_at >= 2 and plain[split_at - 1] == plain[split_at - 2]:
            score -= 1.0
        candidates.append((score, split_at))
    split_at = min(candidates)[1] if candidates else int(round(mid))
    return [plain[:split_at], plain[split_at:]]


def _visible_caption_lines(lines: list[str], progress: float) -> list[str]:
    """Reveal the semantic first line, then add the second line."""
    if len(lines) <= 1 or progress >= 0.55:
        return lines
    return lines[:1]


def _scene_mask_enabled_for_cue(cue_index: int, cue_count: int) -> bool:
    """Alternate spotlight sections with the rhythm observed in the real export."""
    if cue_count <= 1 or cue_index <= 0:
        return False
    if cue_index >= cue_count - 3:
        return cue_index == cue_count - 1
    return cue_index % 3 in (1, 2)


def _scene_mask_opacity_at_time(t: float, cues: list[dict], fade_seconds: float = 0.30) -> float:
    """Return a seek-safe eased mask opacity, holding state through gaps between cues."""
    if not cues:
        return 0.0

    cue_index = -1
    for i, cue in enumerate(cues):
        if t < float(cue["start"]):
            break
        cue_index = i
    if cue_index < 0:
        return 1.0 if _scene_mask_enabled_for_cue(0, len(cues)) else 0.0

    current = 1.0 if _scene_mask_enabled_for_cue(cue_index, len(cues)) else 0.0
    if cue_index == 0:
        return current
    previous = 1.0 if _scene_mask_enabled_for_cue(cue_index - 1, len(cues)) else 0.0
    if previous == current:
        return current

    fade = max(0.001, float(fade_seconds))
    progress = np.clip((t - float(cues[cue_index]["start"])) / fade, 0.0, 1.0)
    eased = float(progress * progress * (3.0 - 2.0 * progress))
    return previous + (current - previous) * eased


def _caption_primary_is_yellow(cue_index: int) -> bool:
    """The real template alternates two yellow beats with two white beats."""
    return cue_index % 4 in (0, 1)


def _build_scene_mask_overlay(w: int, h: int, tpl: dict) -> Image.Image:
    """Build the camera mask as an independent full-frame video layer."""
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, float(w - 1))
    yn = yy / max(1.0, float(h - 1))

    # Measured from the real VIP export: the vertical falloff is asymmetric and
    # strongest at the extreme top/bottom, while the middle side edges stay soft.
    y_knots = np.asarray([0.00, 0.03, 0.15, 0.30, 0.45, 0.60, 0.75, 0.90, 0.97, 1.00])
    a_knots = np.asarray([1.00, 0.93, 0.31, 0.05, 0.00, 0.01, 0.17, 0.79, 0.94, 1.00])
    indices = np.clip(np.searchsorted(y_knots, yn, side="right") - 1, 0, len(y_knots) - 2)
    y0 = y_knots[indices]
    y1 = y_knots[indices + 1]
    mix = np.clip((yn - y0) / np.maximum(1e-6, y1 - y0), 0.0, 1.0)
    mix = mix * mix * (3.0 - 2.0 * mix)
    vertical = a_knots[indices] + (a_knots[indices + 1] - a_knots[indices]) * mix

    dx = np.abs(xn - 0.5) / 0.5
    base_side = np.clip((dx - 0.55) / 0.45, 0.0, 1.0)
    base_side = base_side * base_side * (3.0 - 2.0 * base_side)
    corner_side = np.clip((dx - 0.25) / 0.75, 0.0, 1.0)
    corner_side = corner_side * corner_side * (3.0 - 2.0 * corner_side)
    side = np.clip(base_side * 0.28 + corner_side * 0.72 * np.sqrt(vertical), 0.0, 0.995)
    alpha = 1.0 - (1.0 - vertical) * (1.0 - side)
    arr[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _build_top_title_overlay(w: int, h: int, tpl: dict, top_title: str) -> Image.Image | None:
    """Build only the TOP title and its local banner, never the camera mask."""
    title = (top_title or "").replace("\\n", "\n").strip()
    if not title:
        return None

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    raw_lines = [ln.strip() for ln in re.split(r"[\r\n/|]+", title) if ln.strip()]
    if len(raw_lines) == 1 and len(raw_lines[0]) > 9:
        s = raw_lines[0]
        mid = len(s) // 2
        raw_lines = [s[:mid], s[mid:]]
    raw_lines = raw_lines[:2]

    font_size = max(36, int(round(w * float(tpl.get("title_font_ratio", 0.070)))))
    font = _pick_font(font_size, tpl.get("title_font_style", "kaipai_title_song"))
    stroke_w = max(2, int(round(font_size * float(tpl.get("title_stroke_ratio", 0.048)))))
    center_y = int(round(h * tpl["title_y_ratio"]))

    # Frosted dark band with soft horizontal & vertical feathering behind title
    band_h = int(round(font_size * (len(raw_lines) * 1.28 + 0.65)))
    band_y0 = max(0, center_y - band_h // 2)
    band_y1 = min(h, band_y0 + band_h)
    if tpl.get("title_band"):
        alpha_max = int(tpl.get("title_band_alpha", 145))
        bh = band_y1 - band_y0
        vy = np.ones((bh, 1), dtype=np.float32)
        fade_y = max(1, int(bh * 0.16))
        vy[:fade_y, 0] = np.linspace(0.0, 1.0, fade_y)
        vy[bh - fade_y:, 0] = np.linspace(1.0, 0.0, fade_y)

        hx = np.ones((1, w), dtype=np.float32)
        fade_x = max(1, int(w * 0.12))
        hx[0, :fade_x] = np.linspace(0.15, 1.0, fade_x)
        hx[0, w - fade_x:] = np.linspace(1.0, 0.15, fade_x)

        grad = np.zeros((bh, w, 4), dtype=np.uint8)
        grad[:, :, 3] = np.clip(vy * hx * alpha_max, 0, 255).astype(np.uint8)
        band_img = Image.fromarray(grad, mode="RGBA")
        band_full = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        band_full.paste(band_img, (0, band_y0))
        overlay = Image.alpha_composite(overlay, band_full)

    text_img = _draw_styled_lines(
        w, h, raw_lines, font, center_y,
        tpl["title_color"], tpl["title_color"], tpl["title_stroke_color"],
        stroke_w, line_gap=int(round(font_size * float(tpl.get("title_line_gap_ratio", 0.04)))),
        shadow_blur=float(tpl.get("title_shadow_blur", 2.2)),
        shadow_offset=tuple(tpl.get("title_shadow_offset", (2, 3))),
    )
    return Image.alpha_composite(overlay, text_img)


def _build_cue_overlay(
    w: int,
    h: int,
    tpl: dict,
    cue_text: str,
    cue_index: int = 0,
    progress: float = 1.0,
) -> Image.Image:
    lines = _natural_caption_split(cue_text, max_chars=7)[:2]
    lines = _visible_caption_lines(lines, progress)
    if tpl.get("alternate_yellow", True) and _caption_primary_is_yellow(cue_index) and lines:
        lines = [f"**{lines[0]}**", *lines[1:]]
    font_size = max(34, int(round(w * float(tpl.get("sub_font_ratio", 0.068)))))
    font = _pick_font(font_size, tpl.get("sub_font_style", "kaipai_caption_song"))
    stroke_w = max(2, int(round(font_size * float(tpl.get("sub_stroke_ratio", 0.052)))))
    if float(tpl.get("sub_stroke_ratio", 0.052)) <= 0:
        stroke_w = 0
    center_y = int(round(h * tpl["sub_y_ratio"]))
    text = _draw_styled_lines(
        w, h, lines, font, center_y,
        tpl["sub_primary_color"], tpl["sub_highlight_color"], tpl["sub_stroke_color"],
        stroke_w, line_gap=max(6, int(font_size * 0.18)),
        italic_shear=float(tpl.get("sub_italic_shear", 0.0)),
        shadow_blur=float(tpl.get("sub_shadow_blur", 2.2)),
        shadow_offset=tuple(tpl.get("sub_shadow_offset", (2, 3))),
    )
    box = tpl.get("sub_box")
    if box and lines:
        bbox = text.getchannel("A").getbbox()
        if bbox:
            pad_x, pad_y = int(font_size * 0.45), int(font_size * 0.28)
            layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle(
                (bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y),
                radius=int(font_size * 0.35), fill=tuple(box))
            text = Image.alpha_composite(layer, text)
    return text


def _composite_rgba(frame_bgr: np.ndarray, rgba: Image.Image) -> np.ndarray:
    arr = np.asarray(rgba)
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    rgb_bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    out = rgb_bgr * alpha + frame_bgr.astype(np.float32) * (1.0 - alpha)
    return np.clip(out, 0, 255).astype(np.uint8)


def _overlay_with_opacity(rgba: Image.Image, opacity: float) -> Image.Image:
    """Scale only an overlay's alpha channel for flicker-free temporal fades."""
    opacity = float(np.clip(opacity, 0.0, 1.0))
    if opacity >= 0.999:
        return rgba
    arr = np.asarray(rgba).copy()
    arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * opacity, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def render_video(in_path: str, out_path: str, template_id: str, top_title: str, cues: list[dict]) -> dict:
    tpl = TEMPLATES.get(template_id)
    if not tpl:
        raise ValueError(f"未知本地字幕模板: {template_id}")

    cap = cv2.VideoCapture(in_path)
    if not cap.isOpened():
        raise ValueError(f"无法打开输入视频: {in_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    scene_overlay = _build_scene_mask_overlay(w, h, tpl) if tpl.get("scene_mask") else None
    title_overlay = _build_top_title_overlay(w, h, tpl, top_title)
    cue_overlays: list[tuple[float, float, Image.Image, Image.Image]] = []
    for cue_index, c in enumerate(cues):
        first = _build_cue_overlay(w, h, tpl, str(c["text"]), cue_index, 0.0)
        full = _build_cue_overlay(w, h, tpl, str(c["text"]), cue_index, 1.0)
        if title_overlay is not None:
            first = Image.alpha_composite(title_overlay, first)
            full = Image.alpha_composite(title_overlay, full)
        cue_overlays.append((float(c["start"]), float(c["end"]), first, full))

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _find_bin("ffmpeg")

    with tempfile.TemporaryDirectory(prefix="kp_render_") as tmpdir:
        tmp_out = os.path.join(tmpdir, "subtitled.mp4")
        cmd = [
            ffmpeg, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-",
            "-i", in_path,
            "-map", "0:v:0", "-map", "1:a?",
            "-vf", f"fps={int(tpl.get('output_fps', 30))}",
            "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            tmp_out,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        frame_idx = 0
        cue_idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = frame_idx / fps
            while cue_idx < len(cue_overlays) and t > cue_overlays[cue_idx][1]:
                cue_idx += 1
            active_ov = None
            if cue_idx < len(cue_overlays) and cue_overlays[cue_idx][0] <= t <= cue_overlays[cue_idx][1]:
                st, ed, first_ov, full_ov = cue_overlays[cue_idx]
                progress = (t - st) / max(0.001, ed - st)
                active_ov = full_ov if progress >= 0.55 else first_ov
            elif title_overlay is not None:
                active_ov = title_overlay

            if scene_overlay is not None:
                mask_opacity = _scene_mask_opacity_at_time(
                    t, cues, float(tpl.get("scene_mask_fade_seconds", 0.30))
                )
                if mask_opacity > 0.001:
                    frame = _composite_rgba(frame, _overlay_with_opacity(scene_overlay, mask_opacity))
            if active_ov is not None:
                frame = _composite_rgba(frame, active_ov)
            if proc.stdin:
                proc.stdin.write(frame.tobytes())
            frame_idx += 1

        cap.release()
        if proc.stdin:
            proc.stdin.flush()
            proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        proc.wait(timeout=300)
        if proc.returncode != 0 or not os.path.exists(tmp_out):
            raise RuntimeError(f"FFmpeg 烧录字幕失败: {stderr_bytes.decode('utf-8', 'ignore')[-300:]}")
        shutil.move(tmp_out, out_path)

    return {
        "ok": True,
        "template_id": template_id,
        "width": w,
        "height": h,
        "frames": frame_idx,
        "cues_count": len(cues),
        "output": str(Path(out_path).resolve()),
    }


def render_preview(template_id: str, out_path: str, w: int = 360, h: int = 640) -> dict:
    """Static card preview on a neutral gradient; no video or network needed."""
    tpl = TEMPLATES.get(template_id)
    if not tpl:
        raise ValueError(f"未知本地字幕模板: {template_id}")
    grad = np.linspace(70, 150, h, dtype=np.float32)[:, None, None]
    frame = np.repeat(np.repeat(grad, w, axis=1), 3, axis=2)
    frame[:, :, 0] *= 0.95
    frame[:, :, 2] *= 1.08
    frame = np.clip(frame, 0, 255).astype(np.uint8)
    if tpl.get("scene_mask"):
        frame = _composite_rgba(frame, _build_scene_mask_overlay(w, h, tpl))
    title = _build_top_title_overlay(w, h, tpl, "先解决问题/再谈产品")
    if title is not None:
        frame = _composite_rgba(frame, title)
    frame = _composite_rgba(frame, _build_cue_overlay(w, h, tpl, "做生意要先理解客户", 0, 1.0))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(frame[:, :, ::-1]).save(out_path, quality=88)
    return {"ok": True, "template_id": template_id, "output": str(Path(out_path).resolve())}


def main():
    p = argparse.ArgumentParser(description="Local viral-subtitle renderer")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_tpl = sub.add_parser("templates")
    p_pv = sub.add_parser("preview")
    p_pv.add_argument("--template", required=True)
    p_pv.add_argument("--output", required=True)

    p_tr = sub.add_parser("transcribe")
    p_tr.add_argument("--video", required=True)
    p_tr.add_argument("--model", default="")

    p_rn = sub.add_parser("render")
    p_rn.add_argument("--video", required=True)
    p_rn.add_argument("--output", required=True)
    p_rn.add_argument("--template", default="jianjie_huangbai")
    p_rn.add_argument("--top-title", default="")
    p_rn.add_argument("--cues-json", default="")

    args = p.parse_args()
    try:
        if args.cmd == "preview":
            print(json.dumps(render_preview(args.template, args.output), ensure_ascii=False))
            return
        if args.cmd == "templates":
            print(json.dumps({"ok": True, "templates": [{"id": t["id"], "name": t["name"], "desc": t["desc"], "supports_top_title": t["supports_top_title"]} for t in TEMPLATES.values()]}, ensure_ascii=False))
        elif args.cmd == "transcribe":
            cues = transcribe_cues(args.video, args.model or None)
            print(json.dumps({"ok": True, "cues": cues}, ensure_ascii=False))
        elif args.cmd == "render":
            if args.cues_json:
                cues = json.loads(Path(args.cues_json).read_text(encoding="utf-8"))
            else:
                cues = transcribe_cues(args.video)
            res = render_video(args.video, args.output, args.template, args.top_title, cues)
            print(json.dumps(res, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
