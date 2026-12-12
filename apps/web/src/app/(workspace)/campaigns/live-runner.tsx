"use client";
import { useEffect, useRef, useState } from "react";
import { api, DROP_LABELS, type Campaign, type RunProgress } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { fmtNum } from "@/lib/utils";
import { Progress } from "@/components/ui/progress";
import { StatusPill } from "@/components/ui/status-pill";

const LIVE = new Set(["CREATED", "QUEUED", "VALIDATING", "RESERVED", "RUNNING", "FINALIZING", "PAUSE_REQUESTED"]);
const POLL_MS = 3500;
const TILES: [keyof NonNullable<RunProgress["funnel"]>, string][] = [["candidates_found", "Candidates"], ["sites_crawled", "Crawled"], ["contacts_found", "Contacts"], ["leads_accepted", "Accepted"], ["leads_rejected", "Rejected"]];

const PROVIDER: Record<string, string> = { serper: "Serper search", direct_free_feeds: "Free feeds (₹0)", ddg: "DuckDuckGo", brave: "Brave",
  tavily: "Tavily", news_rss: "Google News", reddit: "Reddit", reddit_comments: "Reddit comments", youtube: "YouTube comments", osm: "OpenStreetMap" };
const STOP: Record<string, string> = { target_reached: "Target reached", supply_exhausted: "No more matching leads found", budget_cap: "Time budget used" };
const MODE_LABEL: Record<string, string> = { B2B: "B2B", B2C: "B2C", HYBRID: "Hybrid" };
const provider = (v?: string | null) => (v ? PROVIDER[v.toLowerCase()] ?? v.replace(/_/g, " ") : null);

function mmss(s: number) { return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }

/** Sticky live panel. Polls GET /v1/runs/{id}/progress every 3.5s ONLY while the run is queued/running; one single fetch otherwise. */
export function LiveRunner({ run, onFinished }: { run: Campaign | undefined; onFinished: () => void }) {
  const [p, setP] = useState<RunProgress | null>(null);
  const live = !!run && LIVE.has(run.state);
  const done = useRef(onFinished);
  useEffect(() => { done.current = onFinished; });
  const id = run?.id;
  useEffect(() => {
    if (!id) return;
    let on = true, timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const r = await api.runProgress(id);
        if (!on) return;
        setP(r);
        if (r.live) timer = setTimeout(tick, POLL_MS); else if (live) done.current();   // stops completely once the run is over
      } catch { if (on && live) timer = setTimeout(tick, POLL_MS * 2); }
    };
    tick();
    return () => { on = false; if (timer) clearTimeout(timer); };
  }, [id, live]);
  if (!run) return null;
  const pct = Math.round(p?.progress_pct ?? 0), f = p?.funnel;
  const drops = Object.entries(p?.drop_reasons ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const dropMax = Math.max(1, ...drops.map(([, n]) => n));
  const via = provider(p?.discovery_provider_used);
  const provs = Object.entries(p?.providers ?? {}).filter(([, v]) => v.posts > 0 || v.fails > 0);
  const target = p?.target ?? run.icp?.target_lead_count ?? null;
  const mode = run.icp?.mode === "hybrid" ? "HYBRID" : run.campaign_mode;
  return (
    <aside data-testid="live-runner" aria-label="Live run" className="glass-card min-w-0 space-y-4 p-5 lg:sticky lg:top-4 lg:self-start">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><div className="text-[12px] text-ink-3">{live ? "Live run" : "Latest run"}</div><div className="truncate text-[15px] font-semibold text-ink">{run.name}</div></div>
        <StatusPill state={p?.state ?? run.state} />
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="outline">{MODE_LABEL[mode] ?? mode}</Badge>
        {provs.length ? provs.map(([k, v]) => (
          <Badge key={k} tone={v.posts > 0 ? "blue" : "amber"} data-testid="provider-badge" title={v.posts > 0 ? `${v.posts} results` : `Unavailable (${v.last ?? "timeout"}), moved to the next source`}>
            {provider(k)}{v.posts > 0 ? "" : " · off"}
          </Badge>
        )) : via ? <Badge tone="blue" data-testid="provider-badge">{via}</Badge> : null}
        {p?.stalled ? <Badge tone="amber">No worker heartbeat</Badge> : null}
      </div>
      <div>
        <div className="num mb-2 text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink" data-testid="live-pct">{pct}%</div>
        <Progress value={pct} label="Run progress" />
        {p?.wave ? (
          <div className="num mt-2 text-[13px] font-medium text-ink" data-testid="wave-line">
            Wave {p.wave.current}/{p.wave.total} · {fmtNum(f?.leads_accepted ?? 0)}{target ? ` / ${fmtNum(target)}` : ""} leads
          </div>
        ) : null}
        {!live && p?.stop_reason ? <div className="text-[12px] text-ink-2" data-testid="stop-reason">{STOP[p.stop_reason] ?? p.stop_reason}</div> : null}
        <div className="mt-2 text-[13px] font-medium text-ink">{p?.current_stage ?? "Queued"}</div>
        <div className="text-[12px] text-ink-2">{p?.current_step_detail || "Waiting for a worker"}</div>
      </div>
      <div className="grid grid-cols-5 gap-1.5">
        {TILES.map(([k, label]) => (
          <div key={k} className="glass-tile min-w-0 px-1.5 py-2 text-center"><div className="num text-[15px] font-semibold text-ink">{fmtNum(f?.[k])}</div><div className="truncate text-[10px] text-ink-3">{label}</div></div>
        ))}
      </div>
      <div data-testid="drop-reasons" className="space-y-2 border-t border-hairline pt-3">
        <div className="text-[12px] font-medium text-ink-3">Why candidates were dropped</div>
        {drops.length ? drops.map(([k, n]) => (
          <div key={k} className="text-[12px]">
            <div className="mb-0.5 flex justify-between gap-2"><span className="min-w-0 truncate text-ink-2">{DROP_LABELS[k] ?? k.replace(/_/g, " ")}</span><span className="num text-ink">{fmtNum(n)}</span></div>
            <div className="h-1 overflow-hidden rounded-full bg-[#1D1D1F]/[0.06]"><div className="h-full rounded-full bg-primary/70" style={{ width: `${(n / dropMax) * 100}%` }} /></div>
          </div>
        )) : <div className="text-[12px] text-ink-3">Nothing dropped yet</div>}
      </div>
      <div className="num text-[12px] text-ink-3">Elapsed {mmss(p?.elapsed_seconds ?? 0)}</div>
      <ul className="max-h-40 space-y-1 overflow-y-auto border-t border-hairline pt-3 text-[12px] text-ink-2" aria-label="Run log">
        {(p?.events ?? []).slice().reverse().map((e, i) => <li key={i} className="flex gap-2"><span className="num shrink-0 text-ink-3">{e.at}</span><span className="min-w-0 break-words">{e.text}</span></li>)}
        {!p?.events?.length ? <li className="text-ink-3">No steps yet</li> : null}
      </ul>
    </aside>
  );
}
