"use client";
import { useMemo, useState } from "react";
import { AlertTriangle, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Empty } from "@/components/bits";
import { ModelName, N, OwnerBadge } from "@/components/kit";
import { FilterBar } from "@/components/filter-bar";
import { api, pct, when } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { sortModels } from "@/lib/models";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Pick = { run: string; i: number };

/** Pattern 5: prompt detail as a run history, then the answer itself with its sources. */
export function AnswersTab() {
  const { query, param, set } = useFilters();
  const grid = useData<any>(() => api.answers(query), [query]);
  const [q, setQ] = useState("");
  const [prompt, setPrompt] = useState<string | null>(param("prompt"));
  const pickRun = param("run");
  const pickI = param("i");
  const picked: Pick | null = pickRun && pickI ? { run: pickRun, i: Number(pickI) } : null;
  const detail = useData<any>(() => (picked ? api.answer(picked.run, picked.i) : Promise.resolve(null)), [picked?.run, picked?.i]);
  const ov = useData<any>(() => api.overview(""), []);

  const g = grid.data;
  const activePrompt = prompt ?? detail.data?.record?.prompt ?? g?.prompts?.[0]?.prompt ?? null;
  const P = g?.prompts.find((p: any) => p.prompt === activePrompt);
  const engines = sortModels(g?.engines || []);
  const cellAnswers = useMemo(() => {
    if (!P) return [] as Pick[];
    const out: Pick[] = [];
    for (const r of g.runs) for (const e of engines) for (const a of P.cells[`${e}|${r.run_id}`]?.answers || []) out.push({ run: r.run_id, i: a.index });
    return out;
  }, [P, g, engines]);
  const choose = (p: Pick) => set({ run: p.run, i: String(p.i) });
  const pos = picked ? cellAnswers.findIndex((x) => x.run === picked.run && x.i === picked.i) : -1;

  if (grid.error) return <Empty>{grid.error}</Empty>;
  if (!g) return <Skeleton className="h-96 w-full" />;
  if (!g.prompts.length) return <><FilterBar engines={ov.data?.engines || []} tags={ov.data?.tags || []} /><Empty>No answers yet. Run an AI visibility scan.</Empty></>;
  const prompts = g.prompts.filter((p: any) => !q || p.prompt.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <FilterBar engines={ov.data?.engines || g.engines} tags={ov.data?.tags || []} countries={ov.data?.countries} personas={ov.data?.personas} />
      <div className="grid gap-4 xl:grid-cols-[20rem_1fr]">
        <Card className="h-fit py-3">
          <CardContent className="px-3">
            <div className="relative mb-2"><Search className="text-muted-foreground absolute top-2 left-2.5 size-4" />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a prompt" className="h-8 pl-8" /></div>
            <p className="text-muted-foreground mb-1 px-1 text-xs">Sorted weakest first · your mention rate</p>
            <ul className="flex max-h-[70vh] flex-col overflow-y-auto">
              {prompts.map((p: any) => (
                <li key={p.prompt}>
                  <button type="button" onClick={() => { setPrompt(p.prompt); set({ run: "", i: "" }); }}
                    className={cn("hover:bg-muted/60 grid w-full grid-cols-[1fr_auto] gap-2 rounded px-2 py-1.5 text-left text-sm", p.prompt === activePrompt && "bg-muted")}>
                    <span className="line-clamp-2">{p.prompt}</span>
                    <span className="text-right text-xs tabular-nums"><span className="font-medium">{pct(p.mention_rate)}</span><br /><span className="text-muted-foreground">n={p.n}</span></span>
                  </button>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <div className="flex min-w-0 flex-col gap-4">
          {P && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{P.prompt}</CardTitle>
                <CardDescription>Runs by model and date. A number is your position in the answer; a dash means not mentioned. <N n={P.n} /></CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="text-sm">
                  <thead><tr><th />{g.runs.map((r: any) => <th key={r.run_id} className="text-muted-foreground px-1 pb-1 text-xs font-normal whitespace-nowrap">{new Date(r.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</th>)}</tr></thead>
                  <tbody>{engines.map((e) => (
                    <tr key={e}><td className="pr-3"><ModelName engine={e} /></td>
                      {g.runs.map((r: any) => {
                        const c = P.cells[`${e}|${r.run_id}`];
                        return <td key={r.run_id} className="p-0.5">
                          <div className="flex gap-0.5">{(c?.answers || []).map((a: any) => {
                            const on = picked?.run === r.run_id && picked?.i === a.index;
                            return <button key={a.index} type="button" onClick={() => choose({ run: r.run_id, i: a.index })}
                              title={a.mentioned ? `Position ${a.position}${a.cited ? ", cited" : ""}` : "Not mentioned"}
                              className={cn("h-8 min-w-10 rounded border text-xs tabular-nums", a.mentioned ? "bg-muted font-semibold" : "text-muted-foreground border-dashed",
                                on && "ring-foreground ring-2")}>{a.mentioned ? `#${a.position ?? "?"}${a.cited ? "·c" : ""}` : "–"}</button>;
                          })}{!c && <span className="text-muted-foreground/50 block h-8 min-w-10 text-center text-xs leading-8">·</span>}</div>
                        </td>;
                      })}
                    </tr>
                  ))}</tbody>
                </table>
                <p className="text-muted-foreground mt-2 text-xs">#n = position · c = cited · – = not mentioned · · = not run</p>
              </CardContent>
            </Card>
          )}
          {!picked ? <Empty>Pick a cell above to read the answer, its sources and fan-out queries.</Empty> :
            !detail.data ? <Skeleton className="h-64 w-full" /> : <AnswerView d={detail.data}
              prev={pos > 0 ? () => choose(cellAnswers[pos - 1]) : undefined}
              next={pos >= 0 && pos < cellAnswers.length - 1 ? () => choose(cellAnswers[pos + 1]) : undefined} posLabel={pos >= 0 ? `${pos + 1} of ${cellAnswers.length}` : ""} />}
        </div>
      </div>
    </>
  );
}

function Highlighted({ text, spans }: { text: string; spans: any[] }) {
  const parts: React.ReactNode[] = [];
  let at = 0;
  spans.forEach((s, k) => {
    if (s.start > at) parts.push(text.slice(at, s.start));
    parts.push(<mark key={k} className={cn("rounded px-0.5", s.is_brand ? "bg-[#cce3fd] font-semibold text-inherit" : "bg-transparent text-inherit underline decoration-dotted underline-offset-2")}>{text.slice(s.start, s.end)}</mark>);
    at = s.end;
  });
  parts.push(text.slice(at));
  return <div className="text-sm leading-relaxed whitespace-pre-wrap">{parts}</div>;
}

function AnswerView({ d, prev, next, posLabel }: { d: any; prev?: () => void; next?: () => void; posLabel: string }) {
  const r = d.record;
  const a = r.analysis?.entities?.[d.brand] || {};
  return (
    <div className="grid gap-4 2xl:grid-cols-[1fr_22rem]">
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base"><ModelName engine={r.engine} /><span className="text-muted-foreground text-sm font-normal">{r.answer.model} · {when(d.ran_at)}{r.persona ? ` · asked as ${r.persona}` : ""}{r.country ? ` · ${r.country}` : ""}</span></CardTitle>
          <CardDescription>{a.mentioned ? `${d.brand} is mentioned at position ${a.position}${a.cited ? " and cited" : ""}.` : `${d.brand} is not mentioned.`} Your brand is highlighted; competitors are underlined.</CardDescription>
          <CardAction className="flex items-center gap-1">
            <Button size="icon" variant="outline" className="size-8" disabled={!prev} onClick={prev} aria-label="Previous answer"><ChevronLeft /></Button>
            <span className="text-muted-foreground px-1 text-xs tabular-nums">{posLabel}</span>
            <Button size="icon" variant="outline" className="size-8" disabled={!next} onClick={next} aria-label="Next answer"><ChevronRight /></Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {d.flags?.length > 0 && (
            <div className="mb-3 flex flex-col gap-1.5">
              {d.flags.map((f: any, k: number) => (
                <div key={k} className="flex gap-2 rounded-md border border-[#dc3c3d]/40 bg-[#dc3c3d]/5 px-3 py-2 text-xs">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-[#dc3c3d]" />
                  <div><span className="font-medium capitalize">{f.verdict}:</span> {f.claim}<br /><span className="text-muted-foreground">Fact: {f.fact || f.correction}</span></div>
                </div>
              ))}
            </div>
          )}
          <Tabs defaultValue="answer">
            <TabsList><TabsTrigger value="answer">Answer</TabsTrigger><TabsTrigger value="fanout">Fan-out queries ({r.answer.queries?.length ?? 0})</TabsTrigger><TabsTrigger value="raw">Raw JSON</TabsTrigger></TabsList>
            <TabsContent value="answer" className="pt-2"><Highlighted text={r.answer.text} spans={d.spans} /></TabsContent>
            <TabsContent value="fanout" className="pt-2">
              {!r.answer.queries?.length ? <Empty>This engine didn&apos;t expose its searches.</Empty> : (
                <ul className="flex flex-col gap-2 text-sm">{r.answer.queries.map((qq: string) => {
                  const fr = a.fanout_ranks?.find((x: any) => x.query === qq);
                  return <li key={qq} className="flex justify-between gap-3 border-b pb-2"><span>{qq}</span><span className="text-muted-foreground text-xs whitespace-nowrap">{fr ? `you rank #${fr.rank}` : "you're not in the results"}</span></li>;
                })}</ul>
              )}
            </TabsContent>
            <TabsContent value="raw" className="pt-2"><pre className="bg-muted max-h-96 overflow-auto rounded-md p-3 text-xs">{JSON.stringify(r, null, 2)}</pre></TabsContent>
          </Tabs>
        </CardContent>
      </Card>
      <Card className="h-fit">
        <CardHeader><CardTitle className="text-base">Sources</CardTitle><CardDescription>{d.sources.length} cited · {d.read_not_cited.length} read but not cited</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-4">
          <ul className="flex flex-col gap-2">{d.sources.map((s: any, k: number) => (
            <li key={k} className="flex items-start gap-2 text-xs"><OwnerBadge owner={s.owner} /><a href={s.url} target="_blank" rel="noreferrer" className="min-w-0 break-all hover:underline">{s.url}</a></li>
          ))}{!d.sources.length && <li className="text-muted-foreground text-xs">No citations.</li>}</ul>
          {d.read_not_cited.length > 0 && <div>
            <div className="text-muted-foreground mb-1.5 text-xs font-medium">Read but not cited</div>
            <ul className="flex flex-col gap-1.5">{d.read_not_cited.slice(0, 12).map((s: any, k: number) => (
              <li key={k} className="flex items-start gap-2 text-xs"><OwnerBadge owner={s.owner} /><span className="min-w-0 break-all">{s.url}</span></li>
            ))}</ul>
          </div>}
        </CardContent>
      </Card>
    </div>
  );
}
