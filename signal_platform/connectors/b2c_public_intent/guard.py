"""SSRF guard for URLs this connector touches or keeps. Only public http(s) hosts pass: loopback, private, link-local and metadata addresses,
internal hostnames and non-http schemes are refused. Every request is additionally pinned by b2b_http (resolve once, refuse any bad address)."""
from signal_platform.adapters import b2b_http as http
from signal_platform.security import ssrf

NO_DNS = lambda host, port, *a: [(2, 1, 6, "", ("93.184.216.34", port))]      # for URLs that are only kept, never fetched: literal IPs / hostnames still checked

def public_url(url, resolver=None):
    try:
        ssrf.pin(url, resolver or http.RESOLVER); return True
    except (ssrf.SSRFBlocked, ValueError):
        return False

def listing_url(url):
    """Cheap check for result URLs we only store (no DNS lookup per result)."""
    return public_url(url, NO_DNS)
