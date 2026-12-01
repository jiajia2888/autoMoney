import socket
import ssl
import struct
import unittest
from io import BytesIO
from unittest.mock import patch, MagicMock
import superdir_media as media


class MediaTests(unittest.TestCase):
    def test_official_mno_media_port_is_scoped(self):
        self.assertTrue(media.trusted_url('https://mno-01.superdir.cn:9020/video.mp4'))
        for url in ['https://api.superdir.cn:9020/file', 'https://evil.superdir.cn:9020/file',
                    'https://mno-01.superdir.cn.evil.example:9020/file',
                    'http://mno-01.superdir.cn:9020/file', 'https://mno-01.superdir.cn:9021/file']:
            self.assertFalse(media.trusted_url(url), url)

    def test_real_http_request_state_survives_tls_dns_retry(self):
        context=ssl.create_default_context()
        connection=media.MediaConnection('oss-sh2.superdir.cn',context=context)
        sock=MagicMock();sock.makefile.return_value=BytesIO(b'HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nMP4!')
        with patch.object(connection,'_create_connection',return_value=sock),patch.object(media.socket,'create_connection',return_value=sock),patch.object(context,'wrap_socket',side_effect=[ssl.SSLError('fake IP'),sock]) as tls,patch.object(media,'fake_dns',return_value=True),patch.object(media,'resolve_media',return_value=['140.206.110.65']):
            connection.request('GET','/video.mp4')
            response=connection.getresponse()
            self.assertEqual(response.read(),b'MP4!')
        self.assertEqual(tls.call_args.kwargs['server_hostname'],'oss-sh2.superdir.cn')
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_official_9020_dns_fallback_preserves_tls_name_and_port(self):
        connection = media.MediaConnection('mno-01.superdir.cn:9020')
        calls = []
        def connect(conn):
            calls.append((conn.host, conn.port))
            if len(calls) == 1:
                raise ssl.SSLError('fake IP')
            conn._create_connection((conn.host, conn.port), 10, None)
        with patch.object(media.http.client.HTTPSConnection, 'connect', connect), patch.object(media, 'fake_dns', return_value=True), patch.object(media, 'resolve_media', return_value=['140.206.110.65']), patch.object(media.socket, 'create_connection') as tcp:
            connection.connect()
        self.assertEqual(calls, [('mno-01.superdir.cn', 9020)] * 2)
        tcp.assert_called_once_with(('140.206.110.65', 9020), 10, None)

    def test_dns_response_with_cname_and_compressed_public_address(self):
        header=struct.pack('!6H',42,0x8180,1,2,0,0)
        question=b'\x03oss\x08superdir\x02cn\0'+struct.pack('!HH',1,1)
        cname=b'\xc0\x0c'+struct.pack('!HHIH',5,1,60,2)+b'\xc0\x0c'
        record=b'\xc0\x0c'+struct.pack('!HHIH',1,1,60,4)+socket.inet_aton('140.206.110.65')
        response=header+question+cname+record
        self.assertEqual(media.dns_answers(response,42),['140.206.110.65'])
        with self.assertRaises(OSError):media.dns_answers(response,99)
        with self.assertRaises(OSError):media.dns_answers(response[:-2],42)
        with self.assertRaises(OSError):media.dns_answers(response.replace(socket.inet_aton('140.206.110.65'),socket.inet_aton('127.0.0.1')),42)

    def test_fallback_preserves_original_hostname_and_restores_connection_factory(self):
        connection=media.MediaConnection('oss-sh2.superdir.cn')
        original=connection._create_connection
        connected=[]
        def connect(conn):
            connected.append(conn.host)
            if len(connected)==1:raise ssl.SSLError('proxy failed')
            conn._create_connection((conn.host,443),10,None)
        with patch.object(media.http.client.HTTPSConnection,'connect',connect),patch.object(media,'fake_dns',return_value=True),patch.object(media,'resolve_media',return_value=['140.206.110.65']),patch.object(media.socket,'create_connection') as tcp:
            connection.connect()
        self.assertEqual(connected,['oss-sh2.superdir.cn']*2)
        tcp.assert_called_once_with(('140.206.110.65',443),10,None)
        self.assertEqual(connection._create_connection,original)

    def test_normal_network_failure_does_not_force_public_dns(self):
        connection=media.MediaConnection('oss-sh2.superdir.cn')
        with patch.object(media.http.client.HTTPSConnection,'connect',side_effect=ssl.SSLError('failed')),patch.object(media,'fake_dns',return_value=False),patch.object(media,'resolve_media') as resolve:
            with self.assertRaises(OSError):connection.connect()
        resolve.assert_not_called()

    def test_redirect_rejects_http_untrusted_host_ports_and_credentials(self):
        handler=media.MediaRedirect()
        for url in ['http://oss-sh2.superdir.cn/file','https://127.0.0.1/file','https://evil.example/file','https://a.superdir.cn:444/file','https://user:pass@a.superdir.cn/file']:
            with self.assertRaises(media.CheckError):handler.redirect_request(None,None,302,'',{},url)
        self.assertTrue(media.trusted_url('https://oss-sh2.superdir.cn/file'))
        self.assertTrue(media.trusted_url('https://a.oss-cn-shanghai.aliyuncs.com/file'))

    def test_media_error_never_exposes_signed_url(self):
        with patch.object(media.urllib.request,'build_opener') as opener:
            opener.return_value.open.side_effect=OSError('secret-signed-query')
            with self.assertRaises(media.CheckError) as exc:media.open_media('https://a.superdir.cn/file?signature=secret')
        self.assertNotIn('secret',str(exc.exception))
