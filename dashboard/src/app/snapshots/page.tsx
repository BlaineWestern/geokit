"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Camera, CircleMinus, CirclePlus, Download, ExternalLink, Loader2, PenLine } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty, Section, Stat } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { API, api } from "@/lib/api";
import { useData } from "@/lib/use-data";

const NOW = "now";
const fmt = (t?: string | null) => (t ? new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "now");

function StatusCell({ s }: { s: number | null }) {
  const bad = !s || s >= 400;
  return <span className={bad ? "font-medium text-[#dc3c3d]" : "text-muted-foreground"}>{s ?? "failed"}</span>;
}

function Settings({ caps, onChange }: { caps: any; onChange: () => void }) {
  async function set(patch: { enabled?: boolean; assets?: boolean }) {
    try { await api.captureSettings(patch); onChange(); } catch (e) { toast.error((e as Error).message); }
  }
  return (
    <div className="flex flex-wrap items-center gap-6 rounded-lg border p-3 text-sm">
      <Label className="flex items-center gap-2 font-normal">
        <Checkbox checked={!!caps?.enabled} onCheckedChange={(v) => set({ enabled: !!v })} />
        Save every page that scans fetch
      </Label>
      <Label className="flex items-center gap-2 font-normal">
        <Checkbox checked={!!caps?.assets} disabled={!caps?.enabled} onCheckedChange={(v) => set({ assets: !!v })} />
        Also save styles, images and fonts, so snapshots look as the site did (slower scans, more disk)
      </Label>
    </div>
  );
}

function DiffView({ host, before, after }: { host: string; before: string; after: string | null }) {
  const d = useData(() => api.snapshotDiff(host, before, after), [host, before, after]);
  if (d.loading) return <Loader2 className="text-muted-foreground size-4 animate-spin" />;
  if (d.error || !d.data) return <Empty>{d.error}</Empty>;
  const s = d.data.summary;
  return (
    <Section title={`Changes from ${fmt(before)} to ${fmt(after)}`}
      description="Pages added, removed or changed between the two snapshots. Markup-only changes (tokens, nonces) are left out.">
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Added" value={s.added} />
        <Stat label="Removed" value={s.removed} />
        <Stat label="Changed" value={s.changed} />
        <Stat label="Same" value={s.same} />
      </div>
      {!s.added && !s.removed && !s.changed ? <Empty>No changes between these snapshots.</Empty> : (
        <div className="flex flex-col gap-2 text-sm">
          {d.data.added.map((p: any) => (
            <div key={"a" + p.key} className="flex items-center gap-2"><CirclePlus className="size-4 text-[#0aac23]" /><span>Added</span><a className="underline" href={`${API}/api/captures/page/${p.id}/view`} target="_blank" rel="noreferrer">{p.title || p.url}</a><span className="text-muted-foreground truncate text-xs">{p.url}</span></div>
          ))}
          {d.data.removed.map((p: any) => (
            <div key={"r" + p.key} className="flex items-center gap-2"><CircleMinus className="size-4 text-[#dc3c3d]" /><span>Removed</span><span>{p.title || p.url}</span><span className="text-muted-foreground truncate text-xs">{p.url}</span></div>
          ))}
          {d.data.changed.map((c: any) => (
            <details key={"c" + c.key} className="rounded-md border p-2">
              <summary className="flex cursor-pointer items-center gap-2">
                <PenLine className="size-4 text-[#f18a59]" /><span>Changed</span>
                <span className="font-medium">{c.after.title || c.url}</span>
                <span className="text-muted-foreground text-xs">{c.why.join(" · ")}</span>
              </summary>
              <div className="mt-2 flex flex-col gap-1 pl-6">
                <div className="flex gap-3 text-xs">
                  <a className="underline" href={`${API}/api/captures/page/${c.before.id}/view`} target="_blank" rel="noreferrer">Before</a>
                  <a className="underline" href={`${API}/api/captures/page/${c.after.id}/view`} target="_blank" rel="noreferrer">After</a>
                </div>
                {c.diff.map((x: any, i: number) => (
                  <div key={i} className={x.op === "added" ? "text-[#0a7d1c]" : "text-[#b02a2b] line-through"}>{x.op === "added" ? "+ " : "− "}{x.text}</div>
                ))}
              </div>
            </details>
          ))}
        </div>
      )}
    </Section>
  );
}

export default function SnapshotsPage() {
  const caps = useData(() => api.captures());
  const sites: any[] = useMemo(() => caps.data?.sites || [], [caps.data]);
  const [host, setHost] = useState<string>("");
  useEffect(() => { if (!host && sites.length) setHost(sites[0].host); }, [host, sites]); // eslint-disable-line react-hooks/set-state-in-effect
  const visits = useData(() => (host ? api.visits(host) : Promise.resolve([])), [host]);
  const [at, setAt] = useState<string>(NOW);
  const [cmp, setCmp] = useState<string>("");
  const atVal = at === NOW ? null : at;
  const snap = useData(() => (host ? api.snapshot(host, atVal) : Promise.resolve(null)), [host, at]);
  const [shots, setShots] = useState(false);
  const [busy, setBusy] = useState(false);

  async function download() {
    setBusy(true);
    try {
      const r = await api.exportSnapshot(host, { at: atVal, screenshots: shots });
      toast.success(`${r.pages} pages${r.screenshots ? `, ${r.screenshots} screenshots` : ""} saved to ${r.dir}`);
      const a = document.createElement("a");
      a.href = `${API}${r.zip}`;
      a.download = "";
      a.click();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }

  const vs: any[] = visits.data || [];
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Snapshots"
        description="Every page geokit fetches is saved to a local database. A snapshot is a site as geokit saw it at a moment, built from those saved copies, so you can look back, compare and export after the site has changed." />
      <Settings caps={caps.data} onChange={caps.refresh} />
      {caps.loading ? <Loader2 className="text-muted-foreground size-4 animate-spin" /> : !sites.length ? (
        <Empty>No saved pages yet. Run any scan (site audit, AI agents, social previews…) and the pages it fetches appear here.</Empty>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Select value={host} onValueChange={(v) => { setHost(v); setAt(NOW); setCmp(""); }}>
              <SelectTrigger className="w-72"><SelectValue placeholder="Site" /></SelectTrigger>
              <SelectContent>
                {sites.map((s) => <SelectItem key={s.host} value={s.host}>{s.host} · {s.pages} pages · {s.visits} visits</SelectItem>)}
              </SelectContent>
            </Select>
            <span className="text-muted-foreground text-sm">as at</span>
            <Select value={at} onValueChange={(v) => { setAt(v); setCmp(""); }}>
              <SelectTrigger className="w-64"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={NOW}>Latest (everything saved so far)</SelectItem>
                {vs.map((v) => <SelectItem key={v.end} value={v.end}>{fmt(v.end)} · {v.pages} pages</SelectItem>)}
              </SelectContent>
            </Select>
            <span className="text-muted-foreground text-sm">compared with</span>
            <Select value={cmp || "none"} onValueChange={(v) => setCmp(v === "none" ? "" : v)}>
              <SelectTrigger className="w-64"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="none">Nothing</SelectItem>
                {vs.filter((v, i) => (atVal === null ? i > 0 : v.end < atVal)).map((v) => <SelectItem key={v.end} value={v.end}>{fmt(v.end)}</SelectItem>)}
              </SelectContent>
            </Select>
            <div className="ml-auto flex items-center gap-3">
              <Label className="flex items-center gap-2 text-sm font-normal"><Checkbox checked={shots} onCheckedChange={(v) => setShots(!!v)} /><Camera className="size-4" /> Screenshots</Label>
              <Button size="sm" onClick={download} disabled={busy || !host}>{busy ? <Loader2 className="animate-spin" /> : <Download />} Download snapshot</Button>
            </div>
          </div>

          {cmp && <DiffView host={host} before={cmp} after={atVal} />}

          {snap.data && (
            <Section title={`${snap.data.host} as at ${fmt(atVal)}`}
              description={`${snap.data.summary.pages} pages, ${snap.data.summary.errors} with errors, captured ${fmt(snap.data.summary.first)} to ${fmt(snap.data.summary.last)}. Each row is the latest saved copy at that time, as a browser saw it (AI crawler probes are kept apart). Saved copies open with scripts removed.`}>
              <Table>
                <TableHeader>
                  <TableRow><TableHead>Status</TableHead><TableHead>Page</TableHead><TableHead className="text-right">Words</TableHead><TableHead>Captured</TableHead><TableHead /></TableRow>
                </TableHeader>
                <TableBody>
                  {snap.data.pages.map((p: any) => (
                    <TableRow key={p.key}>
                      <TableCell><StatusCell s={p.status} /></TableCell>
                      <TableCell className="max-w-[520px]">
                        <div className="truncate font-medium">{p.title || p.key}</div>
                        <div className="text-muted-foreground truncate text-xs">{p.url}{p.error ? ` · ${p.error}` : ""}</div>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{p.words || "–"}</TableCell>
                      <TableCell className="text-muted-foreground text-sm">{fmt(p.fetched_at)}</TableCell>
                      <TableCell className="text-right">
                        {p.sha && (p.content_type || "").includes("html") && (
                          <div className="flex justify-end gap-3 text-sm">
                            <a className="flex items-center gap-1 underline" href={`${API}/api/captures/page/${p.id}/view${atVal ? `?at=${encodeURIComponent(atVal)}` : ""}`} target="_blank" rel="noreferrer"><ExternalLink className="size-3.5" />Saved copy</a>
                            <a className="flex items-center gap-1 underline" href={`${API}/api/captures/page/${p.id}/screenshot`} target="_blank" rel="noreferrer"><Camera className="size-3.5" />Screenshot</a>
                          </div>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Section>
          )}
        </>
      )}
    </div>
  );
}
