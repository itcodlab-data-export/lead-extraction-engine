"""F16: businesses handed over with a campaign (`seed_sites`), read from the static OpenStreetMap file on GitHub Actions because every
public Overpass mirror refused the Render server. A seed is only a place to look: it is read by the same crawler and judged by the same
gates as a site from any other source (pure functions, no I/O)."""
from urllib.parse import urlsplit
from signal_platform.adapters import b2b_web as web

CAP = 1500

def clean(rows):
    """Seed rows -> unique business roots ({root, city, phone, cat}); social / directory hosts and non-web links are dropped."""
    out, have = [], set()
    for r in rows or []:
        u = urlsplit(str(r.get("url") or "").strip())
        if u.scheme not in ("http", "https") or not u.netloc: continue
        root = f"{u.scheme}://{u.netloc.lower()}"
        d = web.domain(root)
        if not d or d in have or any(k in d for k in web.SKIP): continue
        have.add(d)
        out.append({"root": root, "city": str(r.get("city") or "")[:80], "phone": str(r.get("phone") or "")[:30], "cat": str(r.get("category") or r.get("cat") or "")[:40]})
    return out[:CAP]

def candidates(icp, skip=()):
    """Seeds not read yet, as discovery candidates (src osm_file)."""
    return [{"root": r["root"], "city": r.get("city") or "", "seg": "", "snippet": "", "link": r["root"], "phone": r.get("phone") or "", "src": "osm_file"}
            for r in (icp.get("seed_sites") or []) if isinstance(r, dict) and str(r.get("root", "")).startswith("http") and web.domain(r["root"]) not in skip]
