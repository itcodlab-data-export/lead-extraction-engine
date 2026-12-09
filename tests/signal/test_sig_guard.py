"""Static guard rules: each banned pattern is caught, clean code passes. Secrets are built at runtime (never literal)."""
import guard_rules as R

def names(hits): return {h[0] for h in hits}

def test_rls_and_sql_rules():
    assert "bypassrls" in names(R.code_rules("x.sql", "ALTER ROLE a BYPASSRLS;"))
    assert not R.code_rules("x.sql", "CREATE ROLE signal_app NOBYPASSRLS;")
    assert "session_set_tenant" in names(R.code_rules("x.py", "cur.execute(\"SET app.current_tenant_id = %s\")"))
    assert "session_set_tenant" in names(R.code_rules("x.sql", "select set_config('app.current_tenant_id', $1, false)"))
    assert not R.code_rules("x.sql", "select set_config('app.current_tenant_id', $1, true)")
    assert not R.code_rules("x.sql", "SET LOCAL app.current_tenant_id = 'x'")
    assert "tenant_header_trust" in names(R.code_rules("api.py", "t = request.headers['X-Tenant-Id']"))
    assert "vendor_sql" in names(R.code_rules("m.sql", "CREATE EXTENSION pgcrypto;"))

def test_campaign_events_pii_keys():
    assert "pii_in_campaign_events" in names(R.code_rules("j.py", "emit_event(c, t, 'x', {'email': e})"))
    assert "pii_in_campaign_events" in names(R.code_rules("j.py", "journal.emit_event(c, t, 'x', meta={'phone': p})"))
    assert not R.code_rules("j.py", "emit_event(c, t, 'x', {'count': 3})")

def test_secret_patterns():
    fakes = ["gh" + "p_" + "A" * 36, "sk" + "-" + "b" * 40, "AI" + "za" + "c" * 35, "EA" + "A" + "d" * 40,
             "wh" + "sec_" + "e" * 30, "hf" + "_" + "f" * 34, "KG" + "AT_" + "g" * 20, "GG" + "LE_" + "h" * 20,
             "-" * 5 + "BEGIN RSA PRIVATE KEY", "postgresql://" + "u:" + "pw@" + "host/db"]
    for f in fakes: assert R.secret_rules(f"x = '{f}'"), f
    assert not R.secret_rules("task-runner risk-score desk-top postgresql://localhost/db")

def test_ui_bans():
    bad = ['<div className="animate-ping"/>', '<span className="h-2 w-2 animate-pulse"/>', "@keyframes blink {}",
           "color: #D97757;", "background:#faf9f6", "<p>Powered by Claude</p>", "import { Sparkles } from 'lucide-react'",
           'className="bg-gradient-to-r from-purple-500"', 'className="bg-indigo-600"']
    for b in bad: assert R.ui_rules("apps/web/src/app/page.tsx", b), b
    assert "ui_raw_element" in names(R.ui_rules("apps/web/src/app/page.tsx", "<button onClick={f}>x</button>"))
    assert not R.ui_rules("apps/web/src/components/ui/button.tsx", "<button className={cn(base)} />")
    assert not R.ui_rules("apps/web/src/app/page.tsx", '<Button className="bg-[#0071E3]">Run</Button>')

def test_pii_scan():
    assert R.pii_rules("contact " + "jane.doe" + "@" + "gmail.com")
    assert not R.pii_rules("owner@example.com ops@acme.test")
    assert R.pii_rules("call " + "+91" + "9876543210")
    assert not R.pii_rules("+15555550100")

def test_append_only():
    assert R.append_only("a\nb\n", "a\nb\nc\n")
    assert not R.append_only("a\nb\n", "a\nB\nc\n")
    assert not R.append_only("a\nb\n", "a\n")

def test_write_only_upsert_rule():
    sql = 'c.execute("""INSERT INTO mail_vault (a) VALUES (%s)\n ON CONFLICT (tenant_id) DO UPDATE SET a = EXCLUDED.a""")'
    assert "writeonly_upsert" in names(R.code_rules("v.py", sql))
    assert not R.code_rules("v.py", 'c.execute("UPDATE mail_vault SET a = %s WHERE tenant_id = %s")')

def test_root_append_only_files_are_exactly_the_approved_three():
    import signal_bug_risk_guard as G
    assert G.APPEND_ONLY == ("STATE.md", "CHANGELOG.md", "ARCHITECTURE.md")
    assert not any(p.startswith(("core/", "sources/", "main.py", "config.py", "tools/check_pr_rules.py")) for p in G.ALLOWED)
