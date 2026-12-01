import unittest

from superdir_photo import upload_cause


class TosServerError(Exception):
    def __init__(self, status, code):
        super().__init__('https://bucket.tos-cn-beijing.volces.com/x?X-Tos-Signature=secret')
        self.status_code, self.code = status, code


class TosClientError(Exception):
    def __init__(self, cause):
        super().__init__('signed https://x?X-Tos-Credential=AKSECRET')
        self.cause = cause


class UploadCauseTest(unittest.TestCase):
    def test_server_error_shows_status_without_url(self):
        msg = upload_cause(TosServerError(403, 'AccessDenied'))
        self.assertEqual(msg, '存储服务返回 HTTP 403 AccessDenied')

    def test_timeout_and_connection_are_classified(self):
        class ReadTimeout(Exception):
            pass
        class ConnectionError_(Exception):
            pass
        self.assertEqual(upload_cause(TosClientError(ReadTimeout())), '连接超时')
        self.assertEqual(upload_cause(TosClientError(ConnectionError_())), '网络连接失败')

    def test_never_leaks_exception_text(self):
        for exc in (TosClientError(ValueError('x')), RuntimeError('X-Tos-Signature=secret')):
            msg = upload_cause(exc)
            self.assertNotIn('secret', msg.lower())
            self.assertNotIn('http', msg.lower())


if __name__ == '__main__':
    unittest.main()
