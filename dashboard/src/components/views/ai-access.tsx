"use client";
import { Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { api, when } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function AiAccessView({ d }: { d: any }) {
  const robots: Record<string, any> = Object.fromEntries(d.robots.map((r: any) => [r.bot, r]));
  const probed = new Set(d.probes.map((p: any) => p.bot));
  const llms = d.llms_txt?.["llms.txt"] || {};
  // Pattern 7: join the latest log analysis so each bot row shows when it was last seen.
  const logs = useData<any>(async () => { const r = await api.runs("logs"); return r[0] ? api.run(r[0].id) : null; }, []);
  const L = logs.data;
  const seen = (bot: string) => {
    if (!L) return <span className="text-muted-foreground text-xs">no logs</span>;
    const t = L.last_seen?.[bot];
    const v = L.verification?.[bot];
    if (!t) return <span className="text-muted-foreground text-xs">not seen</span>;
    return (
      <span className="flex flex-col text-xs">
        <span className="tabular-nums">{when(t)}</span>
        {v?.status === "checked" && (v.spoofed_hits ? <Verdict v="spoofed" label={`${v.spoofed_hits} spoofed`} /> : <Verdict v="verified" label="IPs verified" />)}
      </span>
    );
  };
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="AI access score" value={`${d.score}/100`} tone={scoreTone(d.score)} />
        <Stat label="Words in raw HTML" value={d.raw_html.word_count} hint="What bots that skip JavaScript can read" tone={d.raw_html.word_count < 150 ? "bad" : undefined} />
        <Stat label="llms.txt" value={llms.present ? "Yes" : "No"} hint={llms.present ? `${llms.links} links, ${llms.sections?.length ?? 0} sections` : "Not found"} />
        <Stat label="Common Crawl" value={d.common_crawl?.checked ? `${d.common_crawl.captures}${d.common_crawl.capped_at_1000 ? "+" : ""}` : "–"} hint={d.common_crawl?.checked ? d.common_crawl.crawl : d.common_crawl ? "Couldn't reach Common Crawl" : "Not checked"} />
      </div>
      {d.recommendations?.length > 0 && (
        <Section title="What to fix">
          <ul className="list-disc space-y-2 pl-5 text-sm">{d.recommendations.map((r: string) => <li key={r}>{r}</li>)}</ul>
        </Section>
      )}
      <Section title="AI crawlers" description={`robots.txt rules, a live fetch as each crawler, and the last visit in your logs${L ? "" : " (import an access log on Run a scan to fill that column)"}.`}>
        <Table>
          <TableHeader><TableRow><TableHead>Crawler</TableHead><TableHead>Vendor</TableHead><TableHead>Purpose</TableHead><TableHead>robots.txt</TableHead><TableHead>Live fetch</TableHead><TableHead className="text-right">HTTP</TableHead><TableHead className="text-right">KB</TableHead><TableHead>Last seen in logs</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.probes.map((p: any) => (
              <TableRow key={p.bot}>
                <TableCell className="font-medium">{p.bot}</TableCell>
                <TableCell>{p.vendor ?? ""}</TableCell>
                <TableCell>{p.purpose && <Badge variant="outline">{p.purpose}</Badge>}</TableCell>
                <TableCell>{robots[p.bot] && <Verdict v={robots[p.bot].allowed_all ? "allowed" : "blocked"} />}</TableCell>
                <TableCell><Verdict v={p.verdict} /></TableCell>
                <TableCell className="text-right tabular-nums">{p.status ?? "–"}</TableCell>
                <TableCell className="text-right tabular-nums">{(p.bytes / 1024).toFixed(1)}</TableCell>
                <TableCell>{seen(p.bot)}</TableCell>
              </TableRow>
            ))}
            {d.robots.filter((r: any) => !probed.has(r.bot)).map((r: any) => (
              <TableRow key={r.bot}>
                <TableCell className="font-medium">{r.bot}</TableCell><TableCell>{r.vendor}</TableCell>
                <TableCell><Badge variant="outline">{r.purpose}</Badge></TableCell>
                <TableCell><Verdict v={r.allowed_all ? "allowed" : "blocked"} /></TableCell>
                <TableCell className="text-muted-foreground text-xs">robots.txt token only</TableCell><TableCell /><TableCell /><TableCell>{seen(r.bot)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
      <Section title="Entity basics" description="Structured data on the home page.">
        <div className="flex flex-wrap gap-2 text-sm">
          <Verdict v={d.entity.organization_schema ? "pass" : "fail"} /> Organization schema
          <span className="text-muted-foreground">· {d.entity.same_as.length} sameAs links · {d.entity.website_schema ? "WebSite schema" : "no WebSite schema"}</span>
        </div>
        <div className="mt-3 flex flex-wrap gap-1">{d.entity.schema_types.map((t: string) => <Badge key={t} variant="secondary">{t}</Badge>)}</div>
      </Section>
    </div>
  );
}
