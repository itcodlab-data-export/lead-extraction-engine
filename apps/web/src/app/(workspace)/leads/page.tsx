"use client";
import { useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, Check, Download, Table2 } from "lucide-react";
import { GlassEmptyState } from "@/components/ui/glass-empty-state";
import { api, download, type Lead, type LeadFilters } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { fmtDate, fmtNum } from "@/lib/utils";
import { PageHeader, ErrorNote } from "@/components/shell/page-header";
import { useSession } from "@/components/shell/session";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Stars } from "@/components/ui/stars";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Segmented } from "@/components/ui/segmented";
import { toast } from "@/components/ui/sonner";
import { LeadSheet, QaBadge, STAGES, TierBadge } from "./lead-sheet";

const col = createColumnHelper<Lead>();
const SORT_KEY: Record<string, string> = { lead_score: "score", full_name: "name", company: "company", crm_stage: "stage", rating_stars: "rating", created_at: "created_at" };
const STAGE_TONE: Record<string, "neutral" | "blue" | "green" | "amber" | "red"> = { New: "neutral", Contacted: "blue", Qualified: "amber", Won: "green", Lost: "red" };

export default function LeadsPage() {
  const me = useSession();
  const stages = useApi(api.insights);
  const clients = useApi(api.clients);
  const searchParams = useSearchParams();
  const [stage, setStage] = useState("All");
  const [client, setClient] = useState(searchParams.get("client") ?? "All");
  const [mode, setMode] = useState<"All" | "B2B" | "B2C">("All");
  const [tier, setTier] = useState("All");
  const [mx, setMx] = useState(false);
  const [qa, setQa] = useState("All");
  const [exporting, setExporting] = useState(false);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const [sel, setSel] = useState<string | null>(null);
  const size = 20;
  const s = sorting[0];
  const filters: LeadFilters = { stage: stage === "All" ? undefined : stage, client: client === "All" ? undefined : client,
    mode: mode === "All" ? undefined : mode, tier: tier === "All" ? undefined : tier, mx_verified: mx ? "true" : undefined, qa: qa === "All" ? undefined : qa, q: query };
  const data = useApi(() => api.leads({ ...filters, page, size, sort: SORT_KEY[s?.id ?? "created_at"], order: s?.desc ? "desc" : "asc" }),
    [stage, client, mode, tier, mx, qa, query, page, s?.id, s?.desc]);
  const exportCsv = async () => {
    setExporting(true);
    try { download(await api.exportFile("csv", filters), "signal-leads-filtered.csv"); } catch { toast.error("Export failed"); } finally { setExporting(false); }
  };
  const columns = useMemo(() => [
    col.accessor("lead_score", { header: "Score", cell: (i) => i.getValue() != null ? (
      <span className="flex items-center gap-1.5"><span className="num font-semibold text-ink">{i.getValue()}</span><TierBadge tier={i.row.original.lead_tier} /></span>
    ) : <span className="text-ink-3">—</span> }),
    col.accessor("full_name", { header: "Name", cell: (i) => <span className="font-medium">{i.getValue() ?? "—"}</span> }),
    col.accessor("role_title", { header: "Role", enableSorting: false, meta: { wide: true }, cell: (i) => <span className="text-ink-2">{i.getValue() ?? "—"}</span> }),
    col.accessor("company", { header: "Company", cell: (i) => i.getValue() ?? "—" }),
    col.display({ id: "why", header: "Why this lead", meta: { wide: true }, cell: (i) => {
      const l = i.row.original;
      return l.signal_reason_type ? (
        <div className="max-w-[300px] min-w-0" data-testid="why-cell">
          <div className="flex flex-wrap items-center gap-1"><Badge tone="blue">{l.signal_reason_type}</Badge>
            {l.matched_terms.slice(0, 2).map((t) => <Badge key={t} tone="outline">{t}</Badge>)}</div>
          <div className="mt-1 truncate text-[12px] text-ink-2">{l.buyer_quote ? `“${l.buyer_quote}”` : l.pain_or_achievement}</div>
          {l.platform ? <div className="mt-0.5 truncate text-[11px] text-ink-3">{l.public_handle ?? "Public author"}{l.public_contact_in_post ? " · shared a contact" : ""}{l.discovery === "CONTAINER" ? " · from your link" : ""}{l.sub_niche ? ` · ${l.sub_niche.replace(/_/g, " ")}` : ""}</div> : null}
        </div>) : <span className="text-ink-3">—</span>;
    } }),
    col.accessor("client", { header: "Client", enableSorting: false, meta: { wide: true }, cell: (i) => i.getValue() ? <Badge tone="outline">{i.getValue()}</Badge> : <span className="text-ink-3">—</span> }),
    col.accessor("qa_status", { header: "Check", enableSorting: false, meta: { wide: true }, cell: (i) => <QaBadge status={i.getValue()} /> }),
    col.accessor("crm_stage", { header: "Stage", cell: (i) => <Badge tone={STAGE_TONE[i.getValue()]}>{i.getValue()}</Badge> }),
    col.accessor("rating_stars", { header: "Rating", cell: (i) => <Stars value={i.getValue()} /> }),
    col.accessor("created_at", { header: "Added", meta: { wide: true }, cell: (i) => <span className="num text-[13px] text-ink-2">{fmtDate(i.getValue())}</span> }),
  ], []);
  // eslint-disable-next-line react-hooks/incompatible-library -- TanStack Table v8 is not React-Compiler aware; it re-renders correctly
  const table = useReactTable({ data: data.data?.items ?? [], columns, state: { sorting }, onSortingChange: (u) => { setSorting(u); setPage(1); },
    manualSorting: true, getCoreRowModel: getCoreRowModel() });
  const pages = Math.max(1, Math.ceil((data.data?.total ?? 0) / size));
  return (
    <>
      <PageHeader title="Leads" subtitle={`${fmtNum(data.data?.total)} people in your CRM`} />
      <ErrorNote error={data.error} />
      {stages.data?.stages.length ? (
        <div className="mb-5 flex flex-wrap gap-2">
          {stages.data.stages.map((s) => (
            <span key={s.stage} className="glass-tile flex items-center gap-1.5 px-3 py-1.5 text-[12px]">
              <span className="text-ink-3">{s.stage}</span><span className="num font-semibold text-ink">{fmtNum(s.n)}</span>
            </span>
          ))}
        </div>
      ) : null}
      <div className="mb-4 flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
        <Tabs value={stage} onValueChange={(v) => { setStage(v); setPage(1); }}>
          <TabsList>{["All", ...STAGES].map((x) => <TabsTrigger key={x} value={x}>{x}</TabsTrigger>)}</TabsList>
        </Tabs>
        <div className="flex flex-wrap items-center gap-2" data-testid="lead-filters">
          <Segmented ariaLabel="Mode" value={mode} onChange={(v) => { setMode(v); setPage(1); }}
            options={[{ value: "All", label: "All" }, { value: "B2B", label: "B2B" }, { value: "B2C", label: "B2C" }]} />
          <Select ariaLabel="Tier" value={tier} onValueChange={(v) => { setTier(v); setPage(1); }} className="w-[130px]"
            options={[{ value: "All", label: "All tiers" }, { value: "HOT", label: "Hot (75+)" }, { value: "WARM", label: "Warm (60-74)" }]} />
          <Select ariaLabel="Quality check" value={qa} onValueChange={(v) => { setQa(v); setPage(1); }} className="w-[150px]"
            options={[{ value: "All", label: "All checks" }, { value: "passed", label: "Passed" }, { value: "review", label: "Needs review" },
              { value: "scrap", label: "Scrap" }, { value: "unchecked", label: "Not checked" }, { value: "not_scrap", label: "Hide scrap" }]} />
          <Button variant="secondary" aria-pressed={mx} onClick={() => { setMx(!mx); setPage(1); }}
            className={mx ? "text-primary ring-1 ring-[#0071E3]/40" : undefined}>{mx ? <Check size={14} strokeWidth={1.5} /> : null}MX verified only</Button>
          {clients.data?.length ? (
            <Select ariaLabel="Client" value={client} onValueChange={(v) => { setClient(v); setPage(1); }} className="w-[180px]"
              options={[{ value: "All", label: "All clients" }, ...clients.data.map((c) => ({ value: c.id, label: c.name }))]} />
          ) : null}
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(q); setPage(1); }}>
            <Input aria-label="Search leads" placeholder="Search name, company, role" value={q} onChange={(e) => setQ(e.target.value)} className="md:w-[280px]" />
            <Button type="submit" variant="secondary">Search</Button>
          </form>
          <Button variant="secondary" disabled={exporting || !data.data?.total} onClick={exportCsv}><Download size={14} strokeWidth={1.5} /> Export Filtered CSV</Button>
        </div>
      </div>
      <Card>
        <Table>
          <THead>{table.getHeaderGroups().map((hg) => (
            <TR key={hg.id}>{hg.headers.map((h) => (
              <TH key={h.id} className={(h.column.columnDef.meta as { wide?: boolean } | undefined)?.wide ? "hidden md:table-cell" : undefined}>
                {h.column.getCanSort() ? (
                  <Button variant="ghost" size="sm" className="-ml-3 h-7 text-[12px] text-ink-3" onClick={h.column.getToggleSortingHandler()}>
                    {flexRender(h.column.columnDef.header, h.getContext())}
                    {h.column.getIsSorted() === "asc" ? <ArrowUp strokeWidth={1.5} /> : h.column.getIsSorted() === "desc" ? <ArrowDown strokeWidth={1.5} /> : null}
                  </Button>
                ) : flexRender(h.column.columnDef.header, h.getContext())}
              </TH>))}</TR>))}
          </THead>
          <TBody>
            {table.getRowModel().rows.map((r) => (
              <TR key={r.id} data-testid="lead-row" className="cursor-pointer hover:bg-canvas" onClick={() => setSel(r.original.id)}>
                {r.getVisibleCells().map((c) => <TD key={c.id} className={(c.column.columnDef.meta as { wide?: boolean } | undefined)?.wide ? "hidden md:table-cell" : undefined}>{flexRender(c.column.columnDef.cell, c.getContext())}</TD>)}
              </TR>))}
            {!data.loading && !data.data?.items.length ? <TR><TD colSpan={10} className="p-0"><GlassEmptyState icon={Table2} title="No leads match" hint="Try a different stage, tier or search term." /></TD></TR> : null}
          </TBody>
        </Table>
        <div className="flex items-center justify-between border-t border-hairline px-4 py-3 text-[13px] text-ink-2">
          <span className="num">Page {page} of {pages}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </div>
      </Card>
      <LeadSheet id={sel} onClose={() => setSel(null)} onChanged={data.reload} isAdmin={me?.role !== "MEMBER"} />
    </>
  );
}
