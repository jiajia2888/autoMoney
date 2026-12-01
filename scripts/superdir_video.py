"""Prepare scene footage and reuse its trained avatar for multiple scripts.

Unknown training submissions are held for reconciliation, never repeated.
"""
import hashlib
from filelock import exclusive
import json
import re
import subprocess
from superdir_auth_check import CheckError
from superdir_photo import upload


def prepare(source, target):
    if not source.is_file() or source.stat().st_size > 500 * 1024 * 1024:
        raise CheckError('视频快照不存在或超过500MB')
    probe = subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(source)],capture_output=True,timeout=30)
    if probe.returncode: raise CheckError('训练视频检测失败')
    info = json.loads(probe.stdout)
    streams = info.get('streams', [])
    if not any(s.get('codec_type') == 'video' for s in streams):
        raise CheckError('训练素材缺少视频流')
    has_audio = any(s.get('codec_type') == 'audio' for s in streams)
    duration = float(info['format']['duration'])
    if duration <= 0 or duration > 480: raise CheckError('训练视频时长须大于0且不超过8分钟')
    vf = 'scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25'
    if has_audio:
        cmd = ['ffmpeg','-y','-v','error','-xerror','-i',str(source),
            '-vf',vf,'-map','0:v:0','-map','0:a:0',
            '-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p',
            '-c:a','aac','-ar','48000','-ac','1','-movflags','+faststart',str(target)]
    else:
        cmd = ['ffmpeg','-y','-v','error','-xerror','-i',str(source),
            '-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t',str(duration),
            '-vf',vf,'-map','0:v:0','-map','1:a:0',
            '-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p',
            '-c:a','aac','-movflags','+faststart',str(target)]
    result = subprocess.run(cmd, capture_output=True, timeout=180)
    if result.returncode: raise CheckError('视频训练素材转码失败')
    return {'original_seconds':duration, 'training_seconds':duration, 'looped':False, 'has_audio':has_audio}


def advance(path, job, client, team, api, save):
    cache_dir = path.parents[3] / 'video-models'
    cache_dir.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(f"{job['ip_id']}:{team['team_id']}:{job.get('source_video_sha')}".encode()).hexdigest()
    with (cache_dir / (identity+'.lock')).open('w') as lock:
        exclusive(lock)
        return _advance(path,job,client,team,api,save)


def _advance(path, job, client, team, api, save):
    sha = job.get('source_video_sha', '')
    if not re.fullmatch('[a-f0-9]{64}', sha): raise CheckError('视频快照哈希无效')
    source = path.parent / 'source-video.mp4'
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != sha:
        raise CheckError('视频快照与关联素材不一致')
    cache_dir = path.parents[3] / 'video-models'
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / (str(job['ip_id'])+'-'+str(team['team_id'])+'-'+sha+'.json')
    record = json.loads(cache_path.read_text()) if cache_path.exists() else None
    if record and record['state'] == 'submitting':
        job['state'] = 'video_model_submitting'
        job['error'] = '此视频建模提交结果待核对，未重复提交；请在超级编导核查'
        save(path, job)
        return job
    if record and record['state'] == 'failed':
        job['state']='failed'; job['error']=record.get('error','视频形象处理失败'); save(path,job); return job
    if not record:
        groups = client.data('/member/digital_person/group/list_count', {'type':1})['items']
        matches = [g for g in groups if g['name'] == job['ip_name']]
        if len(matches) != 1: raise CheckError('未找到此IP的唯一视频数字人分组，请先同步资源')
        training = path.parent / 'training.mp4'
        job['training_preparation'] = prepare(source, training)
        oid = upload(client, training, api)
        record = {'state':'submitting','source_sha256':sha}
        save(cache_path, record)
        job['state']='video_model_submitting'; save(path,job)
        result = api(client, '/member/digital_person/model/create_fast',
            {'group_id':matches[0]['id'],'name':'场景视频-'+sha[:12], 'ftype':3,'fast_type':3,'training_video_oid':oid}, 'POST')
        model_id = result.get('id') or (result.get('item') or {}).get('id')
        if not model_id: raise CheckError('视频建模提交缺少模型ID，请先核对超级编导任务')
        record.update(state='waiting',model_id=model_id);save(cache_path,record)
    # A known model ID is a completed submission, even when its first poll fails.
    # Persist this before querying so the worker can resume without another POST.
    job['state']='video_model_waiting'
    job.pop('error',None)
    save(path,job)
    item = api(client,'/member/digital_person/model/info',{'id':record['model_id'],'type':2})['item']
    if item.get('id') != record['model_id']: raise CheckError('视频模型ID与提交记录不符')
    if item['team_id'] != team['team_id']: raise CheckError('视频模型所属团队不符')
    if item['status'] == 3 or item['audit_status'] == 3:
        record.update(state='failed',error=str(item.get('reason','视频形象处理失败'))[:300]); save(cache_path,record)
        job['state']='failed';job['error']=record['error']
    elif item['status'] == 2 and item['audit_status'] == 2:
        # The UI query category Fast=2 is not the returned backend subtype:
        # create_fast(fast_type=3) returns type=3; legacy fast models return 2.
        if item.get('type') not in (2,3): raise CheckError('返回的形象不是支持的视频数字人类型')
        record.update(state='ready',model_type=item['type']);save(cache_path,record)
        job['avatar_id']=record['model_id'];job['state']='video_model_ready'
    else:
        job['state']='video_model_waiting'
    save(path,job)
    return job
