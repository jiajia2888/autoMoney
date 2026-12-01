"""Prepare the selected photo and upload it with short-lived, memory-only TOS credentials."""
import hashlib
from pathlib import Path
import urllib.parse
from PIL import Image, ImageOps
from superdir_auth_check import CheckError


def prepare(source, target):
    with Image.open(source) as original:
        im = ImageOps.exif_transpose(original).convert('RGB')
        # Keep face and hands intact. Fit the entire selected image into 9:16.
        fitted = ImageOps.contain(im, (1080, 1920), Image.Resampling.LANCZOS)
        color = im.getpixel((0, 0))
        frame = Image.new('RGB', (1080, 1920), color)
        frame.paste(fitted, ((1080-fitted.width)//2, (1920-fitted.height)//2))
        frame.save(target, 'PNG')
    return hashlib.sha256(Path(source).read_bytes()).hexdigest()


def upload_cause(exc):
    """Short reason for a failed TOS upload. Never echoes the exception text:
    it can carry signed URLs or temporary credentials."""
    status = getattr(exc, 'status_code', None)
    if isinstance(status, int) and status:
        code = str(getattr(exc, 'code', '') or '')
        return f'存储服务返回 HTTP {status}' + (f' {code}' if code.isascii() and code.replace('_', '').isalnum() else '')
    seen, text = set(), ''
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        text += type(exc).__name__.lower() + ' '
        cause = getattr(exc, 'cause', None)
        exc = cause if isinstance(cause, BaseException) else (exc.__cause__ or exc.__context__)
    if 'timeout' in text:
        return '连接超时'
    if 'ssl' in text:
        return 'TLS 握手失败'
    if 'connection' in text or 'gaierror' in text or 'oserror' in text:
        return '网络连接失败'
    return '上传异常'


def upload(client, path, api, is_tmp=False):
    import tos
    raw = path.read_bytes()
    digest = hashlib.md5(raw).hexdigest()
    suffix = path.suffix.lower()
    content_types = {'.mp4':'video/mp4', '.png':'image/png', '.mp3':'audio/mpeg'}
    if suffix not in content_types:
        raise CheckError('素材格式不支持上传')
    content_type = content_types[suffix]
    params = api(client, '/member/oss/object/v2/upload_param',
                 {'name':digest+suffix,'md5_hash':digest,'is_tmp':is_tmp,
                  'inner':'0','region':'tos-beijing-06','ignore_minio':True}, 'POST')['item']
    if params['platform'] != 3 or not params['endpoint'].endswith('.volces.com'):
        raise CheckError('素材上传返回不支持的存储平台')
    # Never save or print temporary AK/SK/security_token or signed callback bodies.
    sdk = tos.TosClientV2(params['access_key_id'], params['secret_access_key'],
                         endpoint='https://'+params['endpoint'],region=params['region_id'],
                         security_token=params['session_token'],max_retry_count=1,
                         request_timeout=60, socket_timeout=60)
    session = None
    completed = False
    try:
        session = sdk.create_multipart_upload(params['bucket'], params['object_key'],content_type=content_type)
        part = sdk.upload_part(params['bucket'],params['object_key'],session.upload_id,1,content=raw)
        sdk.complete_multipart_upload(params['bucket'],params['object_key'],session.upload_id,
            parts=[tos.models2.UploadedPart(part_number=1,etag=part.etag)])
        completed = True
    except Exception as exc:
        if session is not None and not completed:
            try:
                sdk.abort_multipart_upload(params['bucket'], params['object_key'], session.upload_id)
            except Exception:
                pass
        raise CheckError(f'素材直传失败（{upload_cause(exc)}），未提交远端任务，可重试') from None
    finally:
        sdk.close()
    result = api(client, '/open/upload/callback',
                 {'body':params['body']+'&object='+urllib.parse.quote(params['object_key'],safe='')},'POST')
    oid=result.get('oid') or result.get('object_oid') or (result.get('item') or {}).get('oid')
    if not oid: raise CheckError('素材上传回调未返回OID')
    return oid
