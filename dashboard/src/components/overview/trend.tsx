"use client";
import { useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Table2, LineChart as LineIcon, StickyNote } from "lucide-react";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty } from "@/components/bits";
import { ModelDot } from "@/components/kit";
import { useEvidence } from "@/components/evidence";
import { modelColor, modelLabel, sortModels } from "@/lib/models";


type Point = { date: string; run_id: string; models: Record<string, { visibility: number; sov: number; position: number | null; n: number }> };
type Ev = { date: string; label: string; kind: string };
const THIN = 8; // fewer answers than this for any shown model: greyed out
const MARK: Record<string, string> = { fix: "▼ ", model: "◆ ", note: "✎ " };
const METRICS = { visibility: "Visibility", sov: "Share of voice", position: "Avg position" } as const;
type Metric = keyof typeof METRICS;

/** Pattern 9: trend with one line per model, events drawn on the time axis. */
export function TrendCard({ trend, events, engines, onChanged }: { trend: Point[]; events: Ev[]; engines: string[]; onChanged?: () => void }) {
  const [metric, setMetric] = useState<Metric>("visibility");
  const [noting, setNoting] = useState(false);
  const [noteDate, setNoteDate] = useState("");
  const [noteText, setNoteText] = useState("");
  const [view, setView] = useState("chart");
  const open = useEvidence();
  const eng = sortModels(engines);
  const fmtDate = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const rows = trend.map((p, i) => {
    const r: Record<string, string | number | null> = { i, date: fmtDate(p.date), iso: p.date, run: p.run_id };
    for (const e of eng) {
      const m = p.models[e];
      r[e] = m ? (metric === "position" ? m.position : Math.round((m[metric] as number) * 100)) : null;
      r[`${e}_n`] = m?.n ?? null;
    }
    return r;
  });
  // Place each event at its date between scans (x is the scan index, so dates in between interpolate).
  const t = trend.map((p) => new Date(p.date).getTime());
  const xOf = (iso: string) => {
    const v = new Date(iso).getTime();
    if (!t.length || v < t[0] || v > t[t.length - 1]) return null;
    const k = t.findIndex((x) => x >= v);
    if (t[k] === v || k === 0) return k;
    return k - 1 + (v - t[k - 1]) / (t[k] - t[k - 1]);
  };
  const marks = new Map<number, string[]>();
  for (const e of events) {
    const x = xOf(e.date);
    if (x === null) continue;
    const key = Math.round(x * 4) / 4;
    marks.set(key, [...(marks.get(key) || []), (MARK[e.kind] ?? "") + e.label]);
  }
  const thin = rows.filter((r) => eng.some((e) => r[`${e}_n`] !== null && (r[`${e}_n`] as number) < THIN)).map((r) => r.i as number);
  const xDate = (x: number) => {
    const k = Math.floor(x);
    const v = t[k] + (t[Math.min(k + 1, t.length - 1)] - t[k]) * (x - k);
    return fmtDate(new Date(v).toISOString());
  };
  const labelAt = (x: number) => marks.get(Math.round(x * 4) / 4);
  async function addNote() {
    try {
      await api.addNote(noteDate, noteText);
      toast.success("Note added to the trend");
      setNoting(false); setNoteText("");
      onChanged?.();
    } catch (e) { toast.error((e as Error).message); }
  }
  const isPos = metric === "position";
  const last = rows[rows.length - 1];
  // Direct end labels: push apart labels whose values are close so they don't overlap.
  const near = isPos ? 0.3 : 5;
  const shift: Record<string, number> = {};
  if (last) {
    const ends = eng.filter((e) => last[e] !== null && last[e] !== undefined).sort((a, b) => (last[b] as number) - (last[a] as number));
    let prev: number | null = null, k = 0;
    for (const e of ends) {
      const v = last[e] as number;
      k = prev !== null && Math.abs(prev - v) < near ? k + 1 : 0;
      shift[e] = k * 13 * (isPos ? -1 : 1);
      prev = v;
    }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Trend by model</CardTitle>
        <CardDescription>{isPos ? "Average position when mentioned (1 is first). " : "Share of answers. "}Dashed lines mark scans, experiments, fixes (▼), model changes (◆) and your notes (✎). Grey bands have fewer than {THIN} answers per model. Click a point for its answers.</CardDescription>
        <CardAction className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setNoting((x) => !x)}><StickyNote />Add note</Button>
          <ToggleGroup type="single" value={view} onValueChange={(v) => v && setView(v)} aria-label="View">
            <ToggleGroupItem value="chart" aria-label="Chart"><LineIcon className="size-4" /></ToggleGroupItem>
            <ToggleGroupItem value="table" aria-label="Table"><Table2 className="size-4" /></ToggleGroupItem>
          </ToggleGroup>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {noting && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border p-2">
            <Input type="date" className="h-8 w-40" value={noteDate} onChange={(e) => setNoteDate(e.target.value)} aria-label="Date" />
            <Input className="h-8 min-w-48 flex-1" placeholder="What happened, e.g. New FAQ pages live" value={noteText} maxLength={60} onChange={(e) => setNoteText(e.target.value)} />
            <Button size="sm" disabled={!noteDate || !noteText.trim()} onClick={addNote}>Add</Button>
          </div>
        )}
        <Tabs value={metric} onValueChange={(v) => setMetric(v as Metric)}>
          <TabsList>{Object.entries(METRICS).map(([k, l]) => <TabsTrigger key={k} value={k}>{l}</TabsTrigger>)}</TabsList>
        </Tabs>
        {rows.length < 2 ? <Empty>Run AI visibility at least twice (weekly works well) to see a trend.</Empty> : view === "table" ? (
          <Table>
            <TableHeader><TableRow><TableHead>Date</TableHead>{eng.map((e) => <TableHead key={e} className="text-right">{modelLabel(e)}</TableHead>)}</TableRow></TableHeader>
            <TableBody>{rows.map((r) => (
              <TableRow key={String(r.run)}><TableCell>{r.date}</TableCell>{eng.map((e) => (
                <TableCell key={e} className="text-right tabular-nums">{r[e] ?? "–"}{r[e] !== null && !isPos ? "%" : ""} <span className="text-muted-foreground text-xs">n={r[`${e}_n`] ?? 0}</span></TableCell>
              ))}</TableRow>
            ))}</TableBody>
          </Table>
        ) : (
          <>
            <div className="flex flex-wrap gap-4 text-xs">{eng.map((e) => <span key={e} className="flex items-center gap-1.5"><ModelDot engine={e} />{modelLabel(e)}</span>)}</div>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={rows} margin={{ left: 0, right: 96, top: 16, bottom: 0 }}
                  onClick={(st: any) => { // eslint-disable-line @typescript-eslint/no-explicit-any
                    const run = rows[st?.activeTooltipIndex ?? -1]?.run;
                    if (run) open({ title: `Answers on ${rows[st.activeTooltipIndex].date}`, run: String(run) });
                  }}>
                  <CartesianGrid vertical={false} stroke="var(--border)" />
                  <XAxis dataKey="i" type="number" domain={[0, rows.length - 1]} ticks={rows.map((r) => r.i as number)} tickFormatter={(i) => String(rows[i]?.date ?? "")}
                    tick={{ fontSize: 12 }} tickLine={false} axisLine={false} stroke="var(--muted-foreground)" />
                  {thin.map((i) => (
                    <ReferenceArea key={`thin${i}`} x1={Math.max(0, i - 0.5)} x2={Math.min(rows.length - 1, i + 0.5)} fill="var(--muted-foreground)" fillOpacity={0.08} stroke="none" ifOverflow="hidden" />
                  ))}
                  <YAxis tick={{ fontSize: 12 }} tickLine={false} axisLine={false} stroke="var(--muted-foreground)" width={44}
                    reversed={isPos} domain={isPos ? [1, "auto"] : [0, 100]} unit={isPos ? "" : "%"} allowDecimals={isPos} />
                  {[...marks.entries()].map(([d, labels]) => (
                    <ReferenceLine key={d} x={d} stroke="var(--muted-foreground)" strokeDasharray="3 3" ifOverflow="hidden"
                      label={{ value: labels.length > 1 ? `${labels.length}` : (labels[0].match(/^[▼◆✎] /) ? labels[0][0] : "•"), position: "top", fontSize: 11, fill: "var(--muted-foreground)" }} />
                  ))}
                  <Tooltip cursor={{ stroke: "var(--muted-foreground)", strokeWidth: 1 }}
                    content={({ active, label, payload }) => active && payload?.length ? (
                      <div className="bg-popover rounded-md border px-3 py-2 text-xs shadow-md">
                        <div className="mb-1 font-medium">{rows[Number(label)]?.date}</div>
                        {payload.map((p) => {
                          const e = String(p.dataKey);
                          const n = (p.payload as Record<string, number>)[`${e}_n`];
                          return <div key={e} className="flex items-center gap-2"><ModelDot engine={e} /><span className="w-20">{modelLabel(e)}</span>
                            <span className="ml-auto font-medium tabular-nums">{p.value ?? "–"}{isPos ? "" : "%"}</span><span className="text-muted-foreground">n={n}</span>
                            {n < 10 && <span className="text-muted-foreground">low n</span>}</div>;
                        })}
                        {labelAt(Number(label)) && <div className="text-muted-foreground mt-1 border-t pt-1">{labelAt(Number(label))!.join(", ")}</div>}
                      </div>) : null} />
                  {eng.map((e) => (
                    <Line key={e} type="monotone" dataKey={e} stroke={modelColor(e)} strokeWidth={2} connectNulls
                      dot={false} activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--background)", cursor: "pointer" }}
                      label={(props: any) => props.index === rows.length - 1 && props.value !== null ? ( // eslint-disable-line @typescript-eslint/no-explicit-any
                        <text x={props.x + 8} y={props.y} dy={4 + (shift[e] ?? 0)} fontSize={11} fill="var(--foreground)">{modelLabel(e)} {props.value}{isPos ? "" : "%"}</text>) : null} />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
            {marks.size > 0 && (
              <ul className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-0.5 text-xs">
                {[...marks.entries()].sort((a, b) => a[0] - b[0]).map(([x, labels]) => (
                  <li key={x}><span className="text-foreground">{xDate(x)}</span> {labels.join(" · ")}</li>
                ))}
              </ul>
            )}
            {last && <p className="text-muted-foreground text-xs">Latest: {eng.map((e) => `${modelLabel(e)} ${last[e] ?? "–"}${isPos ? "" : "%"} (n=${last[`${e}_n`] ?? 0})`).join(" · ")}.</p>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
