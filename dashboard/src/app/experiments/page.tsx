"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { CircleCheck, CircleDashed, CircleMinus, CircleX, FlaskConical, Loader2, Plus } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { Delta } from "@/components/kit";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { api, pct, when } from "@/lib/api";
import { useData } from "@/lib/use-data";

const VERDICT: Record<string, { icon: typeof CircleCheck; color: string; label: string }> = {
  improved: { icon: CircleCheck, color: "#0aac23", label: "Improved" },
  "got worse": { icon: CircleX, color: "#dc3c3d", label: "Got worse" },
  declined: { icon: CircleX, color: "#dc3c3d", label: "Got worse" },
  "no clear change": { icon: CircleMinus, color: "#fbb315", label: "No clear change" },
  "too early": { icon: CircleDashed, color: "#8a8f98", label: "Too early" },
  "not enough data": { icon: CircleDashed, color: "#8a8f98", label: "Not enough data" },
};

function Verdict({ v }: { v?: string }) {
  if (!v) return <span className="text-muted-foreground flex items-center gap-1.5 text-sm"><Loader2 className="size-3.5" /> Waiting for a later scan</span>;
  const s = VERDICT[v] ?? VERDICT["not enough data"];
  return <span className="flex items-center gap-1.5 text-sm font-medium"><s.icon className="size-4" style={{ color: s.color }} />{s.label}</span>;
}

function Measure({ e, onDone }: { e: any; onDone: () => void }) {
  const [run, setRun] = useState("");
  const [busy, setBusy] = useState(false);
  if ((e.metric || "").startsWith("Google")) {
    return (
      <Button size="sm" variant="outline" disabled={busy} onClick={async () => {
        setBusy(true);
        try { const r = await api.measureExperiment(e.id, ""); toast.success(`Measured: ${r.verdict}`); onDone(); }
        catch (err) { toast.error((err as Error).message); } finally { setBusy(false); }
      }}>{busy && <Loader2 className="animate-spin" />}Measure in Search Console</Button>
    );
  }
  if (!e.later_runs?.length) return <p className="text-muted-foreground text-xs">Run a visibility scan after the change, then measure it here.</p>;
  return (
    <div className="flex items-center gap-2">
      <Select value={run} onValueChange={setRun}>
        <SelectTrigger className="h-8 w-48"><SelectValue placeholder="Later visibility scan" /></SelectTrigger>
        <SelectContent>{e.later_runs.map((r: any) => <SelectItem key={r.id} value={r.id}>{when(r.created)}</SelectItem>)}</SelectContent>
      </Select>
      <Button size="sm" variant="outline" disabled={!run || busy} onClick={async () => {
        setBusy(true);
        try { const r = await api.measureExperiment(e.id, run); toast.success(`Measured: ${r.verdict}`); onDone(); }
        catch (err) { toast.error((err as Error).message); } finally { setBusy(false); }
      }}>{busy && <Loader2 className="animate-spin" />}Measure</Button>
    </div>
  );
}

export default function ExperimentsPage() {
  const exps = useData(() => api.experiments(), []);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [hyp, setHyp] = useState("");
  const [urls, setUrls] = useState("");
  const [metric, setMetric] = useState("Brand mention rate");
  const [changed, setChanged] = useState(new Date().toISOString().slice(0, 10));

  async function create() {
    try {
      const google = metric.startsWith("Google");
      await api.createExperiment({ name, hypothesis: hyp || null, urls: urls.split(/\s+/).filter(Boolean), metric, changed: google ? changed : null });
      toast.success(google ? "Experiment started; measure it in Search Console 2-4 weeks after the change" : "Experiment started; the latest visibility scan is its baseline");
      setOpen(false); setName(""); setHyp(""); setUrls("");
      exps.refresh();
    } catch (e) { toast.error((e as Error).message); }
  }

  return (
    <>
      <PageHeader title="Experiments" description="Change something, then test whether AI answers changed. Each experiment compares a baseline visibility scan with a later one."
        action={<Button onClick={() => setOpen(true)}><Plus /> New experiment</Button>} />
      {!exps.data ? null : !exps.data.length ? (
        <Empty>No experiments yet. Start one from an issue in Results › Issues, or with New experiment.</Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {exps.data.map((e) => {
            const r = e.result;
            return (
              <Card key={e.id}>
                <CardHeader>
                  <CardTitle className="flex items-start justify-between gap-3">
                    <span className="flex items-center gap-2"><FlaskConical className="text-muted-foreground size-4" />{e.name}</span>
                    <Verdict v={e.verdict} />
                  </CardTitle>
                  {e.hypothesis && <CardDescription>{e.hypothesis}</CardDescription>}
                  {e.explain && <CardDescription>{e.explain}</CardDescription>}
                </CardHeader>
                <CardContent className="flex flex-col gap-4 text-sm">
                  <dl className="grid grid-cols-[8rem_1fr] gap-y-1.5">
                    <dt className="text-muted-foreground">Metric</dt><dd>{e.metric}</dd>
                    <dt className="text-muted-foreground">Started</dt><dd>{when(e.started)}</dd>
                    <dt className="text-muted-foreground">Baseline</dt>
                    <dd>{e.baseline_run ? <Link className="underline" href={`/results?id=${e.baseline_run}`}>Visibility scan</Link> : "none yet"}</dd>
                    {e.issue_id && <><dt className="text-muted-foreground">From issue</dt><dd><Link className="underline" href="/results?tab=issues">{e.issue_id.split("|").pop()}</Link></dd></>}
                    {e.urls?.length > 0 && <><dt className="text-muted-foreground">Pages changed</dt><dd><Badge variant="secondary">{e.urls.length} URL{e.urls.length === 1 ? "" : "s"}</Badge></dd></>}
                  </dl>
                  {r && (
                    <div className="grid grid-cols-3 gap-3 rounded-lg border p-3">
                      <div><div className="text-muted-foreground text-xs">Before</div><div className="text-2xl font-semibold tabular-nums">{pct(r.mention_rate?.[0])}</div><div className="text-muted-foreground text-xs">n = {r.answers?.[0]}</div></div>
                      <div><div className="text-muted-foreground text-xs">After</div><div className="text-2xl font-semibold tabular-nums">{pct(r.mention_rate?.[1])}</div><div className="text-muted-foreground text-xs">n = {r.answers?.[1]}</div></div>
                      <div><div className="text-muted-foreground text-xs">Change</div><Delta v={r.mention_test?.diff} className="text-base" />
                        <div className="text-muted-foreground text-xs">p = {r.mention_test?.p_value ?? "–"}</div></div>
                    </div>
                  )}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3">
                    <Measure e={e} onDone={exps.refresh} />
                    {e.result_run && <Button size="sm" variant="ghost" asChild><Link href={`/results?id=${e.result_run}`}>Per-model detail</Link></Button>}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
      <p className="text-muted-foreground mt-6 text-xs">p &lt; 0.05 means the change is unlikely to be chance. Small samples rarely reach it: use 3+ runs per prompt and 20+ prompts.</p>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="sm:max-w-md">
          <SheetHeader><SheetTitle>New experiment</SheetTitle></SheetHeader>
          <div className="flex flex-col gap-4 px-4">
            <div className="grid gap-2"><Label htmlFor="n">Name</Label><Input id="n" value={name} onChange={(e) => setName(e.target.value)} placeholder="Add FAQ schema to service pages" /></div>
            <div className="grid gap-2"><Label htmlFor="h">Hypothesis</Label><Textarea id="h" value={hyp} onChange={(e) => setHyp(e.target.value)} placeholder="Answers will mention us more for service prompts." /></div>
            <div className="grid gap-2"><Label htmlFor="u">Pages changed (one per line)</Label><Textarea id="u" value={urls} onChange={(e) => setUrls(e.target.value)} className="font-mono text-xs" /></div>
            <div className="grid gap-2"><Label>Measure with</Label>
              <Select value={metric} onValueChange={setMetric}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Brand mention rate">AI answers (brand mention rate)</SelectItem>
                  <SelectItem value="Google clicks">Google clicks and position (Search Console)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {metric.startsWith("Google") ? (
              <>
                <div className="grid gap-2"><Label htmlFor="c">Date the change went live</Label><Input id="c" type="date" value={changed} onChange={(e) => setChanged(e.target.value)} /></div>
                <p className="text-muted-foreground text-xs">Compares the same number of days before and after this date for the first URL, against the rest of the site&apos;s trend.</p>
              </>
            ) : <p className="text-muted-foreground text-xs">The latest visibility scan becomes the baseline. Make the change, run another visibility scan, then measure.</p>}
            <Button disabled={!name.trim() || (metric.startsWith("Google") && !urls.trim())} onClick={create}>Start experiment</Button>
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
