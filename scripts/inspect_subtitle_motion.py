"""Export frame-by-frame caption comparisons for visual inspection."""
import argparse
from pathlib import Path

import cv2
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--target', required=True)
    parser.add_argument('--local', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    caps = [cv2.VideoCapture(args.target), cv2.VideoCapture(args.local)]
    decoded = []
    for cap in caps:
        frames = []
        fps = cap.get(cv2.CAP_PROP_FPS)
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(frame)
        decoded.append((frames, fps))
    # Each numbered cell is one target frame, paired with the nearest local frame.
    duration = len(decoded[0][0]) / decoded[0][1]
    for start in range(int(duration) + 1):
        count = min(30, len(decoded[0][0]) - start * 30)
        sheet = Image.new('RGB', (1200, ((count + 3) // 4) * 194), '#222222')
        draw = ImageDraw.Draw(sheet)
        for i in range(count):
            t = start + i / 30
            x, y = i % 4 * 300, i // 4 * 194
            draw.text((x + 4, y + 2), f'{t:.3f}s  frame {round(t * 30)}', fill='white')
            for j, (frames, fps) in enumerate(decoded):
                frame = frames[min(len(frames) - 1, round(t * fps))]
                crop = frame[1120:1580, :]
                img = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
                img.thumbnail((296, 82))
                sheet.paste(img, (x + 2, y + 20 + j * 86))
        sheet.save(out / f'caption-{start:.1f}.jpg', quality=94)
    # A larger strip makes the staggered character entrance legible.
    sheet = Image.new('RGB', (1080, 10 * 260), '#222222')
    draw = ImageDraw.Draw(sheet)
    for i in range(10):
        t = 3.4 + i * .1
        y = i * 260
        draw.text((4, y + 2), f'{t:.3f}s: target above / local below', fill='white')
        for j, (frames, fps) in enumerate(decoded):
            frame = frames[min(len(frames) - 1, round(t * fps))]
            img = Image.fromarray(cv2.cvtColor(frame[1190:1420, :], cv2.COLOR_BGR2RGB))
            img.thumbnail((1080, 116))
            sheet.paste(img, (0, y + 20 + j * 118))
    sheet.save(out / 'character-entrance.jpg', quality=95)
    sheet = Image.new('RGB', (1080, 750), '#222222')
    draw = ImageDraw.Draw(sheet)
    for row, (t, top, bottom) in enumerate([(2, 160, 410), (3.5, 1190, 1420), (3.8, 1190, 1420), (4.1, 1190, 1420)]):
        y = row * 185
        for j, (frames, fps) in enumerate(decoded):
            frame = frames[min(len(frames) - 1, round(t * fps))]
            img = Image.fromarray(cv2.cvtColor(frame[top:bottom, :], cv2.COLOR_BGR2RGB))
            img.thumbnail((540, 150))
            sheet.paste(img, (j * 540, y + 25))
            draw.text((j * 540 + 8, y + 5), f'{t:.2f}s  {"TARGET" if j == 0 else "LOCAL"}', fill='white')
    sheet.save(out / 'evidence.jpg', quality=95)
    for cap in caps:
        cap.release()


if __name__ == '__main__':
    main()
