"""M30 gate: GitHub Actions bulk worker. stdout is numeric telemetry only (log_sanitizer): emails, phones, handles, quotes, company names,
URLs and DSNs never pass; a shard refuses plain-text connections and reports a missing secret as a fixed code; the workflow is manual only,
read-only, has no artifacts and never touches run2.yml. Synthetic values only."""
import logging, pathlib, uuid

import pytest

from signal_platform.runtime import bulk_shard as bs, log_sanitizer as ls

ROOT = pathlib.Path(__file__).resolve().parents[2]
LEAKS = ["buyer@example.com", "+919000000000", "@buyer_test", "Rate kya hai?", "Tubby Toys", "https://shop.example.com/x",
         "postgresql://db.example.com/x", "rediss://r.example.com:6379", "shard=1/4 email=a@b.example.com", "note=Hello World"]


@pytest.mark.parametrize("bad", LEAKS)
def test_sanitizer_never_passes_pii_or_urls(bad):
    assert ls.safe(bad) == ls.SUPPRESSED


def test_sanitizer_keeps_numeric_telemetry():
    ok = "shard=1/4 wave=2 candidates=120 staged=35 approved=14 rejected=21 elapsed_s=42"
    assert ls.safe(ok) == ok and ls.line(shard="2/4", state="succeeded", runs=1) == "shard=2/4 state=succeeded runs=1"
    assert ls.line(state="Has Space") == ls.SUPPRESSED and ls.safe("") == ls.SUPPRESSED


def test_exception_is_type_only():
    assert ls.exc(RuntimeError("postgresql://db.example.com")) == "event=error kind=runtimeerror"


def test_log_filter_rewrites_records(capsys):
    h = ls.install()
    try:
        logging.getLogger("signal.b2c").warning("b2c funnel by provider: %s", "youtube:ok=2 buyer@example.com")
        logging.getLogger("x").warning("runs=%d", 3)
        try:
            raise ValueError("https://leak.example.com")
        except ValueError:
            logging.getLogger("x").exception("boom")
    finally:
        logging.getLogger().removeHandler(h)
    err = capsys.readouterr().err
    assert "example.com" not in err and "youtube" not in err and "runs=3" in err and err.count(ls.SUPPRESSED) == 2


def test_env_check_needs_tls_and_reports_codes():
    assert bs.check_env("", "") == "no_database"
    assert bs.check_env("postgresql://db.example.com/x", "") == "no_tls_database"
    assert bs.check_env("postgresql://db.example.com/x?sslmode=require", "redis://r.example.com:6379") == "no_tls_redis"
    assert bs.check_env("postgresql://db.example.com/x?sslmode=require", "rediss://r.example.com:6379") == "ok"


def test_shard_targets_split_the_total():
    assert [bs.shard_target(100, 4, i) for i in range(1, 5)] == [25, 25, 25, 25]
    assert sum(bs.shard_target(101, 3, i) for i in range(1, 4)) == 101 and bs.shard_target(5, 8, 8) == 0


def test_main_missing_secret_is_a_code_not_a_failure(monkeypatch, capsys):
    for k in ("SIGNAL_APP_DSN", "DATABASE_URL", "SIGNAL_REDIS_URL", "REDIS_URL"): monkeypatch.delenv(k, raising=False)
    try:
        assert bs.main(["--shard", "1", "--of", "4", "--target", "100"]) == 0
        assert bs.main(["--shard", "5", "--of", "4"]) == 2 and bs.main(["--shard", "1", "--of", "9"]) == 2
        assert bs.main(["--shard", "1", "--of", "2", "--campaign", "not-a-uuid"]) == 2
    finally:
        for h in list(logging.getLogger().handlers): logging.getLogger().removeHandler(h)
    out = capsys.readouterr().out.split("\n")
    assert out[0] == "shard=1/4 status=no_database" and out[1] == "event=bad_input"


def test_run_loop_only_runs_the_named_campaign(monkeypatch):
    from signal_platform.runtime import runner, scheduler
    want, other = str(uuid.uuid4()), str(uuid.uuid4())
    ran, lines, t = [], [], iter(range(0, 10000, 5))

    def refill(conn, q):
        for cid in (other, want): q.push("t1", {"campaign_id": cid, "fencing_token": 1})
        return 2
    monkeypatch.setattr(scheduler, "refill", refill)
    monkeypatch.setattr(runner, "run_campaign", lambda conn, tid, cid, tok, wid, redis: ran.append(cid) or "SUCCEEDED")
    st = bs.run(1, 2, campaign=want, target=50, seconds=600, conn=None, redis=None, clock=lambda: next(t), out=lines.append)
    assert ran == [want] and st["runs"] == 1 and st["succeeded"] == 1
    assert all(ls.safe(x) == x for x in lines) and lines[-1].startswith("shard=1/2 event=done")
    ran.clear()
    monkeypatch.setattr(scheduler, "refill", lambda conn, q: (q.push("t1", {"campaign_id": other, "fencing_token": 1}), 1)[1])
    assert bs.run(1, 2, campaign=want, seconds=600, clock=lambda: next(t), out=lines.append)["runs"] == 0 and ran == []   # not queued: stops


def test_workflow_is_manual_read_only_no_artifacts():
    raw = (ROOT / ".github/workflows/signal_bulk_worker.yml").read_text()
    on = raw.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert [l.strip() for l in on.splitlines() if l.startswith("  ") and not l.startswith("   ")] == ["workflow_dispatch:"]
    for name in ("campaign_id:", "total_shards:", "target_leads:"): assert f"      {name}" in on
    assert '"8"]' in on and 'default: "4"' in on
    assert "\npermissions:\n  contents: read\n" in raw and "pull_request" not in raw and "schedule" not in raw
    assert "upload-artifact" not in raw and "actions/cache" not in raw and "run2" not in raw and "echo $" not in raw
    assert "shard: ${{ fromJSON(needs.plan.outputs.shards) }}" in raw and "persist-credentials: false" in raw
    runs = [l for l in raw.splitlines() if l.strip().startswith("run:")]
    assert runs and not any("${{" in l for l in runs)                                  # inputs reach the shell only through env
    assert "rediss://" not in raw and "postgresql://" not in raw                       # no connection strings in the file
