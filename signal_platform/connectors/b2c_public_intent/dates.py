"""Post dates from search results / feeds: relative ('3 days ago') and absolute ('Mar 12, 2026', ISO). Returns aware UTC datetimes or None."""
import datetime as dt, re

UTC = dt.timezone.utc
REL = re.compile(r"(\d+)\s*(minute|hour|day|week|month|year)s?\s+ago", re.I)
DAYS = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365}
FORMATS = ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y")

def parse(text, now=None):
    now = now or dt.datetime.now(UTC)
    s = str(text or "").strip()
    if not s: return None
    if s.lower() in ("yesterday",): return now - dt.timedelta(days=1)
    m = REL.search(s)
    if m: return now - dt.timedelta(days=int(m.group(1)) * DAYS[m.group(2).lower()])
    out = None
    try:
        out = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        for f in FORMATS:
            try:
                out = dt.datetime.strptime(s, f); break
            except ValueError:
                continue
    if out is None: return None
    out = out if out.tzinfo else out.replace(tzinfo=UTC)
    out = out.astimezone(UTC)
    return out if out <= now + dt.timedelta(days=1) else None

def age_days(date, now):
    return max(0.0, (now - date).total_seconds() / 86400)
