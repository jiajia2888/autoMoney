"""Create one Superdir cloned voice from a bounded local audio/video sample.

The authorized Superdir session is read from the existing desktop application.
Credentials stay in process memory and are never written to the job state.
"""
import argparse
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from superdir_auth_check import candidates, connect, CheckError
from superdir_photo import upload


GET = {'/member/team/current', '/member/digital_person/voice_cloning/get'}
POST = {'/member/oss/object/v2/upload_param', '/open/upload/callback',
        '/member/digital_person/voice_cloning/create'}


class BusinessError(CheckError):
    pass


def save_state(path, job, **updates):
    job.update(updates, updated_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    temp = path.with_suffix('.tmp')
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as out:
        json.dump(job, out, ensure_ascii=False, indent=2)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)


def api(client, path, params=None, method='GET'):
    if path not in (GET if method == 'GET' else POST):
        raise CheckError('接口不在声音克隆白名单')
    url = 'https://api.superdir.cn' + path
    data = None
    if method == 'GET' and params:
        url += '?' + urllib.parse.urlencode(params)
    elif method == 'POST':
        data = json.dumps(params, ensure_ascii=False).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={
        'token': client._token, 'version': '1.9.81', 'Content-Type': 'application/json'})
    try:
        with client._opener(request, timeout=60) as response:
            raw = response.read(2_000_001)
    except Exception:
        raise CheckError('远端网络或响应失败；写请求可能已受理，请勿重复提交') from None
    if len(raw) > 2_000_000:
        raise CheckError('远端响应超出限制')
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise CheckError('远端返回无效JSON') from None
    if type(body.get('code')) is not int or body['code'] != 0:
        raise BusinessError('超级编导业务请求未通过（code=' + str(body.get('code')) + '）')
    return body.get('data')


def prepare(source, target):
    if not source.is_file() or source.is_symlink() or source.stat().st_size <= 0 or source.stat().st_size > 500 * 1024 * 1024:
        raise CheckError('声音素材不存在、为空或超过500MB')
    try:
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(source)],
                               capture_output=True, timeout=45)
        info = json.loads(probe.stdout) if probe.returncode == 0 else {}
        duration = float((info.get('format') or {}).get('duration', 0))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        raise CheckError('无法读取声音素材') from None
    if not any(item.get('codec_type') == 'audio' for item in info.get('streams', [])):
        raise CheckError('上传文件没有可提取的音轨')
    if duration < 10:
        raise CheckError('声音样本至少需要10秒')
    clip = min(duration, 15)
    command = ['ffmpeg', '-y', '-v', 'error', '-xerror', '-i', str(source), '-t', str(clip),
               '-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', str(target)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired):
        raise CheckError('声音提取失败') from None
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        raise CheckError('声音提取失败，请换用清晰、无背景音乐的人声素材')
    return {'source_seconds': round(duration, 3), 'training_seconds': round(clip, 3)}


def run(source, state_path, team_no, name, job_id, sleep=time.sleep):
    state = json.loads(state_path.read_text(encoding='utf-8'))
    if state.get('id') != job_id or str(state.get('team_no')) != str(team_no):
        raise CheckError('声音克隆任务归属不符')
    prepared = state_path.parent / 'training.mp3'
    save_state(state_path, state, state='preparing', error='')
    state['preparation'] = prepare(source, prepared)
    client, team, _ = connect(candidates(), team_no)
    save_state(state_path, state, state='uploading')
    oid = upload(client, prepared, api, is_tmp=False)
    state['source_oid'] = oid
    save_state(state_path, state, state='submitting')
    created = api(client, '/member/digital_person/voice_cloning/create',
                  {'name': name, 'oid': oid, 'voice_model': 37}, 'POST')
    remote_id = created.get('id') if isinstance(created, dict) else None
    if not remote_id and isinstance(created, dict):
        remote_id = (created.get('item') or {}).get('id')
    if not isinstance(remote_id, int) or remote_id <= 0:
        raise CheckError('克隆已提交但没有返回声音ID，请在超级编导中核对')
    save_state(state_path, state, state='training', remote_id=remote_id)
    for _ in range(120):
        data = api(client, '/member/digital_person/voice_cloning/get', {'id': remote_id})
        item = (data.get('item') or data) if isinstance(data, dict) else {}
        if item.get('id') != remote_id:
            raise CheckError('克隆状态返回了其他声音')
        if item.get('team_id') is not None and str(item['team_id']) != str(team.get('team_id')):
            raise CheckError('克隆声音所属团队不符')
        if item.get('status') == 2:
            save_state(state_path, state, state='success', remote_id=remote_id)
            return state
        if item.get('status') == 3:
            save_state(state_path, state, state='failed', remote_id=remote_id,
                       error='超级编导声音克隆失败')
            return state
        sleep(5)
    save_state(state_path, state, state='unknown', remote_id=remote_id,
               error='克隆已提交但训练超过10分钟，请稍后重新同步声音；系统不会重复提交')
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--state', required=True)
    parser.add_argument('--team-no', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--job-id', required=True)
    args = parser.parse_args()
    state_path = Path(args.state).resolve()
    source = Path(args.source).resolve()
    if source.parent != state_path.parent:
        return 1
    try:
        run(source, state_path, args.team_no, args.name, args.job_id)
        return 0
    except (CheckError, OSError, ValueError) as exc:
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
            current = state.get('state')
            if current == 'submitting':
                save_state(state_path, state, state='unknown', error='克隆提交结果待核对，系统不会自动重复提交')
            elif state.get('remote_id'):
                save_state(state_path, state, state='unknown', error='克隆已提交但状态查询中断，请稍后同步声音；系统不会重复提交')
            else:
                save_state(state_path, state, state='failed', error=str(exc)[:300])
        except Exception:
            pass
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
