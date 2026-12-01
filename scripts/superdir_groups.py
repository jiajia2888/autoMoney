"""Resolve/create a team group once, reconciling uncertain writes by read-back."""
import hashlib
import json
import os
from pathlib import Path
from filelock import exclusive
from superdir_auth_check import CheckError


def ensure_group(client, team_id, name, directory, api):
    name = name.strip()
    if not name:
        raise CheckError('IP名称不能为空')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f'{team_id}:{name}'.encode()).hexdigest()
    marker = directory / (key + '.json')
    with (directory / (key + '.lock')).open('a+b') as lock:
        exclusive(lock)
        def lookup():
            groups = client.data('/member/digital_person/group/list_count', {'type': 1})['items']
            matches = [g for g in groups if g.get('name') == name]
            if len(matches) > 1:
                raise CheckError('超级编导存在多个同名IP分组，请先合并或重命名')
            if matches:
                group_id = matches[0].get('id')
                if not isinstance(group_id, int) or group_id <= 0:
                    raise CheckError('超级编导返回的IP分组身份无效')
                return group_id
        found = lookup()
        if found:
            return found
        if marker.exists():
            raise CheckError('IP分组创建结果待核对，暂未查到分组；已停止重复创建')
        # Persist before the write; timeout/crash must not create duplicates later.
        with marker.open('x', encoding='utf-8') as out:
            json.dump({'team_id': team_id, 'name': name, 'state': 'submitting'}, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        api(client, '/member/digital_person/group/create', {'name': name}, 'POST')
        found = lookup()
        if not found:
            raise CheckError('IP分组已提交，等待超级编导列表确认；不会重复创建')
        return found
