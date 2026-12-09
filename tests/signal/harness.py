"""Fresh PostgreSQL 16 database per test session: roles with runtime-generated passwords, real migrations,
tenant factory. Admin DSN comes from SIGNAL_TEST_ADMIN_DSN (default: local superuser over the unix socket)."""
import os, secrets, uuid
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from signal_platform.db import migrate, session, credits

ADMIN_DSN = os.environ.get("SIGNAL_TEST_ADMIN_DSN", "dbname=postgres")
HOST = os.environ.get("SIGNAL_TEST_HOST", "localhost")

class Harness:
    def setup(self):
        self.dbname = "signal_test_" + secrets.token_hex(4)
        self._pw = {r: secrets.token_urlsafe(24) for r in ("signal_migrator", "signal_app")}
        with psycopg.connect(ADMIN_DSN, autocommit=True) as a:
            for (d,) in a.execute("SELECT datname FROM pg_database WHERE datname LIKE 'signal_test_%'").fetchall():
                a.execute(f'DROP DATABASE "{d}" WITH (FORCE)')
            for r in ("signal_app", "signal_lock_mgr", "signal_migrator"):
                a.execute(f"DROP ROLE IF EXISTS {r}")
            a.execute("CREATE ROLE signal_migrator LOGIN CREATEROLE NOSUPERUSER PASSWORD %s" % _lit(a, self._pw["signal_migrator"]))
            a.execute(f'CREATE DATABASE "{self.dbname}" OWNER signal_migrator')
        self.migrator_dsn = self._dsn("signal_migrator")
        self.applied = migrate.apply(self.migrator_dsn)
        with psycopg.connect(ADMIN_DSN, autocommit=True) as a:
            a.execute("ALTER ROLE signal_app LOGIN PASSWORD %s" % _lit(a, self._pw["signal_app"]))
        self.app_dsn = self._dsn("signal_app")
        self.admin_db_dsn = make_conninfo(ADMIN_DSN, dbname=self.dbname)

    def _dsn(self, role):
        return make_conninfo(host=HOST, dbname=self.dbname, user=role, password=self._pw[role])

    def teardown(self):
        with psycopg.connect(ADMIN_DSN, autocommit=True) as a:
            a.execute(f'DROP DATABASE IF EXISTS "{self.dbname}" WITH (FORCE)')

    def app(self):
        return session.connect(self.app_dsn)

    def admin(self):
        """Superuser connection to the test DB - ONLY for time travel / inspection in tests."""
        return psycopg.connect(self.admin_db_dsn, autocommit=True)

    def new_tenant(self, industry="saas_b2b", credits_amount=0, **quota):
        tid = str(uuid.uuid4())
        with self.app() as c, session.tenant_tx(c, tid, "SUPER_ADMIN"):
            ind = c.execute("SELECT id FROM industries WHERE slug = %s", (industry,)).fetchone()["id"]
            c.execute("INSERT INTO tenants (id, name, primary_industry_id) VALUES (%s, %s, %s)", (tid, "t-" + tid[:8], ind))
            cols = {"daily_lock_quota": 500, "max_won_shields_per_30d": 10, "daily_credit_cap": 100000, **quota}
            names = ", ".join(cols)
            c.execute(f"INSERT INTO tenant_quotas (tenant_id, {names}) VALUES (%s, {', '.join(['%s'] * len(cols))})",
                      (tid, *cols.values()))
            c.execute("INSERT INTO tenant_credit_balances (tenant_id) VALUES (%s)", (tid,))
            if credits_amount: credits.grant_manual_credits(c, tid, credits_amount, actor_user_id=None, reason="test")
        return tid, ind

def _lit(conn, value):
    return sql.Literal(value).as_string(conn)
