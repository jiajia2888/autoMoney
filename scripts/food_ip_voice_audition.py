"""Local CosyVoice audition; run in the existing WSL cosyvoice environment.

Does not modify upstream models or the accepted IP voice profile.
"""
import argparse
import json
import time
from pathlib import Path
import sys
import random

# Repository scripts/filelock.py is an unrelated helper; do not shadow the
# external filelock package used by transformers.
sys.path = [p for p in sys.path if Path(p or '.').resolve() != Path(__file__).resolve().parent]

import torch
import torchaudio
import numpy as np
from cosyvoice.cli.cosyvoice import AutoModel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding='utf-8'))
    output = Path(config['output_dir'])
    output.mkdir(parents=True, exist_ok=True)

    def progress(message, **extra):
        data = {'message': message, **extra}
        (output / 'progress.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        print(message, flush=True)

    progress('正在加载本机CosyVoice模型')
    model = AutoModel(model_dir=config['model_dir'])
    reference = config['reference']
    # CAMPPlus cosine is a relative speaker-embedding diagnostic, not a
    # perceptual similarity percentage or an accent/naturalness rating.
    reference_embedding = model.frontend._extract_spk_embedding(reference).float().reshape(-1)
    results = []
    for index, variant in enumerate(config['variants']):
        seed=variant.get('seed',config['seed'])
        torch.manual_seed(seed)
        if config.get('seed_all',False):
            random.seed(seed)
            np.random.seed(seed)
            if torch.cuda.is_available():torch.cuda.manual_seed_all(seed)
        progress('正在生成：' + variant['name'], completed=index, total=len(config['variants']))
        started = time.monotonic()
        if variant['mode'] == 'cross_lingual':
            stream = model.inference_cross_lingual(
                'You are a helpful assistant.<|endofprompt|>' + config['text'], reference,
                stream=False, speed=variant.get('speed', 1.0))
        elif variant['mode'] == 'zero_shot':
            instruction=variant.get('prompt_instruction','You are a helpful assistant.')
            stream = model.inference_zero_shot(
                config['text'], instruction+'<|endofprompt|>' + config['reference_text'], reference,
                stream=False, speed=variant.get('speed', 1.0),text_frontend=config.get('text_frontend',True))
        else:
            stream = model.inference_instruct2(
                config['text'], variant['instruction'], reference,
                stream=False, speed=variant.get('speed', 1.0))
        chunks = [chunk['tts_speech'].cpu() for chunk in stream]
        if not chunks:
            raise RuntimeError('模型没有返回音频')
        waveform = torch.cat(chunks, dim=1)
        target = output / (variant['id'] + '.wav')
        torchaudio.save(str(target), waveform, model.sample_rate, encoding='PCM_S', bits_per_sample=16)
        embedding = model.frontend._extract_spk_embedding(str(target)).float().reshape(-1)
        similarity = torch.nn.functional.cosine_similarity(reference_embedding[None], embedding[None]).item()
        result = {**variant, 'file': target.name, 'duration': waveform.shape[1] / model.sample_rate,
                  'peak': waveform.abs().max().item(), 'generation_seconds': time.monotonic()-started,
                  'speaker_embedding_cosine': similarity}
        results.append(result)
        (output/'results.json').write_text(json.dumps({
            'text': config['text'], 'reference': reference, 'seed': config['seed'],
            'reference_text': config.get('reference_text',''),
            'seed_all': config.get('seed_all',False),
            'text_frontend': config.get('text_frontend',True),
            'metric_note': 'CAMPPlus cosine is only a relative diagnostic; accent, pronunciation and naturalness need listening.',
            'results': results}, ensure_ascii=False, indent=2), encoding='utf-8')
    progress(f'{len(results)}版配音生成完成，等待试听确认', completed=len(results), total=len(results))


if __name__ == '__main__':
    main()
