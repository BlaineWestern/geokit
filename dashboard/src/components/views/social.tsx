"use client";
import { useState } from "react";
import { ExternalLink, ImageOff } from "lucide-react";
import { Section, Stat, scoreTone } from "@/components/bits";
import { PriorityBadge } from "@/components/kit";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Priority } from "@/lib/api";
import { cn } from "@/lib/utils";

/* eslint-disable @typescript-eslint/no-explicit-any, @next/next/no-img-element */
const RANK: Record<string, number> = { critical: 0, serious: 1, warning: 2, notice: 3 };
const LAYOUT: Record<string, string> = {
  large: "Large image card", small: "Small thumbnail", text: "Text only, no image", icon: "Icon only",
  none: "No preview", result: "Search result",
};

function Img({ src, className }: { src?: string | null; className?: string }) {
  const [bad, setBad] = useState(false);
  if (!src || bad) {
    return <div className={cn("bg-muted text-muted-foreground flex items-center justify-center", className)}><ImageOff className="size-5" aria-hidden /></div>;
  }
  return <img src={src} alt="" className={cn("bg-muted object-cover", className)} onError={() => setBad(true)} />;
}

/** A neutral mock-up of the platform's link card: layout, cut-off text and image, not its branding. */
function Card({ p }: { p: any }) {
  const head = (
    <div className="text-muted-foreground flex items-center justify-between border-b px-3 py-1.5 text-xs">
      <span className="text-foreground font-medium">{p.label}</span>
      <span className="tabular-nums">{p.score}/100</span>
    </div>
  );
  const dom = <div className="text-muted-foreground truncate text-[11px] lowercase">{p.site_name && p.platform !== "x" ? p.site_name : p.domain}</div>;
  let body: React.ReactNode;
  if (p.layout === "none") {
    body = <div className="p-3 text-sm">No preview. {p.problems?.[0]?.message}</div>;
  } else if (p.layout === "result") {
    body = (
      <div className="flex flex-col gap-0.5 p-3">
        <div className="flex items-center gap-2"><Img src={p.icon} className="size-5 rounded-full" />{dom}</div>
        <div className="text-[15px] leading-snug text-[#1a0dab]">{p.title ?? "(Google writes its own title)"}</div>
        <div className="text-muted-foreground text-xs leading-snug">{p.description ?? "(Google picks text from the page)"}</div>
      </div>
    );
  } else if (p.platform === "x" && p.layout === "large") {
    body = (
      <div className="relative">
        <Img src={p.image} className="aspect-[1.91/1] w-full" />
        <span className="absolute bottom-2 left-2 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">{p.domain}</span>
        <div className="text-muted-foreground px-3 py-1.5 text-[11px]">From {p.domain} · X shows only the image and domain in the post</div>
      </div>
    );
  } else if (p.layout === "small" || p.layout === "icon" || p.layout === "text") {
    body = (
      <div className="flex gap-3 p-3">
        {p.layout !== "text" && <Img src={p.image} className="size-16 shrink-0 rounded-md" />}
        <div className="min-w-0">
          {dom}
          <div className="text-sm leading-snug font-semibold">{p.title ?? "(no title)"}</div>
          {p.description && <div className="text-muted-foreground line-clamp-3 text-xs">{p.description}</div>}
        </div>
      </div>
    );
  } else {
    body = (
      <div className={cn(p.platform === "discord" && "border-l-4")} style={p.platform === "discord" ? { borderLeftColor: p.theme_color || "var(--border)" } : undefined}>
        <Img src={p.image} className="aspect-[1.91/1] w-full" />
        <div className="flex flex-col gap-0.5 p-3">
          {dom}
          <div className="text-sm leading-snug font-semibold">{p.title ?? "(no title)"}</div>
          {p.description && <div className="text-muted-foreground line-clamp-3 text-xs">{p.description}</div>}
        </div>
      </div>
    );
  }
  return (
    <div className="bg-card overflow-hidden rounded-lg border">
      {head}
      {body}
      <div className="text-muted-foreground flex items-center justify-between border-t px-3 py-1.5 text-[11px]">
        <span>{LAYOUT[p.layout] ?? p.layout}</span>
        {p.debugger && <a className="inline-flex items-center gap-1 underline" href={p.debugger} target="_blank" rel="noreferrer">Check live<ExternalLink className="size-3" /></a>}
      </div>
    </div>
  );
}

function Tags({ pg }: { pg: any }) {
  const meta = pg.tags?.meta || {};
  const rows: [string, string][] = [["<title>", pg.tags?.title], ["canonical", pg.tags?.canonical], ["lang", pg.tags?.lang]];
  Object.entries(meta).forEach(([k, v]) => rows.push([k, (v as string[]).join(" | ")]));
  (pg.tags?.icons || []).forEach((i: any) => rows.push([`link ${i.rel}${i.sizes ? ` (${i.sizes})` : ""}`, i.href]));
  return (
    <Table>
      <TableHeader><TableRow><TableHead className="w-64">Tag</TableHead><TableHead>Value</TableHead></TableRow></TableHeader>
      <TableBody>{rows.map(([k, v], i) => (
        <TableRow key={i}>
          <TableCell className="font-mono text-xs">{k}</TableCell>
          <TableCell className={cn("text-xs break-all whitespace-normal", !v && "text-muted-foreground")}>{v || "missing"}</TableCell>
        </TableRow>
      ))}</TableBody>
    </Table>
  );
}

export function SocialView({ d }: { d: any }) {
  const pages = d.social_pages || [];
  const [url, setUrl] = useState<string>(pages[0]?.url);
  const pg = pages.find((p: any) => p.url === url) || pages[0];
  const probs = pg && !pg.error
    ? [...pg.checks.map((c: any) => ({ ...c, where: "All platforms" })),
      ...pg.previews.flatMap((p: any) => p.problems.map((c: any) => ({ ...c, where: p.label })))]
      .sort((a: any, b: any) => RANK[a.priority] - RANK[b.priority])
    : [];
  const img = pg?.image;
  const counts = d.summary?.problem_counts || {};
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Social preview score" value={d.summary.score} tone={scoreTone(d.summary.score, 85, 60)}
          hint={`Average of ${d.summary.pages} page${d.summary.pages === 1 ? "" : "s"}: what each platform shows (60%) and tag hygiene (40%)`} />
        <Stat label="Large image cards" value={`${Object.entries(d.platforms).reduce((a: number, [k, p]: [string, any]) => a + (k === "google" ? 0 : p.large_cards), 0)}/${Object.entries(d.platforms).reduce((a: number, [k, p]: [string, any]) => a + (k === "google" ? 0 : p.pages), 0)}`}
          hint="Platform previews with a full-width image" />
        <Stat label="Critical and serious" value={(counts.critical || 0) + (counts.serious || 0)} tone={counts.critical ? "bad" : counts.serious ? "warn" : "good"} />
        <Stat label="Warnings and notices" value={(counts.warning || 0) + (counts.notice || 0)} />
      </div>

      <Section title="By platform" description="Average score across the pages checked, and how many show a large image card.">
        <div className="flex flex-wrap gap-2">
          {Object.entries(d.platforms).map(([k, p]: [string, any]) => (
            <Badge key={k} variant="secondary" className="gap-1.5 py-1">
              {p.label}<span className="tabular-nums">{p.score ?? "–"}</span>
              {k !== "google" && <span className="text-muted-foreground tabular-nums">· {p.large_cards}/{p.pages} large</span>}
            </Badge>
          ))}
        </div>
      </Section>

      {pages.length > 1 && (
        <div className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Page</span>
          <Select value={pg?.url} onValueChange={setUrl}>
            <SelectTrigger className="h-8 w-[32rem] max-w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{pages.map((p: any) => <SelectItem key={p.url} value={p.url}>{p.url} · {p.error ? "error" : `${p.score}/100`}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      )}

      {pg?.error ? <Section title={pg.url}><p className="text-sm">{pg.error}</p></Section> : pg && (
        <>
          <Section title="Previews" description={<>How a link to <span className="break-all">{pg.final_url}</span> renders on each platform. Mock-ups of layout and cut-off text, not screenshots.</>}>
            <div className="grid items-start gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {pg.previews.map((p: any) => <Card key={p.platform} p={p} />)}
            </div>
          </Section>

          <Section title="Fix list" description={`${probs.length} problems on this page, most serious first.`}>
            <Table>
              <TableHeader><TableRow><TableHead className="w-28">Priority</TableHead><TableHead className="w-32">Where</TableHead><TableHead>Problem</TableHead><TableHead>Fix</TableHead></TableRow></TableHeader>
              <TableBody>{probs.map((c: any, i: number) => (
                <TableRow key={i}>
                  <TableCell><PriorityBadge p={c.priority as Priority} /></TableCell>
                  <TableCell className="text-xs">{c.where}</TableCell>
                  <TableCell className="text-sm whitespace-normal">{c.message}</TableCell>
                  <TableCell className="text-muted-foreground text-sm whitespace-normal">{c.fix}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
          </Section>

          <div className="grid gap-4 lg:grid-cols-2">
            <Section title="Share image" description={img ? <span className="break-all">{img.url}</span> : "No og:image"}>
              {img ? (
                <div className="flex flex-col gap-3 text-sm">
                  <Img src={img.url} className="aspect-[1.91/1] w-full rounded-md border" />
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                    <dt className="text-muted-foreground">Size</dt><dd className="tabular-nums">{img.width ?? "?"} × {img.height ?? "?"}</dd>
                    <dt className="text-muted-foreground">Format</dt><dd>{(img.format || img.content_type || "?").toUpperCase()}</dd>
                    <dt className="text-muted-foreground">Weight</dt><dd className="tabular-nums">{img.bytes ? `${Math.round(img.bytes / 1024)} KB` : "?"}</dd>
                    <dt className="text-muted-foreground">HTTP</dt><dd>{img.status ?? img.error}</dd>
                    <dt className="text-muted-foreground">Target</dt><dd>1200 × 630, under 300 KB, JPG or PNG</dd>
                  </dl>
                </div>
              ) : <p className="text-muted-foreground text-sm">Add og:image: a 1200 × 630 JPG or PNG under 300 KB.</p>}
            </Section>
            <Section title="Crawler access" description="The page fetched as each platform's link crawler.">
              <Table>
                <TableHeader><TableRow><TableHead>Platform</TableHead><TableHead>HTTP</TableHead><TableHead>Result</TableHead></TableRow></TableHeader>
                <TableBody>{Object.entries(pg.access || {}).filter(([, a]: any) => a.status !== undefined || a.robots_blocked).map(([k, a]: [string, any]) => (
                  <TableRow key={k}>
                    <TableCell className="text-xs">{d.platforms[k]?.label ?? k}</TableCell>
                    <TableCell className="tabular-nums text-xs">{a.status ?? "–"}</TableCell>
                    <TableCell><PriorityBadge p={a.ok && !a.robots_blocked ? "good" : "critical"}
                      label={a.robots_blocked ? "robots.txt blocks" : a.challenged ? "Challenged" : a.ok ? "OK" : "Blocked"} /></TableCell>
                  </TableRow>
                ))}</TableBody>
              </Table>
            </Section>
          </div>
          <Section title="Tags found" description="As crawlers read them, from the raw HTML.">
            <div className="max-h-[32rem] overflow-auto"><Tags pg={pg} /></div>
          </Section>
        </>
      )}
      <p className="text-muted-foreground text-xs">{d.note}</p>
    </div>
  );
}
