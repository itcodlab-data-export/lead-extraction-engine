"use client";
import { useEffect, useState } from "react";
import { api, streamEvents, type Campaign, type SignalEvent } from "@/lib/api";
import { fmtDate, fmtNum } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { StatusPill } from "@/components/ui/status-pill";
import { Stat } from "@/components/ui/stat";
import { toast } from "@/components/ui/sonner";

const ACTIONS: Record<string, ("pause" | "resume" | "cancel")[]> = {
  RUNNING: ["pause"], QUEUED: ["pause", "cancel"], PAUSED: ["resume", "cancel"], CREATED: ["cancel"], VALIDATING: ["cancel"],
  RESERVED: ["cancel"], NEEDS_REVIEW: ["cancel"],
};

export function CampaignDetail({ id, onClose, canEdit, onChanged }: { id: string | null; onClose: () => void; canEdit: boolean; onChanged: () => void }) {
  return (
    <Sheet open={!!id} onOpenChange={(v) => !v && onClose()}>
      {id ? <Body key={id} id={id} canEdit={canEdit} onChanged={onChanged} /> : null}
    </Sheet>
  );
}

function Body({ id, canEdit, onChanged }: { id: string; canEdit: boolean; onChanged: () => void }) {
  const [c, setC] = useState<Campaign | null>(null);
  const [events, setEvents] = useState<SignalEvent[]>([]);
  const [live, setLive] = useState(false);
  useEffect(() => {
    api.campaign(id).then(setC).catch(() => toast.error("Could not load campaign"));
    const stop = streamEvents(id, (e) => { setEvents((x) => [e, ...x].slice(0, 200)); api.campaign(id).then(setC).catch(() => undefined); }, setLive);
    return stop;
  }, [id]);
  const act = async (a: "pause" | "resume" | "cancel") => {
    try { await api.campaignAction(id, a); setC(await api.campaign(id)); onChanged(); toast.success(`Campaign ${a}d`); }
    catch { toast.error(`Could not ${a} campaign`); }
  };
  const used = c?.hold ? (c.hold.consumed_amount / Math.max(c.hold.reserved_amount, 1)) * 100 : 0;
  return (
      <SheetContent title={c?.name ?? "Campaign"}>
        {c ? (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2"><StatusPill state={c.state} /><Badge tone="outline">{c.campaign_mode}</Badge>
              <Badge tone={live ? "green" : "neutral"}>{live ? "Live stream" : "Reconnecting"}</Badge></div>
            <div>
              <div className="mb-2 flex justify-between text-[12px] text-ink-3"><span>Credits used</span>
                <span className="num">{fmtNum(c.hold?.consumed_amount)} / {fmtNum(c.hold?.reserved_amount)}</span></div>
              <Progress value={used} label="Credits used" />
            </div>
            <div className="grid grid-cols-3 gap-4"><Stat label="Accepted" value={fmtNum(c.accepted)} /><Stat label="Rejected" value={fmtNum(c.rejected)} /><Stat label="DLQ" value={fmtNum(c.dlq)} /></div>
            <div className="flex flex-wrap gap-2">{(c.recipe.connectors ?? []).map((n) => <Badge key={n} tone="blue">{n.replace(/_/g, " ")}</Badge>)}</div>
            {canEdit ? <div className="flex flex-wrap gap-2">{(ACTIONS[c.state] ?? []).map((a) => (
              <Button key={a} size="sm" variant={a === "cancel" ? "danger" : "secondary"} onClick={() => act(a)}>{a[0].toUpperCase() + a.slice(1)}</Button>))}</div> : null}
            <div>
              <h4 className="mb-2 text-[13px] font-semibold text-ink">Activity</h4>
              {events.length ? (
                <ul className="divide-y divide-hairline rounded-[12px] border border-hairline bg-surface" data-testid="event-feed">
                  {events.map((e) => (
                    <li key={e.id} className="flex items-center justify-between gap-3 px-3 py-2 text-[13px]">
                      <span className="truncate text-ink">{e.type.replace(/[._]/g, " ")}{typeof e.meta.reason === "string" ? ` · ${e.meta.reason.toLowerCase().replace(/_/g, " ")}` : ""}</span>
                      <span className="num shrink-0 text-[12px] text-ink-3">{fmtDate(e.at)}</span>
                    </li>))}
                </ul>
              ) : <p className="text-[13px] text-ink-3">No activity yet.</p>}
            </div>
          </div>
        ) : <p className="text-[14px] text-ink-3">Loading…</p>}
      </SheetContent>
  );
}
