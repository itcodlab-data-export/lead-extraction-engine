import { cn } from "@/lib/utils";

export interface FlowNode { label: string; value: string; hint?: string }

/** 3-node horizontal flow: glass card -> curved connector -> elevated folder-tab card -> curved connector -> glass card. Stacks on mobile. */
export function FolderFlowStrip({ left, center, right, className }: { left: FlowNode; center: FlowNode; right: FlowNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-stretch gap-2 sm:flex-row sm:items-center sm:gap-0", className)}>
      <FlowTile node={left} />
      <Connector />
      <FolderTile node={center} />
      <Connector />
      <FlowTile node={right} />
    </div>
  );
}

function FlowTile({ node }: { node: FlowNode }) {
  return (
    <div className="glass-tile min-w-0 flex-1 px-4 py-3">
      <div className="text-[12px] font-medium text-ink-3">{node.label}</div>
      <div className="num mt-0.5 truncate text-[20px] font-semibold text-ink">{node.value}</div>
      {node.hint ? <div className="text-[11px] text-ink-3">{node.hint}</div> : null}
    </div>
  );
}

function FolderTile({ node }: { node: FlowNode }) {
  return (
    <div className="glass-card relative min-w-0 flex-1 px-4 pb-3 pt-4" style={{ background: "linear-gradient(180deg, rgba(16,185,129,0.08), rgba(255,255,255,0.84))" }}>
      <div aria-hidden className="absolute -top-2 left-4 h-2 w-14 rounded-t-[8px]" style={{ background: "linear-gradient(90deg, rgba(0,113,227,0.18), rgba(16,185,129,0.18))" }} />
      <div className="text-[12px] font-medium text-ink-3">{node.label}</div>
      <div className="num mt-0.5 truncate text-[22px] font-bold text-ink">{node.value}</div>
      {node.hint ? <div className="text-[11px] text-ink-3">{node.hint}</div> : null}
    </div>
  );
}

function Connector() {
  return (
    <svg className="hidden h-6 w-10 shrink-0 text-ink-3 sm:block" viewBox="0 0 40 24" aria-hidden>
      <path d="M2 12 H30" stroke="currentColor" strokeWidth={1.5} fill="none" strokeDasharray="3 3" />
      <path d="M26 7 L33 12 L26 17" stroke="currentColor" strokeWidth={1.5} fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
