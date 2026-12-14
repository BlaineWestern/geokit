"use client";
import Link from "next/link";
import { Suspense, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Download, FileText, Link2, Trash2, Upload } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { FilterBar } from "@/components/filter-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, exportUrl, KIND_LABEL, when } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { useData } from "@/lib/use-data";

/** Client reports reuse the same content with the client's logo (pattern 10). */
function Branding() {
  const b = useData(() => api.branding(), []);
  const [draft, setDraft] = useState<{ client?: string; agency?: string; logo?: string; color?: string } | null>(null);
  const v = draft ?? b.data ?? {};
  const patch = (x: Partial<typeof v>) => setDraft({ ...v, ...x });
  async function logo(f: File) {
    if (f.size > 500_000) return toast.error("Use a logo under 500 KB");
    const r = new FileReader();
    r.onload = () => patch({ logo: String(r.result) });
    r.readAsDataURL(f);
  }
  async function save() {
    try { await api.saveBranding(v); toast.success("Report branding saved"); setDraft(null); b.refresh(); }
    catch (e) { toast.error((e as Error).message); }
  }
  return (
    <Card className="h-fit">
      <CardHeader><CardTitle>Client branding</CardTitle><CardDescription>Shown at the top of HTML and PDF reports.</CardDescription></CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="grid gap-2"><Label htmlFor="bc">Client name</Label><Input id="bc" value={v.client ?? ""} onChange={(e) => patch({ client: e.target.value })} /></div>
        <div className="grid gap-2"><Label htmlFor="ba">Prepared by</Label><Input id="ba" value={v.agency ?? ""} placeholder="Your agency" onChange={(e) => patch({ agency: e.target.value })} /></div>
        <div className="grid grid-cols-[1fr_auto] items-end gap-2">
          <div className="grid gap-2"><Label htmlFor="bl">Logo</Label><Input id="bl" type="file" accept="image/png,image/jpeg,image/svg+xml" onChange={(e) => e.target.files?.[0] && logo(e.target.files[0])} /></div>
          <div className="grid gap-2"><Label htmlFor="bk">Rule colour</Label><Input id="bk" type="color" className="h-9 w-14 p-1" value={v.color ?? "#1b1f24"} onChange={(e) => patch({ color: e.target.value })} /></div>
        </div>
        {v.logo && (
          <div className="flex items-center justify-between rounded-md border p-2" style={{ borderBottom: `3px solid ${v.color ?? "#1b1f24"}` }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={v.logo} alt="Client logo preview" className="max-h-10 max-w-40" />
            <Button size="sm" variant="ghost" onClick={() => patch({ logo: "" })}>Remove</Button>
          </div>
        )}
        <Button variant="outline" disabled={!draft} onClick={save}>Save branding</Button>
      </CardContent>
    </Card>
  );
}

function Reports() {
  const runs = useData(() => api.runs(), []);
  const ov = useData<any>(() => api.overview(""), []); // eslint-disable-line @typescript-eslint/no-explicit-any
  const { filters } = useFilters();
  const latest = useMemo(() => {
    const seen = new Set<string>(); const ids: string[] = [];
    for (const r of runs.data || []) if (!seen.has(r.kind)) { seen.add(r.kind); ids.push(r.id); }
    return ids;
  }, [runs.data]);
  const [picked, setPicked] = useState<string[] | null>(null);
  const ids = picked ?? latest;
  const [title, setTitle] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const f = { engines: filters.engines.join(",") || undefined, tags: filters.tags.join(",") || undefined, period: filters.period !== "all" ? filters.period : undefined, country: filters.country || undefined, persona: filters.persona || undefined };

  async function onImport(e: React.ChangeEvent<HTMLInputElement>) {
    for (const x of Array.from(e.target.files || [])) {
      try { await api.importRun(JSON.parse(await x.text())); toast.success(`Imported ${x.name}`); }
      catch (err) { toast.error(`${x.name}: ${(err as Error).message}`); }
    }
    e.target.value = "";
    runs.refresh();
  }

  return (
    <>
      <PageHeader title="Reports" description="A report is a saved view: it covers the scans you pick and states the filters it used."
        action={<>
          <input ref={file} type="file" accept=".json" multiple hidden onChange={onImport} />
          <Button variant="outline" onClick={() => file.current?.click()}><Upload /> Import JSON</Button>
        </>} />
      <FilterBar engines={ov.data?.engines || []} tags={ov.data?.tags || []} countries={ov.data?.countries} personas={ov.data?.personas} />
      <div className="grid items-start gap-4 xl:grid-cols-3">
        <div className="flex flex-col gap-4">
        <Card className="h-fit">
          <CardHeader><CardTitle>Export</CardTitle><CardDescription>{ids.length} scans selected. The filters above go into every export.</CardDescription></CardHeader>
          <CardContent className="flex flex-col gap-3">
            <div className="grid gap-2"><Label htmlFor="t">Report title</Label><Input id="t" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Client name, month" /></div>
            <div className="grid grid-cols-2 gap-2">
              <Button asChild><a href={exportUrl("pdf", { ids: ids.join(","), title: title || undefined, ...f })}><FileText /> Report (PDF)</a></Button>
              <Button variant="outline" asChild><a href={exportUrl("report", { ids: ids.join(","), title: title || undefined, ...f })}><FileText /> Report (HTML)</a></Button>
            </div>
            <Button variant="outline" asChild><a href={exportUrl("visibility", { ids: ids.filter((i) => runs.data?.find((r) => r.id === i)?.kind === "visibility").join(",") || undefined, ...f })}><Download /> Visibility by model (CSV)</a></Button>
            <Button variant="outline" asChild><a href={exportUrl("answers", { ids: ids.filter((i) => runs.data?.find((r) => r.id === i)?.kind === "visibility").join(",") || undefined, ...f })}><Download /> Raw answers (JSONL)</a></Button>
            <Button variant="outline" asChild><a href={exportUrl("issues")}><Download /> Open issues (CSV)</a></Button>
            <Button variant="ghost" onClick={() => { navigator.clipboard?.writeText(window.location.href); toast.success("Link to this view copied"); }}><Link2 /> Copy share link</Button>
            <p className="text-muted-foreground text-xs">Share links work for anyone who can reach this geokit server. CSV files open in Looker Studio and Sheets.</p>
          </CardContent>
        </Card>
        <Branding />
        </div>
        <Card className="py-2 xl:col-span-2">
          <CardContent className="px-2">
            {!runs.data ? <Skeleton className="h-64 w-full" /> : !runs.data.length ? <Empty>No scans yet.</Empty> : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-8" />
                    <TableHead>Module</TableHead><TableHead>Target</TableHead><TableHead>Result</TableHead><TableHead>Date</TableHead><TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {runs.data.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell><Checkbox checked={ids.includes(r.id)} aria-label="Include in report"
                        onCheckedChange={(v) => setPicked(v ? [...ids, r.id] : ids.filter((x) => x !== r.id))} /></TableCell>
                      <TableCell><Link className="font-medium hover:underline" href={`/results?id=${r.id}`}>{KIND_LABEL[r.kind] ?? r.kind}</Link></TableCell>
                      <TableCell className="max-w-72 truncate">{r.target}</TableCell>
                      <TableCell><Badge variant="secondary">{r.metric}: {r.value ?? "–"}{r.unit}</Badge></TableCell>
                      <TableCell className="text-muted-foreground whitespace-nowrap">{when(r.created)}</TableCell>
                      <TableCell className="text-right">
                        <Button size="icon" variant="ghost" aria-label="Delete scan" onClick={async () => { await api.deleteRun(r.id); runs.refresh(); }}><Trash2 /></Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default function ReportsPage() {
  return <Suspense fallback={<Skeleton className="h-96 w-full" />}><Reports /></Suspense>;
}
