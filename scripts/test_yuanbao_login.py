import json
import os
from pathlib import Path
import tempfile
import unittest
from yuanbao_login import cookie_header, save_credentials, open_login_widget
from unittest.mock import MagicMock

class YuanbaoLoginTest(unittest.TestCase):
    def test_anonymous_expired_and_injection_are_not_login(self):
        self.assertIsNone(cookie_header([{'name':'tracking','value':'x','expires':-1}], 100))
        self.assertIsNone(cookie_header([{'name':'hy_user','value':'x','expires':99},{'name':'hy_token','value':'x','expires':-1}],100))
        self.assertIsNone(cookie_header([{'name':'hy_user','value':'x','expires':-1},{'name':'hy_token','value':'x\r\ny','expires':-1}],100))
        self.assertEqual(cookie_header([{'name':'hy_user','value':'x','expires':-1},{'name':'hy_token','value':'y','expires':200}],100),'hy_user=x; hy_token=y')

    def test_credentials_atomic_and_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'auth.json'
            save_credentials(path,{'cookie':'private'})
            self.assertEqual(os.stat(path).st_mode & 0o777,0o600)
            self.assertEqual(json.loads(path.read_text()),{'cookie':'private'})
            self.assertEqual(len(list(Path(tmp).iterdir())),1)

class LoginOverlayTest(unittest.TestCase):
    def test_already_open_overlay_does_not_click_covered_entry(self):
        page = MagicMock()
        widget = page.locator.return_value
        widget.is_visible.return_value = True
        self.assertIs(open_login_widget(page), widget)
        page.get_by_role.assert_not_called()

    def test_auto_open_overlay_during_click_is_accepted(self):
        page = MagicMock()
        widget = page.locator.return_value
        widget.is_visible.side_effect = [False, True]
        page.get_by_role.return_value.or_.return_value.filter.return_value.first.click.side_effect = TimeoutError('entry covered by overlay')
        self.assertIs(open_login_widget(page), widget)

    def test_click_failure_without_overlay_is_not_success(self):
        page = MagicMock()
        page.locator.return_value.is_visible.return_value = False
        page.get_by_role.return_value.or_.return_value.filter.return_value.first.click.side_effect = TimeoutError('no overlay')
        with self.assertRaises(TimeoutError):
            open_login_widget(page)

class LoginNetworkFallbackTest(unittest.TestCase):
    def test_failed_dedicated_route_retries_system_network(self):
        from unittest.mock import patch
        import yuanbao_login as y
        with patch.object(y, '_login_once', side_effect=[y.LoginNetworkError('网络失败'), {'status':'saved'}]) as run:
            self.assertEqual(y.login('auth.json', proxy_server='http://127.0.0.1:1234'), {'status':'saved'})
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args_list[0].kwargs['proxy_server'], 'http://127.0.0.1:1234')
            self.assertIsNone(run.call_args_list[1].kwargs['proxy_server'])

    def test_does_not_retry_scan_or_other_login_errors(self):
        from unittest.mock import patch
        import yuanbao_login as y
        with patch.object(y, '_login_once', side_effect=ValueError('手机确认超时')) as run:
            with self.assertRaisesRegex(ValueError, '手机确认超时'):
                y.login('auth.json', proxy_server='http://127.0.0.1:1234')
            self.assertEqual(run.call_count, 1)

    def test_system_network_failure_is_bounded(self):
        from unittest.mock import patch
        import yuanbao_login as y
        with patch.object(y, '_login_once', side_effect=y.LoginNetworkError('官网连接超时')) as run:
            with self.assertRaisesRegex(y.LoginNetworkError, '官网连接超时'):
                y.login('auth.json')
            self.assertEqual(run.call_count, 1)

    def test_qr_load_failure_falls_back_to_visible_browser(self):
        from unittest.mock import patch
        import yuanbao_login as y
        with patch.object(y, '_login_once', side_effect=[y.LoginQRLoadError('加载官方二维码'), {'status': 'saved'}]) as run:
            self.assertEqual(y.login('auth.json'), {'status': 'saved'})
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args_list[0].kwargs['headless'], True)
            self.assertEqual(run.call_args_list[1].kwargs['headless'], False)

    def test_launch_falls_back_to_chrome_channel(self):
        from unittest.mock import MagicMock
        import yuanbao_login as y
        pw = MagicMock()
        chrome = MagicMock(name='chrome-browser')
        pw.chromium.launch.side_effect = [RuntimeError('no bundled chromium'), chrome]
        self.assertIs(y._launch_browser(pw, headless=True), chrome)
        self.assertEqual(pw.chromium.launch.call_count, 2)
        self.assertNotIn('channel', pw.chromium.launch.call_args_list[0].kwargs)
        self.assertEqual(pw.chromium.launch.call_args_list[1].kwargs.get('channel'), 'chrome')
