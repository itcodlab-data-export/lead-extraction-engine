"""Checksum-verified migration runner (SIG-02). Runs as the migration owner role (never the runtime role).
Already-applied identical files are skipped; an applied file whose content changed fails closed."""
import hashlib, os, re, sys
import psycopg

DEFAULT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "migrations_signal")
NAME = re.compile(r"^(\d{3}[a-z]?)_[a-z0-9_]+\.sql$")

class MigrationTamperError(RuntimeError):
    """An already-applied migration file no longer matches its recorded checksum."""

def files(directory=DEFAULT_DIR):
    out = []
    for f in sorted(os.listdir(directory)):
        m = NAME.match(f)
        if m: out.append((m.group(1), f, os.path.join(directory, f)))
    versions = [v for v, _, _ in out]
    if len(versions) != len(set(versions)): raise RuntimeError("duplicate migration version")
    return out

def sha256(path):
    with open(path, "rb") as fh: return hashlib.sha256(fh.read()).hexdigest()

def ensure_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version TEXT PRIMARY KEY, filename TEXT NOT NULL, sha256_checksum TEXT NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    conn.execute("REVOKE ALL ON schema_migrations FROM PUBLIC")

def apply(dsn, directory=DEFAULT_DIR):
    """Returns (applied, skipped) version lists. Raises MigrationTamperError on checksum mismatch."""
    applied, skipped = [], []
    with psycopg.connect(dsn, autocommit=False) as conn:
        with conn.transaction():
            ensure_table(conn)
            conn.execute("LOCK TABLE schema_migrations IN EXCLUSIVE MODE")  # one runner at a time
            done = {v: c for v, c in conn.execute("SELECT version, sha256_checksum FROM schema_migrations")}
            for version, name, path in files(directory):
                digest = sha256(path)
                if version in done:
                    if done[version] != digest:
                        raise MigrationTamperError(f"migration {name} changed after it was applied")
                    skipped.append(version); continue
                with open(path, encoding="utf-8") as fh: sql = fh.read()
                conn.execute(sql)
                conn.execute("INSERT INTO schema_migrations (version, filename, sha256_checksum) VALUES (%s, %s, %s)",
                             (version, name, digest))
                applied.append(version)
    return applied, skipped

def current_revision(conn):
    row = conn.execute("SELECT max(version) FROM schema_migrations").fetchone()
    return row[0] if row else None

if __name__ == "__main__":
    dsn = os.environ.get("SIGNAL_MIGRATOR_DSN")
    if not dsn: sys.exit("SIGNAL_MIGRATOR_DSN not set")
    a, s = apply(dsn)
    print(f"migrations applied={len(a)} skipped={len(s)}")
