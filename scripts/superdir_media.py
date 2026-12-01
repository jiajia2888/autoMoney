"""Credential-free media downloads with a scoped fallback for proxy fake-IP DNS.

The fallback changes only the connection address; HTTPS still verifies the original
hostname. No system DNS/proxy settings are modified and no media URL is sent to DNS.
"""
import http.client
import ipaddress
import os
import re
import secrets
import socket
import struct
import urllib.parse
import urllib.request

from superdir_auth_check import CheckError


def trusted_url(url):
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ''
    try:
        port = parsed.port
    except ValueError:
        return False
    standard = port in (None, 443) and (host == 'superdir.cn'
               or host.endswith('.superdir.cn') or host.endswith('.aliyuncs.com'))
    media_node = port == 9020 and re.fullmatch(r'mno-[0-9]+\.superdir\.cn', host) is not None
    return (parsed.scheme == 'https' and not parsed.username and not parsed.password
            and (standard or media_node))


def fake_dns(host):
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return any(ipaddress.ip_address(a[4][0]) in ipaddress.ip_network('198.18.0.0/15')
                   for a in addresses if a[0] == socket.AF_INET)
    except OSError:
        return False


def _read_exact(stream, count):
    data = bytearray()
    while len(data) < count:
        part = stream.recv(count - len(data))
        if not part:
            raise OSError('DNS response ended early')
        data.extend(part)
    return bytes(data)


def dns_answers(data, transaction):
    if len(data) < 12:
        raise OSError('Incomplete DNS response')
    ident, flags, questions, answers, _, _ = struct.unpack('!6H', data[:12])
    if ident != transaction or not flags & 0x8000 or flags & 0x020F or questions != 1 or answers > 64:
        raise OSError('Invalid DNS response')
    def skip_name(pos):
        while pos < len(data):
            size = data[pos]; pos += 1
            if size == 0:
                return pos
            if size & 0xC0 == 0xC0:
                if pos >= len(data): break
                return pos + 1
            if size > 63: break
            pos += size
        raise OSError('Invalid DNS name')
    try:
        pos = skip_name(12) + 4
        addresses = []
        for _ in range(answers):
            pos = skip_name(pos)
            kind, klass, _, length = struct.unpack('!HHIH', data[pos:pos + 10])
            pos += 10
            body = data[pos:pos + length]
            if len(body) != length: raise OSError('Invalid DNS record')
            if kind == 1 and klass == 1 and length == 4:
                address = ipaddress.ip_address(body)
                if address.is_global and str(address) not in addresses:
                    addresses.append(str(address))
            pos += length
        if not addresses: raise OSError('No public media addresses')
        return addresses[:4]
    except (ValueError, struct.error, IndexError):
        raise OSError('Invalid DNS record') from None


def resolve_media(host):
    # Same public resolver used by the local WeChat network workaround; optional
    # override is a resolver IP, never a fixed media-server IP.
    resolver = os.environ.get('AUTOMONEY_SUPERDIR_DNS_SERVER', '223.5.5.5')
    ipaddress.ip_address(resolver)
    transaction = secrets.randbelow(65536)
    name = b''.join(bytes([len(label)]) + label.encode('ascii') for label in host.split('.')) + b'\0'
    query = struct.pack('!6H', transaction, 0x0100, 1, 0, 0, 0) + name + struct.pack('!HH', 1, 1)
    with socket.create_connection((resolver, 53), timeout=5) as stream:
        stream.sendall(struct.pack('!H', len(query)) + query)
        length = struct.unpack('!H', _read_exact(stream, 2))[0]
        return dns_answers(_read_exact(stream, length), transaction)


class MediaConnection(http.client.HTTPSConnection):
    def _drop_socket(self):
        # connect() runs while a request is being sent. HTTPConnection.close()
        # would reset that request's state and cause ResponseNotReady afterward.
        if self.sock:
            self.sock.close()
            self.sock = None

    def connect(self):
        try:
            return super().connect()
        except OSError:
            self._drop_socket()
            if self._tunnel_host or not trusted_url('https://' + self.host + ':' + str(self.port)) or not fake_dns(self.host):
                raise
        original = self._create_connection
        try:
            for address in resolve_media(self.host):
                self._create_connection = lambda target, timeout, source_address=None, addr=address: socket.create_connection((addr, target[1]), timeout, source_address)
                try:
                    # HTTPSConnection retains self.host for SNI and certificate verification.
                    return super().connect()
                except OSError:
                    self._drop_socket()
            raise OSError('Media connection failed after DNS fallback')
        finally:
            self._create_connection = original


class MediaHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(MediaConnection, request, context=self._context)


class MediaRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not trusted_url(newurl):
            raise CheckError('媒体重定向地址不受信任')
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def open_media(url):
    if not trusted_url(url):
        raise CheckError('媒体下载地址不受信任')
    opener = urllib.request.build_opener(MediaHTTPSHandler(), MediaRedirect())
    try:
        return opener.open(url, timeout=60)
    except (OSError, ValueError):
        raise CheckError('超级编导媒体连接失败，请检查本机网络；已保留成片任务') from None
