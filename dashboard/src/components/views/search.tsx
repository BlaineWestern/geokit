"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { toast } from "sonner";
import { FileText, Loader2 } from "lucide-react";
import { Empty, Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Spark } from "@/components/kit";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, pct } from "@/lib/api";

const num = (x?: number | null) => (x === null || x === undefined ? "–" : Math.round(x).toLocaleString("en-GB"));
const path = (u: string) => { try { return new URL(u).pathname || "/"; } catch { return u; } };

export function DailySpark({ rows, k = "clicks" }: { rows: any[]; k?: string }) {
  const v = (rows || []).map((r) => r[k] ?? 0);
  const max = Math.max(1, ...v);
  return <Spark values={v.map((x) => x / max)} w={120} h={28} />;
}

/** Starts a job that writes a brief for one URL; tells the parent when it's done. */
export function BriefButton({ url, query, onDone, size = "sm" }: { url: string; query?: string | null; onDone?: (runId: string) => void; size?: "sm" | "default" }) {
  const [busy, setBusy] = useState(false);
  return (
    <Button size={size} variant="outline" disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        const j = await api.startJob({ kind: "brief", url, query: query || null });
        for (let i = 0; i < 240; i++) {
          await new Promise((r) => setTimeout(r, 1000));
          const s = (await api.jobs()).find((x) => x.id === j.id);
          if (s?.status === "done") { toast.success("Brief ready"); onDone?.(s.run_id!); return; }
          if (s?.status === "failed") { toast.error(s.error || "Brief failed"); return; }
        }
      } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
    }}>{busy ? <Loader2 className="animate-spin" /> : <FileText />}Brief</Button>
  );
}

export function SearchConsoleView({ d }: { d: any }) {
  const t = d.totals || {}, p = d.previous?.totals;
  const ai = d.generative_ai?.totals;
  return (
    <div className="flex flex-col gap-6">
      <p className="text-muted-foreground text-sm">{d.site} · {d.start} to {d.end}{d.pulled ? ` · pulled ${d.pulled.slice(0, 16).replace("T", " ")}` : ""}</p>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Clicks" value={num(t.clicks)} hint={p ? `${num(p.clicks)} the period before` : undefined} />
        <Stat label="Impressions" value={num(t.impressions)} hint={p ? `${num(p.impressions)} the period before` : undefined} />
        <Stat label="Average position" value={t.position ?? "–"} hint={`CTR ${pct(t.ctr)}`} />
        <Stat label="AI Overviews & AI Mode" value={ai ? num(ai.impressions) : "–"} hint={ai ? `impressions, ${num(ai.clicks)} clicks` : "not available for this site"} />
      </div>
      {d.branded && Object.keys(d.branded).length > 0 && (
        <Section title="Branded and non-branded" description="Search Console's own classification of queries that name your brand.">
          <Table><TableHeader><TableRow><TableHead /><TableHead className="text-right">Clicks</TableHead><TableHead className="text-right">Impressions</TableHead><TableHead className="text-right">Position</TableHead></TableRow></TableHeader>
            <TableBody>{Object.entries(d.branded).map(([k, v]: [string, any]) => (
              <TableRow key={k}><TableCell>{k === "branded" ? "Branded" : "Non-branded"}</TableCell><TableCell className="text-right tabular-nums">{num(v.clicks)}</TableCell>
                <TableCell className="text-right tabular-nums">{num(v.impressions)}</TableCell><TableCell className="text-right tabular-nums">{v.position ?? "–"}</TableCell></TableRow>
            ))}</TableBody></Table>
        </Section>
      )}
      <Section title="Top pages">
        <Table><TableHeader><TableRow><TableHead>Page</TableHead><TableHead className="text-right">Clicks</TableHead><TableHead className="text-right">Impressions</TableHead><TableHead className="text-right">CTR</TableHead><TableHead className="text-right">Position</TableHead></TableRow></TableHeader>
          <TableBody>{(d.pages || []).slice(0, 25).map((r: any) => (
            <TableRow key={r.page}><TableCell className="max-w-96 truncate" title={r.page}>{path(r.page)}</TableCell><TableCell className="text-right tabular-nums">{num(r.clicks)}</TableCell>
              <TableCell className="text-right tabular-nums">{num(r.impressions)}</TableCell><TableCell className="text-right tabular-nums">{pct(r.ctr)}</TableCell><TableCell className="text-right tabular-nums">{r.position}</TableCell></TableRow>
          ))}</TableBody></Table>
      </Section>
      {d.inspections?.length > 0 && (
        <Section title="Index status (URL Inspection)">
          <Table><TableHeader><TableRow><TableHead>Page</TableHead><TableHead>Status</TableHead><TableHead>Coverage</TableHead><TableHead>Last crawl</TableHead><TableHead>Canonical</TableHead></TableRow></TableHeader>
            <TableBody>{d.inspections.map((x: any) => (
              <TableRow key={x.url}><TableCell className="max-w-72 truncate">{path(x.url)}</TableCell><TableCell><Verdict v={x.error ? "error" : x.verdict === "PASS" ? "pass" : "warn"} label={x.error ? "Error" : x.verdict} /></TableCell>
                <TableCell className="text-xs">{x.coverage || x.error}</TableCell><TableCell className="text-xs">{(x.last_crawl || "").slice(0, 10)}</TableCell>
                <TableCell>{x.canonical_mismatch ? <Verdict v="warn" label="Google chose another" /> : <Verdict v="ok" label="Matches" />}</TableCell></TableRow>
            ))}</TableBody></Table>
        </Section>
      )}
      {d.errors?.length > 0 && <Section title="Not pulled"><ul className="list-disc pl-5 text-sm">{d.errors.map((e: string) => <li key={e}>{e}</li>)}</ul></Section>}
    </div>
  );
}

export function OpportunitiesView({ d, onBrief }: { d: any; onBrief?: (runId: string) => void }) {
  const s = d.summary || {};
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Striking-distance pages" value={s.striking_pages} hint={`about ${num(s.potential_clicks)} more clicks a period at position ${d.settings?.target_position}`} />
        <Stat label="Snippet fixes" value={s.snippet_pages} hint="top-5 rankings with low CTR" />
        <Stat label="Decaying pages" value={s.decaying_pages} hint="clicks down 30% or more" />
        <Stat label="Split queries" value={s.cannibal_queries} hint="queries shared by several pages" />
      </div>
      <Section title="Rewrite first" description="Ranked by the clicks each page could win back or gain. Every row says why.">
        {!d.rewrite_first?.length ? <Empty>Nothing stands out in this period.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Page</TableHead><TableHead>Do</TableHead><TableHead>Main query</TableHead><TableHead className="text-right">Potential clicks</TableHead><TableHead>Why</TableHead><TableHead /></TableRow></TableHeader>
            <TableBody>{d.rewrite_first.map((x: any) => (
              <TableRow key={x.page}>
                <TableCell className="max-w-64 truncate font-medium" title={x.page}>{x.path}</TableCell>
                <TableCell><Badge variant="secondary">{x.kind}</Badge></TableCell>
                <TableCell className="max-w-56 whitespace-normal text-sm">{x.primary_query || "–"}</TableCell>
                <TableCell className="text-right tabular-nums">{num(x.potential_clicks ?? x.score)}{x.potential_conversions != null && <div className="text-muted-foreground text-xs">{x.potential_conversions} key events</div>}</TableCell>
                <TableCell className="max-w-96 whitespace-normal text-xs">{x.reasons.join(" · ")}</TableCell>
                <TableCell><BriefButton url={x.page} query={x.primary_query} onDone={onBrief} /></TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </Section>
      <Section title={`Striking distance: positions ${d.settings?.min_position}-${d.settings?.max_position}`} description="Each page's queries in the band, and the clicks they'd add at the target position (CTR curve calibrated on this site).">
        {!d.striking?.length ? <Empty>No pages in the band.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Page</TableHead><TableHead className="text-right">Queries</TableHead><TableHead className="text-right">Impressions</TableHead><TableHead className="text-right">Avg position</TableHead><TableHead>Top queries</TableHead><TableHead className="text-right">Potential</TableHead></TableRow></TableHeader>
            <TableBody>{d.striking.slice(0, 40).map((p: any) => (
              <TableRow key={p.page}>
                <TableCell className="max-w-56 truncate" title={p.page}>{p.path}</TableCell>
                <TableCell className="text-right tabular-nums">{p.queries_in_band}<div className="text-muted-foreground text-xs">{p.page_one} on page 1</div></TableCell>
                <TableCell className="text-right tabular-nums">{num(p.impressions_in_band)}</TableCell>
                <TableCell className="text-right tabular-nums">{p.avg_position_in_band}</TableCell>
                <TableCell className="max-w-96 whitespace-normal text-xs">{p.top_queries.slice(0, 4).map((q: any) => `${q.query} (${q.position})`).join(" · ")}</TableCell>
                <TableCell className="text-right tabular-nums">{num(p.potential_clicks)}</TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Snippet fixes" description="The page ranks, but searchers pick something else. Rewrite the title and description.">
          {!d.snippet?.length ? <Empty>None.</Empty> : (
            <Table><TableBody>{d.snippet.slice(0, 15).map((x: any) => (
              <TableRow key={x.page}><TableCell className="max-w-48 truncate">{x.path}</TableCell>
                <TableCell className="text-xs whitespace-normal">{x.queries.slice(0, 3).map((q: any) => `${q.query}: ${pct(q.ctr)} vs ${pct(q.expected_ctr)} at ${q.position}`).join(" · ")}</TableCell>
                <TableCell className="text-right tabular-nums">−{num(x.lost_clicks)}</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
        <Section title="Decaying pages" description="Clicks against the period before, and the likely cause.">
          {!d.decay?.length ? <Empty>None.</Empty> : (
            <Table><TableBody>{d.decay.slice(0, 15).map((x: any) => (
              <TableRow key={x.page}><TableCell className="max-w-48 truncate">{x.path}</TableCell><TableCell className="tabular-nums">{x.clicks_before} → {x.clicks}</TableCell>
                <TableCell className="tabular-nums text-xs font-medium">{Math.round(x.change * 100)}%</TableCell><TableCell className="text-xs">{x.cause}</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
        <Section title="Queries split across pages" description="Pick one page per query and link the others to it.">
          {!d.cannibalisation?.length ? <Empty>None.</Empty> : (
            <Table><TableBody>{d.cannibalisation.slice(0, 15).map((c: any) => (
              <TableRow key={c.query}><TableCell className="max-w-48 whitespace-normal">{c.query}</TableCell>
                <TableCell className="text-xs whitespace-normal">{c.pages.map((p: any) => `${path(p.page)} ${pct(p.share)} (pos ${p.position})`).join(" · ")}</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
        <Section title="In Google's AI features" description="Impressions and clicks inside AI Overviews and AI Mode (Search Console, from May 2026).">
          {!d.ai_features?.length ? <Empty>No AI feature data for this period.</Empty> : (
            <Table><TableBody>{d.ai_features.slice(0, 15).map((x: any) => (
              <TableRow key={x.page}><TableCell className="max-w-48 truncate">{x.path}</TableCell><TableCell className="text-right tabular-nums">{num(x.ai_impressions)} impr.</TableCell>
                <TableCell className="text-right tabular-nums">{num(x.ai_clicks)} clicks</TableCell><TableCell className="text-right text-xs">{x.ai_share_of_impressions != null ? `${pct(x.ai_share_of_impressions)} of the page's impressions` : ""}</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
      </div>
    </div>
  );
}

export function BriefView({ d }: { d: any }) {
  if (d.error) return <Empty>Couldn&apos;t fetch the page: {d.error}</Empty>;
  const t = d.target, sc = d.page_score, r = d.recommendations, cur = d.current;
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Page score" value={`${sc.score}/100`} tone={scoreTone(sc.score, 75, 55)} hint={`grade ${sc.grade}`} />
        <Stat label="Primary query" value={<span className="text-base leading-snug">{t.primary_query || "–"}</span>} hint={t.intent} />
        <Stat label="Position" value={t.position ?? "–"} hint={t.impressions != null ? `${num(t.impressions)} impressions, ${num(t.clicks)} clicks` : undefined} />
        <Stat label="Potential clicks" value={num(t.potential_clicks)} hint="at position 3" />
      </div>
      <Section title="Fixes, biggest first" description="Every lost point, with the change that wins it back.">
        <Table>
          <TableHeader><TableRow><TableHead className="w-16 text-right">Points</TableHead><TableHead>Part</TableHead><TableHead>Problem</TableHead><TableHead>Fix</TableHead></TableRow></TableHeader>
          <TableBody>
            {sc.fixes.map((x: any, i: number) => (
              <TableRow key={i}><TableCell className="text-right font-medium tabular-nums">−{x.points}</TableCell><TableCell className="text-xs">{x.part}</TableCell>
                <TableCell className="max-w-80 whitespace-normal text-sm">{x.reason}</TableCell><TableCell className="max-w-96 whitespace-normal text-sm">{x.fix}</TableCell></TableRow>
            ))}
            {sc.not_measured.map((x: any) => (
              <TableRow key={x.part}><TableCell className="text-muted-foreground text-right">–</TableCell><TableCell className="text-xs">{x.part}</TableCell>
                <TableCell className="text-muted-foreground text-sm">Not measured</TableCell><TableCell className="text-muted-foreground max-w-96 whitespace-normal text-sm">{x.how}</TableCell></TableRow>
            ))}
          </TableBody>
        </Table>
        <div className="mt-4 grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {sc.parts.map((p: any) => (
            <div key={p.name} className="rounded-md border p-2 text-xs"><div className="text-muted-foreground">{p.name}</div>
              <div className="text-base font-semibold tabular-nums">{p.measured ? `${p.got}/${p.max}` : "–"}</div></div>
          ))}
        </div>
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Title and description">
          <dl className="grid grid-cols-[7rem_1fr] gap-y-2 text-sm">
            <dt className="text-muted-foreground">Title now</dt><dd>{cur.title} <span className="text-muted-foreground text-xs">({cur.title_length} chars)</span></dd>
            {r.title.draft && <><dt className="text-muted-foreground">Start from</dt><dd className="font-medium">{r.title.draft}</dd></>}
            <dt className="text-muted-foreground">Description</dt><dd>{cur.meta_description || <span className="text-muted-foreground">none</span>}</dd>
            {r.opening && <><dt className="text-muted-foreground">Opening</dt><dd>{r.opening}</dd></>}
            {r.target_words && <><dt className="text-muted-foreground">Length</dt><dd>{cur.words} words now; aim for {r.target_words[0]}-{r.target_words[1]}</dd></>}
          </dl>
        </Section>
        <Section title="Also shown for" description="Other queries this page gets impressions for.">
          {!t.secondary?.length ? <Empty>No Search Console data for this page.</Empty> : (
            <Table><TableBody>{t.secondary.map((q: any) => (
              <TableRow key={q.query}><TableCell className="whitespace-normal">{q.query}</TableCell><TableCell className="text-right tabular-nums">pos {q.position}</TableCell><TableCell className="text-right tabular-nums">{num(q.impressions)} impr.</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
        <Section title="Sections to add">
          {!r.add_sections.length ? <Empty>No gaps found.</Empty> : <ul className="space-y-2 text-sm">{r.add_sections.map((a: any) => <li key={a.h2}><span className="font-medium">{a.h2}</span> <span className="text-muted-foreground text-xs">· {a.why}</span></li>)}</ul>}
        </Section>
        <Section title="Questions to answer">
          {!r.faq.length ? <Empty>None found.</Empty> : <ul className="list-disc space-y-1 pl-5 text-sm">{r.faq.map((q: string) => <li key={q}>{q}</li>)}</ul>}
        </Section>
        {r.phrases.length > 0 && (
          <Section title="Phrases competing pages share" description="Work these in where they're true for you.">
            <div className="flex flex-wrap gap-1">{r.phrases.map((p: string) => <Badge key={p} variant="secondary">{p}</Badge>)}</div>
          </Section>
        )}
        {r.internal_links.length > 0 && (
          <Section title="Internal links to add" description="Your pages shown for related queries.">
            <ul className="space-y-1 text-sm">{r.internal_links.map((x: any) => <li key={x.from}>From <span className="font-medium">{path(x.from)}</span> with the anchor &ldquo;{x.anchor}&rdquo;</li>)}</ul>
          </Section>
        )}
      </div>
      {d.competitors?.length > 0 && (
        <Section title="Compared with" description={`Sources: ${(d.competitor_sources || []).join(", ")}`}>
          <ul className="space-y-1 text-sm">{d.competitors.map((c: any) => <li key={c.url}><a className="underline" href={c.url} target="_blank" rel="noreferrer">{c.title || c.url}</a> <span className="text-muted-foreground text-xs">· {c.words} words</span></li>)}</ul>
        </Section>
      )}
      {d.draft && !d.draft.error && (
        <Section title="Draft from Claude" description="Check every line. Facts it couldn't know are marked [fact needed].">
          <div className="space-y-3 text-sm">
            <div><div className="text-muted-foreground text-xs">Titles</div><ul className="list-disc pl-5">{d.draft.titles.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
            <div><div className="text-muted-foreground text-xs">Descriptions</div><ul className="list-disc pl-5">{d.draft.meta_descriptions.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
            <div><div className="text-muted-foreground text-xs">Opening</div><p>{d.draft.opening_paragraph}</p></div>
            {d.draft.outline.map((s: any) => <div key={s.h2}><div className="font-medium">{s.h2}</div><ul className="list-disc pl-5">{s.points.map((p: string) => <li key={p}>{p}</li>)}</ul></div>)}
          </div>
        </Section>
      )}
      {d.notes?.length > 0 && <p className="text-muted-foreground text-xs">{d.notes.join(" ")}</p>}
      <p className="text-muted-foreground text-xs">{d.measure.how}</p>
    </div>
  );
}

export function ImpactView({ d }: { d: any }) {
  const w = d.window || {};
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3"><Verdict v={d.verdict === "improved" ? "pass" : d.verdict === "declined" ? "fail" : "notice"} label={d.verdict} />
        <span className="text-sm">{d.explain}</span></div>
      {d.before && (
        <>
          <p className="text-muted-foreground text-sm">{d.url} · changed {w.changed} · {w.days} days before ({w.before?.join(" to ")}) vs after ({w.after?.join(" to ")})</p>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Clicks" value={`${num(d.before.clicks)} → ${num(d.after.clicks)}`} hint={d.lift_vs_trend != null ? `${d.lift_vs_trend > 0 ? "+" : ""}${Math.round(d.lift_vs_trend * 100)}% against the site trend` : undefined} />
            <Stat label="Impressions" value={`${num(d.before.impressions)} → ${num(d.after.impressions)}`} />
            <Stat label="Position" value={`${d.before.position ?? "–"} → ${d.after.position ?? "–"}`} hint="lower is better" />
            <Stat label="CTR" value={`${pct(d.before.ctr)} → ${pct(d.after.ctr)}`} hint={d.significance?.clicks_p != null ? `p = ${d.significance.clicks_p}` : undefined} />
          </div>
        </>
      )}
      {d.queries?.length > 0 && (
        <Section title="Query by query" description={d.query_summary ? `${d.query_summary.improved} improved, ${d.query_summary.worse} worse, ${d.query_summary.new} new, ${d.query_summary.lost} lost` : undefined}>
          <Table><TableHeader><TableRow><TableHead>Query</TableHead><TableHead className="text-right">Position</TableHead><TableHead className="text-right">Clicks</TableHead><TableHead className="text-right">Impressions</TableHead></TableRow></TableHeader>
            <TableBody>{d.queries.slice(0, 30).map((q: any) => (
              <TableRow key={q.query}><TableCell className="whitespace-normal">{q.query} {q.status !== "kept" && <Badge variant="outline">{q.status}</Badge>}</TableCell>
                <TableCell className="text-right tabular-nums">{q.position_before ?? "–"} → {q.position_after ?? "–"}</TableCell>
                <TableCell className="text-right tabular-nums">{q.clicks_before} → {q.clicks_after}</TableCell>
                <TableCell className="text-right tabular-nums">{q.impressions_before} → {q.impressions_after}</TableCell></TableRow>
            ))}</TableBody></Table>
        </Section>
      )}
      {d.ga4 && <p className="text-sm">GA4 landing-page sessions {num(d.ga4.sessions_before)} → {num(d.ga4.sessions_after)}, key events {d.ga4.conversions_before} → {d.ga4.conversions_after}.</p>}
      {d.ai_features && <p className="text-sm">AI Overviews / AI Mode: impressions {num(d.ai_features.before?.impressions)} → {num(d.ai_features.after?.impressions)}, clicks {num(d.ai_features.before?.clicks)} → {num(d.ai_features.after?.clicks)}.</p>}
    </div>
  );
}

export function PlanView({ d }: { d: any }) {
  return (
    <div className="flex flex-col gap-6">
      <p className="text-muted-foreground text-sm">{d.site} · {d.period?.join(" to ")}</p>
      <Section title="Briefs written">
        <Table><TableBody>{(d.briefs || []).map((b: any) => (
          <TableRow key={b.url}><TableCell className="max-w-64 truncate">{path(b.url)}</TableCell><TableCell>{b.primary_query}</TableCell>
            <TableCell className="tabular-nums">{b.score ?? "–"}/100</TableCell><TableCell className="max-w-96 whitespace-normal text-xs">{(b.top_fixes || []).join(" · ")}</TableCell></TableRow>
        ))}</TableBody></Table>
      </Section>
    </div>
  );
}
