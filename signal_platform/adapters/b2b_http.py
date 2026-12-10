"""SSRF-safe, polite HTTP for the B2B discovery connector (₹0, no key). Only public http/https hosts: the pinned adapter
(security/ssrf.py) refuses loopback, private, link-local and metadata addresses on every request AND every redirect hop.
Timeout is 8s, bodies are capped, and a short pause between requests keeps the crawl polite. Never raises."""
import logging, socket, time
from urllib.parse import urlsplit
import requests
from signal_platform.security import pinned_http, ssrf

log = logging.getLogger("signal.b2b")
UA = "SignalB2BDiscovery/1.0 (polite public-data crawler; contact: itcodlab.com)"
TIMEOUT = 8
MAX_BYTES = 500_000
POLITE_SEC = 0.4
RESOLVER = socket.getaddrinfo          # tests swap this; production resolves once and pins the IP

def session(adapter=None):
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en"})
    pinned_http.install(s, adapter)
    return s

def _safe(url):
    try:
        ssrf.pin(url, RESOLVER); return True
    except ssrf.SSRFBlocked:
        return False

def _read(r):
    buf, n = [], 0
    for chunk in r.iter_content(32768):
        buf.append(chunk); n += len(chunk)
        if n >= MAX_BYTES: break
    return b"".join(buf).decode(r.encoding or "utf-8", "replace")

def request(s, method, url, **kw):
    """Returns response text ('' on any failure, blocked address, or non-200)."""
    if not _safe(url): return ""
    time.sleep(POLITE_SEC)
    try:
        r = s.request(method, url, timeout=TIMEOUT, allow_redirects=True, stream=True, **kw)
        if r.status_code != 200: log.warning("http %s from %s", r.status_code, urlsplit(url).hostname)
        return _read(r) if r.status_code == 200 else ""
    except Exception as e:
        log.warning("http error %s from %s", type(e).__name__, urlsplit(url).hostname)
        return ""

def get_text(s, url, **kw): return request(s, "GET", url, **kw)
def post_text(s, url, **kw): return request(s, "POST", url, **kw)
