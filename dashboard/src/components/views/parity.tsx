"use client";
import { Fragment, useState } from "react";
import { toast } from "sonner";
import { Bar, Empty, Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";

/* eslint-disable @typescript-eslint/no-explicit-any */
const UA_LABEL: Record<string, string> = { browser: "Browser", "ChatGPT-User": "ChatGPT agent", "Claude-User": "Claude agent", "Perplexity-User": "Perplexity agent" };

export function MagpieView({ d }: { d: any }) {
  const s = d.summary;
  const [open, setOpen] = useState<number | null>(null);
  const uas = Object.entries(s.by_user_agent || {}) as [string, any][];
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Agent task score" value={s.score ?? "–"} hint={`${s.succeeded} of ${s.tasks} confirmed${s.likely ? `, ${s.likely} likely (check by hand)` : ""}`} tone={scoreTone(s.score, 80, 50)} />
        <Stat label="Agent" value={d.agent === "claude" ? "Claude" : "Explorer"} hint={d.agent === "claude" ? "Claude browsing with tools, answers checked" : "Free link-following agent, no AI"} />
        <Stat label="Pages per task" value={s.avg_pages ?? "–"} hint="Fewer pages = easier to find" />
        <Stat label="Site checks failing" value={d.site_checks.filter((c: any) => c.status === "fail").length} tone={d.site_checks.some((c: any) => c.status === "fail") ? "bad" : "good"} />
      </div>
      {uas.length > 1 && (
        <Section title="By agent" description="The same tasks, fetched as each AI assistant's user agent. robots.txt rules for user-triggered bots apply.">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {uas.map(([ua, v]) => (
              <div key={ua} className="rounded-lg border p-3 text-sm">
                <div className="font-medium">{UA_LABEL[ua] ?? ua}</div>
                <div className="text-muted-foreground mb-2 text-xs">{v.succeeded} of {v.tasks} confirmed{v.likely ? ` · ${v.likely} likely` : ""}</div>
                <Bar value={v.tasks ? v.succeeded / v.tasks : 0} />
              </div>
            ))}
          </div>
        </Section>
      )}
      <Section title="Tasks" description="Each goal an agent tried. Done = confirmed (expected answer found, form would submit, contact link). Likely = the page's words match the task, so check it by hand. Click a row for the path. Forms are never sent.">
        <Table>
          <TableHeader><TableRow><TableHead className="w-24">Result</TableHead><TableHead>Goal</TableHead><TableHead>As</TableHead><TableHead className="text-right">Pages</TableHead><TableHead>Answer or reason</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.results.map((r: any, i: number) => (
              <Fragment key={i}>
                <TableRow className="cursor-pointer" onClick={() => setOpen(open === i ? null : i)}>
                  <TableCell><Verdict v={r.verified ? "pass" : r.success ? "warn" : "fail"} label={r.verified ? "Done" : r.success ? "Likely" : "Failed"} /></TableCell>
                  <TableCell className="font-medium whitespace-normal">{r.goal}{r.type === "action" && <Badge variant="outline" className="ml-2">action</Badge>}</TableCell>
                  <TableCell className="text-xs">{UA_LABEL[r.user_agent] ?? r.user_agent}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.pages}</TableCell>
                  <TableCell className="text-muted-foreground max-w-96 text-xs whitespace-normal">
                    {r.success ? <>{r.answer?.slice(0, 140)}{r.answer_url && <> · <span className="font-mono">{new URL(r.answer_url).pathname}</span></>}</> : r.reason}
                  </TableCell>
                </TableRow>
                {open === i && (
                  <TableRow><TableCell colSpan={5} className="bg-muted/30">
                    <ol className="flex flex-col gap-1 text-xs">
                      {r.steps.map((st: any, j: number) => (
                        <li key={j} className="font-mono">
                          {j + 1}. {st.action} {st.url}{st.via ? ` via “${st.via}”` : ""}{st.status ? ` (${st.status})` : ""}
                          {st.result && <span className="text-muted-foreground"> → {st.result.ok ? "form would submit" : (st.result.problems || []).join("; ")}</span>}
                        </li>
                      ))}
                      {(r.blockers || []).map((b: string) => <li key={b} className="text-destructive">Blocker: {b}</li>)}
                    </ol>
                  </TableCell></TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </Section>
      <Section title="Site checks for agents" description="Things that stop AI agents reading or acting on the site.">
        <Table>
          <TableHeader><TableRow><TableHead className="w-24">Status</TableHead><TableHead>Check</TableHead><TableHead>Finding</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.site_checks.map((c: any) => (
              <TableRow key={c.check}><TableCell><Verdict v={c.status} /></TableCell><TableCell className="font-medium whitespace-normal">{c.check}</TableCell><TableCell className="text-muted-foreground text-xs whitespace-normal">{c.detail}</TableCell></TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

export function PromptStrategyView({ d, runId }: { d: any; runId?: string }) {
  const configs = useData(() => api.configs());
  const target = (configs.data || []).find((c) => !c.error && c.brand === d.brand)?.name;
  const [picked, setPicked] = useState<string[]>(() => d.prompts.filter((p: any) => !p.already_tracked && p.priority === "high").map((p: any) => p.text));
  async function add() {
    if (!target) return toast.error("No brand config matches this brand");
    try {
      const rows = d.config_prompts.filter((p: any) => picked.includes(p.text));
      await api.editPrompts(target, { add: rows });
      toast.success(`${rows.length} prompts added to ${target}`);
    } catch (e) { toast.error((e as Error).message); }
  }
  const mix = Object.entries(d.intent_mix || {}) as [string, number][];
  return (
    <div className="flex flex-col gap-6" data-run={runId}>
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Prompts" value={d.size} hint={`${d.tier === "in-depth" ? "In-depth" : "Light"} tier, from ${d.candidates} candidates`} />
        <Stat label="Already tracked" value={d.prompts.filter((p: any) => p.already_tracked).length} />
        <Stat label="Topics found" value={d.topics.length} hint="From page titles and headings" />
        <Stat label="Sources" value={Object.keys(d.sources).length} hint={Object.entries(d.sources).map(([k, v]) => `${k} ${v}`).join(" · ")} />
      </div>
      {(d.suggested_topics || []).length > 0 && target && <TopicPicker key={target} d={d} target={target} />}
      {(d.warnings || []).map((w: string) => (
        <div key={w} className="flex items-start gap-2 rounded-lg border p-3 text-sm"><Verdict v="warn" label="Note" /><span>{w}</span></div>
      ))}
      <Section title="Intent mix" description="Discovery and problem prompts are where new customers meet AI answers; brand prompts check what AI says about you.">
        <div className="grid gap-2">
          {mix.map(([k, v]) => (
            <div key={k} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-3 text-sm">
              <span>{k}</span><Bar value={v / d.size} /><span className="text-right tabular-nums">{v}</span>
            </div>
          ))}
        </div>
      </Section>
      <Section title="Prompts to track" description={d.note}
        action={<Button size="sm" onClick={add} disabled={!picked.length}>Add {picked.length} to {target ?? "config"}</Button>}>
        <Table>
          <TableHeader><TableRow><TableHead className="w-8" /><TableHead>Prompt</TableHead><TableHead>Intent</TableHead><TableHead>Topic</TableHead><TableHead>Source</TableHead><TableHead>Priority</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.prompts.map((p: any) => (
              <TableRow key={p.text} className={p.already_tracked ? "opacity-60" : ""}>
                <TableCell><input type="checkbox" aria-label="Pick" disabled={p.already_tracked} checked={picked.includes(p.text)} onChange={(e) => setPicked((x) => e.target.checked ? [...x, p.text] : x.filter((y) => y !== p.text))} /></TableCell>
                <TableCell className="font-medium whitespace-normal">{p.text}{p.already_tracked && <span className="text-muted-foreground text-xs"> · tracked</span>}</TableCell>
                <TableCell className="text-xs">{p.intent}</TableCell>
                <TableCell className="text-muted-foreground text-xs">{p.topic}</TableCell>
                <TableCell className="text-xs">{p.sources.join(", ")}</TableCell>
                <TableCell><Badge variant={p.priority === "high" ? "default" : "outline"}>{p.priority}</Badge></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

function TopicPicker({ d, target }: { d: any; target?: string }) {
  // Start from the topics saved in the config now (not this scan's copy), so saving adds to them.
  const saved = useData(() => api.parsedConfig(target!).then((c) => (c.topics || []) as string[]));
  const [picked, setPicked] = useState<string[] | null>(null);
  const [extra, setExtra] = useState("");
  const savedTopics = saved.data || [];
  const ticks: string[] = picked ?? (savedTopics.length ? savedTopics
    : d.suggested_topics.filter((t: any) => t.strength >= 3).map((t: any) => t.topic));
  const options = [...savedTopics.filter((t) => !d.suggested_topics.some((s: any) => s.topic === t)).map((t) => ({ topic: t, why: "saved" })),
    ...d.suggested_topics];
  const toggle = (t: string, on: boolean) => setPicked(on ? [...ticks, t] : ticks.filter((y) => y !== t));
  async function save() {
    if (!target) return toast.error("No brand config matches this brand");
    const topics = [...ticks, ...extra.split(",").map((x) => x.trim()).filter(Boolean)];
    const dropped = savedTopics.filter((t) => !topics.includes(t));
    if (dropped.length && !window.confirm(`This removes ${dropped.length} saved topic(s): ${dropped.join(", ")}. Save anyway?`)) return;
    try {
      await api.setTopics(target, topics);
      saved.refresh();
      toast.success(`${topics.length} topics saved to ${target}. Run Prompt strategy again to use them.`);
    } catch (e) { toast.error((e as Error).message); }
  }
  return (
    <Section title="Suggested topics" description="Guessed from the site. Tick what you actually sell, add any missing in customers' words, and save: the next run builds prompts from these only."
      action={<Button size="sm" onClick={save} disabled={saved.loading || (!ticks.length && !extra.trim())}>Save topics to {target ?? "config"}</Button>}>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {saved.loading ? <span className="text-muted-foreground text-sm">Loading saved topics…</span> : options.map((t: any) => (
            <label key={t.topic} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={ticks.includes(t.topic)} onChange={(e) => toggle(t.topic, e.target.checked)} />
              <span>{t.topic}</span><span className="text-muted-foreground text-xs">{t.why}</span>
            </label>
          ))}
        </div>
        <input className="border-input h-8 rounded-md border bg-transparent px-2 text-sm" placeholder="Add topics, comma separated: accessible websites for charities, sanity cms websites"
          value={extra} onChange={(e) => setExtra(e.target.value)} />
      </div>
    </Section>
  );
}

export function PersonaContentView({ d }: { d: any }) {
  const s = d.summary;
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Average answer score" value={s.avg_score} hint={`${d.prompts_checked} prompts against ${d.pages_checked} pages`} tone={scoreTone(s.avg_score, 70, 45)} />
        <Stat label="Weak answers" value={s.gaps} tone={s.gaps ? "warn" : "good"} hint="No page, or a page scoring under 40" />
        <Stat label="New pages needed" value={s.new_pages_needed} tone={s.new_pages_needed ? "bad" : "good"} />
        <Stat label="Personas" value={Object.keys(s.by_persona).length} />
      </div>
      <Section title="Each prompt, the page that answers it" description="Best-matching page by text match (BM25), scored on how quotable the answer is. Click a row for the fixes.">
        <Table>
          <TableHeader><TableRow><TableHead className="w-16 text-right">Score</TableHead><TableHead>Prompt</TableHead><TableHead>Persona</TableHead><TableHead>Best page</TableHead><TableHead className="text-right">AI cites it</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.rows.map((r: any, i: number) => (
              <Fragment key={i}>
                <TableRow className="cursor-pointer" onClick={() => setOpen(open === i ? null : i)}>
                  <TableCell className="text-right font-medium tabular-nums">{r.score}</TableCell>
                  <TableCell className="whitespace-normal">{r.prompt}</TableCell>
                  <TableCell className="text-xs">{r.persona ?? "–"}</TableCell>
                  <TableCell className="max-w-64 truncate text-xs">{r.page ? <span className="font-mono">{new URL(r.page).pathname}</span> : <Verdict v="fail" label="No page" />}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.ai_cites_page || "–"}</TableCell>
                </TableRow>
                {open === i && (
                  <TableRow><TableCell colSpan={5} className="bg-muted/30">
                    <div className="grid gap-4 text-xs md:grid-cols-2">
                      <ul className="flex flex-col gap-1">{(r.checks || []).map((c: any) => <li key={c.check} className="flex items-center gap-2"><Verdict v={c.ok ? "pass" : "fail"} label={c.ok ? "Yes" : "No"} />{c.check}</li>)}</ul>
                      <ul className="flex list-disc flex-col gap-1 pl-4">{(r.recommendations || []).map((x: string) => <li key={x}>{x}</li>)}</ul>
                    </div>
                    {r.draft && <pre className="bg-background mt-3 rounded border p-3 text-xs whitespace-pre-wrap">{r.draft}</pre>}
                  </TableCell></TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

export function CoverageView({ d }: { d: any }) {
  const s = d.summary;
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-5">
        <Stat label="Live pieces" value={s.live} hint={s.errors ? `${s.errors} could not be fetched` : undefined} />
        <Stat label="Followed links" value={s.followed_links} />
        <Stat label="Nofollow / sponsored" value={s.nofollow_or_sponsored} />
        <Stat label="Unlinked mentions" value={s.no_link} tone={s.no_link ? "warn" : undefined} hint="Ask the publisher for a link" />
        <Stat label="On AI-cited publications" value={s.on_ai_cited_publications} hint={s.used_visibility_runs ? `From ${s.used_visibility_runs} visibility scans` : "Run a visibility scan to fill this"} />
      </div>
      <Section title="Coverage" description={d.note}>
        <Table>
          <TableHeader><TableRow><TableHead>Publication</TableHead><TableHead>Piece</TableHead><TableHead>Published</TableHead><TableHead>Mentions</TableHead><TableHead>Link</TableHead><TableHead className="text-right">AI cites publication</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.items.map((i: any) => (
              <TableRow key={i.url}>
                <TableCell className="font-medium">{i.publication}</TableCell>
                <TableCell className="max-w-72 truncate text-xs"><a className="underline" href={i.url} target="_blank" rel="noreferrer">{i.title || i.url}</a></TableCell>
                <TableCell className="text-xs tabular-nums">{i.published ?? "–"}</TableCell>
                <TableCell className="tabular-nums">{i.error ? "–" : i.mentions}</TableCell>
                <TableCell>{i.error ? <Verdict v="fail" label="Not live" /> : <Verdict v={i.link_status === "followed" ? "pass" : i.link_status === "no link" ? "warn" : "manual"} label={i.link_status} />}</TableCell>
                <TableCell className="text-right tabular-nums">{i.ai_cites_publication || "–"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  );
}

export function BriefingView({ d }: { d: any }) {
  if (!d.sections?.length) return <Empty>{d.headline?.[0] ?? "Nothing to report yet."}</Empty>;
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <div className="rounded-lg border p-4">
        <div className="text-muted-foreground mb-2 text-xs uppercase">Headline</div>
        <ul className="flex flex-col gap-1 text-base">{d.headline.map((h: string) => <li key={h}>{h}</li>)}</ul>
      </div>
      {d.sections.map((s: any) => (
        <Section key={s.section} title={s.section}>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">{s.lines.map((l: string) => <li key={l}>{l}</li>)}</ul>
        </Section>
      ))}
    </div>
  );
}
