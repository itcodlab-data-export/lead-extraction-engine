// Typed client for The Signal FastAPI (signal_platform/api). No mock data: every screen reads from here.
export const API_BASE = process.env.NEXT_PUBLIC_SIGNAL_API ?? "http://localhost:8000";
const TOKEN_KEY = "signal.token";

export type Role = "SUPER_ADMIN" | "TENANT_ADMIN" | "MEMBER";
export type Stage = "New" | "Contacted" | "Qualified" | "Won" | "Lost";
export interface Me { user_id: string; tenant_id: string; role: Role }
export interface Overview {
  workspace: string | null; industry: string | null; active_campaigns: number; zero_credit_skips_30d: number;
  credits: { balance: number; reserved: number; available: number };
  quota: { daily_credit_cap: number; consumed_today: number; daily_lock_quota: number; max_concurrent_campaigns: number; tier: string };
  search?: { serper: "OK" | "QUOTA_EXHAUSTED" | "NO_KEY" | "UNKNOWN" };
}
export interface Icp {
  target_buyer_segments?: string[]; target_keywords?: string[]; target_locations?: string[];
  target_lead_count?: number | null; required_contact_fields?: string[]; mode?: string | null; max_waves?: number | null;
}
export interface Client { id: string; name: string; offering: string | null; created_at: string }
export interface Campaign {
  id: string; name: string; state: string; campaign_mode: "B2B" | "B2C" | "HYBRID"; country_code: string | null; state_slug: string | null;
  city_slug: string | null; max_signal_age_days: number; exclusivity_days: number; recipe: { connectors?: string[] };
  client_id: string | null; icp: Icp;
  accepted: number; rejected: number; dlq: number; created_at: string;
  hold?: { reserved_amount: number; consumed_amount: number; status: string } | null;
}
export interface IndustryPack { pack: string; label: string; country: string; sub_niches: { key: string; label: string; mode: "B2B" | "B2C" }[] }
export interface Lead {
  id: string; full_name: string | null; role_title: string | null; email: string | null; phone: string | null; profile_url: string | null;
  crm_stage: Stage; reaction_tag: string | null; rating_stars: number | null; not_my_buyer: boolean; origin_class: string;
  country_code: string | null; company: string | null; domain: string | null; client: string | null; created_at: string; engaged_at: string | null;
  lock?: { locked_until: string | null; idle_release_at: string | null; won_shield_until: string | null; engaged_at: string | null } | null;
  won_shield?: string | null;
  signal_reason_type: string | null; pain_or_achievement: string | null; matched_terms: string[]; evidence_snippet: string | null;
  source_url: string | null; outreach_hook: string | null;
  platform: string | null; public_handle: string | null; post_date: string | null; freshness_badge: string | null;
  buyer_quote?: string | null; parent_context?: string | null; public_contact_in_post?: string | null;
  discovery?: "DIRECT" | "CONTAINER" | null; sub_niche?: string | null;
  qa_status?: "passed" | "review" | "scrap" | null; qa_reason?: string | null; qa_checked_at?: string | null;
  mode?: "B2B" | "B2C" | null; email_verification_status?: "mx_verified" | "phone_only" | "public_thread" | null;
  icp_fit_score?: number | null; intent_freshness_score?: number | null; contactability_score?: number | null;
  lead_score?: number | null; lead_tier?: "HOT" | "WARM" | null; last_seen_at?: string | null;
}
export type LeadFilters = { stage?: string; client?: string; mode?: string; tier?: string; mx_verified?: string; qa?: string; q?: string };
export type ScrapReason = "broker" | "seller_ad" | "portal" | "off_geo" | "not_a_buyer" | "duplicate" | "spam" | "other";
export interface QaMetrics {
  leads: { passed: number; review: number; scrap: number; unchecked: number }; total: number; scrap_rate: number;
  reasons: { status: "scrap" | "review"; reason: string; n: number }[];
  patterns: Record<string, { candidate: number; auto_active: number; disabled: number }>; pattern_hits: number;
}
export const DROP_LABELS: Record<string, string> = {
  serper_quota: "Search quota", off_geo: "Outside target area", broker_spam: "Broker or portal", directory_domain: "Directory site",
  competitor: "Competitor", suppressed_domain: "Suppressed domain", invalid_mx: "Email domain cannot receive mail", no_contact: "No contact found",
  duplicate: "Already found", low_score: "Score below 60", crawl_timeout: "Site did not load",
};
export interface RunProgress {
  run_id?: string | null; live: boolean; state?: string; status?: string; progress_pct?: number; current_stage?: string; current_step_detail?: string;
  elapsed_seconds?: number; events?: { at: string; text: string }[];
  funnel?: { candidates_found: number; filtered_out: number; sites_crawled: number; contacts_found: number; leads_accepted: number; leads_rejected: number };
  drop_reasons?: Record<string, number>; discovery_provider_used?: string | null; stalled?: boolean;
  wave?: { current: number; total: number; name?: string } | null; target?: number | null;
  stop_reason?: "target_reached" | "supply_exhausted" | "budget_cap" | null;
  providers?: Record<string, { posts: number; fails: number; last: number | null }>;
}
export interface Page<T> { total: number; page: number; size: number; items: T[] }
export interface Connector { name: string; pool: string; signal: string; enabled: boolean; missing_credentials: string[]; free?: boolean }
export interface BlockItem { id: number; category: string; match_type: string; value: string; created_at: string }
export interface Insights {
  series: { day: string; accepted: number; rejected: number }[]; reasons: { reason: string; n: number }[];
  stages: { stage: string; n: number }[];
  quality?: { total: number; hot: number; warm: number; mx_verified: number; phone_only: number; public_thread: number; b2b: number; b2c: number; avg_score: number | null };
  drop_reasons?: { reason: string; n: number }[];
  benchmarks: { metric: string; value: number; k_tenants: number }[]; benchmark_note: string | null;
}
export interface TenantRow {
  id: string; name: string; status: string; industry: string; tier: string; daily_credit_cap: number; daily_lock_quota: number;
  max_concurrent_campaigns: number; max_won_shields_per_30d: number; created_at: string;
}
export interface ConnectorHealth { name: string; pool: string; missing_credentials: string[]; runs: number; done: number; failed: number; blocked: number; rate_limited: number }
export interface Console {
  version: string; migration_revision: string; rollback: string; changelog_tail: string[];
  sig_register: { id: string; requirement: string; implementation: string; owner: string; status: string }[];
  incidents: { id: number; severity: string; code: string; message: string; sig_ids: string[]; created_at: string; resolved_at: string | null }[];
  lessons: { id: string; title: string }[]; backup: Record<string, unknown>;
}
export interface Suppression { id: number; domain: string; reason: string; created_at: string }
export interface SignalEvent { id: number; type: string; meta: Record<string, unknown>; at: string }

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) { super(typeof detail === "string" ? detail : `HTTP ${status}`); }
}

export const token = {
  // Kept in localStorage so one sign-in works in every tab and survives a browser restart until the token expires (30 days, server-set).
  // A token left in sessionStorage by the older build is moved over once.
  get(): string | null {
    try {
      const old = window.sessionStorage.getItem(TOKEN_KEY);
      if (old) { window.localStorage.setItem(TOKEN_KEY, old); window.sessionStorage.removeItem(TOKEN_KEY); }
      return window.localStorage.getItem(TOKEN_KEY);
    } catch { return null; }
  },
  set(v: string | null) {
    try {
      window.sessionStorage.removeItem(TOKEN_KEY);
      if (v) window.localStorage.setItem(TOKEN_KEY, v); else window.localStorage.removeItem(TOKEN_KEY);
    } catch { /* storage unavailable */ }
  },
};

const REFRESHED_KEY = "signal.refreshed_at";

/** Swap the stored token for a fresh one at most once an hour while the dashboard is open (server caps it at 30 days from sign-in). */
export async function keepSessionFresh(): Promise<void> {
  try {
    const last = Number(window.localStorage.getItem(REFRESHED_KEY) || 0);
    if (!token.get() || Date.now() - last < 3_600_000) return;
    const r = await api.refresh();
    token.set(r.access_token);
    window.localStorage.setItem(REFRESHED_KEY, String(Date.now()));
  } catch { /* an expired token is cleared by req(); the shell then shows the login page */ }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const t = token.get();
  if (t) headers.set("Authorization", `Bearer ${t}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try { detail = (await res.json()).detail; } catch { /* not json */ }
    if (res.status === 401) token.set(null);
    throw new ApiError(res.status, detail);
  }
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

const body = (v: unknown) => JSON.stringify(v);
const qs = (q: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== "") p.set(k, String(v)); });
  return p.toString();
};

export const api = {
  login: (tenant_id: string, login: string, password: string) =>
    req<{ access_token: string; role: Role }>("/v1/auth/token", { method: "POST", body: body({ tenant_id, login, password }) }),
  refresh: () => req<{ access_token: string; role: Role }>("/v1/auth/refresh", { method: "POST" }),
  me: () => req<Me>("/v1/me"),
  overview: () => req<Overview>("/v1/overview"),
  industries: () => req<{ id: number; slug: string; name: string }[]>("/v1/industries"),
  connectors: () => req<Connector[]>("/v1/connectors"),
  toggleConnector: (name: string, enabled: boolean) => req(`/v1/connectors/${name}`, { method: "PUT", body: body({ enabled }) }),
  campaigns: () => req<Campaign[]>("/v1/campaigns"),
  packs: () => req<{ packs: IndustryPack[] }>("/v1/campaigns/packs"),
  ingestContainers: (id: string, v: { urls: string[] }) =>
    req<{ container_urls: number; container_rows: number; dropped_rows: number }>(`/v1/campaigns/${id}/ingest-containers`, { method: "POST", body: body(v) }),
  campaign: (id: string) => req<Campaign>(`/v1/campaigns/${id}`),
  createCampaign: (v: Record<string, unknown>, key: string) =>
    req<{ id: string; state: string }>("/v1/campaigns", { method: "POST", body: body(v), headers: { "Idempotency-Key": key } }),
  campaignAction: (id: string, action: "pause" | "resume" | "cancel") => req<{ state: string }>(`/v1/campaigns/${id}/${action}`, { method: "POST" }),
  clients: () => req<Client[]>("/v1/clients"),
  createClient: (v: { name: string; offering?: string | null }) => req<Client>("/v1/clients", { method: "POST", body: body(v) }),
  leads: (q: Record<string, string | number | undefined>) => req<Page<Lead>>(`/v1/leads?${qs(q)}`),
  runProgress: (id: string) => req<RunProgress>(`/v1/runs/${id}/progress`),
  lead: (id: string) => req<Lead>(`/v1/leads/${id}`),
  patchLead: (id: string, v: Partial<{ crm_stage: Stage; reaction_tag: string; rating_stars: number; won_shield_days: number }>) =>
    req<Lead>(`/v1/leads/${id}`, { method: "PATCH", body: body(v) }),
  notMyBuyer: (id: string) => req(`/v1/leads/${id}/not-my-buyer`, { method: "POST" }),
  markScrap: (id: string, reason: ScrapReason, phrase?: string) =>
    req<{ id: string; qa_status: string; learned: string[]; active_patterns: number }>(`/v1/leads/${id}/mark-scrap`, { method: "POST", body: body({ reason, ...(phrase ? { phrase } : {}) }) }),
  qaMetrics: () => req<QaMetrics>("/v1/qa/metrics"),
  eraseLead: (id: string) => req(`/v1/leads/${id}/erase`, { method: "POST" }),
  exportFile: (kind: "csv" | "xlsx", f: LeadFilters = {}) => req<Blob>(`/v1/exports/leads.${kind}?${qs(f)}`),
  suppressions: () => req<Suppression[]>("/v1/suppressions"),
  suppress: (domain: string, reason = "junk") => req<Suppression>("/v1/suppressions", { method: "POST", body: body({ domain, reason }) }),
  unsuppress: (id: number) => req(`/v1/suppressions/${id}`, { method: "DELETE" }),
  syncSheets: () => req<{ queued: number }>("/v1/exports/sheets", { method: "POST" }),
  blocklist: () => req<BlockItem[]>("/v1/blocklist"),
  block: (v: { category: string; kind: string; value: string }) => req("/v1/blocklist", { method: "POST", body: body(v) }),
  unblock: (id: number) => req(`/v1/blocklist/${id}`, { method: "DELETE" }),
  insights: () => req<Insights>("/v1/insights"),
  integrations: () => req<Record<string, { configured: boolean; missing: string[] }>>("/v1/integrations"),
  admin: {
    tenants: () => req<TenantRow[]>("/v1/admin/tenants"),
    createTenant: (v: Record<string, unknown>) => req<{ id: string }>("/v1/admin/tenants", { method: "POST", body: body(v) }),
    grant: (id: string, amount: number, reason: string) => req(`/v1/admin/tenants/${id}/credits`, { method: "POST", body: body({ amount, reason }) }),
    industry: (id: string, industry_slug: string) => req(`/v1/admin/tenants/${id}/industry`, { method: "PUT", body: body({ industry_slug }) }),
    quotas: (id: string, v: Record<string, number>) => req(`/v1/admin/tenants/${id}/quotas`, { method: "PUT", body: body(v) }),
    connectors: () => req<ConnectorHealth[]>("/v1/admin/connectors"),
    console: () => req<Console>("/v1/dev/console"),
  },
};

/** SSE over fetch (EventSource cannot send Authorization). Reconnects with Last-Event-ID. Returns a stop function. */
export function streamEvents(campaignId: string, onEvent: (e: SignalEvent) => void, onState?: (live: boolean) => void): () => void {
  let stopped = false, last = 0;
  const ctrl = new AbortController();
  const run = async () => {
    while (!stopped) {
      try {
        const res = await fetch(`${API_BASE}/v1/campaigns/${campaignId}/events?follow=1`, {
          headers: { Authorization: `Bearer ${token.get() ?? ""}`, "Last-Event-ID": String(last) }, signal: ctrl.signal });
        if (!res.ok || !res.body) throw new Error(String(res.status));
        onState?.(true);
        const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
            const id = /^id: (\d+)$/m.exec(chunk); const data = /^data: (.*)$/m.exec(chunk);
            if (id && data) { last = Number(id[1]); onEvent({ id: last, ...JSON.parse(data[1]) }); }
          }
        }
        if (!stopped) await new Promise((r) => setTimeout(r, 30_000));   // stream ended (terminal state): slow re-check
      } catch {
        onState?.(false);
        if (!stopped) await new Promise((r) => setTimeout(r, 3_000));
      }
    }
  };
  run();
  return () => { stopped = true; ctrl.abort(); };
}

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
