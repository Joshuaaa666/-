import ssl
import socket
import urllib.request
import urllib.parse
from urllib.parse import urlparse
from contextlib import contextmanager
import socks
import websockets
from python_socks.async_.asyncio import Proxy


async def websocket_socks5_connect(uri, extra_headers=None, proxy_url=None,
                     ping_interval=10, ping_timeout=10, max_size=10 * 1024 * 1024,
                     connect_timeout=10):
    u = urlparse(uri)
    scheme = u.scheme  # 'ws' or 'wss'
    host = u.hostname
    port = u.port or (443 if scheme == 'wss' else 80)

    sock = None
    ssl_ctx = None
    server_hostname = None

    if proxy_url:
        proxy_url = proxy_url.replace("socks5h", "socks5")
        proxy = Proxy.from_url(proxy_url)
        sock = await proxy.connect(dest_host=host, dest_port=port, timeout=connect_timeout)

        if scheme == 'wss':
            ssl_ctx = ssl.create_default_context()
            server_hostname = host
        return await websockets.connect(
            uri=uri,
            extra_headers=extra_headers,
            ping_interval=ping_interval,
            ping_timeout=ping_timeout,
            max_size=max_size,
            sock=sock,
            ssl=ssl_ctx,
            server_hostname=server_hostname,
        )
    else:
        return await websockets.connect(
            uri=uri,
            extra_headers=extra_headers,
            ping_interval=ping_interval,
            ping_timeout=ping_timeout,
            max_size=max_size,
        )


def urllib_request_urlopen_socks5(url, proxy_host, proxy_port, **kwargs):

    def create_connection(address, timeout=None, source_address=None):
        sock = socks.socksocket()
        sock.set_proxy(
            socks.SOCKS5,
            proxy_host,
            proxy_port,
            username=None,
            password=None,
            rdns=True
        )
        sock.connect(address)
        return sock

    use_proxy = False
    if proxy_host and proxy_port:
        use_proxy = True

    try:
        if use_proxy:
            # 保存原来的 socket.create_connection
            orig_create_connection = socket.create_connection
            # 临时替换
            socket.create_connection = create_connection
        resp = urllib.request.urlopen(url, **kwargs)
        return resp
    finally:
        if use_proxy:
            # 恢复原来的连接函数
            socket.create_connection = orig_create_connection


def _parse_socks_url(proxy_url: str):
    """
    支持：socks5、socks5h（远端解析）
    返回：(proxy_type, host, port, username, password, rdns)
    """
    u = urllib.parse.urlparse(proxy_url)
    scheme = (u.scheme or "").lower()
    if scheme not in ("socks5", "socks5h"):
        raise ValueError(f"unsupported proxy scheme: {scheme}")

    rdns = (scheme == "socks5h")  # h 表示由代理解析域名
    host = u.hostname
    port = u.port
    if host is None or port is None:
        raise ValueError("proxy host/port required")

    username = urllib.parse.unquote(u.username) if u.username else None
    password = urllib.parse.unquote(u.password) if u.password else None

    return (socks.SOCKS5, host, port, username, password, rdns)


@contextmanager
def socks5_proxy(proxy_url):
    if not proxy_url:
        # 不启用代理
        yield
        return

    proxy_type, host, port, username, password, rdns = _parse_socks_url(proxy_url)

    orig_socket = socket.socket
    try:
        socks.set_default_proxy(proxy_type, host, port, username=username, password=password, rdns=rdns)
        socket.socket = socks.socksocket
        yield
    finally:
        socket.socket = orig_socket
