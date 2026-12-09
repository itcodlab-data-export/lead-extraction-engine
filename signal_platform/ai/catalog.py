"""100+ Signal Catalog (SIG-11): source of truth is catalog.json in the repo; sync() upserts it into signal_catalog."""
import json, os, re
from signal_platform.db import session

PATH = os.path.join(os.path.dirname(__file__), "catalog.json")
ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")

def load(path=PATH):
    data = json.load(open(path, encoding="utf-8"))
    ids = [d["id"] for d in data]
    if len(ids) != len(set(ids)): raise ValueError("duplicate catalog id")
    for d in data:
        if not ID.match(d["id"]) or not d.get("name") or not isinstance(d.get("params_schema"), dict): raise ValueError(f"bad entry {d.get('id')}")
    return {d["id"]: d for d in data}

def sync(conn, path=PATH):
    cat = load(path)
    with session.platform_tx(conn) as c:
        for d in cat.values():
            c.execute("""INSERT INTO signal_catalog (id, category, name, description, params_schema, version) VALUES (%s, %s, %s, %s, %s::jsonb, %s)
                         ON CONFLICT (id) DO UPDATE SET category = EXCLUDED.category, name = EXCLUDED.name, description = EXCLUDED.description,
                         params_schema = EXCLUDED.params_schema, version = EXCLUDED.version, updated_at = now()""",
                      (d["id"], d["category"], d["name"], d["description"], json.dumps(d["params_schema"]), d.get("version", 1)))
    return len(cat)
