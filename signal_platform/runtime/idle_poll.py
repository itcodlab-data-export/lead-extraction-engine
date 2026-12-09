"""Adaptive idle-zero-poll (SIG-13): while idle the publisher makes ZERO database queries (so Neon Free can auto-suspend).
It blocks on Redis (BLPOP on the wake key) and touches Postgres only when woken, or once per reconcile interval (60 min)."""
import time
import redis as redislib
from signal_platform.runtime.outbox import WAKE_KEY

RECONCILE_SEC = 3600

class IdlePoller:
    def __init__(self, publisher, r, reconcile_sec=RECONCILE_SEC, clock=time.monotonic):
        self.pub, self.r, self.reconcile_sec, self.clock = publisher, r, reconcile_sec, clock
        self.last_reconcile = clock()

    def step(self, max_block_sec=30):
        """One loop iteration. Returns 'woken', 'reconcile' or 'idle'."""
        due = self.reconcile_sec - (self.clock() - self.last_reconcile)
        if due <= 0:
            self._drain(); self.last_reconcile = self.clock(); return "reconcile"
        try:
            got = self.r.blpop([WAKE_KEY], timeout=max(1, int(min(max_block_sec, due))))
        except redislib.RedisError:
            time.sleep(min(5, max_block_sec)); return "idle"           # Redis down: stay quiet, reconcile still runs
        if got:
            self._drain(); return "woken"
        return "idle"

    def _drain(self, max_rounds=50):
        for _ in range(max_rounds):
            if self.pub.publish_once() == 0: break
