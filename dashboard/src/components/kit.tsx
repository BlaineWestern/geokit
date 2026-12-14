"use client";
import { AlertOctagon, AlertTriangle, ArrowDownRight, ArrowUpRight, CheckCircle2, Info, Minus, ShieldAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { STATUS, modelColor, modelLabel } from "@/lib/models";
import { pct, pts, type Priority } from "@/lib/api";

const PRIORITY: Record<Priority | "good", { icon: typeof Info; color: string; label: string }> = {
  critical: { icon: AlertOctagon, color: STATUS.critical, label: "Critical" },
  serious: { icon: ShieldAlert, color: STATUS.serious, label: "Serious" },
  warning: { icon: AlertTriangle, color: STATUS.warning, label: "Warning" },
  notice: { icon: Info, color: "var(--muted-foreground)", label: "Notice" },
  good: { icon: CheckCircle2, color: STATUS.good, label: "Good" },
};

/** Status always travels with an icon and a word, never colour alone. */
export function PriorityBadge({ p, label, className }: { p: Priority | "good"; label?: string; className?: string }) {
  const s = PRIORITY[p] ?? PRIORITY.notice;
  const Icon = s.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap", className)}>
      <Icon className="size-3.5" style={{ color: s.color }} aria-hidden />{label ?? s.label}
    </span>
  );
}

const CHECK_TO_P: Record<string, Priority | "good"> = { pass: "good", warn: "warning", fail: "critical", manual: "notice" };
export function CheckBadge({ status }: { status: string }) {
  return <PriorityBadge p={CHECK_TO_P[status] ?? "notice"} label={status === "manual" ? "Manual" : status[0].toUpperCase() + status.slice(1)} />;
}

export function ModelDot({ engine, className }: { engine: string; className?: string }) {
  return <span className={cn("inline-block size-2 shrink-0 rounded-full", className)} style={{ background: modelColor(engine) }} aria-hidden />;
}
export function ModelName({ engine }: { engine: string }) {
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap"><ModelDot engine={engine} />{modelLabel(engine)}</span>;
}

/** A change, with direction carried by an arrow and a sign as well as colour. */
export function Delta({ v, unit = "pts", invert = false, className }: { v: number | null | undefined; unit?: "pts" | "num"; invert?: boolean; className?: string }) {
  if (v === null || v === undefined) return <span className={cn("text-muted-foreground text-xs", className)}>no previous scan</span>;
  v = unit === "pts" ? Math.round(v * 100) / 100 : v;
  const good = invert ? v < 0 : v > 0;
  const Icon = v === 0 ? Minus : v > 0 ? ArrowUpRight : ArrowDownRight;
  const text = unit === "pts" ? pts(v) : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v)}`;
  return (
    <span className={cn("inline-flex items-center gap-0.5 text-xs font-medium tabular-nums", v === 0 ? "text-muted-foreground" : good ? "text-[#0a8a1d]" : "text-[#c2302f]", className)}>
      <Icon className="size-3.5" aria-hidden />{text}
    </span>
  );
}

export function N({ n, what = "answers" }: { n?: number | null; what?: string }) {
  if (n === null || n === undefined) return null;
  return <span className="text-muted-foreground text-xs tabular-nums">n = {n} {what}</span>;
}

/** Thin per-model bars that sit under a blended score. */
export function ModelBars({ rows, onPick }: { rows: { engine: string; rate: number | null; n?: number; delta?: number | null }[]; onPick?: (engine: string) => void }) {
  return (
    <div className="flex flex-col gap-1.5">
      {rows.map((r) => (
        <button key={r.engine} type="button" onClick={() => onPick?.(r.engine)}
          className="group grid grid-cols-[5.5rem_1fr_2.5rem] items-center gap-2 text-left text-xs hover:opacity-80">
          <span className="flex items-center gap-1.5 truncate"><ModelDot engine={r.engine} />{modelLabel(r.engine)}</span>
          <span className="bg-muted h-1.5 rounded-full"><span className="block h-1.5 rounded-full" style={{ width: `${(r.rate ?? 0) * 100}%`, background: modelColor(r.engine) }} /></span>
          <span className="text-right tabular-nums">{pct(r.rate)}</span>
        </button>
      ))}
    </div>
  );
}

export function Spark({ values, w = 64, h = 18 }: { values: number[]; w?: number; h?: number }) {
  if (values.length < 2) return <span className="text-muted-foreground text-xs">–</span>;
  const pts2 = values.map((v, i) => `${(i / (values.length - 1)) * (w - 4) + 2},${h - 2 - v * (h - 4)}`).join(" ");
  const last = values[values.length - 1];
  return (
    <svg width={w} height={h} role="img" aria-label={`Trend, latest ${pct(last)}`}>
      <polyline points={pts2} fill="none" stroke="var(--chart-1)" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={w - 2} cy={h - 2 - last * (h - 4)} r={2} fill="var(--chart-1)" />
    </svg>
  );
}

export function OwnerBadge({ owner }: { owner: string }) {
  const map: Record<string, string> = { you: "You", competitor: "Competitor", review: "Review site", community: "Community", other: "Publisher" };
  return <span className={cn("inline-flex h-5 items-center rounded border px-1.5 text-[11px] font-medium whitespace-nowrap", owner === "you" && "border-foreground/40 bg-foreground/5")}>{map[owner] ?? owner}</span>;
}
