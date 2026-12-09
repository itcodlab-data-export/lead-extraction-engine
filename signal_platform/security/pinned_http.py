"""requests transport that enforces the SSRF guard and connects to the pinned IP (TLS still verifies the real hostname).
Every redirect hop re-enters send(), so redirects to internal addresses are refused too."""
import socket
from urllib.parse import urlsplit
import requests.certs, urllib3
from requests.adapters import HTTPAdapter
from signal_platform.security import ssrf

class PinnedAdapter(HTTPAdapter):
    def __init__(self, resolver=socket.getaddrinfo, pool_factory=None, **kw):
        super().__init__(**kw)
        self.resolver = resolver
        self.pool_factory = pool_factory or _pool

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        host, port, ip = ssrf.pin(request.url, self.resolver)
        u = urlsplit(request.url)
        pool = self.pool_factory(u.scheme, ip, port, host)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        headers = dict(request.headers)
        headers["Host"] = u.netloc.rsplit("@", 1)[-1]
        t = timeout if isinstance(timeout, (int, float)) else 10
        resp = pool.urlopen(request.method, path, body=request.body, headers=headers, redirect=False, retries=False,
                            timeout=urllib3.Timeout(connect=t, read=t), preload_content=False, decode_content=False)
        return self.build_response(request, resp)

def _pool(scheme, ip, port, host):
    if scheme == "https":
        return urllib3.HTTPSConnectionPool(ip, port, server_hostname=host, assert_hostname=host,
                                           cert_reqs="CERT_REQUIRED", ca_certs=requests.certs.where(), maxsize=1)
    return urllib3.HTTPConnectionPool(ip, port, maxsize=1)

def install(session, adapter=None):
    """Mount the pinned adapter on an existing requests.Session object (runtime only; no file edits)."""
    a = adapter or PinnedAdapter()
    session.mount("http://", a); session.mount("https://", a)
    return a
