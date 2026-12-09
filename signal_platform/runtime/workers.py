"""Stateless 2-pool workers. FAST = HTTP/API connectors, HEAVY = browser work (recycled every N pages).
Caps are configurable; the defaults are INITIAL capacity targets, not load-tested numbers (see ARCHITECTURE.md)."""
import concurrent.futures as cf, os

FAST_WORKERS = int(os.environ.get("SIGNAL_FAST_WORKERS", "8"))          # target range 8-12
HEAVY_WORKERS = int(os.environ.get("SIGNAL_HEAVY_WORKERS", "2"))        # target range 2-3
BROWSER_RECYCLE_PAGES = int(os.environ.get("SIGNAL_BROWSER_RECYCLE", "25"))

class Pool:
    def __init__(self, kind, cap, recycle_every=None, factory=None):
        self.kind, self.cap, self.recycle_every = kind, cap, recycle_every
        self.factory = factory                      # creates a browser/session resource; None for FAST
        self.pages, self.recycled, self._res = 0, 0, None
        self.ex = cf.ThreadPoolExecutor(max_workers=cap, thread_name_prefix=f"signal-{kind.lower()}")

    def resource(self):
        if self.factory is None: return None
        if self._res is None or (self.recycle_every and self.pages >= self.recycle_every):
            if self._res is not None and hasattr(self._res, "close"): self._res.close()
            if self._res is not None: self.recycled += 1
            self._res, self.pages = self.factory(), 0
        self.pages += 1
        return self._res

    def submit(self, fn, *a):
        return self.ex.submit(fn, self.resource(), *a) if self.factory else self.ex.submit(fn, *a)

    def shutdown(self):
        self.ex.shutdown(wait=True)
        if self._res is not None and hasattr(self._res, "close"): self._res.close()

def pools(browser_factory=None):
    return {"FAST": Pool("FAST", FAST_WORKERS), "HEAVY": Pool("HEAVY", HEAVY_WORKERS, BROWSER_RECYCLE_PAGES, browser_factory)}
