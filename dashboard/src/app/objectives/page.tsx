"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { CalendarClock, Loader2, Pencil, Play, Plus } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty, Section, Verdict } from "@/components/bits";
import { ObjectiveEditor } from "@/components/views/objective-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { api, KIND_LABEL, when, type Job } from "@/lib/api";
import { STATUS_WORD, type Draft, type Objective, type ObjectivesView, type TestResult } from "@/lib/objectives";
import { useBrand } from "@/lib/use-brand";
import { useData } from "@/lib/use-data";

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const asDraft = (o: Objective): Draft => ({ id: o.id, name: o.name, area: o.area, tests: o.tests.map((t) => t.test) });
/** The job log says "running | magpie"; say it in words. */
const step = (line?: string) => {
  const [what, which] = (line ?? "").split(" | ");
  return what === "running" ? `Running ${KIND_LABEL[which] ?? which}. This can take a few minutes.` : what === "page" ? `Checking ${which}` : line || "Starting";
};
const RANK = { met: 3, check: 2, partly: 1, not_met: 0, untested: -1 };

export default function ObjectivesPage() {
  const { brand, loading } = useBrand();
  if (loading) return <Skeleton className="h-96 w-full" />;
  if (!brand) return <><PageHeader title="Objectives" /><Empty>Add your brand first, in <Link className="underline" href="/brands">Brands &amp; prompts</Link>.</Empty></>;
  return <Objectives key={brand} config={brand} />;
}

function Objectives({ config }: { config: string }) {
  const view = useData(() => api.objectives(config), [config]);
  const [edit, setEdit] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const v = view.data;

  async function save(next: Draft[], done: string) {
    setBusy(true);
    try { await api.saveObjectives(config, next); toast.success(done); setEdit(null); view.refresh(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }
  if (view.error && !v) return <><PageHeader title="Objectives" /><Empty>{view.error}</Empty></>;
  if (!v) return <Skeleton className="h-96 w-full" />;
  const drafts = v.objectives.map(asDraft);
  const put = (d: Draft) => save(d.id ? drafts.map((x) => (x.id === d.id ? d : x)) : [...drafts, d], "Objective saved");
  const s = v.summary;
  const rest = ([["partly", "partly met"], ["not_met", "not met"], ["check", "to check by hand"], ["untested", "not tested"]] as const).filter(([k]) => s[k]).map(([k, w]) => `${s[k]} ${w}`);

  return (
    <>
      <PageHeader title="Objectives" description="What your site and wider web presence should do, and whether they do it."
        action={<Button variant={v.objectives.length ? "outline" : "default"} onClick={() => setEdit({ name: "", area: "site", tests: [] })}><Plus /> New objective</Button>} />
      <div className="flex flex-col gap-6">
        {v.problems.length > 0 && (
          <div className="rounded-lg border p-3 text-sm"><p className="font-medium">Some tests in the config can&apos;t be used</p>
            <ul className="text-muted-foreground mt-1 list-disc pl-5">{v.problems.map((p) => <li key={p}>{p}</li>)}</ul></div>
        )}
        {v.objectives.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-2xl tabular-nums">{s.met} of {s.objectives} met</CardTitle>
              <p className="text-muted-foreground text-sm">{[rest.join(", "), v.last_tested ? `Last tested ${when(v.last_tested)}` : ""].filter(Boolean).join(". ")}</p>
            </CardHeader>
            <CardContent><TestPanel v={v} config={config} onDone={view.refresh} /></CardContent>
          </Card>
        )}
        {(["site", "web"] as const).map((area) => {
          const rows = v.objectives.filter((o) => o.area === area);
          return rows.length > 0 && (
            <section key={area} className="flex flex-col gap-3">
              <h2 className="text-lg font-semibold">{v.areas[area]}</h2>
              {rows.map((o) => <ObjectiveCard key={o.id} o={o} onEdit={() => setEdit(asDraft(o))} />)}
            </section>
          );
        })}
        {v.suggestions.length > 0 && (
          <Section title={v.objectives.length ? "More you could add" : "Start with one of these"} description="Filled in from your brand's prompts, competitors and tasks. Change anything before you save it.">
            <ul className="divide-y">
              {v.suggestions.map((d) => (
                <li key={d.name} className="flex items-center gap-3 py-2.5 text-sm first:pt-0 last:pb-0">
                  <span className="min-w-0 flex-1">{d.name}<span className="text-muted-foreground block text-xs">{v.areas[d.area]}</span></span>
                  <Button size="sm" variant="outline" onClick={() => setEdit({ name: d.name, area: d.area, tests: d.tests })}><Plus /> Add</Button>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>
      {edit && <ObjectiveEditor key={edit.id ?? edit.name} start={edit} view={v} busy={busy} onSave={put} onClose={() => setEdit(null)}
        onDelete={edit.id ? () => save(drafts.filter((x) => x.id !== edit.id), "Objective deleted") : undefined} />}
    </>
  );
}

function ObjectiveCard({ o, onEdit }: { o: Objective; onEdit: () => void }) {
  const [tone, word] = STATUS_WORD[o.status];
  const moved = o.before && o.before !== o.status && RANK[o.before] >= 0 && RANK[o.status] >= 0;
  return (
    <Card className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle className="flex flex-wrap items-center gap-x-3 gap-y-1 text-base leading-snug">
          {o.name}<Verdict v={tone} label={word} />
          {moved && <Badge variant="outline">{RANK[o.status] > RANK[o.before!] ? "Better" : "Worse"} than last time: was {STATUS_WORD[o.before!][1].toLowerCase()}</Badge>}
        </CardTitle>
        <CardAction><Button size="sm" variant="ghost" onClick={onEdit} aria-label={`Edit: ${o.name}`}><Pencil /> Edit</Button></CardAction>
      </CardHeader>
      <CardContent className="px-4">
        {!o.tests.length ? <p className="text-muted-foreground text-sm">No tests yet, so geokit can&apos;t tell. Edit it to add one.</p>
          : <ul className="divide-y">{o.tests.map((t, i) => <TestRow key={i} t={t} />)}</ul>}
      </CardContent>
    </Card>
  );
}

function TestRow({ t }: { t: TestResult }) {
  const [tone, word] = STATUS_WORD[t.status];
  const page = t.type === "page" ? String(t.test.url) : null;
  return (
    <li className="grid gap-x-4 gap-y-1 py-2.5 text-sm first:pt-0 last:pb-0 sm:grid-cols-[7.5rem_minmax(0,1fr)_minmax(0,1fr)]">
      <span className="pt-0.5"><Verdict v={tone} label={word} /></span>
      <span className="min-w-0 break-words">{t.label}</span>
      <div className="min-w-0 text-xs">
        {t.measured && <p className="text-sm font-medium tabular-nums">{t.measured}</p>}
        {t.detail && <p className="text-muted-foreground break-words">{t.detail}</p>}
        {t.fix && <p className="mt-1"><span className="font-medium">Next: </span>{t.fix}</p>}
        <p className="text-muted-foreground mt-1">
          {t.scanned ? <>{when(t.scanned)} · {page ? <a className="underline" href={page} target="_blank" rel="noreferrer">Open the page</a>
            : <Link className="underline" href={`/results?id=${t.run_id}`}>See the evidence</Link>}</> : <>Needs {page ? "a test" : KIND_LABEL[t.scan]}</>}
        </p>
      </div>
    </li>
  );
}

function TestPanel({ v, config, onDone }: { v: ObjectivesView; config: string; onDone: () => void }) {
  const [paid, setPaid] = useState(false);
  const [live, setLive] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const running = job?.status === "running";
  const { plan } = v;
  const answers = plan.paid.reduce((a, p) => a + p.answers, 0);
  const free = [plan.free.length && plural(plan.free.length, "free scan"), plan.pages && plural(plan.pages, "page check")].filter(Boolean).join(" and ");
  const nothing = !free && !(paid && answers);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(async () => {
      try {
        const j = await api.job(job!.id);
        setJob(j);
        if (j.status === "done") {
          const errors = ((await api.run(j.run_id!)).errors ?? []) as { scan: string; error: string }[];
          if (errors.length) toast.warning(`Tested, but ${errors.map((e) => KIND_LABEL[e.scan] ?? e.scan).join(" and ")} didn't run: ${errors[0].error}`);
          else toast.success("Objectives tested");
          onDone();
        }
        if (j.status === "failed") toast.error(j.error);
      } catch { /* the next tick tries again */ }
    }, 1500);
    return () => clearInterval(t);
  }, [running, job, onDone]);

  const body = { kind: "objectives", config, live };
  async function start() {
    try { setJob(await api.startJob({ ...body, paid })); } catch (e) { toast.error((e as Error).message); }
  }
  async function weekly() {
    try { await api.addSchedule(body, 7); toast.success("The free tests will run every week while geokit is open"); } catch (e) { toast.error((e as Error).message); }
  }
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={start} disabled={running || nothing}>{running ? <Loader2 className="animate-spin" /> : <Play />} {running ? "Testing" : "Test now"}</Button>
        <Button variant="outline" onClick={weekly} disabled={!free}><CalendarClock /> Test every week</Button>
        <span className="text-muted-foreground">{running ? step(job!.log.at(-1)) : free ? `Runs ${free}${v.site ? ` on ${v.site}` : ""}.` : "Your tests only use paid or Google data."}</span>
      </div>
      {answers > 0 && <label className="flex items-center gap-2"><Checkbox checked={paid} onCheckedChange={(x) => setPaid(x === true)} />Also ask the AI models. This uses your API keys and costs money: {plural(answers, "answer")}.</label>}
      {plan.free.includes("magpie") && <label className="flex items-center gap-2"><Checkbox checked={live} onCheckedChange={(x) => setLive(x === true)} />Use a real browser for agent tasks. Slower, with video. Forms are never sent.</label>}
      {plan.connect.length > 0 && <p className="text-muted-foreground text-xs">Google tests read your last pull. <Link className="underline" href="/search">Connect or refresh Google</Link>.</p>}
    </div>
  );
}
