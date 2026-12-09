"""Weighted per-tenant fair queue (SIG-06): deficit round-robin across tenants so one tenant's backlog can never
starve the others. Pure in-memory structure; the orchestrator refills it from list_queued_campaigns()."""
import collections

class FairQueue:
    def __init__(self, quantum=1):
        self.q = collections.OrderedDict()        # tenant -> deque of jobs
        self.weight, self.deficit, self.quantum = {}, collections.Counter(), quantum

    def push(self, tenant, job, weight=1):
        if tenant not in self.q: self.q[tenant] = collections.deque()
        self.weight[tenant] = max(1, int(weight))
        self.q[tenant].append(job)

    def __len__(self):
        return sum(len(d) for d in self.q.values())

    def pop(self):
        """Next job, or None. Each visit grants a tenant `weight * quantum` credits; one job costs 1."""
        for _ in range(2 * max(1, len(self.q))):
            if not self.q: return None
            tenant, jobs = next(iter(self.q.items()))
            if self.deficit[tenant] <= 0: self.deficit[tenant] += self.weight[tenant] * self.quantum
            job = jobs.popleft(); self.deficit[tenant] -= 1
            if not jobs:
                del self.q[tenant]; self.deficit.pop(tenant, None)
            elif self.deficit[tenant] <= 0:
                self.q.move_to_end(tenant)
            return tenant, job
        return None
