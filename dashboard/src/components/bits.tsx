import { CircleAlert, CircleCheck, CircleDashed, CircleMinus, CircleX, Info, Loader2, TriangleAlert } from "lucide-react";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const TONE = {
  good: { icon: CircleCheck, color: "#0aac23", word: "Good" },
  warn: { icon: TriangleAlert, color: "#fbb315", word: "Needs work" },
  bad: { icon: CircleAlert, color: "#dc3c3d", word: "Poor" },
};

/** A score tile. Values stay in text colour; status is an icon and a word, never colour alone. */
export function Stat({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: string; tone?: "good" | "warn" | "bad" }) {
  const t = tone ? TONE[tone] : null;
  return (
    <Card className="gap-2 py-4">
      <CardHeader className="px-4">
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-3xl font-semibold tabular-nums">{value}</CardTitle>
      </CardHeader>
      {(t || hint) && (
        <CardContent className="text-muted-foreground flex flex-col gap-1 px-4 text-xs">
          {t && <span className="text-foreground flex items-center gap-1 font-medium"><t.icon className="size-3.5" style={{ color: t.color }} aria-hidden />{t.word}</span>}
          {hint && <span>{hint}</span>}
        </CardContent>
      )}
    </Card>
  );
}

export function scoreTone(v?: number | null, good = 80, warn = 50): "good" | "warn" | "bad" | undefined {
  if (v === null || v === undefined) return undefined;
  return v >= good ? "good" : v >= warn ? "warn" : "bad";
}

type VTone = "good" | "warning" | "serious" | "critical" | "neutral" | "running";
const VERDICT: Record<string, VTone> = {
  ok: "good", allowed: "good", correct: "good", answered: "good", pass: "good", done: "good", verified: "good",
  reduced: "warning", partial: "warning", warn: "warning", medium: "warning", outdated: "warning", warning: "warning",
  running: "running",
  blocked: "critical", incorrect: "critical", missing: "serious", fail: "critical", error: "critical", failed: "critical", spoofed: "critical",
  notice: "neutral", unverifiable: "neutral", manual: "neutral", baseline: "neutral",
};
const VSTYLE: Record<VTone, { icon: typeof CircleCheck; color: string }> = {
  good: { icon: CircleCheck, color: "#0aac23" },
  warning: { icon: TriangleAlert, color: "#fbb315" },
  serious: { icon: CircleMinus, color: "#f18a59" },
  critical: { icon: CircleX, color: "#dc3c3d" },
  neutral: { icon: Info, color: "var(--muted-foreground)" },
  running: { icon: Loader2, color: "var(--muted-foreground)" },
};

/** Status as an icon and a word. The word stays in text colour. */
export function Verdict({ v, label }: { v: string; label?: string }) {
  const s = VSTYLE[VERDICT[v] ?? "neutral"] ?? { icon: CircleDashed, color: "var(--muted-foreground)" };
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap">
      <s.icon className={cn("size-3.5 shrink-0", v === "running" && "animate-spin")} style={{ color: s.color }} aria-hidden />
      {label ?? v.charAt(0).toUpperCase() + v.slice(1)}
    </span>
  );
}

export function Bar({ value, className }: { value: number; className?: string }) {
  return (
    <div className={cn("bg-muted h-2 w-full min-w-20 rounded-full", className)}>
      <div className="h-2 rounded-full bg-[#338ced]" style={{ width: `${Math.max(0, Math.min(100, value * 100))}%` }} />
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="text-muted-foreground rounded-lg border border-dashed p-8 text-center text-sm">{children}</div>;
}

export function Section({ title, description, children, action }: { title: string; description?: React.ReactNode; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
        {action && <CardAction>{action}</CardAction>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}
