"""schema.org JSON-LD (Organization / LocalBusiness) on a company's own pages: name, email, telephone. Pure parsing, never raises."""
import json

KINDS = {"organization", "localbusiness", "corporation", "store", "professionalservice", "realestateagent", "school", "preschool"}

def _walk(node):
    if isinstance(node, list):
        for x in node: yield from _walk(x)
    elif isinstance(node, dict):
        yield node
        yield from _walk(node.get("@graph") or [])

def parse(soup):
    out = {"name": "", "email": "", "phone": ""}
    for tag in soup.select('script[type="application/ld+json"]'):
        try: data = json.loads(tag.string or "")
        except ValueError: continue
        for n in _walk(data):
            kind = n.get("@type")
            kinds = {str(k).lower() for k in (kind if isinstance(kind, list) else [kind])}
            if not kinds & KINDS: continue
            out["name"] = out["name"] or str(n.get("name") or "").strip()[:120]
            out["email"] = out["email"] or str(n.get("email") or "").replace("mailto:", "").strip()
            out["phone"] = out["phone"] or str(n.get("telephone") or "").strip()
    return out
