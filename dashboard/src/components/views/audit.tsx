"use client";
import { useMemo, useState } from "react";
import { Bar as RBar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function AuditView({ d }: { d: any }) {
  const s = d.summary;
  const [sev, setSev] = useState("all");
  const [q, setQ] = useState("");
  const counts = Object.entries(d.issue_counts as Record<string, number>).slice(0, 15).map(([code, n]) => ({ code, n }));
  const issues = useMemo(() => d.issues.filter((i: any) =>
    (sev === "all" || i.severity === sev) &&
    (!q || `${i.code} ${i.message} ${i.url ?? ""}`.toLowerCase().includes(q.toLowerCase()))).slice(0, 500), [d.issues, sev, q]);
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Health" value={`${s.health_score}/100`} tone={scoreTone(s.health_score)} />
        <Stat label="HTML pages" value={s.html_pages} hint={`${s.indexable_pages} indexable`} />
        <Stat label="Errors" value={s.issues.error ?? 0} tone={(s.issues.error ?? 0) ? "bad" : "good"} />
        <Stat label="Warnings" value={s.issues.warning ?? 0} tone={(s.issues.warning ?? 0) ? "warn" : "good"} />
        <Stat label="Sitemap URLs" value={s.sitemap_urls} hint={s.sitemaps.length ? `${s.sitemaps.length} sitemap file(s)` : "No sitemap found"} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Issue types">
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={counts} layout="vertical" margin={{ left: 40 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="code" width={130} interval={0} tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" />
                <Tooltip contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8 }} />
                <RBar dataKey="n" fill="var(--chart-1)" radius={4} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
        <Section title="Pages by status and schema">
          <div className="mb-4 flex flex-wrap gap-2">
            {Object.entries(s.status_counts).map(([k, v]) => <Badge key={k} variant={k.startsWith("2") ? "success" : k === "blocked" ? "warning" : "destructive"}>{k}: {String(v)}</Badge>)}
          </div>
          <div className="text-muted-foreground mb-2 text-sm">Schema types found</div>
          <div className="flex flex-wrap gap-1">
            {Object.entries(s.schema_types).length ? Object.entries(s.schema_types).map(([k, v]) => <Badge key={k} variant="secondary">{k} · {String(v)}</Badge>) : <span className="text-sm">None</span>}
          </div>
        </Section>
      </div>
      <Section title="Issues" description={`${d.issues.length} in total`}>
        <div className="mb-3 flex flex-wrap gap-3">
          <Tabs value={sev} onValueChange={setSev}>
            <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="error">Errors</TabsTrigger><TabsTrigger value="warning">Warnings</TabsTrigger><TabsTrigger value="notice">Notices</TabsTrigger></TabsList>
          </Tabs>
          <Input className="max-w-xs" placeholder="Filter by text or URL" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Table>
          <TableHeader><TableRow><TableHead>Severity</TableHead><TableHead>Issue</TableHead><TableHead>URL</TableHead></TableRow></TableHeader>
          <TableBody>
            {issues.map((i: any, n: number) => (
              <TableRow key={n}>
                <TableCell><Verdict v={i.severity} /></TableCell>
                <TableCell><div className="font-mono text-xs">{i.code}</div><div className="whitespace-normal">{i.message}</div></TableCell>
                <TableCell className="max-w-96 text-xs break-all whitespace-normal">{i.url}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}
