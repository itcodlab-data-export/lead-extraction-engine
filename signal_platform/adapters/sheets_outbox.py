"""Independent batched Google Sheets outbox worker (SIG-19). Idempotent upsert keyed by Lead_Key (contact id), so a retry
after 429 never duplicates rows. 429/5xx -> exponential backoff with jitter. The real client uses gspread (needs a service
account = HITL); tests use an in-memory client with the same 2-method interface."""
import random, time

HEADERS = ["Lead_Key", "Full_Name", "Role_Title", "Company", "Domain", "Email", "Phone", "Stage", "Origin", "Delivered_At"]

class RateLimited(Exception):
    """Sheets API answered 429 (or a retryable 5xx)."""

class SheetsSink:
    def __init__(self, client, max_retries=6, base_delay=1.0, sleep=time.sleep):
        self.client, self.max_retries, self.base_delay, self.sleep = client, max_retries, base_delay, sleep
        self.retries = 0

    def _call(self, fn, *a):
        for attempt in range(self.max_retries + 1):
            try:
                return fn(*a)
            except RateLimited:
                if attempt == self.max_retries: raise
                self.retries += 1
                self.sleep(min(64, self.base_delay * 2 ** attempt) + random.uniform(0, 0.5))

    def upsert(self, rows):
        """rows: list of dicts with HEADERS keys. One read + one batched write per call. Returns (updated, appended)."""
        existing = self._call(self.client.read_keys)            # {lead_key: row_number}
        updates, appends = [], []
        for r in rows:
            vals = [str(r.get(h, "") or "") for h in HEADERS]
            (updates.append((existing[r["Lead_Key"]], vals)) if r["Lead_Key"] in existing else appends.append(vals))
        if updates or appends: self._call(self.client.write, updates, appends)
        return len(updates), len(appends)

class GspreadClient:
    """Real client (used only with live credentials: GOOGLE_SA_JSON + SIGNAL_SHEET_ID)."""
    def __init__(self, worksheet):
        self.ws = worksheet

    def _wrap(self, fn, *a):
        import gspread
        try:
            return fn(*a)
        except gspread.exceptions.APIError as e:
            if getattr(e.response, "status_code", 0) in (429, 500, 502, 503): raise RateLimited() from e
            raise

    def read_keys(self):
        col = self._wrap(self.ws.col_values, 1)
        return {k: i + 1 for i, k in enumerate(col) if i > 0 and k}

    def write(self, updates, appends):
        if updates:
            self._wrap(self.ws.batch_update, [{"range": f"A{n}", "values": [v]} for n, v in updates], value_input_option="RAW")
        if appends: self._wrap(self.ws.append_rows, appends, value_input_option="RAW")
