import { Bar, Empty, Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { pct, when } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function AccuracyView({ d }: { d: any }) {
  const s = d.summary;
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Claims correct" value={pct(s.accuracy_rate)} tone={scoreTone(s.accuracy_rate * 100, 90, 70)} />
        <Stat label="Wrong or outdated" value={pct(s.error_rate)} tone={s.error_rate > 0.1 ? "bad" : undefined} />
        <Stat label="Claims checked" value={s.claims_checked} />
      </div>
      <Section title="Wrong or outdated claims" description="With the sources the engine cited, so you know what to fix or who to contact.">
        {!d.problems.length ? <Empty>No wrong claims found.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Engine</TableHead><TableHead>Claim</TableHead><TableHead>Verdict</TableHead><TableHead>Correction</TableHead><TableHead>Sources</TableHead></TableRow></TableHeader>
            <TableBody>
              {d.problems.map((p: any, i: number) => (
                <TableRow key={i}>
                  <TableCell>{p.engine}</TableCell>
                  <TableCell className="max-w-72 whitespace-normal">{p.claim}</TableCell>
                  <TableCell><Verdict v={p.verdict} /> <Badge variant="outline">{p.severity}</Badge></TableCell>
                  <TableCell className="max-w-72 whitespace-normal">{p.correction}</TableCell>
                  <TableCell className="text-xs whitespace-normal">{p.sources.join(", ")}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Section>
      {s.sources_behind_errors?.length > 0 && (
        <Section title="Sources behind errors">
          <div className="flex flex-wrap gap-1">{s.sources_behind_errors.map(([d, n]: [string, number]) => <Badge key={d} variant="secondary">{d} · {n}</Badge>)}</div>
        </Section>
      )}
    </div>
  );
}

export function EntityView({ d }: { d: any }) {
  const wd = d.wikidata || {};
  return (
    <div className="flex flex-col gap-6">
      <Section title="What to fix">
        {d.recommendations.length ? <ul className="list-disc space-y-2 pl-5 text-sm">{d.recommendations.map((r: string) => <li key={r}>{r}</li>)}</ul> : <Empty>Nothing to fix.</Empty>}
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="sameAs profiles">
          {d.profiles.length ? (
            <Table><TableBody>{d.profiles.map((p: any) => (
              <TableRow key={p.url}><TableCell>{p.type}</TableCell><TableCell className="text-xs break-all whitespace-normal">{p.url}</TableCell><TableCell><Verdict v={p.ok ? "ok" : "blocked"} /></TableCell></TableRow>
            ))}</TableBody></Table>
          ) : <Empty>No sameAs links in Organization schema.</Empty>}
        </Section>
        <Section title="Wikidata">
          {!wd.checked ? <Empty>Not checked: {wd.error}</Empty> : wd.match ? (
            <div className="space-y-1 text-sm">
              <div><a className="font-medium underline" href={`https://www.wikidata.org/wiki/${wd.match.id}`} target="_blank">{wd.match.id}</a> · {wd.match.label}</div>
              <div className="text-muted-foreground">{wd.match.description}</div>
              <div>Wikipedia: {wd.match.wikipedia ?? "none"} · {wd.match.claims} statements</div>
            </div>
          ) : <Empty>No Wikidata item lists this website as its official site.</Empty>}
        </Section>
      </div>
    </div>
  );
}

export function ContentView({ d }: { d: any }) {
  if (d.error) return <Empty>{d.error}</Empty>;
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Structure score" value={`${d.structure_score}/100`} tone={scoreTone(d.structure_score, 75, 50)} />
        <Stat label="Words" value={d.word_count} />
        {d.fanout && <Stat label="Fan-out coverage" value={pct(d.fanout.coverage_rate)} hint={d.query} tone={scoreTone(d.fanout.coverage_rate * 100, 75, 50)} />}
      </div>
      <Section title="Structure checks">
        <Table><TableBody>{d.checks.map((c: any) => (
          <TableRow key={c.check}><TableCell>{c.check}</TableCell><TableCell><Verdict v={c.pass ? "pass" : "fail"} /></TableCell><TableCell className="text-muted-foreground text-right">{c.weight} pts</TableCell></TableRow>
        ))}</TableBody></Table>
      </Section>
      {d.fanout && (
        <Section title="Fan-out sub-queries" description={d.fanout.summary}>
          <Table>
            <TableHeader><TableRow><TableHead>Sub-query</TableHead><TableHead>Coverage</TableHead><TableHead>Fix</TableHead></TableRow></TableHeader>
            <TableBody>{d.fanout.subqueries.map((q: any) => (
              <TableRow key={q.query}><TableCell className="max-w-64 whitespace-normal">{q.query}</TableCell><TableCell><Verdict v={q.coverage} /></TableCell><TableCell className="whitespace-normal">{q.fix}</TableCell></TableRow>
            ))}</TableBody>
          </Table>
        </Section>
      )}
    </div>
  );
}

const PURPOSE: Record<string, { label: string; color: string; help: string }> = {
  training: { label: "Training", color: "#9dc8f7", help: "collects pages to train models" },
  search: { label: "Search", color: "#338ced", help: "builds the index AI answers cite" },
  user: { label: "User fetch", color: "#1757ac", help: "fetches live because someone asked" },
};

/** Pattern 7: AI bot hits split by what the bot is for, with spoofing checked against published IP ranges. */
export function LogsView({ d }: { d: any }) {
  const total = Math.max(1, d.ai_bot_hits);
  const max = Math.max(1, ...d.hits_by_bot.map(([, n]: [string, number]) => n));
  const v = d.verification || {};
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="AI bot hits" value={d.ai_bot_hits} hint={`${d.lines} log lines`} />
        {["training", "search", "user"].map((k) => (
          <Stat key={k} label={`${PURPOSE[k].label} bots`} value={d.hits_by_purpose?.[k] ?? 0}
            hint={`${Math.round(((d.hits_by_purpose?.[k] ?? 0) / total) * 100)}% of AI hits · ${PURPOSE[k].help}`} />
        ))}
      </div>
      <Section title="Hits by purpose" description="Search and user-fetch bots are the ones that lead to citations. Training bots don't.">
        <div className="flex h-3 w-full gap-0.5 overflow-hidden rounded">
          {["training", "search", "user"].map((k) => (d.hits_by_purpose?.[k] ?? 0) > 0 && (
            <div key={k} style={{ width: `${(d.hits_by_purpose[k] / total) * 100}%`, background: PURPOSE[k].color }} title={`${PURPOSE[k].label}: ${d.hits_by_purpose[k]}`} />
          ))}
        </div>
        <div className="mt-2 flex flex-wrap gap-4 text-xs">
          {["training", "search", "user"].map((k) => (
            <span key={k} className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: PURPOSE[k].color }} />{PURPOSE[k].label} {d.hits_by_purpose?.[k] ?? 0}</span>
          ))}
        </div>
      </Section>
      <Section title="Hits by crawler" description={d.note}>
        <Table>
          <TableHeader><TableRow>
            <TableHead>Crawler</TableHead><TableHead>Purpose</TableHead><TableHead className="w-1/4">Hits</TableHead><TableHead className="text-right">n</TableHead>
            <TableHead>Status codes</TableHead><TableHead>Last seen</TableHead><TableHead>IP check</TableHead>
          </TableRow></TableHeader>
          <TableBody>{d.hits_by_bot.map(([b, n]: [string, number]) => {
            const p = d.purpose_by_bot?.[b];
            const x = v[b];
            return (
              <TableRow key={b}>
                <TableCell className="font-medium">{b}</TableCell>
                <TableCell className="text-xs">{p ? <span className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: PURPOSE[p]?.color }} />{PURPOSE[p]?.label ?? p}</span> : "–"}</TableCell>
                <TableCell><Bar value={n / max} /></TableCell>
                <TableCell className="text-right tabular-nums">{n}</TableCell>
                <TableCell className="text-xs tabular-nums">{Object.entries(d.status_by_bot[b] || {}).map(([s, c]) => `${s.replace("00", "xx")}: ${c}`).join(" · ")}</TableCell>
                <TableCell className="text-muted-foreground text-xs whitespace-nowrap">{d.last_seen?.[b] ? when(d.last_seen[b]) : "–"}</TableCell>
                <TableCell>
                  {!x ? <span className="text-muted-foreground text-xs">not checked</span>
                    : x.status === "checked" ? (x.spoofed_hits ? <Verdict v="spoofed" label={`${x.spoofed_hits} of ${x.hits} spoofed`} /> : <Verdict v="verified" label="All verified" />)
                    : <span className="text-muted-foreground text-xs">{x.status}</span>}
                </TableCell>
              </TableRow>
            );
          })}</TableBody>
        </Table>
      </Section>
    </div>
  );
}
