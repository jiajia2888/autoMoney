"""Generate a fixed-IP voice from an immutable per-job configuration in WSL."""
import json
from pathlib import Path
import sys
import random
import numpy as np
from local_ip_voice_style import instruction_for

sys.path=[p for p in sys.path if Path(p or '.').resolve()!=Path(__file__).resolve().parent]
import torch
import torchaudio
from cosyvoice.cli.cosyvoice import AutoModel

config=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
torch.manual_seed(config['seed'])
random.seed(config['seed'])
np.random.seed(config['seed'] % (2**32))
model=AutoModel(model_dir='/mnt/d/digital-human/CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B')
prefix='You are a helpful assistant.<|endofprompt|>'
chunks=[]
timing=[]
samples=0
for text in config.get('segments') or [config['text']]:
    if config['mode']=='zero_shot':
        if not config.get('reference_text','').strip():raise ValueError('参考录音原文不能为空')
        stream=model.inference_zero_shot(text,prefix+config['reference_text'],config['reference'],stream=False,speed=config.get('speed',1.0))
    elif config['mode']=='cross_lingual':
        stream=model.inference_cross_lingual(prefix+text,config['reference'],stream=False,speed=config.get('speed',1.0))
    elif config['mode']=='instruct2':
        instruction='You are a helpful assistant. '+instruction_for(text,config.get('instruction',''))+'<|endofprompt|>'
        stream=model.inference_instruct2(text,instruction,config['reference'],stream=False,speed=config.get('speed',1.0))
    else:raise ValueError('声音模式无效')
    pieces=[x['tts_speech'].cpu() for x in stream]
    if not pieces:raise RuntimeError('模型没有返回声音')
    chunk=torch.cat(pieces,dim=1)
    # Short pause belongs to this segment; next scene starts at its actual sample.
    pause=.08 if config['mode']=='instruct2' else .16
    chunk=torch.cat([chunk,torch.zeros((1,int(model.sample_rate*pause)))],dim=1)
    timing.append({'text':text,'start':samples/model.sample_rate,'end':(samples+chunk.shape[1])/model.sample_rate})
    samples+=chunk.shape[1]
    chunks.append(chunk)
waveform=torch.cat(chunks,dim=1)
torchaudio.save(config['output'],waveform,model.sample_rate,encoding='PCM_S',bits_per_sample=16)
Path(config['output']).with_name('speech-segments.json').write_text(json.dumps(timing,ensure_ascii=False,indent=2),encoding='utf-8')
print('VOICE_COMPLETE',waveform.shape[1]/model.sample_rate,flush=True)
