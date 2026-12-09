"""Static bug-risk rules for The Signal (pure functions; no git, no IO except reading given text).
Each rule returns a list of (rule_name, line_no, message). Patterns are written so they never match themselves."""
import ast, re

CODE_EXT = (".py", ".sql", ".ts", ".tsx", ".js", ".mjs", ".css")
UI_EXT = (".ts", ".tsx", ".js", ".mjs", ".css")
PII_KEYS = {"email", "phone", "full_name", "first_name", "last_name", "name", "address", "mobile", "whatsapp"}

CODE_RULES = [
    ("bypassrls", re.compile(r"(?i)(?<!no)bypassrls")),
    ("session_set_tenant", re.compile(r"(?i)\bset\s+(session\s+)?app\.current_tenant_id|set_config\(\s*'app\.current_tenant_id'\s*,[^)]*,\s*false\s*\)")),
    ("tenant_header_trust", re.compile(r"(?i)x[-_]tenant[-_]id")),
    ("vendor_sql", re.compile(r"(?i)\bcreate\s+extension\b|\bneon_[a-z_]+\(|@neondatabase|\bpg_cron\b|\bpgvector\b")),
]
SECRET_RULES = [
    ("secret_kaggle", re.compile(r"\bKGAT_[A-Za-z0-9]{12,}")),
    ("secret_ggle", re.compile(r"\bGGLE_[A-Za-z0-9]{12,}")),
    ("secret_google_api", re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}")),
    ("secret_github", re.compile(r"\b(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("secret_hf", re.compile(r"\bhf_[A-Za-z0-9]{20,}")),
    ("secret_sk", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("secret_whsec", re.compile(r"\bwhsec_[A-Za-z0-9]{12,}")),
    ("secret_meta_token", re.compile(r"\bEAA[0-9A-Za-z]{20,}")),
    ("secret_private_key", re.compile(r"-{5}BEGIN [A-Z ]*PRIVATE KEY")),
    ("secret_db_url_password", re.compile(r"postgres(?:ql)?://[^/\s:@]+:[^@\s]+@")),
]
UI_RULES = [
    ("ui_blink_pulse", re.compile(r"animate-(ping|pulse)\b|@keyframes\s+(blink|pulse|ping)\b|\b(radar|beacon)[-_](ring|pulse)")),
    ("ui_claude_colors", re.compile(r"(?i)#(FAF9F6|F5F4EF|D97757|CC785C)\b")),
    ("ui_claude_copy", re.compile(r"\b(Claude|Anthropic)\b|(?i:\bai magic\b)")),
    ("ui_ai_icons", re.compile(r"\b(Sparkles|Wand2)\b")),
    ("ui_purple_gradient", re.compile(r"\b(from|via|to|bg|text|border)-(purple|violet|fuchsia)-\d|\bbg-indigo-600\b")),
]
RAW_EL = re.compile(r"<(button|input|table)\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+\.)+[A-Za-z]{2,}\b")
SAFE_EMAIL_DOMAIN = re.compile(r"@(([a-z0-9\-]+\.)*(example\.(com|org|net)|test|invalid|localhost)|[a-z0-9.\-]+\.(test|invalid|example))$", re.I)
PHONE = re.compile(r"(?<![\w.])\+\d{10,14}\b")
SAFE_PHONE = re.compile(r"^\+(1555|91900000|44700900)\d*$")

def _hits(rules, text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for name, rx in rules:
            if rx.search(line): out.append((name, i, line.strip()[:120]))
    return out

WRITE_ONLY_UPSERT = re.compile(r"INSERT INTO mail_vault[^;]{0,800}?ON CONFLICT", re.S | re.I)   # L-005: EXCLUDED needs SELECT

def code_rules(path, text):
    extra = [("writeonly_upsert", text[:m.start()].count("\n") + 1, "upsert on a write-only column table") for m in WRITE_ONLY_UPSERT.finditer(text)]
    return _hits(CODE_RULES, text) + extra + (_event_pii(text) if path.endswith(".py") else [])

def _event_pii(text):
    """campaign_events must never receive PII keys: any emit_event(...) dict literal with a PII key fails."""
    try: tree = ast.parse(text)
    except SyntaxError as e: return [("python_syntax", e.lineno or 0, "unparseable")]
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "emit_event":
            for d in [a for a in list(n.args) + [k.value for k in n.keywords] if isinstance(a, ast.Dict)]:
                for k in d.keys:
                    if isinstance(k, ast.Constant) and str(k.value).lower() in PII_KEYS:
                        out.append(("pii_in_campaign_events", n.lineno, f"key {k.value!r}"))
    return out

def secret_rules(text):
    return [(n, i, "secret-like value (redacted)") for n, i, _ in _hits(SECRET_RULES, text)]

def ui_rules(path, text):
    out = _hits(UI_RULES, text)
    if path.endswith(".tsx") and "/components/ui/" not in path:
        out += [("ui_raw_element", i, ln) for _, i, ln in _hits([("raw", RAW_EL)], text)]
    return out

def pii_rules(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for m in EMAIL.finditer(line):
            if not SAFE_EMAIL_DOMAIN.search(m.group(0)): out.append(("pii_email", i, "email-like value (redacted)"))
        for m in PHONE.finditer(line):
            if not SAFE_PHONE.match(m.group(0)): out.append(("pii_phone", i, "phone-like value (redacted)"))
    return out

def append_only(old, new):
    """Root STATE.md / CHANGELOG.md may only grow at the end."""
    return new.startswith(old) or (not old.endswith("\n") and new.startswith(old + "\n"))
