"""Signal test harness entry: real PostgreSQL 16 (no SQLite). Each session creates a fresh database, roles and
ephemeral test-only keys/passwords (generated at runtime, never printed or stored).
Legacy `pytest tests` (ci.yml, pre-commit) does not collect these tests unless SIGNAL_TESTS=1."""
import os, secrets, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

if os.environ.get("SIGNAL_TESTS") != "1":
    collect_ignore_glob = ["test_*.py", "*/test_*.py"]
else:
    import pytest
    for p in (HERE, ROOT, os.path.join(ROOT, "tools", "signal")):
        if p not in sys.path: sys.path.insert(0, p)
    from apikit import world  # noqa: E402,F401  (module-scoped API fixture shared by M2+ tests)
    for k in ("CONTACT_LOCK_HMAC_KEY", "ERASURE_HMAC_KEY", "JWT_SECRET"):
        os.environ.setdefault(k, secrets.token_hex(32))

    @pytest.fixture(scope="session")
    def db():
        import harness
        h = harness.Harness()
        h.setup()
        yield h
        h.teardown()

    @pytest.fixture(autouse=True)
    def _pinned_query_rounds(monkeypatch):
        """F17: campaigns start at a per-campaign query offset; tests that pin absolute rounds run with offset 0 (test_sig_m41 covers it on)."""
        monkeypatch.setenv("SIGNAL_QUERY_OFFSET", "0")
        monkeypatch.delenv("SIGNAL_WORKER_POOL", raising=False)

    @pytest.fixture(autouse=True)
    def _fresh_circuit_breaker():
        """The per-host circuit breaker is process-wide state: each test starts with every host closed."""
        from signal_platform.adapters import b2b_http, provider_pool
        b2b_http.breaker_reset()
        provider_pool.reset()                                   # key-pool cool-downs are process-wide too
        yield
