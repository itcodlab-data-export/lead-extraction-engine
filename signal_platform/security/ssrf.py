"""App-level SSRF guard (SIG-16). Resolve ONCE, reject if ANY address is non-public, then connect to that pinned IP
(defeats DNS rebinding: the hostname is never resolved a second time for the actual connection)."""
import ipaddress, socket
from urllib.parse import urlsplit

BLOCKED_NETS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
    "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
    "255.255.255.255/32", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8", "64:ff9b::/96", "2001:db8::/32", "2002::/16")]
ALLOWED_PORTS = {80, 443, 8080, 8443}

class SSRFBlocked(ValueError):
    """Destination is not a public internet address (or the URL is not allowed)."""

def _bad(ip):
    if ip.version == 6 and ip.ipv4_mapped: ip = ip.ipv4_mapped           # ::ffff:127.0.0.1 -> 127.0.0.1
    if ip.version == 6 and ip.sixtofour: ip = ip.sixtofour
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
            or any(ip in n for n in BLOCKED_NETS if n.version == ip.version))

def check_ip(addr):
    ip = ipaddress.ip_address(addr.split("%")[0])
    if _bad(ip): raise SSRFBlocked("non-public address")
    return str(ip)

def pin(url, resolver=socket.getaddrinfo):
    """Validate scheme/port/host and return (host, port, pinned_ip). Raises SSRFBlocked."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https"): raise SSRFBlocked("scheme not allowed")
    if not u.hostname or u.username or u.password: raise SSRFBlocked("bad host")
    port = u.port or (443 if u.scheme == "https" else 80)
    if port not in ALLOWED_PORTS: raise SSRFBlocked("port not allowed")
    host = u.hostname.rstrip(".").lower()
    if host in ("localhost", "metadata.google.internal") or host.endswith((".localhost", ".internal", ".local")):
        raise SSRFBlocked("internal hostname")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None: return host, port, check_ip(host)
    try:
        infos = resolver(host, port, 0, socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise SSRFBlocked("dns failure") from e
    addrs = sorted({i[4][0] for i in infos})
    if not addrs: raise SSRFBlocked("no address")
    for a in addrs: check_ip(a)                                              # ANY bad address => refuse
    return host, port, addrs[0]
