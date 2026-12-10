"use client";
import { useEffect, useRef, useState } from "react";
import { api, type Campaign, type RunProgress } from "@/lib/api";
import { fmtNum } from "@/lib/utils";
import { Progress } from "@/components/ui/progress";
import { StatusPill } from "@/components/ui/status-pill";

const LIVE = new Set(["CREATED", "QUEUED", "VALIDATING", "RESERVED", "RUNNING", "FINALIZING", "PAUSE_REQUESTED"]);
const POLL_MS = 3500;
const TILES: [keyof NonNullable<RunProgress["funnel"]>, string][] = [["candidates_found", "Candidates"], ["sites_crawled", "Crawled"], ["contacts_found", "Contacts"], ["leads_accepted", "Accepted"], ["leads_rejected", "Rejected"]];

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
  return (
    <aside data-testid="live-runner" aria-label="Live run" className="glass-card min-w-0 space-y-4 p-5 lg:sticky lg:top-4 lg:self-start">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><div className="text-[12px] text-ink-3">{live ? "Live run" : "Latest run"}</div><div className="truncate text-[15px] font-semibold text-ink">{run.name}</div></div>
        <StatusPill state={p?.state ?? run.state} />
      </div>
      <div>
        <div className="num mb-2 text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink" data-testid="live-pct">{pct}%</div>
        <Progress value={pct} label="Run progress" />
        <div className="mt-2 text-[13px] font-medium text-ink">{p?.current_stage ?? "Queued"}</div>
        <div className="text-[12px] text-ink-2">{p?.current_step_detail || "Waiting for a worker"}</div>
      </div>
      <div className="grid grid-cols-5 gap-1.5">
        {TILES.map(([k, label]) => (
          <div key={k} className="glass-tile min-w-0 px-1.5 py-2 text-center"><div className="num text-[15px] font-semibold text-ink">{fmtNum(f?.[k])}</div><div className="truncate text-[10px] text-ink-3">{label}</div></div>
        ))}
      </div>
      <div className="num text-[12px] text-ink-3">Elapsed {mmss(p?.elapsed_seconds ?? 0)}</div>
      <ul className="max-h-40 space-y-1 overflow-y-auto border-t border-hairline pt-3 text-[12px] text-ink-2" aria-label="Run log">
        {(p?.events ?? []).slice().reverse().map((e, i) => <li key={i} className="flex gap-2"><span className="num shrink-0 text-ink-3">{e.at}</span><span className="min-w-0 break-words">{e.text}</span></li>)}
        {!p?.events?.length ? <li className="text-ink-3">No steps yet</li> : null}
      </ul>
    </aside>
  );
}
