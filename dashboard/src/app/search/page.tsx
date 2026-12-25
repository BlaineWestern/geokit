"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { CheckCircle2, ExternalLink, Loader2, LogOut, RefreshCw, Upload } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty, Section, Stat, Verdict } from "@/components/bits";
import { BriefView, DailySpark, ImpactView, OpportunitiesView } from "@/components/views/search";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, googleLoginUrl, pct, when, type GoogleStatus } from "@/lib/api";
import { useData } from "@/lib/use-data";

const num = (x?: number | null) => (x === null || x === undefined ? "–" : Math.round(x).toLocaleString("en-GB"));

async function runJob(body: Record<string, unknown>, label: string) {
  const j = await api.startJob(body);
  toast.message(`${label} started`);
  for (let i = 0; i < 600; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    const s = (await api.jobs()).find((x) => x.id === j.id);
    if (s?.status === "done") { toast.success(`${label} done`); return s; }
    if (s?.status === "failed") throw new Error(s.error || `${label} failed`);
  }
  throw new Error(`${label} is still running`);
}

function Connect({ st, onChange }: { st: GoogleStatus; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const sites = useData(() => (st.connected ? api.googleSites() : Promise.resolve(null)), [st.connected]);

  async function upload(f: File) {
    try { await api.googleClient(await f.text()); toast.success("Client saved. Now connect."); onChange(); }
    catch (e) { toast.error((e as Error).message); }
  }

  if (!st.connected) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Connect Google Search Console and GA4</CardTitle>
          <CardDescription>Sign in once and every scan pulls fresh clicks, rankings and AI traffic. Read-only access; the token stays on this computer.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 text-sm">
          <ol className="list-decimal space-y-1 pl-5">
            <li>In Google Cloud, enable the Search Console API, Google Analytics Data API and Google Analytics Admin API.</li>
            <li>Create an OAuth client of type <b>Desktop app</b> and download its JSON. (Full steps in docs/google-setup.md.)</li>
            <li>Upload it here, then connect.</li>
          </ol>
          <div className="flex flex-wrap items-center gap-3">
            <Label className="inline-flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2">
              <Upload className="size-4" />{st.client_saved ? "Replace client JSON" : "Upload client JSON"}
              <input type="file" accept="application/json,.json" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
            </Label>
            {st.client_saved && <Verdict v="ok" label="Client saved" />}
            <Button disabled={!st.client_saved} asChild={st.client_saved}>
              {st.client_saved ? <a href={googleLoginUrl()}>Connect Google</a> : <span>Connect Google</span>}
            </Button>
          </div>
          {st.method && st.error && <p className="text-destructive text-xs">{st.error}</p>}
          <p className="text-muted-foreground text-xs">Open the dashboard at http://127.0.0.1 (not a LAN address) so Google can send you back here. You can also run <code>geokit google login --client-secret file.json</code> in a terminal.</p>
        </CardContent>
      </Card>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><CheckCircle2 className="size-4 text-[#0aac23]" />Google connected{st.email ? ` as ${st.email}` : ""}</CardTitle>
        <CardDescription>Via {st.method === "geokit_login" ? "geokit sign-in" : st.method === "service_account" ? "service account" : "gcloud credentials"}. Pick the site and property to track.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-end gap-4">
        <div className="grid gap-1.5"><Label>Search Console site</Label>
          <Select value={st.site ?? undefined} onValueChange={async (v) => { await api.googleSettings({ site: v }); onChange(); }}>
            <SelectTrigger className="w-72"><SelectValue placeholder={sites.loading ? "Loading…" : "Pick a site"} /></SelectTrigger>
            <SelectContent>{sites.data?.sites.map((s) => <SelectItem key={s.site} value={s.site}>{s.site}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <div className="grid gap-1.5"><Label>GA4 property</Label>
          <Select value={st.property ?? undefined} onValueChange={async (v) => { await api.googleSettings({ property: v }); onChange(); }}>
            <SelectTrigger className="w-72"><SelectValue placeholder="Pick a property (optional)" /></SelectTrigger>
            <SelectContent>{sites.data?.properties.map((p) => <SelectItem key={p.property} value={p.property}>{p.name} ({p.property})</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={st.auto_refresh} onChange={async (e) => { await api.googleSettings({ auto_refresh: e.target.checked }); onChange(); }} />
          Pull fresh data after each scan
        </label>
        <div className="ml-auto flex gap-2">
          <Button disabled={!st.site || busy} onClick={async () => {
            setBusy(true);
            try { await runJob({ kind: "opportunities", days: 28 }, "Google pull"); onChange(); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
          }}>{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}Pull now</Button>
          <Button variant="ghost" onClick={async () => { await api.googleLogout(); onChange(); }}><LogOut />Sign out</Button>
        </div>
        {sites.error && <p className="text-destructive w-full text-xs">{sites.error}</p>}
      </CardContent>
    </Card>
  );
}

function ImpactForm({ onDone }: { onDone: (id: string) => void }) {
  const [url, setUrl] = useState("");
  const [changed, setChanged] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="grid gap-1.5"><Label htmlFor="iu">Page URL</Label><Input id="iu" className="w-96" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.example.com/page" /></div>
      <div className="grid gap-1.5"><Label htmlFor="ic">Changed on</Label><Input id="ic" type="date" value={changed} onChange={(e) => setChanged(e.target.value)} /></div>
      <Button disabled={!url || !changed || busy} onClick={async () => {
        setBusy(true);
        try { const s = await runJob({ kind: "impact", url, changed, days: 28 }, "Before/after check"); onDone(s.run_id!); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
      }}>{busy && <Loader2 className="animate-spin" />}Check</Button>
    </div>
  );
}

function SearchPage() {
  const q = useSearchParams();
  const st = useData(() => api.googleStatus(), []);
  const data = useData(() => api.search(), []);
  const [open, setOpen] = useState<string | null>(null);
  const run = useData<any>(() => (open ? api.run(open) : Promise.resolve(null)), [open]);
  const [tab, setTab] = useState("rewrite");

  useEffect(() => {
    const g = q.get("google");
    if (g === "connected") toast.success("Google connected");
    if (g === "failed") toast.error(`Google sign-in failed: ${q.get("reason") || ""}`);
    if (g === "expired") toast.error("That sign-in link expired. Try again.");
  }, [q]);
  const refresh = () => { st.refresh(); data.refresh(); };
  const d = data.data;
  const s = d?.search, g = d?.ga4;

  return (
    <>
      <PageHeader title="Search & rewrites" description="Live Google Search Console and GA4 data: which pages to rewrite first, a brief for each, and a before/after check once you've changed them." />
      <div className="flex flex-col gap-6">
        {!st.data ? <Skeleton className="h-40" /> : <Connect st={st.data} onChange={refresh} />}
        {s && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Stat label="Google clicks" value={num(s.clicks)} hint={s.clicks_change != null ? `${s.clicks_change >= 0 ? "+" : ""}${num(s.clicks_change)} vs the period before · ${s.start} to ${s.end}` : `${s.start} to ${s.end}`} />
            <Stat label="Impressions" value={num(s.impressions)} hint={`average position ${s.position ?? "–"}`} />
            <Stat label="In AI Overviews & AI Mode" value={num(s.ai_impressions)} hint={s.ai_impressions != null ? `impressions, ${num(s.ai_clicks)} clicks` : "no data"} />
            <Stat label="AI assistant visits" value={g ? num(g.ai_sessions) : "–"} hint={g ? `${pct(g.ai_share)} of sessions${g.ai_sessions_change != null ? `, ${g.ai_sessions_change >= 0 ? "+" : ""}${g.ai_sessions_change} vs before` : ""}` : "connect GA4"} />
            <Card className="gap-2 py-4"><CardHeader className="px-4"><CardDescription>Daily clicks</CardDescription></CardHeader><CardContent className="px-4"><DailySpark rows={s.daily} /></CardContent></Card>
          </div>
        )}
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="rewrite">Rewrite first</TabsTrigger>
            <TabsTrigger value="briefs">Briefs <span className="text-muted-foreground text-xs">{d?.briefs?.length || ""}</span></TabsTrigger>
            <TabsTrigger value="impact">Before/after <span className="text-muted-foreground text-xs">{d?.impacts?.length || ""}</span></TabsTrigger>
            <TabsTrigger value="ai">AI traffic</TabsTrigger>
          </TabsList>
          <TabsContent value="rewrite" className="mt-3">
            {!d ? <Skeleton className="h-96" /> : d.opportunities ? <OpportunitiesView d={d.opportunities} onBrief={(id) => { data.refresh(); setOpen(id); }} />
              : <Empty>No Search Console data yet. Connect Google, pick a site and press Pull now, or run <code>geokit opportunities</code>.</Empty>}
          </TabsContent>
          <TabsContent value="briefs" className="mt-3">
            {!d?.briefs?.length ? <Empty>No briefs yet. Press Brief next to a page in Rewrite first.</Empty> : (
              <Table><TableHeader><TableRow><TableHead>Page</TableHead><TableHead>Primary query</TableHead><TableHead className="text-right">Score</TableHead><TableHead>Written</TableHead></TableRow></TableHeader>
                <TableBody>{d.briefs.map((b: any) => (
                  <TableRow key={b.id} className="cursor-pointer" onClick={() => setOpen(b.id)}>
                    <TableCell className="max-w-96 truncate font-medium underline-offset-2 hover:underline">{b.url}</TableCell><TableCell>{b.query || "–"}</TableCell>
                    <TableCell className="text-right tabular-nums">{b.score ?? "–"}/100</TableCell><TableCell className="text-muted-foreground text-xs">{when(b.created)}</TableCell></TableRow>
                ))}</TableBody></Table>
            )}
          </TabsContent>
          <TabsContent value="impact" className="mt-3 flex flex-col gap-4">
            <Section title="Did the change work?" description="Same number of days before and after the change date, against the rest of the site's trend. Wait 2-4 weeks after publishing.">
              <ImpactForm onDone={(id) => { data.refresh(); setOpen(id); }} />
            </Section>
            {d?.impacts?.length > 0 && (
              <Table><TableBody>{d.impacts.map((x: any) => (
                <TableRow key={x.id} className="cursor-pointer" onClick={() => setOpen(x.id)}>
                  <TableCell className="max-w-80 truncate">{x.url}</TableCell><TableCell><Verdict v={x.verdict === "improved" ? "pass" : x.verdict === "declined" ? "fail" : "notice"} label={x.verdict} /></TableCell>
                  <TableCell className="max-w-[32rem] whitespace-normal text-xs">{x.explain}</TableCell><TableCell className="text-muted-foreground text-xs">{when(x.created)}</TableCell></TableRow>
              ))}</TableBody></Table>
            )}
          </TabsContent>
          <TabsContent value="ai" className="mt-3">
            {!g ? <Empty>Connect GA4 to see visits from ChatGPT, Perplexity, Gemini, Copilot and Claude.</Empty> : (
              <div className="grid gap-6 lg:grid-cols-2">
                <Section title="By assistant" description={g.live ? `GA4 property ${g.property}, ${g.start} to ${g.end}` : "From an uploaded GA4 export"}>
                  <Table><TableHeader><TableRow><TableHead>Assistant</TableHead><TableHead className="text-right">Sessions</TableHead><TableHead className="text-right">Key events</TableHead></TableRow></TableHeader>
                    <TableBody>{(g.assistants || []).map((a: any) => (
                      <TableRow key={a.assistant}><TableCell>{a.assistant}</TableCell><TableCell className="text-right tabular-nums">{num(a.sessions)}</TableCell><TableCell className="text-right tabular-nums">{num(a.conversions)}</TableCell></TableRow>
                    ))}</TableBody></Table>
                </Section>
                <Section title="Landing pages AI assistants send people to">
                  {!g.ai_landing_pages?.length ? <Empty>Live GA4 only.</Empty> : (
                    <Table><TableBody>{g.ai_landing_pages.slice(0, 20).map((p: any) => (
                      <TableRow key={p.page}><TableCell className="max-w-64 truncate">{p.page}</TableCell><TableCell className="text-right tabular-nums">{num(p.sessions)}</TableCell>
                        <TableCell className="text-xs">{Object.entries(p.by_assistant || {}).map(([k, v]) => `${k} ${v}`).join(" · ")}</TableCell></TableRow>
                    ))}</TableBody></Table>
                  )}
                </Section>
              </div>
            )}
          </TabsContent>
        </Tabs>
      </div>
      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-4xl">
          <SheetHeader><SheetTitle className="flex items-center gap-2">{run.data?._meta?.kind === "impact" ? "Before/after check" : "Rewrite brief"}
            {run.data?.url && <a href={run.data.url} target="_blank" rel="noreferrer" className="text-muted-foreground"><ExternalLink className="size-4" /></a>}</SheetTitle></SheetHeader>
          <div className="px-4 pb-8">
            {!run.data ? <Skeleton className="h-96" /> : run.data._meta?.kind === "impact" ? <ImpactView d={run.data} /> : <BriefView d={run.data} />}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}

export default function Page() {
  return <Suspense fallback={<Skeleton className="h-96 w-full" />}><SearchPage /></Suspense>;
}
