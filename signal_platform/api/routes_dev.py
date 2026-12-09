"""Read-only Developer Console API (SIG-30). GET only; there is deliberately no write or rollback endpoint."""
import glob, json, os, re
from fastapi import APIRouter, Depends
from signal_platform import __version__
from signal_platform.api import deps
from signal_platform.db import session

router = APIRouter(prefix="/v1/dev")
SIG_ROW = re.compile(r"^\| (SIG-\d\d) \| (.+?) \| (.+?) \|.*\| (M[0-9/M]+) \| (.+?) \|$")

def _read(path):
    try:
        with open(path, encoding="utf-8") as fh: return fh.read()
    except OSError:
        return ""

def sig_board(docs):
    return [{"id": m.group(1), "requirement": m.group(2), "implementation": m.group(3), "owner": m.group(4), "status": m.group(5)}
            for m in (SIG_ROW.match(line) for line in _read(os.path.join(docs, "SIG_REGISTER.md")).splitlines()) if m]

def backup_status(docs):
    raw = _read(os.environ.get("SIGNAL_BACKUP_STATUS_FILE", os.path.join(docs, "memory", "backup_status.json")))
    try:
        return json.loads(raw) if raw else {"status": "no backup recorded yet"}
    except ValueError:
        return {"status": "unreadable"}

@router.get("/console")
def console(p=Depends(deps.SUPER), c=Depends(deps.conn), s=Depends(deps.settings)):
    with session.platform_tx(c) as t:
        rev = t.execute("SELECT schema_revision() AS r").fetchone()["r"]
        inc = t.execute("""SELECT id, severity, code, message, sig_ids, created_at, resolved_at FROM dev_incidents
                           ORDER BY id DESC LIMIT 50""").fetchall()
    lessons = [{"id": os.path.basename(f)[:-3], "title": (_read(f).splitlines() or [""])[0].lstrip("# ")}
               for f in sorted(glob.glob(os.path.join(s.docs_dir, "lessons", "L-*.md")))]
    return {"version": __version__, "migration_revision": rev, "sig_register": sig_board(s.docs_dir),
            "changelog_tail": _read(os.path.join(s.docs_dir, "CHANGELOG.md")).splitlines()[-40:],
            "incidents": inc, "lessons": lessons, "backup": backup_status(s.docs_dir), "rollback": "read-only (see ARCHITECTURE.md)"}
