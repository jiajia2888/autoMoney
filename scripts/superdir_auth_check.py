"""Read-only Superdir authentication check for the explicitly authorized local app.

Never imports the reference scripts, copies a token, or submits a billable task.
"""
import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

def default_profile():
    """Electron userData of the installed 超级编导 app (macOS / Windows %APPDATA%)."""
    if os.environ.get('SUPERDIR_PROFILE'):
        return Path(os.environ['SUPERDIR_PROFILE'])
    if sys.platform == 'win32':
        base = Path(os.environ.get('APPDATA') or Path.home() / 'AppData/Roaming')
    else:
        base = Path.home() / 'Library/Application Support'
    return base / '超级编导/Partitions/view/Local Storage/leveldb'


PROFILE = default_profile()
READ_PATHS = {
    '/member/team/list',
    '/member/digital_person/group/list_count',
    '/member/digital_person/voice_cloning/list',
    '/member/digital_person/model/page',
}
MESSAGES = {4011: '缺少登录凭证', 4012: '登录凭证无效', 4017: '账号已在别处登录'}


class CheckError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward an application's session token to a redirected host.
        return None


class Client:
    def __init__(self, token=None, opener=None):
        self._token = token
        self._opener = opener or urllib.request.build_opener(NoRedirect()).open

    def get(self, path, params=None):
        if path not in READ_PATHS:
            raise CheckError('只允许核验及资源列表的只读接口')
        url = 'https://api.superdir.cn' + path
        if params:
            url += '?' + urllib.parse.urlencode(params)
        headers = {'version': '1.9.81', 'Content-Type': 'application/json'}
        if self._token:
            headers['token'] = self._token
        req = urllib.request.Request(url, headers=headers, method='GET')
        try:
            with self._opener(req, timeout=15) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                status = response.status
        except urllib.error.HTTPError as exc:
            # Do not expose arbitrary response text or request credentials.
            raise CheckError('远端HTTP错误：' + str(exc.code)) from None
        except Exception:
            raise CheckError('远端网络失败或超时') from None
        if len(raw) > 2 * 1024 * 1024:
            raise CheckError('远端响应超出限制')
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            raise CheckError('远端返回无效JSON') from None
        if not isinstance(body, dict) or type(body.get('code')) is not int:
            raise CheckError('远端响应缺少有效业务状态')
        return status, body

    def data(self, path, params=None):
        _, body = self.get(path, params)
        code = body['code']
        if code != 0:
            raise CheckError(MESSAGES.get(code, '远端业务请求失败') + '（code=' + str(code) + '）')
        return body.get('data')


def rows(data):
    result = data.get('items') if isinstance(data, dict) else data
    if not isinstance(result, list) or any(not isinstance(item, dict) for item in result):
        raise CheckError('远端列表结构不完整')
    return result


def candidates(profile=PROFILE):
    """Inspect only this application's local storage; JWT expiry is only a hint.

    Local storage may contain superseded tokens. Every candidate must pass a real
    server request; an unexpired JWT does not prove a usable session.
    """
    found = {}
    if not profile.is_dir():
        raise CheckError('未找到本机超级编导的指定会话目录')
    for path in profile.iterdir():
        if path.is_symlink() or path.suffix not in ('.ldb', '.log') or not path.is_file():
            continue
        stat = path.stat()
        if stat.st_size > 30_000_000:
            continue
        for match in re.finditer(rb'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}', path.read_bytes()):
            token = match.group().decode('ascii')
            try:
                segment = token.split('.')[1]
                claims = json.loads(base64.urlsafe_b64decode(segment + '=' * (-len(segment) % 4)))
                expiry = float(claims.get('exp', 0))
                if expiry > time.time():
                    found[token] = max(found.get(token, 0), stat.st_mtime)
            except (ValueError, TypeError, AttributeError):
                continue
    return [token for token, _ in sorted(found.items(), key=lambda pair: pair[1], reverse=True)][:8]


def connect(tokens, expected_team, factory=Client):
    rejected = []
    for token in tokens:
        client = factory(token)
        status, body = client.get('/member/team/list')
        code = body['code']
        if code in MESSAGES:
            rejected.append({'http': status, 'code': code})
            continue
        if code != 0:
            # Network/unknown permission errors must not be called expired login.
            raise CheckError('团队核验业务失败（code=' + str(code) + '）')
        teams = rows(body.get('data'))
        matched = [team for team in teams if str(team.get('team_no')) == str(expected_team)]
        if not matched:
            rejected.append({'http': status, 'code': 0, 'expected_team_present': False})
            continue
        return client, matched[0], rejected
    raise CheckError('未找到属于目标团队的有效本机会话；请检查超级编导当前登录账号')


def paged(client, path):
    result = []
    seen = set()
    for page in range(1, 21):
        data = client.data(path, {'page': page, 'page_size': 100})
        items = rows(data)
        if not items:
            return result
        new = [item for item in items if item.get('id') is not None and item['id'] not in seen]
        if len(new) != len(items):
            raise CheckError('远端分页出现重复或缺失ID，未返回不完整列表')
        result.extend(new)
        seen.update(item['id'] for item in new)
        total = data.get('total') if isinstance(data, dict) else None
        if isinstance(total, int) and total >= 0:
            if len(result) >= total:
                return result
        elif len(items) < 100:
            return result
        time.sleep(0.1)
    raise CheckError('资源超过20页上限，未返回不完整列表')


def verify_resource_teams(team, items):
    # team/list.id identifies membership; it is NOT the business team_id.
    if team.get('team_id') is None:
        raise CheckError('团队响应缺少业务team_id，停止绑定资源')
    for item in items:
        if item.get('team_id') is not None and str(item['team_id']) != str(team['team_id']):
            raise CheckError('资源所属团队与核验团队不一致，停止使用')


def catalog_payload(team, groups, voices, models, ip_name, checks=None, rejected=None):
    group_ids = {item['id'] for item in groups if ip_name in str(item.get('name', ''))}
    voice_fields = ('id', 'name', 'status', 'voice_model', 'demo_url', 'team_id')
    return {
        'authenticated': True, 'team_no': team.get('team_no'), 'team_id': team.get('team_id'),
        'auth_checks': checks or [], 'rejected_local_candidates': rejected or [],
        'group_count': len(groups), 'voice_count': len(voices), 'model_count': len(models),
        'ip_groups': [{key: item.get(key) for key in ('id', 'name', 'model_count')} for item in groups if item.get('id') in group_ids],
        # Voices belong to the verified team, not to a digital-person group or an
        # IP-name convention. Return the complete team catalog so each local IP
        # can explicitly choose its own voice.
        'voices': [{key: item.get(key) for key in voice_fields} for item in voices],
        'voice_name_matches': [{key: item.get(key) for key in voice_fields} for item in voices if ip_name in str(item.get('name', ''))],
        'ip_models': [{key: item.get(key) for key in ('id', 'name', 'group_id', 'type', 'status', 'audit_status', 'avatar', 'preview_url')} for item in models if item.get('group_id') in group_ids],
        'note': '声音来自已核验团队的完整列表；名称匹配仅供诊断。未上传、未生成、未扣费。'
    }


def session_check(expected_team):
    # Keepalive needs only current authorization and the expected business team.
    # Full catalog and negative authorization tests belong to explicit sync.
    _, team, _ = connect(candidates(), expected_team)
    if not team.get('team_id'):
        raise CheckError('团队响应缺少业务team_id，尚未确认连接')
    return {'authenticated': True, 'team_no': team['team_no'], 'team_id': team['team_id']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--team-no', required=True, help='核对用户指定团队，不自动选择其他团队')
    parser.add_argument('--ip', default='达总')
    parser.add_argument('--session-only', action='store_true', help='仅核验登录与团队，不读取资源目录')
    args = parser.parse_args()
    authenticated = False
    try:
        if args.session_only:
            print(json.dumps(session_check(args.team_no), ensure_ascii=False))
            return 0
        checks = []
        for label, token in [('missing', None), ('invalid', 'invalid-auth-test')]:
            status, body = Client(token).get('/member/team/list')
            expected = 4011 if token is None else 4012
            if body['code'] != expected:
                raise CheckError('鉴权反向测试未得到预期拒绝：' + label)
            checks.append({'case': label, 'http': status, 'code': body['code']})
        client, team, rejected = connect(candidates(), args.team_no)
        authenticated = True
        groups = rows(client.data('/member/digital_person/group/list_count', {'type': 1}))
        voices = paged(client, '/member/digital_person/voice_cloning/list')
        models = paged(client, '/member/digital_person/model/page')
        verify_resource_teams(team, voices + models)
        print(json.dumps(catalog_payload(team, groups, voices, models, args.ip, checks, rejected), ensure_ascii=False, indent=2))
    except (CheckError, OSError) as exc:
        # OSError text can include filesystem details; keep the error bounded.
        print(json.dumps({'ok': False, 'authenticated': authenticated, 'error': str(exc) if isinstance(exc, CheckError) else '读取指定应用会话失败'}, ensure_ascii=False))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
