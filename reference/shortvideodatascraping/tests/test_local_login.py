import asyncio
from importlib import import_module
import json
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create_app
from client.login_helper import launch_arguments, login_session, server_address
from scan_fixtures import FACTORIES, KWARGS, reset


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    reset()
    monkeypatch.setenv('CHANNELS_ADMIN_TOKEN','desktop-fixture-admin')
    app=create_app(data_dir=tmp_path,start_worker=False,**KWARGS)
    with TestClient(app,headers={'X-Requested-With':'channels-console'}) as client:
        admin={'Authorization':'Bearer desktop-fixture-admin'}
        tenant=client.post('/api/admin/tenants',json={'name':'本机租户'},headers=admin).json()
        other=client.post('/api/admin/tenants',json={'name':'其他租户'},headers=admin).json()
        colleague=client.post('/api/admin/tenants/'+tenant['id']+'/keys',json={'name':'同事'},headers=admin).json()
        yield app,client,admin,tenant,other,colleague
    reset()


def auth(value):
    return {'Authorization':'Bearer '+(value.get('member') or value)['key']}


def start(desktop,platform='xhs',cookies=''):
    app,client,admin,tenant,other,colleague=desktop
    headers=auth(tenant)
    account=client.post('/api/'+platform+'/accounts',json={'name':'本机账号','cookies':cookies},headers=headers).json()
    response=client.post('/client-helper/attempts',json={'platform':platform,'account_id':account['id']},headers=headers)
    assert response.status_code==200,response.text
    attempt=response.json()
    server,ticket=launch_arguments(attempt['launch_url'])
    assert server=='http://testserver'
    claim=client.post('/client-helper/connect',json={'ticket':ticket})
    assert claim.status_code==200,claim.text
    return account,attempt,ticket,claim.json()['upload_token']


def wait(client,identity,headers):
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        result=client.get('/client-helper/attempts/'+identity,headers=headers).json()
        if result['status'] not in ('pending','running','verifying'):
            return result
        time.sleep(.03)
    raise AssertionError(result)


@pytest.mark.parametrize('platform',['xhs','douyin','kuaishou'])
def test_desktop_capability_is_single_use_tenant_scoped_and_verified_before_save(desktop,platform):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop,platform)
    path='/client-helper/attempts/'+attempt['id']
    assert client.get(path).status_code==401
    assert client.get(path,headers=auth(other)).status_code==404
    shared=client.get(path,headers=auth(colleague))
    assert shared.status_code==200 and 'launch_url' not in shared.json() and token not in shared.text
    assert client.post('/client-helper/connect',json={'ticket':ticket}).status_code==401
    assert client.post('/client-helper/upload',json={'cookies':FACTORIES[platform].cookie}).status_code==401
    capability={'Authorization':'Bearer '+token}
    assert client.post('/client-helper/upload',headers=capability,json={'cookies':'guest=invalid'}).status_code==422
    FACTORIES[platform].completed=True
    response=client.post('/client-helper/upload',headers=capability,json={'cookies':FACTORIES[platform].cookie})
    assert response.status_code==200 and response.json()['status']=='verifying'
    assert 'scan-private' not in response.text
    result=wait(client,attempt['id'],auth(colleague))
    assert result['status']=='succeeded',result
    assert client.get('/client-helper/result',headers=capability).json()['status']=='succeeded'
    assert client.post('/client-helper/upload',headers=capability,json={'cookies':FACTORIES[platform].cookie}).status_code==401
    child=app.state.tenancy.apps[tenant['id']]
    model=import_module('app.'+platform+'.models').Account
    with child.state.factory() as db:
        saved=db.get(model,account['id'])
        assert saved.state=='ready' and not saved.owner
        assert saved.secret and 'scan-private' not in saved.secret
        assert saved.user_id=='scan-'+platform
        assert 'scan-private' in str(getattr(child.state,platform).worker.decode(saved))
    assert client.get('/api/'+platform+'/accounts',headers=auth(other)).json()==[]


def test_revoke_actor_rejects_upload_and_releases_account(desktop):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop)
    assert client.delete('/api/admin/keys/'+tenant['member']['id'],headers=admin).status_code==200
    result=client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':FACTORIES['xhs'].cookie})
    assert result.status_code==409
    accounts=client.get('/api/xhs/accounts',headers=auth(colleague)).json()
    assert not accounts[0]['has_session'] and not accounts[0]['busy']


def test_cancel_and_expiry_preserve_existing_session(desktop):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop,cookies=FACTORIES['xhs'].cookie)
    child=app.state.tenancy.apps[tenant['id']]
    model=import_module('app.xhs.models').Account
    with child.state.factory() as db:original=db.get(model,account['id']).secret
    assert client.post('/client-helper/attempts/'+attempt['id']+'/cancel',headers=auth(other)).status_code==404
    cancelled=client.post('/client-helper/attempts/'+attempt['id']+'/cancel',headers=auth(colleague))
    assert cancelled.json()['status']=='cancelled'
    new=client.post('/client-helper/attempts',json={'platform':'xhs','account_id':account['id']},headers=auth(tenant)).json()
    app.state.desktop_logins.attempts[new['id']]['expires_at']=time.time()-1
    assert client.get('/client-helper/attempts/'+new['id'],headers=auth(tenant)).json()['status']=='expired'
    with child.state.factory() as db:
        saved=db.get(model,account['id']);assert saved.secret==original and not saved.owner


def test_native_browser_close_cancels_the_bound_request(desktop):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop)
    response=client.post('/client-helper/abort',headers={'Authorization':'Bearer '+token})
    assert response.json()['status']=='cancelled'
    assert client.get('/api/xhs/accounts',headers=auth(tenant)).json()[0]['busy'] is False
    assert client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':FACTORIES['xhs'].cookie}).status_code==401


def test_disabling_tenant_permanently_ends_its_pending_native_login(desktop):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop)
    path='/api/admin/tenants/'+tenant['id']
    assert client.patch(path,json={'enabled':False},headers=admin).status_code==200
    assert client.patch(path,json={'enabled':True},headers=admin).status_code==200
    assert client.get('/client-helper/attempts/'+attempt['id'],headers=auth(tenant)).json()['status']=='failed'
    assert client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':FACTORIES['xhs'].cookie}).status_code==401
    account=client.get('/api/xhs/accounts',headers=auth(tenant)).json()[0]
    assert not account['has_session'] and not account['busy']


def test_actor_revocation_during_server_verification_prevents_save(desktop,monkeypatch):
    app,client,admin,tenant,other,colleague=desktop
    account,attempt,ticket,token=start(desktop)
    factory=FACTORIES['xhs']
    factory.completed=True
    original=factory.check
    async def delayed(self):
        await asyncio.sleep(.3)
        return await original(self)
    monkeypatch.setattr(factory,'check',delayed)
    assert client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':factory.cookie}).status_code==200
    assert client.delete('/api/admin/keys/'+tenant['member']['id'],headers=admin).status_code==200
    done=wait(client,attempt['id'],auth(colleague))
    assert done['status']=='failed'
    assert client.get('/api/xhs/accounts',headers=auth(colleague)).json()[0]['has_session'] is False


@pytest.mark.parametrize('existing',[False,True])
def test_network_verification_does_not_claim_ready_or_replace_existing(desktop,monkeypatch,existing):
    app,client,admin,tenant,other,colleague=desktop
    factory=FACTORIES['xhs']
    account,attempt,ticket,token=start(desktop,cookies=factory.cookie if existing else '')
    child=app.state.tenancy.apps[tenant['id']]
    model=import_module('app.xhs.models').Account
    with child.state.factory() as db:original=db.get(model,account['id']).secret
    async def blocked(self):raise self.error('平台要求人工验证',state='verification')
    monkeypatch.setattr(factory,'check',blocked)
    client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':factory.cookie})
    result=wait(client,attempt['id'],auth(tenant))
    assert result['status']==('failed' if existing else 'uploaded')
    with child.state.factory() as db:
        saved=db.get(model,account['id']);assert saved.state!='ready' and not saved.owner
        if existing:assert saved.secret==original
        else:assert saved.secret and saved.state=='unchecked'


def test_creation_requires_member_and_origin_and_bilibili_keeps_qr_only(desktop):
    app,client,admin,tenant,other,colleague=desktop
    body={'platform':'xhs','account_id':'unknown'}
    assert client.post('/client-helper/attempts',json=body).status_code==401
    assert client.post('/client-helper/attempts',json=body,headers={**auth(tenant),'Origin':'https://untrusted.invalid'}).status_code==403
    assert client.post('/client-helper/attempts',json={**body,'platform':'bilibili'},headers=auth(tenant)).status_code==422
    assert client.post('/client-helper/attempts',json=body,headers=auth(tenant)).status_code==404


def test_unchecked_duplicate_cookie_is_reported_and_releases_new_account(desktop,monkeypatch):
    app,client,admin,tenant,other,colleague=desktop
    factory=FACTORIES['xhs']
    client.post('/api/xhs/accounts',headers=auth(tenant),json={'name':'已有导入','cookies':factory.cookie})
    account,attempt,ticket,token=start(desktop)
    async def blocked(self):raise self.error('平台要求验证',state='verification')
    monkeypatch.setattr(factory,'check',blocked)
    client.post('/client-helper/upload',headers={'Authorization':'Bearer '+token},json={'cookies':factory.cookie})
    result=wait(client,attempt['id'],auth(tenant))
    assert result['status']=='failed' and '已有账号' in result['message']
    fresh=next(a for a in client.get('/api/xhs/accounts',headers=auth(tenant)).json() if a['id']==account['id'])
    assert not fresh['busy'] and not fresh['has_session']


@pytest.mark.parametrize('uri',[
    'jiliu-login://connect?server=http%3A%2F%2Ftestserver&ticket=a.b&ticket=c.d',
    'jiliu-login://connect?server=file%3A%2F%2FC%3A&ticket=a.b',
    'jiliu-login://evil?server=http%3A%2F%2Ftestserver&ticket=a.b',
    'jiliu-login://connect?server=http%3A%2F%2Fuser%3Apassword%40testserver&ticket=a.b',
])
def test_native_launch_rejects_ambiguous_or_non_web_target(uri):
    with pytest.raises(ValueError):launch_arguments(uri)


@pytest.mark.asyncio
async def test_native_helper_waits_for_identity_then_uploads_only_to_bound_server(monkeypatch):
    from client import login_helper
    calls=[];events=[]
    original=httpx.AsyncClient
    def handler(request):
        assert request.url.host=='bound.invalid'
        calls.append(request.url.path)
        if request.url.path.endswith('/connect'):
            return httpx.Response(200,json={'platform':'xhs','tenant_name':'租户','account_name':'账号','upload_token':'id.secret','expires_at':time.time()+30})
        if request.url.path.endswith('/upload'):
            assert request.headers['authorization']=='Bearer id.secret'
            assert json.loads(request.content)['cookies']=='{"cookies": ["local-test"]}'
            return httpx.Response(200,json={'status':'verifying'})
        return httpx.Response(200,json={'status':'succeeded' if '/client-helper/upload' in calls else 'running','message':'完成'})
    monkeypatch.setattr(login_helper.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    class Browser:
        def __init__(self,**kwargs):
            assert kwargs['headless'] is False, 'Visible login must stay on the client'
            self.context=self;self.reads=0
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def open_login(self):pass
        def login_alive(self):return True
        async def identity(self):
            self.reads+=1
            if self.reads==1:raise ValueError('guest')
            return {'user_id':'local-user'}
        async def storage_state(self):return {'cookies':['local-test']}
    await login_session('http://bound.invalid','ticket',lambda k,v:events.append((k,v)),threading.Event(),Browser)
    assert events[-1][0]=='done' and calls.count('/client-helper/upload')==1
