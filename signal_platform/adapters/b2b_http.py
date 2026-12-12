"""SSRF-safe, polite HTTP for the B2B discovery connector (₹0, no key). Only public http/https hosts: the pinned adapter
(security/ssrf.py) refuses loopback, private, link-local and metadata addresses on every request AND every redirect hop.
Timeout is 5s, bodies are capped, a short pause between requests keeps the crawl polite, and a host that fails 3 times in a
row is skipped for 5 minutes (circuit breaker). Never raises."""
import logging, socket, threading, time
from urllib.parse import urlsplit
import requests
from signal_platform.security import pinned_http, ssrf

log = logging.getLogger("signal.b2b")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
TIMEOUT = 5
MAX_BYTES = 500_000
POLITE_SEC = 0.1
RESOLVER = socket.getaddrinfo          # tests swap this; production resolves once and pins the IP
BREAKER_FAILS, BREAKER_COOL_SEC = 3, 300   # per-host circuit breaker: 3 failures in a row -> host skipped for 5 minutes
_now = time.monotonic
_lock, _fails, _open_until = threading.Lock(), {}, {}

def breaker_open(host):
    with _lock: return _open_until.get(host, 0) > _now()

def breaker_reset():
    with _lock: _fails.clear(); _open_until.clear()

def _record(host, ok):
    with _lock:
        if ok: _fails.pop(host, None); _open_until.pop(host, None); return
        _fails[host] = _fails.get(host, 0) + 1
        if _fails[host] >= BREAKER_FAILS: _open_until[host], _fails[host] = _now() + BREAKER_COOL_SEC, 0

def session(adapter=None):
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9", "Upgrade-Insecure-Requests": "1",
                      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7"})
    s.deadline = 0.0                      # discovery sets this: no request starts or waits past the run budget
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

def request_status(s, method, url, **kw):
    """(status, text): status 0 when nothing was sent (blocked address, past the deadline) or the request failed; text is read for every answer
    (capped), so callers can tell a quota / credit error from an empty result. Never raises."""
    if not _safe(url): return 0, ""
    host = (urlsplit(url).hostname or "").lower()
    if breaker_open(host): return 0, ""
    dl = getattr(s, "deadline", 0.0)
    if dl and time.time() >= dl: return 0, ""
    time.sleep(POLITE_SEC)
    to = min(kw.pop("timeout", TIMEOUT), max(1.0, dl - time.time()) if dl else TIMEOUT)
    try:
        r = s.request(method, url, timeout=to, allow_redirects=True, stream=True, **kw)
        if r.status_code != 200: log.warning("http %s from %s", r.status_code, host)
        _record(host, r.status_code < 500 and r.status_code != 429)
        return r.status_code, _read(r)
    except Exception as e:
        log.warning("http error %s from %s", type(e).__name__, host)
        _record(host, False)
        return 0, ""

def request(s, method, url, **kw):
    """Returns response text ('' on any failure, blocked address, or non-200)."""
    code, txt = request_status(s, method, url, **kw)
    return txt if code == 200 else ""

def get_text(s, url, **kw): return request(s, "GET", url, **kw)
def post_text(s, url, **kw): return request(s, "POST", url, **kw)
def post_status(s, url, **kw): return request_status(s, "POST", url, **kw)
