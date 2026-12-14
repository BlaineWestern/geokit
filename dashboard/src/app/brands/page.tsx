"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { FileUp, Plus, Save, Search, Sparkles, X } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { ModelDot, Spark } from "@/components/kit";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { api, pct, when } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { sortModels } from "@/lib/models";
import { useData } from "@/lib/use-data";

const TEMPLATE = `brand:
  name: Your Brand
  aliases: [YB]
  domains: [yourbrand.co.uk]
competitors:
  - name: Rival One
    domains: [rivalone.com]
engines:
  claude: {effort: low, location: {country: GB}}
runs_per_prompt: 3
personas:
  - name: Marketing director
    context: I'm a marketing director at a 200-person B2B company.
prompts:
  - text: Who are the best providers of <your service> in the UK?
    tags: [category]
    personas: [Marketing director]
facts:
  - text: Your Brand is based in <city>.
    source: https://yourbrand.co.uk/about
`;

function BrandCard({ b, you }: { b: any; you?: boolean }) {
  const name = typeof b === "string" ? b : b.name;
  const aliases: string[] = b.aliases || [];
  const domains: string[] = b.domains || (b.domain ? [b.domain] : []);
  return (
    <Card className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle className="flex items-center gap-2 text-base">{name}{you && <Badge variant="outline">You</Badge>}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 px-4 text-sm">
        <div className="flex flex-wrap items-center gap-1"><span className="text-muted-foreground w-16 text-xs">Aliases</span>
          {aliases.length ? aliases.map((a) => <Badge key={a} variant="secondary">{a}</Badge>) : <span className="text-muted-foreground text-xs">none</span>}</div>
        <div className="flex flex-wrap items-center gap-1"><span className="text-muted-foreground w-16 text-xs">Domains</span>
          {domains.length ? domains.map((d) => <Badge key={d} variant="outline" className="font-mono">{d}</Badge>) : <span className="text-muted-foreground text-xs">none</span>}</div>
      </CardContent>
    </Card>
  );
}

function PromptsTab({ cfg, name, onChange }: { cfg: any; name: string; onChange: () => void }) {
  const [q, setQ] = useState("");
  const [tag, setTag] = useState("all");
  const [sel, setSel] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [draftTags, setDraftTags] = useState("");
  const [busy, setBusy] = useState(false);
  const gsc = useData(() => api.runs("gsc"), []);
  const prompts: any[] = useMemo(() => cfg.prompts || [], [cfg.prompts]);
  const tags = useMemo(() => [...new Set(prompts.flatMap((p) => p.tags || []))].sort(), [prompts]);
  const rows = prompts.filter((p) => (!q || p.text.toLowerCase().includes(q.toLowerCase())) && (tag === "all" || (p.tags || []).includes(tag)));
  const adds = draft.split("\n").map((s) => s.trim()).filter(Boolean);
  const perPrompt = (cfg.engines?.length || 1) * (cfg.runs || 1);
  const delta = (adds.length - sel.length) * perPrompt;

  async function apply() {
    setBusy(true);
    try {
      const t = draftTags.split(",").map((s) => s.trim()).filter(Boolean);
      const r = await api.editPrompts(name, { add: adds.map((text) => ({ text, tags: t })), remove: sel });
      toast.success(`Saved: ${r.added} added, ${r.removed} removed, ${r.prompts} prompts now`);
      setSel([]); setDraft(""); setDraftTags("");
      onChange();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }
  async function fromGsc() {
    const id = gsc.data?.[0]?.id;
    if (!id) return;
    const d: any = await api.run(id);
    const have = new Set(prompts.map((p) => p.text));
    const s = (d.suggested_prompts || []).map((x: any) => x.text).filter((t: string) => !have.has(t));
    setDraft((x) => [x, ...s].filter(Boolean).join("\n"));
    setDraftTags((x) => x || "gsc");
    toast.success(`${s.length} suggestions from Search Console`);
  }
  async function fromCsv(f: File) {
    const lines = (await f.text()).split(/\r?\n/).map((l) => l.split(",")[0].replace(/^"|"$/g, "").trim()).filter((l) => l && !/^(prompt|text|query)$/i.test(l));
    setDraft((x) => [x, ...lines].filter(Boolean).join("\n"));
  }

  const byTag = tags.map((t) => {
    const ps = prompts.filter((p) => (p.tags || []).includes(t));
    const v = ps.filter((p) => p.visibility !== null && p.visibility !== undefined);
    const n = v.reduce((a, p) => a + p.n, 0);
    return { tag: t, prompts: ps.length, n, vis: n ? v.reduce((a, p) => a + p.visibility * p.n, 0) / n : null };
  });

  return (
    <Tabs defaultValue="prompts">
      <TabsList>
        <TabsTrigger value="prompts">Prompts <span className="text-muted-foreground text-xs">{prompts.length}</span></TabsTrigger>
        <TabsTrigger value="topics">Topics & tags <span className="text-muted-foreground text-xs">{tags.length}</span></TabsTrigger>
      </TabsList>
      <TabsContent value="prompts" className="flex flex-col gap-4">
        <Card className="gap-3 py-4">
          <CardContent className="grid gap-3 px-4 lg:grid-cols-[1fr_16rem]">
            <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Add prompts, one per line" className="min-h-20 text-sm" />
            <div className="flex flex-col gap-2">
              <Input value={draftTags} onChange={(e) => setDraftTags(e.target.value)} placeholder="Tags for new prompts, comma separated" className="h-8" />
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" asChild>
                  <label className="cursor-pointer"><FileUp /> From CSV<input type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => e.target.files?.[0] && fromCsv(e.target.files[0])} /></label>
                </Button>
                <Button size="sm" variant="outline" disabled={!gsc.data?.length} onClick={fromGsc} title={gsc.data?.length ? "" : "Run a Search Console import first"}><Sparkles /> From Search Console</Button>
              </div>
            </div>
          </CardContent>
        </Card>
        {(adds.length > 0 || sel.length > 0) && (
          <div className="bg-background sticky top-28 z-10 flex flex-wrap items-center gap-3 rounded-lg border px-4 py-2 text-sm shadow-sm">
            <span>{adds.length > 0 && <>Add <b>{adds.length}</b></>}{adds.length > 0 && sel.length > 0 && ", "}{sel.length > 0 && <>remove <b>{sel.length}</b></>}</span>
            <span className="text-muted-foreground">
              {delta === 0 ? "No change" : `${delta > 0 ? "+" : "−"}${Math.abs(delta)} answers per scan`} ({cfg.engines?.length} models × {cfg.runs} runs per prompt)
            </span>
            <div className="ml-auto flex gap-2">
              <Button size="sm" variant="ghost" onClick={() => { setSel([]); setDraft(""); }}><X /> Clear</Button>
              <Button size="sm" disabled={busy} onClick={apply}><Save /> Apply</Button>
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative"><Search className="text-muted-foreground absolute top-2 left-2.5 size-4" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a prompt" className="h-8 w-64 pl-8" /></div>
          <Select value={tag} onValueChange={setTag}>
            <SelectTrigger className="h-8 w-44"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All topics</SelectItem>{tags.map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}</SelectContent>
          </Select>
          <span className="text-muted-foreground ml-auto text-xs">Visibility and position from the latest scan; trend over the last 6 scans.</span>
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-8"><Checkbox checked={rows.length > 0 && rows.every((r) => sel.includes(r.text))}
                onCheckedChange={(v) => setSel(v ? rows.map((r) => r.text) : [])} aria-label="Select all" /></TableHead>
              <TableHead>Prompt</TableHead><TableHead>Intent</TableHead><TableHead>Tags</TableHead><TableHead>Models</TableHead>
              <TableHead className="text-right">Visibility</TableHead><TableHead className="text-right">Avg position</TableHead>
              <TableHead>6 scans</TableHead><TableHead>Last run</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((p) => (
              <TableRow key={p.text}>
                <TableCell><Checkbox checked={sel.includes(p.text)} onCheckedChange={(v) => setSel((s) => v ? [...s, p.text] : s.filter((x) => x !== p.text))} aria-label="Select prompt" /></TableCell>
                <TableCell className="max-w-md"><Link className="line-clamp-2 hover:underline" href={`/results?tab=answers&prompt=${encodeURIComponent(p.text)}`}>{p.text}</Link></TableCell>
                <TableCell className="text-muted-foreground text-xs">{p.intent ?? "–"}</TableCell>
                <TableCell><div className="flex flex-wrap gap-1">{(p.tags || []).map((t: string) => <Badge key={t} variant="secondary">{t}</Badge>)}</div></TableCell>
                <TableCell><div className="flex gap-1">{sortModels(p.engines || []).map((e: string) => <ModelDot key={e} engine={e} />)}</div></TableCell>
                <TableCell className="text-right tabular-nums">
                  <Link href={`/results?tab=answers&prompt=${encodeURIComponent(p.text)}`} className="hover:underline">{pct(p.visibility)}</Link>
                  {p.n ? <div className="text-muted-foreground text-xs">n = {p.n}</div> : null}
                </TableCell>
                <TableCell className="text-right tabular-nums">{p.avg_position ? `#${p.avg_position}` : "–"}</TableCell>
                <TableCell><Spark values={[...(p.spark || [])].reverse()} /></TableCell>
                <TableCell className="text-muted-foreground text-xs whitespace-nowrap">{when(p.last_run) || "never"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TabsContent>
      <TabsContent value="topics">
        {!byTag.length ? <Empty>No tags yet. Add tags to prompts to group them into topics.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Topic</TableHead><TableHead className="text-right">Prompts</TableHead><TableHead className="text-right">Visibility</TableHead><TableHead className="text-right">Answers</TableHead></TableRow></TableHeader>
            <TableBody>
              {byTag.map((t) => (
                <TableRow key={t.tag}>
                  <TableCell><Link className="hover:underline" href={`/?tags=${encodeURIComponent(t.tag)}`}>{t.tag}</Link></TableCell>
                  <TableCell className="text-right tabular-nums">{t.prompts}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(t.vis)}</TableCell>
                  <TableCell className="text-muted-foreground text-right text-xs tabular-nums">n = {t.n}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TabsContent>
    </Tabs>
  );
}

function YamlTab({ name, onSaved, isNew }: { name: string; onSaved: () => void; isNew: boolean }) {
  const [text, setText] = useState(isNew ? TEMPLATE : "");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!isNew) api.config(name).then((c) => setText(c.text)).catch(() => {});
  }, [name, isNew]);
  async function save() {
    setSaving(true);
    try { await api.saveConfig(name, text); toast.success(`Saved ${name}`); onSaved(); }
    catch (e) { toast.error((e as Error).message); } finally { setSaving(false); }
  }
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between">
        <div><CardTitle>{name}</CardTitle><CardDescription>The full config as YAML. Saved to the configs folder of your geokit data directory.</CardDescription></div>
        <Button onClick={save} disabled={saving}><Save /> Save</Button>
      </CardHeader>
      <CardContent><Textarea className="min-h-[520px] font-mono text-xs leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} /></CardContent>
    </Card>
  );
}

function Brands() {
  const { param, set } = useFilters();
  const list = useData(() => api.configs());
  const [created, setCreated] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const ok = (list.data || []).filter((c) => !c.error);
  const name = param("config") ?? created ?? ok[0]?.name ?? null;
  const isNew = !!created && name === created && !list.data?.some((c) => c.name === created);
  const cfg = useData<any>(() => (name && !isNew ? api.parsedConfig(name) : Promise.resolve(null)), [name, isNew]);
  const tab = param("tab") || (isNew ? "yaml" : "prompts");

  function create() {
    const n = newName.trim().replace(/\s+/g, "-").toLowerCase();
    if (!n) return;
    const file = n.endsWith(".yaml") ? n : `${n}.yaml`;
    setCreated(file); setNewName(""); set({ config: file, tab: "yaml" });
  }

  return (
    <>
      <PageHeader title="Brands & prompts" description="Who you track, what you ask the models, and the facts answers are checked against."
        action={
          <div className="flex items-center gap-2">
            <Select value={name ?? undefined} onValueChange={(v) => set({ config: v })}>
              <SelectTrigger className="h-9 w-56"><SelectValue placeholder="Choose a set" /></SelectTrigger>
              <SelectContent>
                {ok.map((c) => <SelectItem key={c.name} value={c.name}>{c.brand ?? c.name}</SelectItem>)}
                {isNew && created && <SelectItem value={created}>{created} (new)</SelectItem>}
              </SelectContent>
            </Select>
            <Input placeholder="new-set" value={newName} onChange={(e) => setNewName(e.target.value)} className="h-9 w-32" />
            <Button variant="outline" size="icon" onClick={create} aria-label="New brand and prompt set"><Plus /></Button>
          </div>
        } />
      {(list.data || []).filter((c) => c.error).map((c) => <p key={c.name} className="text-sm text-[#dc3c3d]">{c.name}: {c.error}</p>)}
      {!name ? <Empty>No brand and prompt sets yet. Create one with the + button.</Empty> : (
        <Tabs value={tab} onValueChange={(v) => set({ tab: v })}>
          <TabsList>
            <TabsTrigger value="brands" disabled={isNew}>Brands</TabsTrigger>
            <TabsTrigger value="facts" disabled={isNew}>Facts</TabsTrigger>
            <TabsTrigger value="prompts" disabled={isNew}>Prompts</TabsTrigger>
            <TabsTrigger value="personas" disabled={isNew}>Personas</TabsTrigger>
            <TabsTrigger value="yaml">YAML</TabsTrigger>
          </TabsList>
          {!isNew && !cfg.data ? <Skeleton className="h-96 w-full" /> : (
            <>
              <TabsContent value="brands">
                <p className="text-muted-foreground mb-3 text-sm">Aliases and domains drive matching: an answer counts as a mention if it names any alias, and a citation if it links any domain.</p>
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                  {cfg.data?.brand && <BrandCard b={cfg.data.brand} you />}
                  {(cfg.data?.competitors || []).map((c: any) => <BrandCard key={typeof c === "string" ? c : c.name} b={c} />)}
                </div>
              </TabsContent>
              <TabsContent value="facts">
                <p className="text-muted-foreground mb-3 text-sm">Ground truth for the accuracy module. Right rate comes from the latest accuracy scan.</p>
                {!cfg.data?.facts?.length ? <Empty>No facts yet. Add a facts list in the YAML tab.</Empty> : (
                  <Table>
                    <TableHeader><TableRow><TableHead>Fact</TableHead><TableHead>Source</TableHead><TableHead className="text-right">Answers right</TableHead></TableRow></TableHeader>
                    <TableBody>
                      {cfg.data.facts.map((f: any) => (
                        <TableRow key={f.text}>
                          <TableCell className="max-w-xl">{f.text}</TableCell>
                          <TableCell className="text-xs">{f.source ? <a className="underline" href={f.source} target="_blank" rel="noreferrer">{f.source.replace(/^https?:\/\//, "")}</a> : <span className="text-muted-foreground">add a source page</span>}</TableCell>
                          <TableCell className="text-right tabular-nums">
                            {f.checked ? <Link className="hover:underline" href="/results?tab=accuracy">{pct(f.right_rate)}</Link> : "–"}
                            <div className="text-muted-foreground text-xs">{f.checked ? `n = ${f.checked} claims` : "not checked yet"}</div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </TabsContent>
              {cfg.data && (
              <TabsContent value="personas" className="flex flex-col gap-3">
        <p className="text-muted-foreground text-sm">
          A persona is a short first-person introduction put before the prompt, so you can see how answers change for different buyers.
          Each prompt that lists a persona is asked once per persona, which adds answers per scan.
        </p>
        {!(cfg.data?.personas || []).length ? (
          <Empty>No personas yet. In the YAML tab add <code>personas:</code> with a name and context, then list them on prompts under <code>personas:</code> (or <code>all</code>).</Empty>
        ) : (
          <Table>
            <TableHeader><TableRow><TableHead>Persona</TableHead><TableHead>Introduction</TableHead><TableHead className="text-right">Prompts</TableHead><TableHead className="text-right">Visibility</TableHead><TableHead className="text-right">Avg position</TableHead></TableRow></TableHeader>
            <TableBody>
              {cfg.data.personas.map((x: any) => (
                <TableRow key={x.name}>
                  <TableCell className="font-medium"><Link className="hover:underline" href={`/?persona=${encodeURIComponent(x.name)}`}>{x.name}</Link></TableCell>
                  <TableCell className="text-muted-foreground max-w-md text-sm whitespace-normal">&ldquo;{x.context}&rdquo;</TableCell>
                  <TableCell className="text-right tabular-nums">{x.prompts}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(x.visibility)}{x.n ? <div className="text-muted-foreground text-xs">n = {x.n}</div> : null}</TableCell>
                  <TableCell className="text-right tabular-nums">{x.avg_position ? `#${x.avg_position}` : "–"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TabsContent>
              )}
              <TabsContent value="prompts">{cfg.data && <PromptsTab cfg={cfg.data} name={name} onChange={cfg.refresh} />}</TabsContent>
            </>
          )}
          <TabsContent value="yaml"><YamlTab key={`${name}-${isNew}`} name={name} isNew={isNew} onSaved={() => { list.refresh(); cfg.refresh(); setCreated(null); }} /></TabsContent>
        </Tabs>
      )}
    </>
  );
}

export default function BrandsPage() {
  return <Suspense fallback={<Skeleton className="h-96 w-full" />}><Brands /></Suspense>;
}
