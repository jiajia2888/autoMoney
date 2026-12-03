import json
import time

from fastapi.testclient import TestClient
import pytest

from app.db import Comment, CommentPublication, Node, Video
from app.main import create_app
from app.worker import normalized_video


class FakeComments:
    calls = None
    ready = 1
    fail = False
    state = 'submitted'

    def __init__(self, node, token):
        assert token == 'private-node-token'

    async def close(self):
        pass

    async def request(self, path, body=None):
        self.calls.append((path, body))
        if path == 'status':
            return {'ready_clients': self.ready}
        if path == 'preview':
            return {'state':'preview', 'preview_id':'private-preview-secret', 'expires_in_seconds':300,
                    'identity':{'username':'current@finder','nickname':'微信当前身份','role_type':1},
                    'target':{'object_id':body['object_id'],'author_id':'author@finder','author':'测试作者','description':'目标视频'},
                    'content':body['content'], 'reply_comment_id':body['reply_comment_id']}
        if path == 'publish':
            if self.fail:
                raise ConnectionError('sensitive transport error')
            return {'state': self.state, 'comment_id':'99999' if self.state == 'submitted' else '', 'platform_ret':0}
        if path.startswith('requests/'):
            return {'state':'submitted','comment_id':'99999'}
        raise AssertionError(path)


@pytest.fixture
def publishing(tmp_path):
    class Transport(FakeComments):
        calls = []
    app = create_app(data_dir=tmp_path, start_worker=False, comment_client_factory=Transport)
    with TestClient(app, headers={'X-Requested-With':'channels-console'}) as client:
        node = client.post('/api/nodes', json={'name':'本机账号','base_url':'http://127.0.0.1:2026','token':'private-node-token'}).json()
        with app.state.factory.begin() as session:
            session.add(Video(**normalized_video({'id':'12345','objectNonceId':'private-nonce','objectDesc':{'description':'目标视频'},'contact':{'username':'author@finder','nickname':'测试作者'}})))
            session.flush()
            session.add(Comment(video_id='12345',id='67890',content='已有评论',nickname='评论者',raw={},collected_at=time.time()))
            session.add(Comment(video_id='12345',id='67891',root_id='67890',content='已有回复',raw={},collected_at=time.time()))
        yield app, client, Transport, node['id']


def preview(system, **changes):
    app, client, transport, node = system
    return client.post('/api/comment-publications/preview', json={'node_id':node,'video_id':'12345','content':'新评论',**changes})


def cooldown(system):
    app, _, _, node = system
    with app.state.factory.begin() as session:
        session.get(Node,node).next_request_at = 0


def test_preview_context_and_encrypted_record_never_publish(publishing):
    app, client, native, node = publishing
    context = client.get('/api/comment-publications/context?video_id=12345&reply_comment_id=67890').json()
    assert context['reply']['nickname'] == '评论者'
    response = preview(publishing, reply_comment_id='67890')
    assert response.status_code == 200
    record = response.json()
    assert record['state'] == 'preview' and record['identity']['nickname'] == '微信当前身份'
    assert [c[0] for c in native.calls] == ['status','preview']
    assert native.calls[-1][1]['reply_comment_id'] == '67890'
    assert native.calls[-1][1]['expected_author_id'] == 'author@finder'
    for secret in ('private-node-token','private-preview-secret','private-nonce'):
        assert secret not in response.text and secret not in client.get('/api/comment-publications').text
    with app.state.factory() as session:
        row = session.get(CommentPublication,record['id'])
        assert '新评论' not in row.payload and 'private-preview-secret' not in row.payload
        assert session.get(Node,node).lease_until == 0


def test_publish_is_explicit_and_repeated_submission_cannot_send_twice(publishing):
    app, client, native, _ = publishing
    record = preview(publishing).json()
    path = f'/api/comment-publications/{record["id"]}/publish'
    assert client.post(path,json={}).status_code == 422
    cooldown(publishing)
    result = client.post(path,json={'commit':True})
    assert result.status_code == 200 and result.json()['comment_id'] == '99999'
    assert client.post(path,json={'commit':True}).json() == result.json()
    assert [c[0] for c in native.calls].count('publish') == 1
    assert native.calls[-1][1]['request_id'] == record['id']
    assert client.get('/api/comment-publications').json()['items'][0]['state'] == 'submitted'


def test_timeout_stays_unknown_and_only_get_can_reconcile(publishing):
    app, client, native, node = publishing
    record = preview(publishing).json(); cooldown(publishing)
    native.fail = True
    path = f'/api/comment-publications/{record["id"]}'
    response = client.post(path+'/publish', json={'commit':True})
    assert response.json()['state'] == 'unknown' and 'sensitive transport' not in response.text
    assert client.post(path+'/publish', json={'commit':True}).json()['state'] == 'unknown'
    assert [c[0] for c in native.calls].count('publish') == 1
    native.fail = False
    assert client.get(path).json()['state'] == 'submitted'
    assert [c[0] for c in native.calls].count('publish') == 1
    with app.state.factory() as session:
        assert session.get(Node,node).lease_until == 0


def test_busy_disabled_multiple_pages_and_reply_target_are_guarded(publishing):
    app, client, native, node = publishing
    assert preview(publishing, reply_comment_id='does-not-exist').status_code == 422
    assert preview(publishing, reply_comment_id='55555').status_code == 404
    assert preview(publishing, reply_comment_id='67891').status_code == 409
    assert preview(publishing, content='   ').status_code == 422
    with app.state.factory.begin() as session:
        session.get(Node,node).lease_until = time.time()+100
    assert preview(publishing).status_code == 409
    assert native.calls == []
    with app.state.factory.begin() as session:
        row = session.get(Node,node); row.lease_until=0; row.enabled=False
    assert preview(publishing).status_code == 409
    with app.state.factory.begin() as session:
        session.get(Node,node).enabled=True
    native.ready = 2
    assert preview(publishing).status_code == 409
    assert [c[0] for c in native.calls] == ['status']


def test_expired_preview_does_not_publish(publishing):
    app, client, native, node = publishing
    record = preview(publishing).json()
    with app.state.factory.begin() as session:
        row = session.get(CommentPublication,record['id'])
        data = json.loads(app.state.encryption.decrypt(row.payload.encode()))
        data['expires_at'] = time.time()-1
        row.payload=app.state.encryption.encrypt(json.dumps(data).encode()).decode()
    cooldown(publishing)
    assert client.post(f'/api/comment-publications/{record["id"]}/publish',json={'commit':True}).status_code == 409
    assert 'publish' not in [c[0] for c in native.calls]
    assert client.get(f'/api/comment-publications/{record["id"]}').json()['state'] == 'preview'


def test_restart_keeps_uncertain_attempt_and_queries_without_resending(publishing, tmp_path):
    app, client, native, _ = publishing
    record = preview(publishing).json(); cooldown(publishing)
    native.fail = True
    path = f'/api/comment-publications/{record["id"]}'
    assert client.post(path+'/publish',json={'commit':True}).json()['state']=='unknown'
    restarted = create_app(data_dir=tmp_path,start_worker=False,comment_client_factory=native)
    with TestClient(restarted,headers={'X-Requested-With':'channels-console'}) as again:
        assert again.get('/api/comment-publications').json()['items'][0]['state']=='unknown'
        assert again.post(path+'/publish',json={'commit':True}).json()['state']=='unknown'
        assert again.get(path).json()['state']=='submitted'
    assert [p for p,b in native.calls].count('publish')==1
