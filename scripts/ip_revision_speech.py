"""Isolated expressive speech experiment; production voice settings untouched."""
import json, random, sys
from pathlib import Path
sys.path=[p for p in sys.path if Path(p or '.').resolve()!=Path(__file__).resolve().parent]
import numpy as np
import torch, torchaudio
from cosyvoice.cli.cosyvoice import AutoModel
c=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
torch.manual_seed(c['seed']);random.seed(c['seed']);np.random.seed(c['seed'])
m=AutoModel(model_dir='/mnt/d/digital-human/CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B')
audio=[];timing=[];samples=0
for i,text in enumerate(c['segments']):
    instruction='You are a helpful assistant. '+c['instructions'][i]+'<|endofprompt|>'
    chunks=[x['tts_speech'].cpu() for x in m.inference_instruct2(text,instruction,c['reference'],stream=False,speed=c['speed'])]
    if not chunks:raise RuntimeError('No speech returned')
    wave=torch.cat(chunks+[torch.zeros((1,int(m.sample_rate*.08)))],dim=1)
    timing.append(dict(text=text,start=samples/m.sample_rate,end=(samples+wave.shape[1])/m.sample_rate))
    samples+=wave.shape[1];audio.append(wave)
    print(f'SPEECH {i+1}/{len(c["segments"])}',flush=True)
torchaudio.save(c['output'],torch.cat(audio,dim=1),m.sample_rate,encoding='PCM_S',bits_per_sample=16)
Path(c['output']).with_name('speech-segments.json').write_text(json.dumps(timing,ensure_ascii=False,indent=2),encoding='utf-8')
print('VOICE_COMPLETE',samples/m.sample_rate,flush=True)
