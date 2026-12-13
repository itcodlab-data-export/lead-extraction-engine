"""Zero-PII stdout for public CI logs (GitHub Actions bulk worker). Only `key=value` telemetry whose keys are lower-case codes and whose
values are numbers, `n/m` shard fractions or fixed lower-case codes is printed; every other log line becomes `event=log_suppressed`, and an
exception is reduced to its type name. Emails, phones, handles, quotes, company names, URLs, hosts and DSNs can never pass: they contain
characters (@ . : / upper-case letters, spaces inside a value) that the value pattern rejects."""
import logging, re

PAIR = re.compile(r"^[a-z_]{1,24}=(?:-?\d{1,12}(?:\.\d{1,3})?|\d{1,3}/\d{1,3}|[a-z_]{1,24})$")
SUPPRESSED = "event=log_suppressed"

def safe(line):
    """`line` when every space-separated token is an allowed key=value pair, else SUPPRESSED."""
    toks = str(line or "").split()
    return " ".join(toks) if toks and len(toks) <= 24 and all(PAIR.match(t) for t in toks) else SUPPRESSED

def line(**kw):
    """Build one telemetry line from keyword counts / codes, already checked: `shard=1/4 wave=2 staged=35`."""
    return safe(" ".join(f"{k}={v}" for k, v in kw.items()))

def exc(e):
    """An exception as a fixed telemetry line: its type name only, never its message (messages can hold a DSN or a URL)."""
    name = re.sub(r"[^A-Za-z]", "", type(e).__name__)[:24].lower() or "error"
    return safe(f"event=error kind={name}")

class Filter(logging.Filter):
    """Rewrites every record to its safe form; exception info and arguments are dropped."""
    def filter(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            msg = ""
        record.msg, record.args, record.exc_info, record.exc_text, record.stack_info = safe(msg), None, None, None, None
        return True

def install(level=logging.INFO):
    """Route all logging through one stdout handler with the filter (root logger; earlier handlers removed)."""
    root = logging.getLogger()
    for h in list(root.handlers): root.removeHandler(h)
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    h.addFilter(Filter())
    root.addHandler(h); root.setLevel(level)
    logging.captureWarnings(True)
    return h
