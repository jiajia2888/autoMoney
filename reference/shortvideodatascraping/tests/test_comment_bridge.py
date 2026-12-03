import asyncio
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from app.comment_bridge import create_app, Journal, NativeTransport


def test_background_page_heartbeat_can_arrive_once_per_minute(monkeypatch):
    import app.comment_bridge as bridge

    transport = NativeTransport()
    monkeypatch.setattr(bridge.time, 'monotonic', lambda: 200)
    transport.clients = {
        'background-page': {'ready': True, 'seen': 140},
        'stale-page': {'ready': True, 'seen': 109},
        'unready-page': {'ready': False, 'seen': 199},
    }
    assert transport.ready() == ['background-page']
from scripts.build_comment_bridge import extend_asset


class Native:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.calls = []
        self.error = False
        self.count = 1

    def ready(self):
        return [object()] * self.count

    async def call(self, action, body, identity=None):
        self.calls.append((action, body, identity))
        if self.error:
            raise ConnectionError('private-transport-context')
        if action == 'preview':
            return {'state': 'preview', 'identity': {'username': 'me@finder', 'nickname': '测试身份', 'role_type': 1},
                    'target': {'object_id': body['object_id'], 'description': '目标文案', 'author_id': 'author@finder', 'author': '作者'},
                    'content': body['content'], 'reply_comment_id': body['reply_comment_id']}
        return {'state': 'submitted', 'comment_id': '12345678901234567890', 'content': body['content']}


@pytest.fixture
def comments(tmp_path):
    native = Native()
    app = create_app('node-secret', tmp_path, Fernet(Fernet.generate_key()), native)
    with TestClient(app, headers={'X-Local-Auth': 'node-secret'}) as client:
        yield app, client, native


def plan(client, **changes):
    response = client.post('/api/channels/comment/preview', json={
        'object_id': '12345', 'nonce_id': 'nonce', 'content': '一条保留的评论', **changes})
    assert response.status_code == 200, response.text
    return response.json()['preview_id']


def publish(client, preview, identity=None):
    return client.post('/api/channels/comment/publish', json={
        'preview_id': preview, 'request_id': identity or str(uuid4()), 'commit': True})


def test_auth_origin_and_preview_never_publish(comments):
    app, client, native = comments
    assert client.get('/api/channels/comment/status', headers={'X-Local-Auth': 'wrong'}).status_code == 401
    assert client.get('/api/channels/comment/status', headers={'Origin': 'https://untrusted.test'}).status_code == 403
    plan(client)
    assert [x[0] for x in native.calls] == ['preview']
    assert client.get('/api/channels/comment/status').json()['auto_delete'] is False


def test_one_publish_persists_and_duplicate_returns_same_result(comments):
    app, client, native = comments
    preview = plan(client)
    identity = str(uuid4())
    first = publish(client, preview, identity)
    assert first.status_code == 200 and first.json()['state'] == 'submitted'
    assert first.json()['comment_id'] == '12345678901234567890'
    assert publish(client, preview, identity).json() == first.json()
    assert [x[0] for x in native.calls] == ['preview', 'publish']
    assert native.calls[-1][1]['expected_author_id'] == 'author@finder'
    assert native.calls[-1][1]['identity_username'] == 'me@finder'
    # A different request ID cannot reuse a consumed preview to post twice.
    assert publish(client, preview).status_code == 409
    assert client.get('/api/channels/comment/requests/' + identity).json() == first.json()


def test_disconnect_is_unknown_and_never_retried(comments):
    app, client, native = comments
    preview = plan(client)
    native.error = True
    identity = str(uuid4())
    result = publish(client, preview, identity)
    assert result.json()['state'] == 'unknown'
    assert 'private-transport-context' not in result.text
    assert publish(client, preview, identity).json() == result.json()
    assert len(native.calls) == 2


def test_persisted_uncertain_write_survives_restart(tmp_path):
    encryption = Fernet(Fernet.generate_key())
    journal = Journal(tmp_path, encryption)
    identity = str(uuid4())
    assert journal.begin(identity, 'preview', {'content': '保密文案'})
    reloaded = Journal(tmp_path, encryption)
    assert reloaded.get(identity)['state'] == 'unknown'
    assert not reloaded.begin(identity, 'preview', {'content': '保密文案'})
    assert '保密文案'.encode() not in journal.path.read_bytes()


def test_reply_forwarding_and_explicit_commit(comments):
    app, client, native = comments
    preview = plan(client, reply_comment_id='9988')
    response = client.post('/api/channels/comment/publish', json={'preview_id': preview, 'request_id': str(uuid4())})
    assert response.status_code == 422
    assert publish(client, preview).status_code == 200
    assert native.calls[-1][1]['reply_comment_id'] == '9988'
    assert all(x[0] != 'delete' for x in native.calls)


def test_id_cannot_change_preview_and_multiple_pages_block(comments):
    app, client, native = comments
    one, two = plan(client), plan(client)
    identity = str(uuid4())
    assert publish(client, one, identity).status_code == 200
    assert publish(client, two, identity).status_code == 409
    native.count = 2
    assert publish(client, two).status_code == 503
    assert len([x for x in native.calls if x[0] == 'publish']) == 1


def test_asset_extension_preserves_size_and_reader():
    original = b'window.__wx_api_client = { reader: true };\n' + b'// padding resource capacity\n' * 50
    modified = extend_asset(original, 'window.commentBridge = true;')
    assert len(modified) == len(original)
    assert b'reader: true' in modified and b'window.commentBridge = true;' in modified
    with pytest.raises(ValueError):
        extend_asset(original, 'x' * len(original))


def test_http_to_authenticated_websocket_end_to_end(tmp_path):
    app = create_app('secret', tmp_path, Fernet(Fernet.generate_key()))
    headers = {'X-Local-Auth': 'secret'}
    with TestClient(app, headers=headers) as client, client.websocket_connect('/ws/comments', headers={'Origin': 'https://channels.weixin.qq.com'}) as ws:
        ws.send_json({'type': 'hello', 'token': 'secret', 'version': 1, 'ready': True})
        with ThreadPoolExecutor() as pool:
            request = pool.submit(client.post, '/api/channels/comment/preview', json={'object_id': '12345', 'nonce_id': 'n', 'content': '评论'})
            message = ws.receive_json()
            assert message['action'] == 'preview'
            ws.send_json({'type': 'result', 'id': message['id'], 'result': {
                'state': 'preview', 'identity': {'username': 'me', 'role_type': 1},
                'target': {'description': '目标', 'author_id': 'author'}, 'content': '评论'}})
            preview = request.result(timeout=5).json()['preview_id']
            identity = str(uuid4())
            request = pool.submit(publish, client, preview, identity)
            message = ws.receive_json()
            assert message['action'] == 'publish' and message['id'] == identity
            assert message['body']['content'] == '评论'
            ws.send_json({'type': 'result', 'id': identity, 'result': {'state': 'submitted', 'comment_id': '999'}})
            assert request.result(timeout=5).json()['comment_id'] == '999'


def test_page_pairing_is_separate_from_http_management_token(tmp_path):
    app = create_app('management-token', tmp_path, Fernet(Fernet.generate_key()), pairing_token='page-pairing-token')
    with TestClient(app, headers={'X-Local-Auth': 'management-token'}) as client:
        with client.websocket_connect('/ws/comments', headers={'Origin': 'https://channels.weixin.qq.com'}) as ws:
            ws.send_json({'type': 'hello', 'token': 'management-token', 'version': 1, 'ready': True})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        assert client.get('/api/channels/comment/status').json()['connected_clients'] == 0
        with client.websocket_connect('/ws/comments', headers={'Origin': 'https://channels.weixin.qq.com'}) as ws:
            ws.send_json({'type': 'hello', 'token': 'page-pairing-token', 'version': 1, 'ready': True})
            ws.send_json({'type': 'heartbeat', 'ready': True})
            # Ordered round-trip ensures hello/heartbeat were processed before checking readiness.
            with ThreadPoolExecutor() as pool:
                request = pool.submit(client.post, '/api/channels/comment/preview', json={'object_id': '123', 'nonce_id': 'n', 'content': '预览'})
                message = ws.receive_json()
                ws.send_json({'type': 'result', 'id': message['id'], 'result': {'state': 'rejected', 'error': '测试仅检查配对'}})
                assert request.result(timeout=5).status_code == 409
        assert client.get('/api/channels/comment/status', headers={'X-Local-Auth': 'page-pairing-token'}).status_code == 401
