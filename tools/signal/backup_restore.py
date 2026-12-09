"""AES-256-GCM encrypted DB backup + fresh-DB restore + erasure-tombstone replay drill (SIG-26).
Backups are taken by the DB operator role (needs to read every row; on Neon/managed PG that is the provider's owner role = HITL).
Tombstones are exported separately (small, append-only) so a restore of an OLDER backup can be re-erased.
Owners and grants are kept (SECURITY DEFINER functions must stay owned by signal_lock_mgr); roles must exist on the target cluster.
  backup  : python tools/signal/backup_restore.py backup  <operator_dsn> <out.sigbak>
  restore : python tools/signal/backup_restore.py restore <operator_dsn_of_fresh_db> <in.sigbak>
Key: SIGNAL_BACKUP_KEY = base64 of 32 random bytes (never in the repo). Nothing secret is printed."""
import base64, datetime as dt, json, os, subprocess, sys, tempfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"SIGBAK1\n"

def _key():
    raw = base64.b64decode(os.environ.get("SIGNAL_BACKUP_KEY", ""))
    if len(raw) != 32: raise SystemExit("SIGNAL_BACKUP_KEY must be base64 of 32 bytes")
    return raw

def encrypt(data: bytes, key=None) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key or _key()).encrypt(nonce, data, MAGIC)

def decrypt(blob: bytes, key=None) -> bytes:
    if not blob.startswith(MAGIC): raise ValueError("not a Signal backup")
    nonce, ct = blob[len(MAGIC):len(MAGIC) + 12], blob[len(MAGIC) + 12:]
    return AESGCM(key or _key()).decrypt(nonce, ct, MAGIC)        # raises InvalidTag if tampered or wrong key

def _run(cmd):
    """Run a PG client tool; on failure raise with the tool's stderr tail (L-007: a bare CalledProcessError hides the cause)."""
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        tail = " ".join(p.stderr.decode("utf-8", "replace").split())[-600:]
        raise RuntimeError(f"{cmd[0]} exited {p.returncode}: {tail}")
    return p.stdout

def backup(dsn, out, key=None, status_file=None):
    dump = _run(["pg_dump", "--format=custom", "--dbname", dsn])
    blob = encrypt(dump, key)
    with open(out, "wb") as fh: fh.write(blob)
    status = {"status": "OK", "created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "bytes": len(blob), "cipher": "AES-256-GCM"}
    if status_file:
        with open(status_file, "w") as fh: json.dump(status, fh)
    return status

def restore(dsn, src, key=None):
    data = decrypt(open(src, "rb").read(), key)
    with tempfile.NamedTemporaryFile(suffix=".dump") as tmp:
        tmp.write(data); tmp.flush()
        _run(["pg_restore", "--exit-on-error", "--dbname", dsn, tmp.name])

def export_tombstones(conn):
    """Operator connection: every tombstone (HMAC digests only, zero PII)."""
    return [list(r) for r in conn.execute("SELECT tenant_id::text, hmac_digest, key_version, entity_type FROM erasure_tombstones ORDER BY id")]

def import_tombstones(conn, rows):
    n = 0
    for t, d, v, e in rows:
        n += conn.execute("""INSERT INTO erasure_tombstones (tenant_id, hmac_digest, key_version, entity_type) VALUES (%s, %s, %s, %s)
                             ON CONFLICT (tenant_id, hmac_digest, key_version) DO NOTHING""", (t, d, v, e)).rowcount
    return n

if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("backup", "restore"): sys.exit(__doc__)
    if sys.argv[1] == "backup":
        s = backup(sys.argv[2], sys.argv[3]); print(f"backup ok bytes={s['bytes']}")
    else:
        restore(sys.argv[2], sys.argv[3]); print("restore ok")
