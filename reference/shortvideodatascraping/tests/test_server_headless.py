"""Remote account operations must never create an interactive server browser."""
from importlib import import_module
import time

from fastapi.testclient import TestClient
import pytest

from app.main import create_app
from app.scan_browser import headless_login, server_browser_factory
from scan_fixtures import FACTORIES, KWARGS, reset


@pytest.mark.parametrize('platform', ['xhs', 'douyin', 'kuaishou'])
def test_desktop_and_environment_cannot_enable_a_visible_server_renderer(monkeypatch, platform):
    monkeypatch.setenv(platform.upper()+'_LOGIN_HEADLESS', '0')
    monkeypatch.setenv('DOUYIN_HEADLESS', '0')
    monkeypatch.setenv('DISPLAY', ':0')
    assert headless_login(platform) is True
    factory = server_browser_factory(import_module('app.'+platform+'.browser').Browser)
    assert factory().headless is True
    assert factory(headless=False).headless is True


@pytest.mark.parametrize('platform', ['xhs', 'douyin', 'kuaishou'])
def test_remote_qr_check_and_cookie_upload_use_only_headless_browsers(tmp_path, monkeypatch, platform):
    reset()
    calls=[]
    parent=FACTORIES[platform]
    class StrictBrowser(parent):
        completed=True
        def __init__(self,state=None,*,headless=None):
            assert headless is True, 'A server path requested an interactive browser'
            calls.append(headless)
            super().__init__(state,headless=headless)
    monkeypatch.setenv('CHANNELS_ADMIN_TOKEN','headless-test-admin')
    monkeypatch.setenv(platform.upper()+'_LOGIN_HEADLESS','0')
    monkeypatch.setenv('DOUYIN_HEADLESS','0')
    kwargs={**KWARGS, platform+'_browser_factory':StrictBrowser}
    app=create_app(data_dir=tmp_path,start_worker=False,**kwargs)
    headers={'Authorization':'Bearer headless-test-admin','X-Requested-With':'channels-console'}
    with TestClient(app,headers=headers) as client:
        tenant=client.post('/api/admin/tenants',json={'name':'远程用户'}).json()
        member={'Authorization':'Bearer '+tenant['member']['key']}
        prefix='/api/'+platform
        account=client.post(prefix+'/accounts',json={'name':'服务器不弹窗'},headers=member).json()
        qr=client.post(prefix+'/accounts/'+account['id']+'/login',headers=member)
        assert qr.status_code==200,qr.text
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            result=client.get(prefix+'/logins/'+qr.json()['id'],headers=member).json()
            if result['status']!='pending':break
            time.sleep(.05)
        assert result['status']=='succeeded',result
        assert client.post(prefix+'/accounts/'+account['id']+'/check',headers=member).status_code==200
        attempt=client.post('/client-helper/attempts',headers=member,json={'platform':platform,'account_id':account['id']}).json()
        from urllib.parse import parse_qs,urlsplit
        ticket=parse_qs(urlsplit(attempt['launch_url']).query)['ticket'][0]
        claim=client.post('/client-helper/connect',json={'ticket':ticket}).json()
        cap={'Authorization':'Bearer '+claim['upload_token']}
        assert client.post('/client-helper/upload',headers=cap,json={'cookies':parent.cookie}).status_code==200
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            result=client.get('/client-helper/result',headers=cap).json()
            if result['status']!='verifying':break
            time.sleep(.05)
        assert result['status']=='succeeded',result
        # The collector and all account operations use this same server boundary.
        child=app.state.tenancy.apps[tenant['id']]
        assert getattr(child.state,platform).worker.browser_factory(headless=False).headless is True
        assert len(calls)>=4
    reset()
