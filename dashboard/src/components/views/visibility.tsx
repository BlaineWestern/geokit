"use client";
import { useState } from "react";
import { Bar as RBar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from "recharts";
import { Bar, Empty, Section, Stat } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { pct } from "@/lib/api";
import { ModelDot } from "@/components/kit";
import { modelLabel } from "@/lib/models";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function VisibilityView({ d }: { d: any }) {
  const s = d.summary;
  const engines = Object.keys(s.by_engine).sort((a, b) => (a === "all" ? -1 : b === "all" ? 1 : a.localeCompare(b)));
  const [eng, setEng] = useState(engines.includes("all") ? "all" : engines[0]);
  const [open, setOpen] = useState<number | null>(null);
  const blk = s.by_engine[eng];
  if (!blk) return <Empty>No answers were analysed. {s.errors?.[0]?.error}</Empty>;
  const brand = blk.entities.find((e: any) => e.is_brand);
  const sov = blk.entities.map((e: any) => ({ name: e.name, sov: Math.round(e.share_of_voice * 100), brand: e.is_brand }));

  return (
    <div className="flex flex-col gap-6">
      <Tabs value={eng} onValueChange={setEng}>
        <TabsList>{engines.map((e) => <TabsTrigger key={e} value={e}>{e === "all" ? "All models" : <><ModelDot engine={e} />{modelLabel(e)}</>}</TabsTrigger>)}</TabsList>
      </Tabs>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Mentioned" value={pct(brand?.mention_rate)} hint={`n = ${blk.answers} answers`} />
        <Stat label="Own site cited" value={pct(brand?.citation_rate)} hint={`n = ${blk.answers} answers`} />
        <Stat label="Share of voice" value={pct(brand?.share_of_voice)} hint="Your mentions out of all brand mentions" />
        <Stat label="Average position" value={brand?.avg_position ?? "–"} hint="Order named in the answer" />
      </div>
      {d.cost?.[eng] && <CostLine c={d.cost[eng]} />}
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <Section title="Brand vs competitors">
            <Table>
              <TableHeader><TableRow><TableHead>Name</TableHead><TableHead>Mentioned</TableHead><TableHead className="text-right">Position</TableHead><TableHead className="text-right">Cited</TableHead><TableHead className="text-right">Fan-out RRF</TableHead></TableRow></TableHeader>
              <TableBody>
                {blk.entities.map((e: any) => (
                  <TableRow key={e.name} className={e.is_brand ? "bg-muted/60 font-medium" : ""}>
                    <TableCell>{e.name}</TableCell>
                    <TableCell><div className="flex items-center gap-2"><Bar value={e.mention_rate} /><span className="w-10 text-right tabular-nums">{pct(e.mention_rate)}</span></div></TableCell>
                    <TableCell className="text-right tabular-nums">{e.avg_position ?? "–"}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct(e.citation_rate)}</TableCell>
                    <TableCell className="text-right tabular-nums">{e.rrf_total}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        </div>
        <div className="lg:col-span-2">
          <Section title="Share of voice">
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sov} layout="vertical">
                  <XAxis type="number" unit="%" hide />
                  <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 12 }} stroke="var(--muted-foreground)" />
                  <Tooltip formatter={(v) => `${v}%`} contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8 }} />
                  <RBar dataKey="sov" radius={4}>
                    {sov.map((x: any) => <Cell key={x.name} fill={x.brand ? "#1757ac" : "#9dc8f7"} />)}
                  </RBar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Section>
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Domains AI engines cite most" description="Targets for digital PR and outreach.">
          <Table><TableBody>
            {s.top_cited_domains.slice(0, 15).map(([dom, n]: [string, number]) => (
              <TableRow key={dom}><TableCell>{dom}</TableCell><TableCell className="text-right tabular-nums">{n}</TableCell></TableRow>
            ))}
          </TableBody></Table>
        </Section>
        <Section title="Fan-out queries" description="Searches the engines ran to build their answers.">
          {s.top_fanout_queries.length ? (
            <Table><TableBody>
              {s.top_fanout_queries.slice(0, 15).map(([q, n]: [string, number]) => (
                <TableRow key={q}><TableCell>{q}</TableCell><TableCell className="text-right tabular-nums">{n}</TableCell></TableRow>
              ))}
            </TableBody></Table>
          ) : <Empty>None captured. Claude, ChatGPT and Gemini return them; Perplexity does not.</Empty>}
        </Section>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title={`Prompts where ${d.brand} is missing`}>
          {s.prompts_brand_missing.length ? (
            <ul className="list-disc space-y-1 pl-5 text-sm">{s.prompts_brand_missing.map((p: string) => <li key={p}>{p}</li>)}</ul>
          ) : <Empty>Mentioned in every prompt.</Empty>}
          {s.competitors_winning_when_brand_missing.length > 0 && (
            <div className="mt-4 flex flex-wrap items-center gap-1 text-sm">
              <span className="text-muted-foreground mr-1">Named instead:</span>
              {s.competitors_winning_when_brand_missing.map(([n, c]: [string, number]) => <Badge key={n} variant="secondary">{n} · {c}</Badge>)}
            </div>
          )}
        </Section>
        <Section title={`${d.brand} pages cited`}>
          {s.brand_pages_cited.length ? (
            <Table><TableBody>
              {s.brand_pages_cited.map(([u, n]: [string, number]) => (
                <TableRow key={u}><TableCell className="text-xs break-all whitespace-normal">{u}</TableCell><TableCell className="text-right">{n}</TableCell></TableRow>
              ))}
            </TableBody></Table>
          ) : <Empty>No pages from your site were cited.</Empty>}
          {Object.keys(s.sentiment || {}).length > 0 && (
            <div className="mt-4 flex flex-wrap gap-1">{Object.entries(s.sentiment).map(([k, v]) => <Badge key={k} variant="outline">{k}: {String(v)}</Badge>)}</div>
          )}
        </Section>
      </div>
      <Section title="Answers" description="Click a row to read the answer.">
        <Table>
          <TableHeader><TableRow><TableHead>Engine</TableHead><TableHead>Prompt</TableHead><TableHead>{d.brand}</TableHead><TableHead className="text-right">Citations</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.records.filter((r: any) => eng === "all" || r.engine === eng).map((r: any, i: number) => {
              const me = r.analysis?.entities?.[d.brand];
              return [
                <TableRow key={i} className="cursor-pointer" onClick={() => setOpen(open === i ? null : i)}>
                  <TableCell>{r.engine}</TableCell>
                  <TableCell className="max-w-96 whitespace-normal">{r.prompt}</TableCell>
                  <TableCell>{r.answer.error ? <Badge variant="destructive">error</Badge> : me?.mentioned ? <Badge variant="success">#{me.position}{me.cited ? " · cited" : ""}</Badge> : <Badge variant="outline">absent</Badge>}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.answer.citations.length}</TableCell>
                </TableRow>,
                open === i && (
                  <TableRow key={`${i}-x`} className="hover:bg-transparent">
                    <TableCell colSpan={4} className="bg-muted/30 whitespace-normal">
                      {r.answer.error && <p className="text-destructive text-sm">{r.answer.error}</p>}
                      <p className="max-w-4xl text-sm leading-relaxed whitespace-pre-wrap">{r.answer.text}</p>
                      {r.answer.queries.length > 0 && <div className="mt-3 flex flex-wrap gap-1">{r.answer.queries.map((q: string) => <Badge key={q} variant="secondary">{q}</Badge>)}</div>}
                      {r.judge && <p className="text-muted-foreground mt-3 text-sm">Sentiment: {r.judge.sentiment} · {r.judge.description}</p>}
                    </TableCell>
                  </TableRow>
                ),
              ];
            })}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

function CostLine({ c }: { c: any }) {
  const usd = (v: number) => "$" + (v < 1 ? v.toFixed(3) : v.toFixed(2));
  const parts = [
    "Cost " + (c.unpriced && c.unpriced === c.answers ? "not priced" : usd(c.cost_usd)),
    c.answers + " answers",
    (c.input_tokens + c.output_tokens).toLocaleString() + " tokens",
    c.searches + " searches",
  ];
  if (c.retries) parts.push(c.retries + " retries");
  if (c.errors) parts.push(c.errors + " failed");
  if (c.unpriced && c.unpriced < c.answers) parts.push(c.unpriced + " answers unpriced (add prices under pricing: in the config)");
  return <p className="text-muted-foreground -mt-2 text-sm">{parts.join(" · ")}</p>;
}
