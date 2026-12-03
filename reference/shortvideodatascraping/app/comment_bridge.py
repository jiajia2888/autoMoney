"""Authenticated persistent native-comment API; no UI automation or auto deletion."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import time
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware


# A background WeChat WebView can batch its JavaScript timers once per minute.
# Match the collection bridge's 90-second application heartbeat window.
PAGE_HEARTBEAT_TIMEOUT = 90


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    object_id: str = Field(pattern=r'^\d{1,30}$')
    nonce_id: str = Field(min_length=1, max_length=1000)
    content: str = Field(min_length=1, max_length=1000)
    reply_comment_id: str = Field(default='', pattern=r'^\d{0,30}$')
    expected_description: str = Field(default='', max_length=10000)
    expected_author_id: str = Field(default='', max_length=250)

    @field_validator('content')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('评论不能为空')
        return value


class PublishInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    preview_id: str = Field(min_length=20, max_length=100)
    commit: bool = False


class Journal:
    def __init__(self, directory: Path, encryption: Fernet):
        directory.mkdir(parents=True, exist_ok=True)
        self.path, self.encryption = directory / 'operations.sqlite3', encryption
        with self.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS previews (id TEXT PRIMARY KEY, payload BLOB NOT NULL, expires REAL NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, preview_id TEXT UNIQUE NOT NULL, payload_hash TEXT NOT NULL, state TEXT NOT NULL, result BLOB, created REAL NOT NULL)')

    def connection(self):
        return sqlite3.connect(self.path, timeout=10)

    def encode(self, value):
        return self.encryption.encrypt(json.dumps(value, ensure_ascii=False, sort_keys=True).encode())

    def decode(self, value):
        return json.loads(self.encryption.decrypt(value))

    def save_preview(self, value):
        identity = secrets.token_urlsafe(24)
        with self.connection() as db:
            db.execute('INSERT INTO previews VALUES (?,?,?)', (identity, self.encode(value), time.time() + 300))
        return identity

    def preview(self, identity):
        with self.connection() as db:
            row = db.execute('SELECT payload,expires FROM previews WHERE id=?', (identity,)).fetchone()
        if not row or row[1] < time.time():
            raise HTTPException(409, '预览不存在或已过期，请重新预览')
        return self.decode(row[0])

    def get(self, identity):
        with self.connection() as db:
            row = db.execute('SELECT state,result FROM operations WHERE id=?', (identity,)).fetchone()
        if not row:
            raise HTTPException(404, '请求不存在')
        return {'request_id': identity, 'state': row[0], **(self.decode(row[1]) if row[1] else {'error': '请求可能已发送；禁止自动重发，请回读核对'})}

    def begin(self, identity, preview_id, payload):
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.connection() as db:
            try:
                db.execute('INSERT INTO operations VALUES (?,?,?,?,?,?)', (identity, preview_id, digest, 'unknown', None, time.time()))
                return True
            except sqlite3.IntegrityError:
                row = db.execute('SELECT preview_id,payload_hash FROM operations WHERE id=?', (identity,)).fetchone()
                if not row or row != (preview_id, digest):
                    raise HTTPException(409, '请求 ID 或预览已用于其他发布，未再次发送')
                return False

    def finish(self, identity, result):
        with self.connection() as db:
            db.execute('UPDATE operations SET state=?,result=? WHERE id=?', (result['state'], self.encode(result), identity))


class NativeTransport:
    def __init__(self):
        self.clients = {}
        self.pending = {}
        self.lock = asyncio.Lock()

    def ready(self):
        cutoff = time.monotonic() - PAGE_HEARTBEAT_TIMEOUT
        return [ws for ws, status in self.clients.items() if status['ready'] and status['seen'] > cutoff]

    async def call(self, action, body, identity=None):
        clients = self.ready()
        if len(clients) != 1:
            raise HTTPException(503, '请保留一个已就绪的视频号页面；当前就绪页面数：' + str(len(clients)))
        ws = clients[0]
        identity = identity or str(uuid4())
        future = asyncio.get_running_loop().create_future()
        self.pending[identity] = (ws, future)
        try:
            await ws.send_json({'id': identity, 'action': action, 'body': body})
            return await asyncio.wait_for(future, timeout=65)
        finally:
            self.pending.pop(identity, None)


def create_app(token: str, directory: Path, encryption: Fernet, transport=None, pairing_token=None):
    if not token:
        raise ValueError('Comment bridge requires a node token')
    journal = Journal(Path(directory), encryption)
    native = transport or NativeTransport()
    pairing = pairing_token or token
    app = FastAPI(title='视频号原生评论桥接', version='1.0.0')
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])
    app.state.journal, app.state.native = journal, native

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exception):
        return JSONResponse({'detail': [{'loc': list(e['loc']), 'msg': e['msg'], 'type': e['type']} for e in exception.errors()]}, status_code=422)

    @app.middleware('http')
    async def authorize(request: Request, call_next):
        if not hmac.compare_digest(request.headers.get('X-Local-Auth', '').encode(), token.encode()):
            return JSONResponse({'detail': '节点令牌不匹配'}, status_code=401)
        if request.headers.get('origin'):
            return JSONResponse({'detail': '评论接口不接受浏览器跨站调用'}, status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/api/channels/comment/status')
    async def status():
        return {'version': 1, 'connected_clients': len(getattr(native, 'clients', {})), 'ready_clients': len(native.ready()),
                'heartbeat_timeout_seconds': PAGE_HEARTBEAT_TIMEOUT, 'transport': 'wechat-native', 'auto_delete': False}

    @app.post('/api/channels/comment/preview')
    async def preview(body: PreviewInput):
        async with native.lock:
            try:
                result = await native.call('preview', body.model_dump())
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(502, '微信预览失败，请检查页面连接') from exc
            if result.get('state') != 'preview':
                raise HTTPException(409, result.get('error', '评论预览失败'))
            identity = journal.save_preview({'body': body.model_dump(), 'preview': result})
            return {'preview_id': identity, 'expires_in_seconds': 300, **result}

    @app.post('/api/channels/comment/publish')
    async def publish(body: PublishInput):
        if body.commit is not True:
            raise HTTPException(422, '发布需要 commit=true')
        identity = str(body.request_id)
        # Repeated requests can retrieve the durable result after preview expiry.
        with journal.connection() as db:
            old = db.execute('SELECT preview_id FROM operations WHERE id=?', (identity,)).fetchone()
        if old:
            if old[0] != body.preview_id:
                raise HTTPException(409, '请求 ID 已绑定其他预览')
            return journal.get(identity)
        plan = journal.preview(body.preview_id)
        async with native.lock:
            if len(native.ready()) != 1:
                raise HTTPException(503, '需要唯一且就绪的视频号页面')
            if not journal.begin(identity, body.preview_id, plan):
                return journal.get(identity)
            preview = plan['preview']
            payload = {**plan['body'], 'commit': True,
                       'expected_description': preview['target']['description'],
                       'expected_author_id': preview['target']['author_id'],
                       'identity_username': preview['identity']['username'],
                       'identity_role_type': preview['identity']['role_type']}
            try:
                result = await native.call('publish', payload, identity)
                if result.get('state') not in ('submitted', 'rejected', 'unknown'):
                    result = {'state': 'unknown', 'error': '无法识别发布响应，请回读核对'}
                if result['state'] == 'submitted' and not result.get('comment_id'):
                    result = {'state': 'unknown', 'error': '发布响应缺少评论 ID，请回读核对'}
            except Exception:
                result = {'state': 'unknown', 'error': '调用中断或超时；禁止自动重发，请回读核对'}
            journal.finish(identity, result)
            return journal.get(identity)

    @app.get('/api/channels/comment/requests/{request_id}')
    async def request_result(request_id: UUID):
        return journal.get(str(request_id))

    @app.websocket('/ws/comments')
    async def comments_socket(ws: WebSocket):
        # This connection comes from the injected official video-channel page.
        if ws.headers.get('origin') not in ('https://channels.weixin.qq.com',):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            hello = await asyncio.wait_for(ws.receive_json(), timeout=5)
            if hello.get('type') != 'hello' or not hmac.compare_digest(str(hello.get('token', '')).encode(), pairing.encode()) or hello.get('version') != 1:
                await ws.close(code=1008)
                return
            native.clients[ws] = {'ready': hello.get('ready') is True, 'seen': time.monotonic()}
            while True:
                message = await ws.receive_json()
                if message.get('type') == 'heartbeat':
                    native.clients[ws] = {'ready': message.get('ready') is True, 'seen': time.monotonic()}
                elif message.get('type') == 'result':
                    pending = native.pending.get(message.get('id'))
                    if pending and pending[0] is ws and not pending[1].done() and isinstance(message.get('result'), dict):
                        pending[1].set_result(message['result'])
        except (WebSocketDisconnect, TimeoutError, ValueError):
            pass
        finally:
            native.clients.pop(ws, None)
            for owner, future in list(native.pending.values()):
                if owner is ws and not future.done():
                    future.set_exception(ConnectionError('WeChat page disconnected'))

    return app
