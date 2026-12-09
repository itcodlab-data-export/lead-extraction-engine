"""M1 gate: checksum migrations (SIG-02) + signal_app least privilege (SIG-03). Real PostgreSQL 16."""
import os, shutil, tempfile
import psycopg, pytest
from signal_platform.db import migrate, session

def test_all_four_migrations_applied_with_checksums(db):
    applied, _ = db.applied
    expected = [v for v, _, _ in migrate.files()]
    assert applied == expected and expected[:4] == ["001", "002", "003", "004"]
    with db.admin() as a:
        rows = a.execute("SELECT version, filename, length(sha256_checksum) FROM schema_migrations ORDER BY version").fetchall()
    assert [r[0] for r in rows] == expected and all(r[2] == 64 for r in rows)

def test_double_apply_skips_cleanly(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and skipped == [v for v, _, _ in migrate.files()]

def test_tampered_applied_migration_fails_closed(db):
    d = tempfile.mkdtemp()
    try:
        for f in os.listdir(migrate.DEFAULT_DIR): shutil.copy(os.path.join(migrate.DEFAULT_DIR, f), d)
        with open(os.path.join(d, "002_credit_ledger.sql"), "a") as fh: fh.write("\n-- tampered\n")
        with pytest.raises(migrate.MigrationTamperError): migrate.apply(db.migrator_dsn, d)
    finally:
        shutil.rmtree(d)
    with db.admin() as a:   # nothing new recorded
        assert a.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == len(migrate.files())

def test_signal_app_role_attributes(db):
    with db.admin() as a:
        r = a.execute("""SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = 'signal_app'""").fetchone()
        assert r == (False, False, False, False)
        owned = a.execute("""SELECT count(*) FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner
                             WHERE r.rolname = 'signal_app' AND c.relnamespace = 'public'::regnamespace""").fetchone()[0]
        assert owned == 0

@pytest.mark.parametrize("sql", [
    "CREATE TABLE evil (x int)",
    "SELECT * FROM schema_migrations",
    "INSERT INTO schema_migrations VALUES ('999','x','y',now())",
    "SELECT * FROM industry_lead_locks",
    "SELECT * FROM industry_company_locks",
    "SELECT * FROM cross_industry_velocity",
    "UPDATE credit_ledger SET amount = 0",
    "DELETE FROM credit_ledger",
    "DELETE FROM campaign_events",
    "UPDATE admin_audit_log SET action = 'x'",
    "DELETE FROM erasure_tombstones",
    "TRUNCATE credit_ledger",
])
def test_signal_app_is_denied(db, sql):
    with db.app() as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with c.transaction(): c.execute(sql)

def test_append_only_trigger_even_for_owner(db):
    """Even the migration owner cannot rewrite the ledger: the trigger blocks UPDATE/DELETE for everyone."""
    tid, _ = db.new_tenant(credits_amount=5)
    with psycopg.connect(db.migrator_dsn, autocommit=True) as m:
        m.execute(f"SET app.current_tenant_id = '{tid}'")     # owner is also subject to FORCE RLS
        with pytest.raises(psycopg.errors.InsufficientPrivilege): m.execute("UPDATE credit_ledger SET amount = 0")
        with pytest.raises(psycopg.errors.InsufficientPrivilege): m.execute("DELETE FROM credit_ledger")

def test_runtime_role_is_not_migrator(db):
    with db.app() as c:
        assert c.execute("SELECT current_user AS u").fetchone()["u"] == "signal_app"
        assert session.current_tenant(c) is None

def test_definer_functions_are_pinned_and_lock_mgr_cannot_create(db):
    with db.admin() as a:
        rows = a.execute("""SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig FROM pg_proc p
                            WHERE p.pronamespace = 'public'::regnamespace AND p.prosecdef""").fetchall()
        names = {r[0] for r in rows}
        assert {"claim_industry_lead_locks", "reap_idle_locks", "apply_won_shield", "check_cross_industry_velocity"} <= names
        for name, owner, _, cfg in rows:
            assert owner == "signal_lock_mgr" and cfg == ["search_path=pg_catalog, public"], name
        assert a.execute("SELECT has_schema_privilege('signal_lock_mgr', 'public', 'CREATE')").fetchone()[0] is False
        assert a.execute("SELECT has_schema_privilege('signal_app', 'public', 'CREATE')").fetchone()[0] is False

def test_lock_function_refuses_foreign_tenant_context(db):
    a_t, ind = db.new_tenant()
    b_t, _ = db.new_tenant()
    with db.app() as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        with session.tenant_tx(c, a_t) as t:
            t.execute("SELECT claim_industry_lead_locks(%s, %s::smallint, %s, NULL, 'B2C', 30, 14)", (b_t, ind, ["a" * 64]))
