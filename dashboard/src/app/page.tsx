"use client";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight, FileCog, Play } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { FilterBar } from "@/components/filter-bar";
import { Empty } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CheckBadge, Delta, ModelBars, ModelName, N, PriorityBadge } from "@/components/kit";
import { useEvidence } from "@/components/evidence";
import { TrendCard } from "@/components/overview/trend";
import { AudiencesCard } from "@/components/overview/audiences";
import { ObjectivesCard } from "@/components/overview/objectives";
import { CompetitorMatrix } from "@/components/overview/matrix";
import { api, MODULE_LABEL, pct, when, type Issue } from "@/lib/api";
import { modelLabel } from "@/lib/models";
import { useFilters } from "@/lib/filters";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function Page() {
  return <Suspense><Overview /></Suspense>;
}

function Overview() {
  const { query, filters } = useFilters();
  const ov = useData<any>(() => api.overview(query), [query]);
  const d = ov.data;
  if (ov.error) return <Empty>Can&apos;t reach the geokit API: {ov.error}. Start it with <code>geokit serve</code>.</Empty>;
  if (!d) return <Skeleton className="h-[600px] w-full" />;
  if (!d.has_data) return <FirstRun />;
  const k = d.kpis;
  return (
    <>
      <PageHeader title="Overview" description="How the brand shows up in AI answers, and what to fix next." />
      <FilterBar engines={d.engines} tags={d.tags} countries={d.countries} personas={d.personas} />
      {d.compare && (
        <p className="text-muted-foreground -mt-3 mb-3 text-xs">
          Visibility and share of voice changes compare the latest scan in this view with {d.compare.with_date
            ? <>the {d.compare.mode === "period" ? "last scan before this period" : "scan before it"}, {when(d.compare.with_date)}.</>
            : "nothing: there is no earlier scan."}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <VisibilityKpi k={k.visibility} />
        <Kpi label="Share of voice" k={k.share_of_voice} value={k.share_of_voice && pct(k.share_of_voice.value)}
          extra={k.share_of_voice && <span className="text-muted-foreground text-sm">rank {k.share_of_voice.rank} of {k.share_of_voice.of}</span>}
          evidence={k.share_of_voice && { title: "Share of voice: answers behind it", run: k.share_of_voice.run_id }} />
        <Kpi label="Answer accuracy" k={k.accuracy} value={k.accuracy && pct(k.accuracy.value)} nWhat="claims" href="/results?tab=accuracy" />
        <Kpi label="Technical health" k={k.health} value={k.health && `${k.health.value}`} unit="/100" deltaUnit="num" nWhat="pages" href="/results?tab=issues" />
        <Kpi label="AI crawler access" k={k.ai_access} value={k.ai_access && `${k.ai_access.value}`} unit="/100" deltaUnit="num" nWhat="bots probed" href="/results?tab=ai_access" />
      </div>
      <ObjectivesCard />
      <AudiencesCard />
      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2"><TrendCard trend={d.trend} events={d.events} engines={filters.engines.length ? filters.engines : d.engines} onChanged={ov.refresh} /></div>
        <Movers movers={d.movers} runId={k.visibility?.run_id} />
      </div>
      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        {d.matrix ? <CompetitorMatrix matrix={d.matrix} /> : <Card><CardHeader><CardTitle>Competitors by model</CardTitle></CardHeader><CardContent><Empty>Run AI visibility to compare brands.</Empty></CardContent></Card>}
        <FixFirst issues={d.fix_first} counts={d.issue_counts} />
        <LatestAnswers answers={d.latest_answers} />
        <ChecklistProgress c={d.checklist} />
      </div>
    </>
  );
}

function FirstRun() {
  return (
    <div className="mx-auto mt-16 max-w-xl">
      <Card>
        <CardHeader>
          <CardTitle className="text-xl">Set up your first project</CardTitle>
          <CardDescription>Add your brand, competitors and the prompts buyers ask AI. Then run a scan to see visibility, crawler access and technical issues here.</CardDescription>
        </CardHeader>
        <CardFooter className="gap-2">
          <Button asChild><Link href="/brands"><FileCog />Brands & prompts</Link></Button>
          <Button variant="outline" asChild><Link href="/run"><Play />Run a scan</Link></Button>
        </CardFooter>
      </Card>
    </div>
  );
}

function Kpi({ label, k, value, unit, extra, nWhat = "answers", deltaUnit = "pts", href, evidence, children }: {
  label: string; k: any; value: React.ReactNode; unit?: string; extra?: React.ReactNode; nWhat?: string; deltaUnit?: "pts" | "num";
  href?: string; evidence?: { title: string; run: string }; children?: React.ReactNode;
}) {
  const open = useEvidence();
  const body = (
    <>
      <CardHeader className="gap-1">
        <CardDescription>{label}</CardDescription>
        <CardTitle className="flex items-baseline gap-2 text-3xl font-semibold tabular-nums">
          {k ? value : "–"}{k && unit && <span className="text-muted-foreground text-base font-normal">{unit}</span>}{k && extra}
        </CardTitle>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5">{k ? <><Delta v={k.delta} unit={deltaUnit} /><N n={k.n} what={nWhat} /></> : <span className="text-muted-foreground text-xs">No scan yet</span>}</div>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col justify-end gap-3">
        {children}
        {k?.sentence && <p className="text-muted-foreground text-xs leading-snug">{k.sentence}</p>}
      </CardContent>
    </>
  );
  const cls = "flex h-full flex-col gap-3 py-4 transition-shadow hover:shadow-md";
  if (evidence && k) return <Card className={cn(cls, "cursor-pointer")} onClick={() => open(evidence)}>{body}</Card>;
  return <Link href={k ? href ?? "#" : "/run"}><Card className={cls}>{body}</Card></Link>;
}

function VisibilityKpi({ k }: { k: any }) {
  const open = useEvidence();
  return (
    <Kpi label="AI visibility" k={k} value={k && pct(k.value)} evidence={k && { title: "AI visibility: all answers", run: k.run_id }}>
      {k && <div onClick={(e) => e.stopPropagation()}><ModelBars rows={k.per_model}
        onPick={(e) => open({ title: `AI visibility on ${modelLabel(e)}`, run: k.run_id, engine: e })} /></div>}
    </Kpi>
  );
}

function Movers({ movers, runId }: { movers: any[]; runId?: string }) {
  const open = useEvidence();
  const ups = movers.filter((m) => m.delta > 0).slice(0, 4);
  const downs = movers.filter((m) => m.delta < 0).slice(0, 4);
  const row = (m: any) => (
    <button key={m.topic} type="button" onClick={() => runId && open({ title: `Topic: ${m.topic}`, run: runId, tag: m.topic })}
      className="hover:bg-muted/60 grid w-full grid-cols-[1fr_auto_auto] items-center gap-3 rounded px-2 py-1.5 text-left text-sm">
      <span className="truncate">{m.topic}</span>
      <span className="tabular-nums">{pct(m.previous)} → {pct(m.rate)}</span>
      <Delta v={m.delta} className="w-16 justify-end" />
    </button>
  );
  return (
    <Card className="h-full">
      <CardHeader><CardTitle>Biggest movers</CardTitle><CardDescription>Topics where your visibility changed most since the previous scan.</CardDescription></CardHeader>
      <CardContent className="flex flex-col gap-3">
        {!movers.length ? <Empty>Needs two visibility scans with tagged prompts.</Empty> : <>
          <div><div className="text-muted-foreground mb-1 px-2 text-xs font-medium">Gains</div>{ups.length ? ups.map(row) : <p className="text-muted-foreground px-2 text-sm">None</p>}</div>
          <div><div className="text-muted-foreground mb-1 px-2 text-xs font-medium">Drops</div>{downs.length ? downs.map(row) : <p className="text-muted-foreground px-2 text-sm">None</p>}</div>
          <p className="text-muted-foreground px-2 text-xs">n = {movers[0]?.n} answers per topic in the latest scan. Small topics move a lot by chance.</p>
        </>}
      </CardContent>
    </Card>
  );
}

function FixFirst({ issues, counts }: { issues: Issue[]; counts: any }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Fix first</CardTitle>
        <CardDescription>{Object.entries(counts?.priority || {}).map(([p, n]) => `${n} ${p}`).join(" · ") || "No issues"}</CardDescription>
        <CardAction><Button size="sm" variant="ghost" asChild><Link href="/results?tab=issues">All issues <ArrowRight /></Link></Button></CardAction>
      </CardHeader>
      <CardContent>
        {!issues.length ? <Empty>No open issues. Run a technical audit or AI access scan.</Empty> : (
          <ul className="divide-y">
            {issues.map((i) => (
              <li key={i.id}><Link href={`/results?tab=issues&issue=${encodeURIComponent(i.id)}`} className="hover:bg-muted/50 grid grid-cols-[5.5rem_1fr_auto] items-center gap-3 rounded px-1 py-2 text-sm">
                <PriorityBadge p={i.priority} />
                <span className="min-w-0"><span className="block truncate font-medium">{i.title}</span><span className="text-muted-foreground text-xs">{MODULE_LABEL[i.module] ?? i.module}{i.effort ? ` · ${i.effort} effort` : ""}</span></span>
                <span className="text-muted-foreground text-xs tabular-nums">{i.count} {i.module === "accuracy" ? "claim" : "URL"}{i.count === 1 ? "" : "s"}</span>
              </Link></li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function LatestAnswers({ answers }: { answers: any[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Latest answers</CardTitle><CardDescription>From the most recent visibility scan.</CardDescription>
        <CardAction><Button size="sm" variant="ghost" asChild><Link href="/results?tab=answers">All answers <ArrowRight /></Link></Button></CardAction>
      </CardHeader>
      <CardContent>
        {!answers.length ? <Empty>No answers yet.</Empty> : (
          <ul className="divide-y">{answers.map((a) => (
            <li key={`${a.run_id}-${a.index}`}><Link href={`/results?tab=answers&run=${a.run_id}&i=${a.index}`} className="hover:bg-muted/50 block rounded px-1 py-2">
              <div className="flex items-center gap-2 text-xs"><ModelName engine={a.engine} /><span className="text-muted-foreground">·</span>
                {a.mentioned ? <span className="font-medium">Position {a.position}</span> : <span className="text-muted-foreground border-b border-dashed">not mentioned</span>}</div>
              <div className="truncate text-sm font-medium">{a.prompt}</div>
            </Link></li>
          ))}</ul>
        )}
      </CardContent>
    </Card>
  );
}

function ChecklistProgress({ c }: { c: any }) {
  const parts = c ? [["pass", c.pass], ["warn", c.warn], ["fail", c.fail], ["manual", c.manual]] as [string, number][] : [];
  const total = parts.reduce((a, [, n]) => a + n, 0) || 1;
  const col: Record<string, string> = { pass: "#0aac23", warn: "#fbb315", fail: "#dc3c3d", manual: "var(--muted)" };
  return (
    <Card>
      <CardHeader>
        <CardTitle>GEO checklist</CardTitle>
        <CardDescription>{c ? `${c.target} · score ${c.score}/100` : "Technical, on-site, off-site authority and tracking."}</CardDescription>
        <CardAction><Button size="sm" variant="ghost" asChild><Link href="/checklist">Open <ArrowRight /></Link></Button></CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {!c ? <Empty>Run the GEO checklist from Run a scan.</Empty> : <>
          <div className="flex h-3 w-full gap-0.5 overflow-hidden rounded-full">{parts.map(([k, n]) => n > 0 && <span key={k} style={{ width: `${(n / total) * 100}%`, background: col[k] }} />)}</div>
          <div className="flex flex-wrap gap-4">{parts.map(([k, n]) => <span key={k} className="flex items-center gap-1.5 text-sm"><CheckBadge status={k} /><span className="tabular-nums">{n}</span></span>)}</div>
          <div className="grid gap-1.5 sm:grid-cols-2">{Object.entries(c.by_section || {}).map(([s, v]: [string, any]) => (
            <div key={s} className="text-muted-foreground flex justify-between text-xs"><span>{s}</span><span className="tabular-nums">{v.pass}/{v.pass + v.warn + v.fail + v.manual} pass</span></div>
          ))}</div>
        </>}
      </CardContent>
    </Card>
  );
}
