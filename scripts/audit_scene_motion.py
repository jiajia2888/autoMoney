"""Read-only motion audit for the saved scene/production example; no cloud calls."""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps


ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / '.local/scene/bca38d27d86840aaba7617a7c3850153'
JOB = ROOT / '.local/production/jobs/1/fcceaf780f924a4c943e1b07c475181f'
OUT = ROOT / '.local/diagnostics/scene-motion-audit'


def frames(path):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    result = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        result.append(np.asarray(ImageOps.pad(rgb, (180,320), color='black')))
    cap.release()
    if not result or not fps:
        raise ValueError(f'Cannot decode {path}')
    return np.asarray(result), fps


def sheet(name, tiles, cols=6):
    canvas = Image.new('RGB', (cols * 184, ((len(tiles)+cols-1)//cols)*346), '#202020')
    draw = ImageDraw.Draw(canvas)
    for n, (label, frame) in enumerate(tiles):
        x, y = (n % cols)*184, (n//cols)*346
        canvas.paste(Image.fromarray(frame).resize((180, 320)), (x, y+22))
        draw.text((x+2, y+4), label, fill='white')
    canvas.save(OUT/name)


def sample(arr, fps, times, prefix):
    return [(f'{prefix} {t:.2f}s', arr[min(round(t*fps), len(arr)-1)]) for t in times]


def body_features(arr):
    # Exclude mouth/face; compare arm/torso pose rather than changed lip sync.
    return np.asarray([cv2.resize(f[115:280, 20:165], (24, 28)).reshape(-1)
                       for f in arr], dtype=np.float32) / 255


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    src, sfps = frames(JOB/'source-video.mp4')
    final, ffps = frames(JOB/'output.mp4')
    training, tfps = frames(JOB/'training.mp4')
    tiles = []
    for k, index in enumerate([6, 17, 5]):
        original = np.asarray(ImageOps.pad(Image.open(SCENE/f'{index}.jpg').convert('RGB'),(180,320)))
        generated = np.asarray(ImageOps.pad(Image.open(SCENE/f'combo_src_{k}.png').convert('RGB'),(180,320)))
        tiles.extend([(f'original #{index}',original),(f'generated {k+1}',generated)])
    sheet('01-inputs.jpg', tiles)
    sheet('02-source.jpg', sample(src,sfps,np.arange(0,10.34,.5),'source'))
    sheet('03-final.jpg', sample(final,ffps,np.arange(0,22.2,1),'final'))
    sheet('04-training-loops.jpg', sample(training,tfps,[0,10,10.28,10.36,10.44,20.6,20.68,20.76,29.8],'train'))
    sheet('05-repeat-evidence.jpg', sample(final,ffps,
          [0,10.32,20.68,1,11.32,21.68,8,18.32,9,19.32,10.28,10.36], 'final'))
    s, f = body_features(src), body_features(final)
    matches, distances = [], []
    for row in f:
        dist = np.mean(np.abs(s-row), axis=1)
        best = int(np.argmin(dist))
        matches.append(best/sfps)
        distances.append(float(dist[best]))
    mapping = [{'final_seconds':round(n/ffps,3),'source_seconds':round(matches[n],3),
                'body_mae':round(distances[n],5)} for n in range(0,len(final),round(ffps))]
    motion = np.mean(np.abs(src[1:].astype(float)-src[:-1].astype(float)),axis=(1,2,3))
    jumps = sorted(range(len(motion)),key=lambda n:motion[n],reverse=True)[:8]
    repeats = sorted([{'lag_seconds':round(lag/ffps,3),
                       'body_mae':float(np.mean(np.abs(f[lag:]-f[:-lag])))}
                      for lag in range(round(8*ffps),round(12*ffps))],key=lambda row:row['body_mae'])[:5]
    report = {'source':{'frames':len(src),'fps':sfps,'seconds':len(src)/sfps},
              'training':{'frames':len(training),'fps':tfps,'seconds':len(training)/tfps},
              'final':{'frames':len(final),'fps':ffps,'seconds':len(final)/ffps},
              'final_to_source_body_matches':mapping,
              'final_best_repeat_lags':repeats,
              'source_largest_adjacent_changes':[{'seconds':round((n+1)/sfps,3),'mean_pixel_delta':round(float(motion[n]),3)} for n in jumps]}
    (OUT/'metrics.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
