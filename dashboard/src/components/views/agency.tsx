import { Bar, Empty, Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { pct } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const ORDER: Record<string, number> = { fail: 0, warn: 1, manual: 2, pass: 3 };

export function ChecklistView({ d }: { d: any }) {
  const s = d.summary;
  const sections = Object.keys(s.by_section);
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-5">
        <Stat label="Checklist score" value={s.score} hint="Pass = 1, warn = ½, manual items not scored" tone={scoreTone(s.score, 80, 55)} />
        <Stat label="Fail" value={s.fail} tone={s.fail ? "bad" : "good"} />
        <Stat label="Warn" value={s.warn} tone={s.warn ? "warn" : undefined} />
        <Stat label="Pass" value={s.pass} />
        <Stat label="Needs a person" value={s.manual} hint="Data geokit can't see yet" />
      </div>
      {sections.map((sec) => {
        const items = d.checklist.filter((i: any) => i.section === sec).sort((a: any, b: any) => ORDER[a.status] - ORDER[b.status]);
        const c = s.by_section[sec];
        return (
          <Section key={sec} title={sec} description={`${c.pass} pass · ${c.warn} warn · ${c.fail} fail · ${c.manual} manual`}>
            <Table>
              <TableHeader><TableRow><TableHead className="w-24">Status</TableHead><TableHead>Check</TableHead><TableHead>Finding</TableHead><TableHead>What to do</TableHead></TableRow></TableHeader>
              <TableBody>
                {items.map((i: any) => (
                  <TableRow key={i.check}>
                    <TableCell><Verdict v={i.status} /></TableCell>
                    <TableCell className="font-medium whitespace-normal">{i.check}</TableCell>
                    <TableCell className="text-muted-foreground max-w-64 text-xs whitespace-normal">{i.detail}</TableCell>
                    <TableCell className="max-w-80 text-xs whitespace-normal">{i.fix}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        );
      })}
    </div>
  );
}

export function GscView({ d }: { d: any }) {
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Queries" value={d.total_queries.toLocaleString()} />
        <Stat label="Clicks" value={d.total_clicks.toLocaleString()} />
        <Stat label="Prompts to track" value={d.suggested_prompts.length} hint="Add these to a brand config" />
      </div>
      <Section title="Query groups" description="Long, question-style and comparison queries are the ones AI answers are taking over.">
        <Table>
          <TableHeader><TableRow><TableHead>Group</TableHead><TableHead className="text-right">Queries</TableHead><TableHead className="text-right">Clicks</TableHead><TableHead className="text-right">CTR</TableHead><TableHead>Share of clicks</TableHead><TableHead>What to do</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.groups.map((g: any) => (
              <TableRow key={g.group}>
                <TableCell className="font-medium">{g.group.replace("_", " ")}</TableCell>
                <TableCell className="text-right tabular-nums">{g.queries}</TableCell>
                <TableCell className="text-right tabular-nums">{g.clicks}</TableCell>
                <TableCell className="text-right tabular-nums">{pct(g.ctr)}</TableCell>
                <TableCell><Bar value={g.click_share} /></TableCell>
                <TableCell className="max-w-80 text-xs whitespace-normal">{g.action}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Suggested prompts" description="Real searches phrased the way people ask AI. Copy them into the prompts list of a config.">
          {!d.suggested_prompts.length ? <Empty>No question or comparison queries found.</Empty> : (
            <pre className="bg-muted max-h-96 overflow-auto rounded-md p-3 text-xs">{d.suggested_prompts.map((p: any) => `  - text: ${p.text}\n    tags: [${p.tags.join(", ")}]`).join("\n")}</pre>
          )}
        </Section>
        <Section title="Seen but not clicked" description="High impressions, under 1% CTR. Often answered on the results page by an AI Overview.">
          {!d.low_ctr_queries.length ? <Empty>None.</Empty> : (
            <Table><TableBody>{d.low_ctr_queries.map((q: any) => (
              <TableRow key={q.query}><TableCell className="whitespace-normal">{q.query}</TableCell><TableCell className="text-right tabular-nums">{q.impressions}</TableCell></TableRow>
            ))}</TableBody></Table>
          )}
        </Section>
      </div>
    </div>
  );
}

export function PrTargetsView({ d }: { d: any }) {
  const briefs: Record<string, any> = Object.fromEntries((d.briefs || []).map((b: any) => [b.domain, b]));
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap gap-1">
        {Object.entries(d.by_type).filter(([, n]) => (n as number) > 0).map(([k, n]) => <Badge key={k} variant="secondary">{k} · {n as number}</Badge>)}
      </div>
      <Section title="Sites AI engines cite" description="Your own and competitor sites are left out. 'High' means the page names competitors but not you.">
        {!d.targets.length ? <Empty>No third-party citations in these results.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Site</TableHead><TableHead>Type</TableHead><TableHead className="text-right">Cited</TableHead><TableHead>Priority</TableHead><TableHead>Top page</TableHead><TableHead>Pitch angle</TableHead></TableRow></TableHeader>
            <TableBody>
              {d.targets.map((t: any) => (
                <TableRow key={t.domain}>
                  <TableCell className="font-medium">{t.domain}</TableCell>
                  <TableCell><Badge variant="outline">{t.type}</Badge></TableCell>
                  <TableCell className="text-right tabular-nums">{t.citations}</TableCell>
                  <TableCell>{t.priority ? <Verdict v={t.priority === "high" ? "fail" : t.priority === "medium" ? "warning" : "ok"} /> : <span className="text-muted-foreground text-xs">not checked</span>}
                    {t.page_check?.competitors_on_page?.length > 0 && <div className="text-muted-foreground mt-1 text-xs">names {t.page_check.competitors_on_page.join(", ")}</div>}</TableCell>
                  <TableCell className="max-w-64 text-xs break-all whitespace-normal"><a className="hover:underline" href={t.urls[0]?.url} target="_blank" rel="noreferrer">{t.urls[0]?.title || t.urls[0]?.url}</a></TableCell>
                  <TableCell className="max-w-72 text-xs whitespace-normal">{briefs[t.domain]?.angle}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Section>
    </div>
  );
}

export function CompareView({ d }: { d: any }) {
  const rows = d.rows.filter((r: any) => r.engine === "all").concat(d.rows.filter((r: any) => r.engine !== "all"));
  const tone = d.verdict === "improved" ? "good" : d.verdict === "got worse" ? "bad" : undefined;
  const pt = d.paired?.all;
  const pts = (v: number) => Math.round(v * 100);
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Result" value={d.verdict} tone={tone} hint={d.method ? "Method: " + d.method : undefined} />
        <Stat label="Brand mention change" value={pt ? (pt.mean_change > 0 ? "+" : "") + pts(pt.mean_change) + " pts" : "–"}
          hint={pt ? "95% range " + pts(pt.ci95[0]) + " to " + pts(pt.ci95[1]) + " pts · p = " + pt.p_value + " · n = " + pt.prompts + " prompts" : "Needs 2+ prompts in both scans"} />
        <Stat label="Baseline" value={d.baseline.ran_at?.slice(0, 10)} />
        <Stat label="Test" value={d.test.ran_at?.slice(0, 10)} hint={d.prompt_set_matches ? "Same prompts" : "Prompt sets differ: compare with care"} />
      </div>
      {pt && (
        <p className="text-muted-foreground -mt-2 text-sm">
          {pt.improved_prompts} prompts improved, {pt.worse_prompts} got worse.
          {pt.min_detectable_change != null && " With " + pt.prompts + " prompts, changes smaller than about " + pts(pt.min_detectable_change) + " pts can't be told apart from noise."}
        </p>
      )}
      <Section title="Before and after" description={d.note}>
        <Table>
          <TableHeader><TableRow><TableHead>Engine</TableHead><TableHead>Brand</TableHead><TableHead className="text-right">Mentioned</TableHead><TableHead className="text-right">Cited</TableHead><TableHead className="text-right">p (mention)</TableHead><TableHead className="text-right">q</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {rows.map((r: any) => (
              <TableRow key={r.engine + r.name} className={r.is_brand ? "bg-muted/50" : ""}>
                <TableCell>{r.engine}</TableCell>
                <TableCell className="font-medium">{r.name}</TableCell>
                <TableCell className="text-right tabular-nums">{pct(r.mention_rate[0])} → {pct(r.mention_rate[1])}</TableCell>
                <TableCell className="text-right tabular-nums">{pct(r.citation_rate[0])} → {pct(r.citation_rate[1])}</TableCell>
                <TableCell className="text-right tabular-nums">{r.mention_test?.p_value ?? "–"}</TableCell>
                <TableCell className="text-right tabular-nums">{r.q_value ?? "–"}</TableCell>
                <TableCell>{r.significant && <Badge>significant</Badge>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

export function ReferralsView({ d }: { d: any }) {
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="AI share of sessions" value={pct(d.ai_share)} />
        <Stat label="AI sessions" value={d.ai_sessions.toLocaleString()} />
        <Stat label="AI conversions" value={d.ai_conversions} />
        <Stat label="AI revenue" value={d.ai_revenue.toLocaleString()} />
      </div>
      <Section title="By assistant">
        <Table>
          <TableHeader><TableRow><TableHead>Assistant</TableHead><TableHead className="text-right">Sessions</TableHead><TableHead className="text-right">Conversions</TableHead><TableHead className="text-right">Revenue</TableHead></TableRow></TableHeader>
          <TableBody>{d.assistants.map((a: any) => (
            <TableRow key={a.assistant}><TableCell className="font-medium">{a.assistant}</TableCell><TableCell className="text-right tabular-nums">{a.sessions}</TableCell><TableCell className="text-right tabular-nums">{a.conversions}</TableCell><TableCell className="text-right tabular-nums">{a.revenue}</TableCell></TableRow>
          ))}</TableBody>
        </Table>
      </Section>
      <Section title="GA4 channel group regex" description="Add a custom channel called 'AI assistants' above Referral, with source matching this regex.">
        <pre className="bg-muted overflow-auto rounded-md p-3 text-xs">{d.ga4_channel_regex}</pre>
      </Section>
    </div>
  );
}

export function CwvView({ d }: { d: any }) {
  return (
    <Section title={`Core Web Vitals (${d.strategy})`} description={d.note}>
      <Table>
        <TableHeader><TableRow><TableHead>Page</TableHead><TableHead>Field</TableHead><TableHead>LCP</TableHead><TableHead>INP</TableHead><TableHead>CLS</TableHead><TableHead className="text-right">Lab score</TableHead></TableRow></TableHeader>
        <TableBody>{d.pages.map((p: any) => (
          <TableRow key={p.url}>
            <TableCell className="max-w-64 text-xs break-all whitespace-normal">{p.url}{p.error && <div className="text-destructive">{p.error}</div>}</TableCell>
            <TableCell>{p.field_overall ? <Verdict v={p.field_overall === "FAST" ? "pass" : p.field_overall === "AVERAGE" ? "warning" : "fail"} /> : <span className="text-muted-foreground text-xs">no data</span>}</TableCell>
            {["LCP", "INP", "CLS"].map((m) => {
              const f = (p.field || []).find((x: any) => x.metric === m);
              return <TableCell key={m} className="tabular-nums">{f ? <>{f.p75}{f.unit} <Verdict v={f.category === "FAST" ? "pass" : f.category === "AVERAGE" ? "warning" : "fail"} /></> : "–"}</TableCell>;
            })}
            <TableCell className="text-right tabular-nums">{p.lab?.performance_score ?? "–"}</TableCell>
          </TableRow>
        ))}</TableBody>
      </Table>
    </Section>
  );
}

export function RenderView({ d }: { d: any }) {
  const keys = ["word_count", "internal_links", "headings", "title", "h1", "canonical", "meta_robots", "schema_types"];
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <Stat label="Verdict" value={d.verdict} tone={d.verdict === "ok" ? "good" : d.verdict === "partial" ? "warn" : "bad"} hint={d.advice} />
        <Stat label="Words visible without JavaScript" value={pct(d.raw_to_rendered_words)} />
      </div>
      <Section title="Raw HTML vs rendered page">
        <Table>
          <TableHeader><TableRow><TableHead /><TableHead>Raw HTML (most AI crawlers)</TableHead><TableHead>Rendered (Googlebot, users)</TableHead></TableRow></TableHeader>
          <TableBody>{keys.map((k) => (
            <TableRow key={k}>
              <TableCell className="font-medium">{k.replace("_", " ")}</TableCell>
              <TableCell className="text-xs whitespace-normal">{JSON.stringify(d.raw[k])}</TableCell>
              <TableCell className="text-xs whitespace-normal">{JSON.stringify(d.rendered[k])}</TableCell>
            </TableRow>
          ))}</TableBody>
        </Table>
      </Section>
    </div>
  );
}

export function RedirectsView({ d }: { d: any }) {
  const rows = [...d.results].sort((a: any, b: any) => Number(a.ok) - Number(b.ok));
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Passing" value={`${d.passed}/${d.checked}`} tone={d.failed ? "bad" : "good"} />
        <Stat label="Failing" value={d.failed} />
        <div className="flex flex-wrap content-start gap-1">{Object.entries(d.problem_counts).map(([k, n]) => <Badge key={k} variant="secondary">{k} · {n as number}</Badge>)}</div>
      </div>
      <Section title="Redirects">
        <Table>
          <TableHeader><TableRow><TableHead>Old URL</TableHead><TableHead>Lands on</TableHead><TableHead>Hops</TableHead><TableHead>Problems</TableHead></TableRow></TableHeader>
          <TableBody>{rows.map((r: any, i: number) => (
            <TableRow key={i}>
              <TableCell className="max-w-64 text-xs break-all whitespace-normal">{r.old}</TableCell>
              <TableCell className="max-w-64 text-xs break-all whitespace-normal">{r.final} <span className="text-muted-foreground">({r.status})</span></TableCell>
              <TableCell className="tabular-nums">{r.chain.join(" → ") || "–"}</TableCell>
              <TableCell>{r.ok ? <Verdict v="pass" /> : <span className="text-destructive text-xs">{r.problems.join("; ")}</span>}</TableCell>
            </TableRow>
          ))}</TableBody>
        </Table>
      </Section>
    </div>
  );
}
