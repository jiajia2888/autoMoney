"""Full-script digital-person generation; credentials stay in the authorized app session.

Each invocation advances a durable job once. Pending writes are never blindly retried.
"""
import argparse
import json
import math
import os
import time
import subprocess
from filelock import exclusive
from pathlib import Path
import urllib.request
import urllib.parse
from superdir_auth_check import candidates, connect, CheckError, paged, verify_resource_teams

GET = {'/member/team/current', '/member/lib_effect/tts_sys/info',
       '/member/digital_person/model/info', '/member/task/open_cap_task/info',
       '/member/digital_person/video/info'}
class BusinessError(CheckError):
    pass


POST = {'/member/digital_person/group/create', '/member/digital_person/model/create_fast', '/member/digital_person/model/create_photo', '/member/oss/object/v2/upload_param', '/open/upload/callback', '/member/task/open_cap_task/create', '/member/digital_person/video/compose'}


def api(client, path, params=None, method='GET'):
    if path not in (GET if method == 'GET' else POST):
        raise CheckError('接口不在生成白名单')
    url = 'https://api.superdir.cn' + path
    data = None
    if method == 'GET' and params:
        url += '?' + urllib.parse.urlencode(params)
    elif method == 'POST':
        data = json.dumps(params, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=data, method=method,
        headers={'token': client._token, 'version': '1.9.81', 'Content-Type': 'application/json'})
    try:
        with client._opener(req, timeout=45) as response:
            body = json.loads(response.read(2_000_000))
    except Exception:
        raise CheckError('远端网络或响应失败；写请求可能已受理，请勿重复提交') from None
    if type(body.get('code')) is not int or body['code'] != 0:
        # Only bounded business messages, never raw response/headers/session.
        raise BusinessError('远端业务错误 code=' + str(body.get('code')) + '：' + str(body.get('message', ''))[:240])
    return body.get('data')


def save(path, job):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w') as out:
        json.dump(job, out, ensure_ascii=False, indent=2)
        out.flush(); os.fsync(out.fileno())
    os.replace(tmp, path)


def download(url, dest):
    from superdir_media import open_media
    # No application credentials are sent with media downloads.
    with open_media(url) as response, dest.open('wb') as out:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk: break
            total += len(chunk)
            if total > 512 * 1024 * 1024: raise CheckError('媒体超过512MB限制')
            out.write(chunk)


def verify(path):
    probe = subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)], capture_output=True, timeout=60)
    if probe.returncode: raise CheckError('成片媒体检测失败')
    info = json.loads(probe.stdout)
    kinds = {s['codec_type'] for s in info['streams']}
    if not {'audio','video'} <= kinds or float(info['format']['duration']) <= 0:
        raise CheckError('成片缺少视频或音轨')
    decoded = subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],capture_output=True,timeout=120)
    if decoded.returncode: raise CheckError('成片完整解码失败')
    return {'duration':float(info['format']['duration']), 'streams':[
        {k:s[k] for k in ['codec_type','codec_name','width','height','sample_rate'] if k in s} for s in info['streams']]}


def validate_voice(client, team, job):
    voices = paged(client, '/member/digital_person/voice_cloning/list')
    selected = [v for v in voices if v.get('id') == job['voice_id']]
    if len(selected) != 1 or selected[0].get('status') != 2:
        raise CheckError('所选音色不在当前团队的可用资源中')
    verify_resource_teams(team, selected)


def advance(path):
    job = json.loads(path.read_text())
    if job['state'] == 'video_ready':
        retry = path.parent / 'retry-download'
        if retry.exists():
            retry.unlink()
            job.update(download_attempts=0, download_paused=False, download_retry_at=0)
        if job.get('download_paused') or time.time() < job.get('download_retry_at', 0):
            return job
        temp = path.parent / 'output.part.mp4'
        job['download_attempts'] = job.get('download_attempts', 0) + 1
        # Persist before the attempt so restarts cannot reset the retry budget.
        job['download_retry_at'] = time.time() + 15 * 2 ** min(job['download_attempts'] - 1, 3)
        job['download_paused'] = job['download_attempts'] >= 5
        save(path, job)
        try:
            download(job['video_url'], temp)
            job['verification'] = verify(temp)
            os.replace(temp, path.parent / 'output.mp4')
        except (CheckError, OSError, ValueError, subprocess.SubprocessError) as exc:
            detail = str(exc)[:240] if isinstance(exc, CheckError) else '本机媒体下载或校验失败'
            job['error'] = '平台已合成，下载未完成：' + detail
            save(path, job)
            return job
        job['state'] = 'success'; job.pop('error', None)
        job.update(download_retry_at=0, download_paused=False)
        save(path, job)
        return job
    if job['state'] in ('success', 'failed', 'tts_submitting', 'compose_submitting', 'photo_submitting', 'video_model_submitting'):
        return job
    c, team, _ = connect(candidates(), job['team_no'])
    current = api(c, '/member/team/current')['item']
    if current['id'] != team['team_id']:
        raise CheckError('当前会话团队与目标不一致')
    state = job['state']
    if job.get('source_video_sha') and state in ('new', 'video_model_waiting'):
        validate_voice(c, team, job)
        from superdir_video import advance as advance_video
        return advance_video(path, job, c, team, api, save)
    if state == 'new' and job.get('image_id'):
        from superdir_photo import prepare, upload
        from superdir_groups import ensure_group
        image = path.parent / 'source.png'
        if not image.is_file(): raise CheckError('任务缺少所选图片快照')
        # All IP jobs share one durable lock/receipt per verified team and name.
        job['photo_group_id'] = ensure_group(c, team['team_id'], job['ip_name'],
                                            path.resolve().parents[2] / 'group-creation', api)
        job['source_sha256'] = prepare(image, path.parent / 'prepared.png')
        job['photo_oid'] = upload(c, path.parent / 'prepared.png', api)
        job['state'] = 'photo_submitting'; save(path, job)
        result = api(c, '/member/digital_person/model/create_photo',
                     {'group_id':job['photo_group_id'],'name':'图片口播-'+job['id'][:12],
                      'ftype':3,'img_oid':job['photo_oid']}, 'POST')
        job['photo_create'] = result
        job['photo_model_id'] = result.get('id') or (result.get('item') or {}).get('id')
        job['state'] = 'photo_waiting'
    elif state == 'photo_waiting':
        if not job.get('photo_model_id'): raise CheckError('照片模型已提交但未返回ID，需核对已保存结果')
        item = api(c, '/member/digital_person/model/info', {'id':job['photo_model_id'],'type':5})['item']
        job['photo_info'] = item
        if item['team_id'] != team['team_id']: raise CheckError('照片模型所属团队不符')
        if item['status'] == 2 and item['audit_status'] == 2:
            if item.get('type') != 5: raise CheckError('返回的模型不是照片数字人')
            job['avatar_id'] = job['photo_model_id']; job['state'] = 'photo_ready'
        elif item['status'] == 3 or item['audit_status'] == 3:
            job['state'] = 'failed'; job['error'] = str(item.get('reason','照片处理失败'))[:300]
    elif state in ('new', 'photo_ready', 'video_model_ready'):
        validate_voice(c, team, job)
        model = api(c, '/member/digital_person/model/info', {'id':job['avatar_id']})['item']
        if model['team_id'] != team['team_id'] or model['status'] != 2 or model['audit_status'] != 2:
            raise CheckError('形象未就绪或不属于当前团队')
        voice = api(c, '/member/lib_effect/tts_sys/info', {'id':job['voice_id'], 'type':1})
        if voice['id'] != job['voice_id'] or not voice['code']:
            raise CheckError('音色信息不完整')
        tts = dict(source_type=1, platform_id=voice['platform_id'], tts_id=voice['id'],
                   code=voice['code'], params=voice['params'], text=job['text'],
                   language_switch=1, language='zh', speed=job.get('speed',1)*50, volume=50,
                   has_segment=False, remove_silence=0, remove_silence_weight=0.5,
                   subtitles_switch=0, subtitles_correct=0)
        data = dict(tid=current['tid'], text=job['text'], tts=tts)
        job['state'] = 'tts_submitting'; save(path, job)
        result = api(c, '/member/task/open_cap_task/create',
                     {'task_type':1006,'data':data,'order_id':job['order_id']}, 'POST')
        job['tts_create'] = result
        job['state'] = 'tts_waiting'
    elif state == 'tts_waiting':
        create = job['tts_create']
        no = create.get('task_no') or (create.get('item') or {}).get('task_no')
        if not no: raise CheckError('配音提交响应缺少task_no，需核对已保存结果')
        result = api(c, '/member/task/open_cap_task/info', {'task_no':no})
        job['tts_info'] = result
        item = result['item']
        if item['status'] == 2:
            job['tts_result'] = json.loads(item['result']) if isinstance(item['result'],str) else item['result']
            job['state'] = 'audio_ready'
        elif item['status'] in [3,4,5,999]:
            job['state'] = 'failed'; job['error'] = str(item.get('reason','配音失败'))[:300]
    elif state == 'audio_ready':
        obj = job['tts_result']['object']
        if not obj.get('oid') or not obj.get('duration'):
            raise CheckError('配音结果缺少音频或时长')
        # open_cap_task object.duration is milliseconds; video/compose bills seconds.
        duration_ms = obj['duration']
        if isinstance(duration_ms, bool) or not isinstance(duration_ms, (int, float)) or not math.isfinite(duration_ms) or duration_ms <= 0:
            raise CheckError('配音时长无效，未提交合成')
        model = api(c, '/member/digital_person/model/info', {'id':job['avatar_id']})['item']
        if model['team_id'] != team['team_id'] or model['status'] != 2 or model['audit_status'] != 2:
            raise CheckError('形象未就绪或不属于当前团队')
        job['compose_duration_seconds'] = duration_ms / 1000
        job['audio_url'] = 'https://api.superdir.cn/oss/object/' + obj['oid']
        job['state'] = 'compose_submitting'; save(path, job)
        result = api(c, '/member/digital_person/video/compose',
                     {'url':job['audio_url'], 'duration':job['compose_duration_seconds'], 'model_id':job['avatar_id']}, 'POST')
        job['compose_create'] = result
        job['compose_id'] = result.get('id') or (result.get('item') or {}).get('id')
        job['state'] = 'composing'
    elif state == 'composing':
        result = api(c,'/member/digital_person/video/info',{'id':job['compose_id']})
        job['video_info'] = result
        item = result.get('items') or result.get('item')
        if item['status'] == 2:
            job['video_url'] = item['url']; job['state'] = 'video_ready'
        elif item['status'] == 3:
            job['state'] = 'failed'; job['error'] = str(item.get('reason','合成失败'))[:300]
    save(path, job)
    return job


def main():
    p=argparse.ArgumentParser();p.add_argument('job');args=p.parse_args()
    path=Path(args.job)
    try:
        with path.with_suffix('.lock').open('w') as lock:
            exclusive(lock)
            job=advance(path)
        print(json.dumps(job,ensure_ascii=False))
    except BusinessError as exc:
        job=json.loads(path.read_text())
        if job['state'] in ('new','tts_submitting','compose_submitting', 'photo_submitting', 'video_model_submitting'):
            job['state']='failed';job['error']=str(exc);save(path,job)
        print(json.dumps({'error':str(exc)},ensure_ascii=False));return 1
    except (CheckError, OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        message=str(exc) if isinstance(exc,CheckError) else '生成结果结构或本机媒体处理失败'
        print(json.dumps({'error':message},ensure_ascii=False));return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
