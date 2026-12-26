"use client";
import { Badge } from "@/components/ui/badge";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowDownRight, ArrowUpRight, ClipboardCopy, FlaskConical, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty } from "@/components/bits";
import { PriorityBadge } from "@/components/kit";
import { api, currentProject, KIND_LABEL, MODULE_LABEL, when, type Issue } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

const PRIORITIES = ["critical", "serious", "warning", "notice"] as const;
const STATUSES = ["open", "in progress", "fixed", "ignored"];

/** Copy instructions for Claude Code, Cursor or Codex that cover these issues. */
async function copyFixPrompt(ids: string[], run?: string | null) {
  try {
    const r = await api.fixPrompt({ ids, run, project: run ? undefined : currentProject() || undefined });
    if (!r.included) return toast.info("Nothing here can be fixed in the site's code", { description: "These need a change on other sites or a person's answer." });
    await navigator.clipboard.writeText(r.prompt);
    const extra = [r.left_out ? `${r.left_out} lower-value ones left out` : "", r.not_code ? `${r.not_code} can't be fixed in code` : ""].filter(Boolean).join(", ");
    toast.success(`Fix prompt copied: ${r.included} issue${r.included > 1 ? "s" : ""}`, { description: `Paste it into Claude Code, Cursor or Codex in the site's code.${extra ? ` (${extra}.)` : ""}` });
  } catch (e) { toast.error((e as Error).message); }
}

function useWide() {
  const [wide, setWide] = useState(true);
  useEffect(() => {
    const m = window.matchMedia("(min-width: 1280px)");
    const on = () => setWide(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return wide;
}

/** Pattern 6: issues as explained, sized hints, with history across scans. */
export function IssuesTab() {
  const { param, set } = useFilters();
  const run = param("run");
  const compare = param("compare");
  const iss = useData(() => api.issues(run, compare), [run, compare]);
  const runs = useData(() => api.runs());
  const [pri, setPri] = useState<string[]>([]);
  const [mod, setMod] = useState<string[]>([]);
  const [chg, setChg] = useState<string[]>(["new", "existing", "first scan"]);
  const [st, setSt] = useState<string[]>(["open", "in progress"]);
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(param("issue"));
  const wide = useWide();

  const list = useMemo(() => (iss.data?.issues || []).filter((i) =>
    (!pri.length || pri.includes(i.priority)) && (!mod.length || mod.includes(i.module)) &&
    (!chg.length || chg.includes(i.change)) && (!st.length || st.includes(i.status) || (i.change === "fixed" && chg.includes("fixed"))) &&
    (!q || (i.title + i.urls.join(" ")).toLowerCase().includes(q.toLowerCase()))), [iss.data, pri, mod, chg, st, q]);
  const selected = iss.data?.issues.find((i) => i.id === sel) ?? null;
  const scanRuns = (runs.data || []).filter((r) => ["audit", "ai_access", "entity", "content", "accuracy", "render", "cwv", "redirects", "checklist", "social", "magpie"].includes(r.kind));
  const cur = scanRuns.find((r) => r.id === run);
  const sameKind = scanRuns.filter((r) => cur && r.kind === cur.kind && r.id !== cur.id);

  async function update(i: Issue, patch: { status?: string; owner?: string }) {
    try { await api.setIssueState(i.id, patch); iss.refresh(); } catch (e) { toast.error(String((e as Error).message)); }
  }
  if (iss.error) return <Empty>{iss.error}</Empty>;
  if (!iss.data) return <Skeleton className="h-96 w-full" />;
  const c = iss.data.counts;
  const all = iss.data.issues;
  const count = (k: keyof Issue, v: string) => all.filter((i) => i[k] === v && i.change !== "fixed").length;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Select value={run ?? "latest"} onValueChange={(v) => set({ run: v === "latest" ? "" : v, compare: "" })}>
          <SelectTrigger className="h-8 w-80"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="latest">Latest scan of every module</SelectItem>
            {scanRuns.map((r) => <SelectItem key={r.id} value={r.id}>{KIND_LABEL[r.kind]} · {r.target} · {when(r.created)}</SelectItem>)}
          </SelectContent>
        </Select>
        <span className="text-muted-foreground text-sm">compared with</span>
        {run ? (
          <Select value={compare ?? "previous"} onValueChange={(v) => set({ compare: v === "previous" ? "" : v })}>
            <SelectTrigger className="h-8 w-72"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="previous">Previous scan of the same site</SelectItem>
              {sameKind.map((r) => <SelectItem key={r.id} value={r.id}>{r.target} · {when(r.created)}</SelectItem>)}
            </SelectContent>
          </Select>
        ) : <span className="text-sm">each module&apos;s previous scan</span>}
        <Button size="sm" variant="outline" className="ml-auto" disabled={!list.some((i) => i.change !== "fixed")} onClick={() => copyFixPrompt(list.map((i) => i.id), run)}><ClipboardCopy />Copy fix prompt</Button>
        <div className="relative"><Search className="text-muted-foreground absolute top-2 left-2.5 size-4" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search issues and URLs" className="h-8 w-64 pl-8" /></div>
      </div>
      <div className="text-muted-foreground text-xs">
        {iss.data.scans.map((s) => `${MODULE_LABEL[s.kind] ?? s.kind} ${when(s.created)}${s.compared_with ? "" : " (first scan)"}`).join(" · ")}
      </div>
      <div className={cn("grid gap-4", wide && selected ? "grid-cols-[13rem_1fr_26rem]" : "grid-cols-1 lg:grid-cols-[13rem_1fr]")}>
        <Card className="h-fit py-4">
          <CardContent className="flex flex-col gap-4 px-4 text-sm">
            <Facet title="Priority" values={PRIORITIES.map((p) => [p, c.priority[p] ?? 0, <PriorityBadge key={p} p={p} />])} sel={pri} setSel={setPri} />
            <Facet title="Module" values={Object.entries(c.module).map(([m, n]) => [m, n, MODULE_LABEL[m] ?? m])} sel={mod} setSel={setMod} />
            <Facet title="Change" values={[["new", c.change.new ?? 0, "New"], ["existing", c.change.existing ?? 0, "Existing"], ["first scan", c.change["first scan"] ?? 0, "First scan"], ["fixed", c.change.fixed ?? 0, "Fixed since last scan"]]} sel={chg} setSel={setChg} />
            <Facet title="Status" values={STATUSES.map((s) => [s, count("status", s), s[0].toUpperCase() + s.slice(1)])} sel={st} setSel={setSt} />
          </CardContent>
        </Card>
        <Card className="min-w-0 py-0">
          <Table>
            <TableHeader><TableRow>
              <TableHead className="w-28 pl-4">Priority</TableHead><TableHead>Issue</TableHead><TableHead className="text-right">URLs</TableHead>
              <TableHead className="text-right">vs last scan</TableHead><TableHead>Status</TableHead><TableHead className="pr-4">Owner</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {!list.length && <TableRow><TableCell colSpan={6} className="text-muted-foreground py-10 text-center">No issues match these filters.</TableCell></TableRow>}
              {list.map((i) => (
                <TableRow key={i.id} onClick={() => setSel(i.id)} className={cn("cursor-pointer", sel === i.id && "bg-muted/60", i.change === "fixed" && "opacity-60")}>
                  <TableCell className="pl-4"><PriorityBadge p={i.priority} />{i.effort && <div className="text-muted-foreground mt-1 text-[11px]">{i.effort} effort</div>}</TableCell>
                  <TableCell className="max-w-md whitespace-normal">
                    <div className="font-medium">{i.title}</div>
                    <div className="text-muted-foreground text-xs">{MODULE_LABEL[i.module] ?? i.module} · {i.target}</div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{i.module === "accuracy" ? "–" : i.count}</TableCell>
                  <TableCell className="text-right"><Change i={i} /></TableCell>
                  <TableCell onClick={(e) => e.stopPropagation()}>
                    <Select value={i.status} onValueChange={(v) => update(i, { status: v })}>
                      <SelectTrigger className="h-7 w-28 text-xs"><SelectValue /></SelectTrigger>
                      <SelectContent>{STATUSES.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}</SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell className="pr-4" onClick={(e) => e.stopPropagation()}>
                    <Input defaultValue={i.owner ?? ""} placeholder="—" className="h-7 w-24 text-xs" onBlur={(e) => e.target.value !== (i.owner ?? "") && update(i, { owner: e.target.value })} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="text-muted-foreground border-t px-4 py-2 text-xs">{list.length} of {all.length} issues shown</div>
        </Card>
        {selected && wide && <Card className="h-fit max-h-[calc(100vh-9rem)] overflow-y-auto py-4"><CardContent className="px-4"><IssueDetail i={selected} onClose={() => setSel(null)} /></CardContent></Card>}
      </div>
      <Sheet open={!!selected && !wide} onOpenChange={(o) => !o && setSel(null)}>
        <SheetContent>{selected && <><SheetHeader className="border-b"><SheetTitle>{selected.title}</SheetTitle></SheetHeader>
          <div className="overflow-y-auto px-4 pb-6"><IssueDetail i={selected} /></div></>}</SheetContent>
      </Sheet>
    </div>
  );
}

function Change({ i }: { i: Issue }) {
  if (i.change === "first scan") return <span className="text-muted-foreground text-xs">first scan</span>;
  if (i.change === "new") return <span className="inline-flex items-center gap-0.5 text-xs font-medium text-[#c2302f]"><ArrowUpRight className="size-3.5" />new</span>;
  if (i.change === "fixed") return <span className="inline-flex items-center gap-0.5 text-xs font-medium text-[#0a8a1d]"><ArrowDownRight className="size-3.5" />fixed</span>;
  if (!i.delta) return <span className="text-muted-foreground text-xs">no change</span>;
  return i.delta > 0
    ? <span className="inline-flex items-center gap-0.5 text-xs font-medium text-[#c2302f]"><ArrowUpRight className="size-3.5" />+{i.delta}</span>
    : <span className="inline-flex items-center gap-0.5 text-xs font-medium text-[#0a8a1d]"><ArrowDownRight className="size-3.5" />{i.delta}</span>;
}

function Facet({ title, values, sel, setSel }: { title: string; values: [string, number, React.ReactNode][]; sel: string[]; setSel: (v: string[]) => void }) {
  return (
    <div>
      <div className="text-muted-foreground mb-1.5 text-xs font-medium">{title}</div>
      <div className="flex flex-col gap-1.5">
        {values.map(([v, n, label]) => (
          <Label key={v} className="justify-between font-normal">
            <span className="flex items-center gap-2"><Checkbox checked={sel.includes(v)} onCheckedChange={(c) => setSel(c ? [...sel, v] : sel.filter((x) => x !== v))} />{label}</span>
            <span className="text-muted-foreground text-xs tabular-nums">{n}</span>
          </Label>
        ))}
      </div>
    </div>
  );
}

function IssueDetail({ i, onClose }: { i: Issue; onClose?: () => void }) {
  const msgs = (i.evidence?.messages || {}) as Record<string, string>;
  const ev = i.evidence as { engine?: string; question?: string; sources?: string[] };
  const router = useRouter();
  async function startExperiment() {
    try {
      const e = await api.createExperiment({ name: `Fix: ${i.title}`.slice(0, 120), issue_id: i.id, urls: i.urls,
        hypothesis: `Fixing "${i.title}" on ${i.count} URL(s) improves how often AI answers mention the brand.`, metric: "Brand mention rate" });
      toast.success("Experiment started", { description: `Baseline saved. Measure it after the next visibility scan.`, action: { label: "Open", onClick: () => router.push("/experiments") } });
      return e;
    } catch (err) { toast.error(String((err as Error).message)); }
  }
  return (
    <div className="flex flex-col gap-4 text-sm">
      {onClose && <div className="flex items-start justify-between gap-2"><h3 className="font-semibold">{i.title}</h3><button onClick={onClose} className="text-muted-foreground text-xs hover:underline">Close</button></div>}
      <div className="flex flex-wrap items-center gap-3"><PriorityBadge p={i.priority} />{i.effort && <Badge variant="outline">{i.effort} effort</Badge>}<span className="text-muted-foreground text-xs">{MODULE_LABEL[i.module]} · scanned {when(i.scanned)}</span></div>
      {i.detail && <p className="text-muted-foreground">{i.detail}</p>}
      {i.why && <section><h4 className="mb-1 font-medium">Why it matters</h4><p>{i.why}</p></section>}
      {i.fix && <section><h4 className="mb-1 font-medium">How to fix</h4><p>{i.fix}</p></section>}
      {ev?.question && <section><h4 className="mb-1 font-medium">Evidence</h4><p>{ev.engine} answering “{ev.question}”. Sources it cited: {ev.sources?.join(", ") || "none"}.</p></section>}
      {i.urls.length > 0 && (
        <section>
          <h4 className="mb-1 font-medium">Affected URLs ({i.count})</h4>
          <ul className="flex max-h-72 flex-col gap-1.5 overflow-y-auto">
            {i.urls.slice(0, 200).map((u) => <li key={u} className="text-xs"><a href={u} target="_blank" rel="noreferrer" className="break-all hover:underline">{u}</a>{msgs[u] && <div className="text-muted-foreground">{msgs[u]}</div>}</li>)}
          </ul>
        </section>
      )}
      {i.fixed_urls && i.fixed_urls.length > 0 && <section><h4 className="mb-1 font-medium">Fixed since last scan ({i.fixed_urls.length})</h4>
        <ul className="text-muted-foreground max-h-40 overflow-y-auto text-xs">{i.fixed_urls.map((u) => <li key={u} className="break-all">{u}</li>)}</ul></section>}
      <div className="flex flex-wrap gap-2 border-t pt-3">
        <Button size="sm" onClick={startExperiment}><FlaskConical />Start experiment</Button>
        {i.change !== "fixed" && <Button size="sm" variant="outline" onClick={() => copyFixPrompt([i.id], i.run_id)}><ClipboardCopy />Copy fix prompt</Button>}
        <Button size="sm" variant="outline" asChild><Link href={`/results?id=${i.run_id}`}>Open scan</Link></Button>
      </div>
      <p className="text-muted-foreground text-xs">Start experiment saves this issue, its URLs and the latest visibility scan as a baseline, so you can measure the fix.</p>
    </div>
  );
}
