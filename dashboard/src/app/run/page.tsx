"use client";
import Link from "next/link";
import { Suspense, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { CalendarClock, CircleCheck, CircleX, GitCompareArrows, Loader2, Play, ShieldAlert, Trash2, Upload } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { ModelDot } from "@/components/kit";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { api, KIND_LABEL, when, type Job } from "@/lib/api";
import { modelLabel, sortModels } from "@/lib/models";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

type Mod = { kind: string; help: string; needs: "url" | "config" | "both"; paid?: boolean };
const MODULES: Mod[] = [
  { kind: "checklist", needs: "url", help: "Full GEO audit: technical, on-site, off-site and tracking, each pass, warn or fail." },
  { kind: "ai_access", needs: "url", help: "robots.txt and live fetches for 19 AI crawlers, llms.txt, raw HTML." },
  { kind: "audit", needs: "url", help: "Crawl for technical SEO issues, click depth and orphan pages." },
  { kind: "entity", needs: "url", help: "Organization schema, sameAs profiles and Wikidata." },
  { kind: "content", needs: "url", help: "How easy the start page is for AI to quote." },
  { kind: "render", needs: "url", help: "Raw HTML against the page after JavaScript runs." },
  { kind: "cwv", needs: "url", help: "Core Web Vitals from PageSpeed Insights." },
  { kind: "social", needs: "url", help: "Open Graph, X cards and icons: how a shared link looks on Facebook, LinkedIn, X, Slack, WhatsApp, iMessage, Discord and Google." },
  { kind: "visibility", needs: "config", paid: true, help: "Ask each model your prompts; mentions, citations, share of voice." },
  { kind: "accuracy", needs: "config", paid: true, help: "Check what models say about you against your facts." },
  { kind: "magpie", needs: "both", help: "Send AI agents to find information and complete tasks (book, enquire) on the site. Uses the agent tasks in the prompt set." },
  { kind: "prompt_strategy", needs: "both", help: "Build a Light (25) or In-depth (100) prompt set from the site, personas and competitors." },
  { kind: "persona_content", needs: "both", help: "For each persona's prompts, find the page that answers it, score it and list rewrites." },
];
const TOOLS = [
  { kind: "compare", help: "Did a change work? Baseline against a later visibility scan, with a significance test." },
  { kind: "pr_targets", help: "Sites the models cite for your prompts, minus you and competitors: an outreach list." },
  { kind: "gsc", help: "Search Console queries export: finds AI-style questions to track as prompts. Connected Google? Search & rewrites pulls this live." },
  { kind: "referrals", help: "GA4 traffic acquisition export: visits from AI assistants. Connected Google? Search & rewrites pulls this live." },
  { kind: "coverage", help: "PR coverage list (one URL per line): live, brand mentioned, link followed or not, and whether AI cites the publication." },
  { kind: "briefing", help: "What changed since the last scans, in a few sentences: visibility, competitors, sources, issues, agents." },
  { kind: "redirects", help: "Migration redirect map (old URL, new URL): checks every redirect." },
  { kind: "logs", help: "Web server access log (plain text, combined format): AI bot visits by purpose, last seen, and spoofing checked against vendors' published IP ranges." },
];
const FILE_TOOLS = ["gsc", "referrals", "redirects", "logs", "coverage"];

function Builder({ onStarted }: { onStarted: () => void }) {
  const sp = useSearchParams();
  const [mods, setMods] = useState<string[]>(() => (sp.get("modules") || "checklist,ai_access,visibility").split(","));
  const [urlIn, setUrl] = useState<string | null>(null);
  const [configIn, setConfig] = useState("");
  const [enginesIn, setEngines] = useState<string[] | null>(null);
  const [runs, setRuns] = useState(3);
  const [maxPages, setMaxPages] = useState(100);
  const [socialPages, setSocialPages] = useState(5);
  const [query, setQuery] = useState("");
  const [judge, setJudge] = useState(false);
  const [every, setEvery] = useState("0");
  const [checkpoint, setCheckpoint] = useState("");
  const [busy, setBusy] = useState(false);
  const [agent, setAgent] = useState("explorer");
  const [live, setLive] = useState(false);
  const [repeats, setRepeats] = useState(1);
  const [agentUas, setAgentUas] = useState<string[]>(["browser", "ChatGPT-User", "Claude-User"]);
  const [tier, setTier] = useState("light");
  const configs = useData(() => api.configs());
  const okFirst = (configs.data || []).find((c) => !c.error)?.name;
  const parsed = useData<any>(() => (configIn || okFirst ? api.parsedConfig(configIn || okFirst!) : Promise.resolve(null)), [configIn, okFirst]); // eslint-disable-line @typescript-eslint/no-explicit-any
  const ov = useData<any>(() => api.overview(""), []); // eslint-disable-line @typescript-eslint/no-explicit-any
  const exps = useData(() => api.experiments(), []);
  const okConfigs = (configs.data || []).filter((c) => !c.error);
  const config = configIn || okConfigs[0]?.name || "";
  const engines = enginesIn ?? sortModels(parsed.data?.engines || []);
  const site = parsed.data?.brand?.domains?.[0] || parsed.data?.brand?.domain || "";
  const url = urlIn ?? (site ? (site.startsWith("http") ? site : `https://${site}`) : "");

  const needsUrl = mods.some((m) => ["url", "both"].includes(MODULES.find((x) => x.kind === m)?.needs ?? ""));
  const needsCfg = mods.some((m) => ["config", "both"].includes(MODULES.find((x) => x.kind === m)?.needs ?? ""));
  const needsAi = mods.some((m) => MODULES.find((x) => x.kind === m)?.needs === "config");
  const nPrompts = parsed.data?.prompts?.length ?? 0;
  const nPersonas = parsed.data?.personas?.length ?? 0;
  const asks = (parsed.data?.prompts || []).reduce((a: number, p: any) => // eslint-disable-line @typescript-eslint/no-explicit-any
    a + (p.personas === "all" || p.personas?.[0] === "all" ? Math.max(1, nPersonas) : Math.max(1, (p.personas || []).length)), 0);
  const nFacts = parsed.data?.facts?.length ?? 0;
  const crawl = mods.includes("audit") || mods.includes("checklist");
  const est = {
    pages: (crawl ? maxPages : mods.filter((m) => ["content", "render", "cwv", "entity", "ai_access"].includes(m)).length ? 1 : 0) + (mods.includes("social") ? socialPages : 0),
    answers: mods.includes("visibility") ? asks * engines.length * runs : 0,
    facts: mods.includes("accuracy") ? nFacts * engines.length : 0,
  };
  const secs = est.pages * 0.7 + est.answers * 5 + est.facts * 6 + (mods.includes("cwv") ? 40 : 0) + (mods.includes("ai_access") ? 30 : 0);
  const mins = Math.max(1, Math.round(secs / 60));
  const paidCalls = est.answers + est.facts + (judge ? est.answers : 0);
  const access = ov.data?.kpis?.ai_access;
  const running = (exps.data || []).filter((e) => e.status === "running");

  function job(kind: string) {
    return {
      kind, url: ["url", "both"].includes(MODULES.find((m) => m.kind === kind)?.needs ?? "") ? url : null,
      config: ["config", "both"].includes(MODULES.find((m) => m.kind === kind)?.needs ?? "") ? config : null,
      agent, user_agents: agentUas, live, repeats, tier,
      max_pages: maxPages, query: query || null, judge, runs, sitemap_pages: kind === "social" ? socialPages : 0,
      engines: engines.length ? engines : null, brand: parsed.data?.brand?.name ?? null,
    };
  }

  async function start(schedule: boolean) {
    if (!mods.length) return toast.error("Pick at least one module");
    if (needsUrl && !/^https?:\/\//.test(url)) return toast.error("Enter the site URL, starting https://");
    if (needsCfg && !config) return toast.error("Pick a brand and prompt set");
    setBusy(true);
    let ok = 0;
    for (const m of mods) {
      try {
        if (schedule) await api.addSchedule(job(m), Number(every) || 7);
        else await api.startJob(job(m));
        ok++;
      } catch (e) {
        toast.error(`${KIND_LABEL[m]}: ${(e as Error).message}`);
      }
    }
    setBusy(false);
    if (ok) toast.success(schedule ? `${ok} module${ok > 1 ? "s" : ""} scheduled every ${Number(every) || 7} days` : `${ok} module${ok > 1 ? "s" : ""} started`);
    onStarted();
  }

  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <Card className="xl:col-span-2">
        <CardHeader>
          <CardTitle>New scan</CardTitle>
          <CardDescription>One form for every module. Each module runs on its own, so one failure doesn&apos;t stop the rest.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {access?.blocked?.length > 0 && (
            <Alert tone="warning">
              <ShieldAlert />
              <AlertTitle>robots.txt or the server blocks some AI bots on {access.target}</AlertTitle>
              <AlertDescription>
                {access.blocked.join(", ")}. Answers from those models may not cite the site.{" "}
                <Link className="underline" href="/results?tab=ai_access">See AI access</Link>
              </AlertDescription>
            </Alert>
          )}
          <div className="grid gap-4 md:grid-cols-2">
            <div className="grid gap-2">
              <Label htmlFor="url">Site</Label>
              <Input id="url" placeholder="https://www.example.co.uk" value={url} onChange={(e) => setUrl(e.target.value)} />
            </div>
            <div className="grid gap-2">
              <Label>Brand and prompt set</Label>
              <Select value={config} onValueChange={(v) => { setConfig(v); setEngines(null); }}>
                <SelectTrigger><SelectValue placeholder="Choose a set" /></SelectTrigger>
                <SelectContent>
                  {okConfigs.map((c) => <SelectItem key={c.name} value={c.name}>{c.brand} · {c.prompts} prompts</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="grid gap-2">
            <Label>Modules</Label>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {MODULES.map((m) => {
                const on = mods.includes(m.kind);
                return (
                  <label key={m.kind} className={cn("flex cursor-pointer gap-3 rounded-lg border p-3 text-sm transition-colors", on ? "border-foreground/40 bg-muted/50" : "hover:bg-muted/30")}>
                    <Checkbox checked={on} onCheckedChange={(v) => setMods((p) => v ? [...p, m.kind] : p.filter((x) => x !== m.kind))} />
                    <span className="flex flex-col gap-0.5">
                      <span className="font-medium">{KIND_LABEL[m.kind]}{m.paid && <span className="text-muted-foreground font-normal"> · uses API keys</span>}</span>
                      <span className="text-muted-foreground text-xs leading-snug">{m.help}</span>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
          {mods.includes("magpie") && (
            <div className="grid gap-4 md:grid-cols-2">
              <div className="grid gap-2">
                <Label>Agent</Label>
                <Select value={agent} onValueChange={setAgent}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="explorer">Explorer (free, follows links)</SelectItem>
                    <SelectItem value="claude">Claude browsing (uses API key)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-muted-foreground text-xs">{(parsed.data?.agent_tasks || []).length} agent tasks in this set. Forms are tested but never sent.</p>
              </div>
              <div className="grid gap-2">
                <Label>How it visits</Label>
                <Select value={live ? "live" : "html"} onValueChange={(v) => setLive(v === "live")}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="html">Reads the page code (fast)</SelectItem>
                    <SelectItem value="live">Clicks in a real browser (records video)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-muted-foreground text-xs">{live ? "Opens menus, closes cookie banners and tests forms. Needs Playwright on this computer." : "Can't open menus or run scripts, so it misses content that needs them."}</p>
              </div>
              <div className="grid gap-2">
                <Label htmlFor="tries">Tries per task</Label>
                <Select value={String(repeats)} onValueChange={(v) => setRepeats(Number(v))}>
                  <SelectTrigger id="tries"><SelectValue /></SelectTrigger>
                  <SelectContent>{[1, 2, 3, 5].map((n) => <SelectItem key={n} value={String(n)}>{n}</SelectItem>)}</SelectContent>
                </Select>
                <p className="text-muted-foreground text-xs">
                  {(parsed.data?.agent_tasks || []).length * agentUas.length * repeats} attempts in total.
                  {agent === "claude" ? " Claude takes a different route each time, so 3 tries is a fairer test. Each one costs API credit." : " The explorer repeats the same steps, so more tries mainly catch a slow or unreliable site."}
                </p>
              </div>
              <div className="grid gap-2">
                <Label>Visit as</Label>
                <ToggleGroup type="multiple" value={agentUas} onValueChange={(v) => v.length && setAgentUas(v)} className="flex-wrap justify-start">
                  {["browser", "ChatGPT-User", "Claude-User", "Perplexity-User"].map((u) => <ToggleGroupItem key={u} value={u}>{u === "browser" ? "Browser" : u}</ToggleGroupItem>)}
                </ToggleGroup>
              </div>
            </div>
          )}
          {mods.includes("prompt_strategy") && (
            <div className="grid gap-2 md:w-1/2">
              <Label>Prompt strategy size</Label>
              <Select value={tier} onValueChange={setTier}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="light">Light: 25 prompts</SelectItem>
                  <SelectItem value="in-depth">In-depth: 100 prompts</SelectItem>
                </SelectContent>
              </Select>
            </div>
          )}
          {needsAi && (
            <div className="grid gap-4 md:grid-cols-2">
              <div className="grid gap-2">
                <Label>Models</Label>
                {(parsed.data?.engines || []).length ? (
                  <ToggleGroup type="multiple" value={engines} onValueChange={setEngines} className="flex-wrap justify-start">
                    {sortModels(parsed.data.engines).map((e: string) => (
                      <ToggleGroupItem key={e} value={e}><ModelDot engine={e} />{modelLabel(e)}</ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                ) : <p className="text-muted-foreground text-sm">Pick a prompt set first.</p>}
              </div>
              <div className="grid gap-2">
                <Label htmlFor="runs">Runs per prompt</Label>
                <Select value={String(runs)} onValueChange={(v) => setRuns(Number(v))}>
                  <SelectTrigger id="runs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {[1, 2, 3, 5, 10].map((n) => <SelectItem key={n} value={String(n)}>{n}{n === 3 ? " (recommended)" : n === 1 ? " (noisy)" : ""}</SelectItem>)}
                  </SelectContent>
                </Select>
                <p className="text-muted-foreground text-xs">Answers vary between runs, so one run per prompt is noisy.</p>
              </div>
            </div>
          )}
          <div className="grid gap-4 md:grid-cols-2">
            <div className="grid gap-2">
              <Label>Schedule</Label>
              <Select value={every} onValueChange={setEvery}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="0">Run once now</SelectItem>
                  <SelectItem value="1">Every day</SelectItem>
                  <SelectItem value="7">Every week</SelectItem>
                  <SelectItem value="14">Every two weeks</SelectItem>
                  <SelectItem value="30">Every month</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {running.length > 0 && (
              <div className="grid gap-2">
                <Label>Experiment checkpoint</Label>
                <Select value={checkpoint || "none"} onValueChange={(v) => setCheckpoint(v === "none" ? "" : v)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">Not a checkpoint</SelectItem>
                    {running.map((e) => <SelectItem key={e.id} value={e.id}>{e.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            )}
          </div>
          {checkpoint && (
            <p className="text-muted-foreground text-sm">
              When the visibility scan finishes, measure it on <Link className="underline" href="/experiments">Experiments</Link> against the baseline.
            </p>
          )}
          <Accordion type="single" collapsible>
            <AccordionItem value="crawl">
              <AccordionTrigger>Crawl and answer settings</AccordionTrigger>
              <AccordionContent className="grid gap-4 md:grid-cols-2">
                <div className="grid gap-2">
                  <Label htmlFor="mp">Max pages to crawl</Label>
                  <Input id="mp" type="number" min={1} max={5000} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value))} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="sp">Social previews: pages to check (start URL plus sitemap pages)</Label>
                  <Input id="sp" type="number" min={1} max={50} value={socialPages} onChange={(e) => setSocialPages(Math.max(1, Math.min(50, Number(e.target.value))))} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="q">Target query for the start page</Label>
                  <Input id="q" placeholder="technical seo agency brighton" value={query} onChange={(e) => setQuery(e.target.value)} />
                </div>
                <Label className="font-normal"><Checkbox checked={judge} onCheckedChange={(v) => setJudge(!!v)} /> Judge sentiment with Claude (one extra call per answer)</Label>
              </AccordionContent>
            </AccordionItem>
          </Accordion>
        </CardContent>
      </Card>

      <Card className="h-fit xl:sticky xl:top-20">
        <CardHeader>
          <CardTitle>Estimate</CardTitle>
          <CardDescription>What this scan will do before you start it.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <dl className="grid grid-cols-2 gap-y-3 text-sm">
            <dt className="text-muted-foreground">Pages fetched</dt><dd className="text-right tabular-nums">{crawl ? `up to ${est.pages}` : est.pages}</dd>
            <dt className="text-muted-foreground">AI answers</dt>
            <dd className="text-right tabular-nums">{est.answers}{est.answers > 0 && <div className="text-muted-foreground text-xs">{nPrompts} prompts{asks !== nPrompts ? ` (${asks} with personas)` : ""} × {engines.length} models × {runs} runs</div>}</dd>
            <dt className="text-muted-foreground">Fact checks</dt>
            <dd className="text-right tabular-nums">{est.facts}{est.facts > 0 && <div className="text-muted-foreground text-xs">{nFacts} facts × {engines.length} models</div>}</dd>
            <dt className="text-muted-foreground">Paid API calls</dt><dd className="text-right font-medium tabular-nums">{paidCalls}</dd>
            <dt className="text-muted-foreground">Time</dt><dd className="text-right tabular-nums">about {mins} min</dd>
          </dl>
          {paidCalls > 0 && <p className="text-muted-foreground text-xs">Paid calls use your own model API keys and are billed by each provider.</p>}
          <div className="flex flex-col gap-2">
            <Button disabled={busy || !mods.length} onClick={() => start(false)}>{busy ? <Loader2 className="animate-spin" /> : <Play />} Start scan</Button>
            <Button variant="outline" disabled={busy || !mods.length || every === "0"} onClick={() => start(true)}>
              <CalendarClock /> {every === "0" ? "Pick a schedule to save" : "Save as schedule"}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function Tools({ onStarted }: { onStarted: () => void }) {
  const [kind, setKind] = useState("compare");
  const [csv, setCsv] = useState<{ name: string; text: string } | null>(null);
  const [brandTerms, setBrandTerms] = useState("");
  const [toolCfg, setToolCfg] = useState("");
  const cfgs = useData(() => api.configs());
  const [picked, setPicked] = useState<string[]>([]);
  const [baseline, setBaseline] = useState("");
  const [testRun, setTestRun] = useState("");
  const [busy, setBusy] = useState(false);
  const [verifyIps, setVerifyIps] = useState(true);
  const vis = useData(() => api.runs("visibility"));
  const spec = TOOLS.find((t) => t.kind === kind)!;

  async function go(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.startJob({
        kind, csv_text: FILE_TOOLS.includes(kind) ? csv?.text ?? null : null,
        config: kind === "coverage" ? toolCfg || (cfgs.data || []).find((c) => !c.error)?.name || null : null,
        brand_terms: brandTerms ? brandTerms.split(",").map((s) => s.trim()).filter(Boolean) : null,
        run_ids: kind === "pr_targets" ? picked : kind === "compare" ? [baseline, testRun] : null,
        fetch: kind === "logs" ? verifyIps : true, label: kind === "compare" ? "Compare two scans" : null,
      });
      toast.success(`${KIND_LABEL[kind]} started`);
      onStarted();
    } catch (err) {
      toast.error((err as Error).message);
    } finally { setBusy(false); }
  }

  return (
    <Card id="tools">
      <CardHeader>
        <CardTitle>Compare, import and analyse</CardTitle>
        <CardDescription>{spec.help}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={go} className="grid gap-4 md:grid-cols-[14rem_1fr_auto] md:items-end">
          <div className="grid gap-2">
            <Label>Tool</Label>
            <Select value={kind} onValueChange={setKind}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>{TOOLS.map((t) => <SelectItem key={t.kind} value={t.kind}>{t.kind === "compare" ? "Compare two scans" : KIND_LABEL[t.kind]}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {kind === "compare" && (
            <div className="grid gap-4 sm:grid-cols-2">
              {([["Before", baseline, setBaseline], ["After", testRun, setTestRun]] as const).map(([label, val, set]) => (
                <div key={label} className="grid gap-2">
                  <Label>{label}</Label>
                  <Select value={val} onValueChange={set}>
                    <SelectTrigger><SelectValue placeholder="Visibility scan" /></SelectTrigger>
                    <SelectContent>{(vis.data || []).map((r) => <SelectItem key={r.id} value={r.id}>{when(r.created)} · {r.value}%</SelectItem>)}</SelectContent>
                  </Select>
                </div>
              ))}
            </div>
          )}
          {kind === "pr_targets" && (
            <div className="flex max-h-28 flex-wrap gap-x-4 gap-y-1 overflow-auto rounded-md border p-2">
              {(vis.data || []).map((r) => (
                <Label key={r.id} className="font-normal">
                  <Checkbox checked={picked.includes(r.id)} onCheckedChange={(v) => setPicked((p) => v ? [...p, r.id] : p.filter((x) => x !== r.id))} />
                  {when(r.created)}
                </Label>
              ))}
              {!vis.data?.length && <span className="text-muted-foreground text-sm">Run a visibility scan first.</span>}
            </div>
          )}
          {FILE_TOOLS.includes(kind) && (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="grid gap-2">
                <Label htmlFor="csv">{kind === "logs" ? "Access log" : kind === "coverage" ? "Coverage URLs (CSV or text)" : "CSV file"}</Label>
                <Input id="csv" type="file" accept={kind === "logs" || kind === "coverage" ? ".log,.txt,.csv,text/plain,text/csv" : ".csv,text/csv"} onChange={async (e) => { const f = e.target.files?.[0]; setCsv(f ? { name: f.name, text: await f.text() } : null); }} />
              </div>
              {kind === "logs" && (
                <Label className="font-normal"><Checkbox checked={verifyIps} onCheckedChange={(v) => setVerifyIps(!!v)} /> Check IPs against published ranges</Label>
              )}
              {kind === "coverage" && (
                <div className="grid gap-2">
                  <Label>Brand</Label>
                  <Select value={toolCfg || (cfgs.data || []).find((c) => !c.error)?.name || ""} onValueChange={setToolCfg}>
                    <SelectTrigger><SelectValue placeholder="Choose a brand" /></SelectTrigger>
                    <SelectContent>{(cfgs.data || []).filter((c) => !c.error).map((c) => <SelectItem key={c.name} value={c.name}>{c.brand}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
              )}
              {kind === "gsc" && (
                <div className="grid gap-2">
                  <Label htmlFor="bt">Brand terms to leave out</Label>
                  <Input id="bt" placeholder="acme, acme search" value={brandTerms} onChange={(e) => setBrandTerms(e.target.value)} />
                </div>
              )}
            </div>
          )}
          <Button type="submit" variant="outline" disabled={busy}>{busy ? <Loader2 className="animate-spin" /> : kind === "compare" ? <GitCompareArrows /> : <Upload />} Run</Button>
        </form>
      </CardContent>
    </Card>
  );
}

function Queue({ jobs }: { jobs: Job[] }) {
  const [sel, setSel] = useState<string | null>(null);
  const current = jobs.find((j) => j.id === sel) ?? jobs.find((j) => j.status === "running") ?? jobs[0];
  if (!jobs.length) return <Empty>No scans started in this session yet.</Empty>;
  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <div className="xl:col-span-3">
        <Table>
          <TableHeader><TableRow><TableHead>Module</TableHead><TableHead>Target</TableHead><TableHead>Status</TableHead><TableHead>Started</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {jobs.map((j) => (
              <TableRow key={j.id} onClick={() => setSel(j.id)} className={cn("cursor-pointer", current?.id === j.id && "bg-muted/50")}>
                <TableCell><Badge variant="outline">{KIND_LABEL[j.kind]}</Badge></TableCell>
                <TableCell className="text-muted-foreground max-w-56 truncate text-xs">{j.target}</TableCell>
                <TableCell>
                  {j.status === "running" ? <span className="flex items-center gap-1.5"><Loader2 className="size-3.5 animate-spin" /> Running</span>
                    : j.status === "done" ? <span className="flex items-center gap-1.5"><CircleCheck className="size-3.5 text-[#0aac23]" /> Done</span>
                    : <span className="flex items-center gap-1.5"><CircleX className="size-3.5 text-[#dc3c3d]" /> Failed</span>}
                </TableCell>
                <TableCell className="text-muted-foreground text-xs">{when(j.started)}</TableCell>
                <TableCell>{j.run_id && <Button size="sm" variant="outline" asChild><Link href={`/results?id=${j.run_id}`}>Open</Link></Button>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {current && (
        <div className="xl:col-span-2">
          <div className="text-muted-foreground mb-2 text-xs">Log · {KIND_LABEL[current.kind]}</div>
          <div className="bg-muted/40 h-72 overflow-auto rounded-md border p-3 font-mono text-xs leading-relaxed">
            {current.log.length ? current.log.slice(-300).map((l, i) => <div key={i} className="break-all">{l}</div>) : <span className="text-muted-foreground">Waiting for output…</span>}
            {current.error && <div className="mt-2 text-[#dc3c3d]">{current.error}</div>}
          </div>
        </div>
      )}
    </div>
  );
}

function Schedules() {
  const sc = useData(() => api.schedules(), []);
  if (!sc.data?.length) return null;
  return (
    <Card>
      <CardHeader><CardTitle>Schedules</CardTitle><CardDescription>Runs while geokit serve is running.</CardDescription></CardHeader>
      <CardContent>
        <Table>
          <TableHeader><TableRow><TableHead>Module</TableHead><TableHead>Target</TableHead><TableHead>Every</TableHead><TableHead>Next run</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {sc.data.map((s) => (
              <TableRow key={s.id}>
                <TableCell><Badge variant="outline">{KIND_LABEL[s.job.kind]}</Badge></TableCell>
                <TableCell className="text-muted-foreground text-xs">{s.job.url || s.job.config}</TableCell>
                <TableCell>{s.every_days} days</TableCell>
                <TableCell className="text-muted-foreground text-xs">{when(s.next_run)}</TableCell>
                <TableCell><Button size="icon" variant="ghost" aria-label="Delete schedule" onClick={async () => { await api.deleteSchedule(s.id); sc.refresh(); }}><Trash2 /></Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function RunScan() {
  const jobs = useData(() => api.jobs(), [], 2000);
  const [k, setK] = useState(0);
  const list = useMemo(() => jobs.data || [], [jobs.data]);
  const refresh = () => { jobs.refresh(); setK((x) => x + 1); };
  return (
    <>
      <PageHeader title="Run a scan" description="Scans run on this computer. Every module saves its own result."
        action={<Button variant="outline" asChild><a href="#tools"><GitCompareArrows /> Compare two scans</a></Button>} />
      <div className="flex flex-col gap-6">
        <Builder onStarted={refresh} />
        <Card>
          <CardHeader><CardTitle>Queue</CardTitle><CardDescription>Updates every two seconds. Click a row for its log.</CardDescription></CardHeader>
          <CardContent><Queue jobs={list} /></CardContent>
        </Card>
        <Schedules key={k} />
        <Tools onStarted={refresh} />
      </div>
    </>
  );
}

export default function RunPage() {
  return <Suspense fallback={<Skeleton className="h-96 w-full" />}><RunScan /></Suspense>;
}
