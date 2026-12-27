"use client";
import { Fragment, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Bar, Section, Stat, Verdict, scoreTone } from "@/components/bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { mediaUrl } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const UA_LABEL: Record<string, string> = { browser: "Browser", "ChatGPT-User": "ChatGPT agent", "Claude-User": "Claude agent", "Perplexity-User": "Perplexity agent" };
const VERDICT: Record<string, [string, string]> = {
  done: ["pass", "Done"], likely: ["warn", "Likely"], failed: ["fail", "Failed"], blocked: ["blocked", "Blocked"], inconclusive: ["manual", "Inconclusive"],
};
// Results saved before verdicts existed only say whether the task worked.
const verdictOf = (r: any): string => r.verdict ?? (r.verified ? "done" : r.success ? "likely" : "failed");
const path = (u?: string) => { try { return new URL(u!).pathname; } catch { return u ?? ""; } };

export function MagpieView({ d }: { d: any }) {
  const s = d.summary;
  const [open, setOpen] = useState<number | null>(null);
  const uas = Object.entries(s.by_user_agent || {}) as [string, any][];
  const counted = s.counted ?? s.tasks;
  const causes = (s.causes || []) as { cause: string; label: string; count: number }[];
  const aside = [s.likely && `${s.likely} likely (check by hand)`, s.blocked && `${s.blocked} blocked`, s.inconclusive && `${s.inconclusive} inconclusive, not counted`].filter(Boolean).join(", ");
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Agent task score" value={s.score ?? "–"} hint={`${s.succeeded} of ${counted} confirmed${uas.length > 1 ? ` (${s.tasks / uas.length} tasks × ${uas.length} visitors)` : ""}${aside ? `. ${aside}` : ""}`} tone={scoreTone(s.score, 80, 50)} />
        <Stat label="Agent" value={d.agent === "claude" ? "Claude" : "Explorer"}
          hint={`${d.mode === "live" ? "Clicking in a real browser" : "Reading the page code"}, ${d.agent === "claude" ? "answers checked" : "no AI"}${s.cost_usd != null ? `. Cost $${s.cost_usd.toFixed(2)}` : ""}`} />
        <Stat label="Pages per task" value={s.avg_pages ?? "–"} hint="Fewer pages means easier to find" />
        <Stat label="Site checks failing" value={d.site_checks.filter((c: any) => c.status === "fail").length} tone={d.site_checks.some((c: any) => c.status === "fail") ? "bad" : "good"} />
      </div>
      {d.video_note && <p className="text-muted-foreground text-sm">{d.video_note}</p>}
      {causes.length > 0 && (
        <Section title="Why tasks failed" description="The most likely cause of each failed or blocked task, worked out from what the agent met.">
          <div className="grid gap-2">
            {causes.map((c) => (
              <div key={c.cause} className="grid grid-cols-[minmax(12rem,20rem)_1fr_2rem] items-center gap-3 text-sm">
                <span>{c.label}</span><Bar value={c.count / causes[0].count} /><span className="text-right tabular-nums">{c.count}</span>
              </div>
            ))}
          </div>
        </Section>
      )}
      {uas.length > 1 && (
        <Section title="By agent" description="The same tasks, fetched as each AI assistant's user agent. robots.txt rules for user-triggered bots apply.">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {uas.map(([ua, v]) => (
              <div key={ua} className="rounded-lg border p-3 text-sm">
                <div className="font-medium">{UA_LABEL[ua] ?? ua}</div>
                <div className="text-muted-foreground mb-2 text-xs">{v.succeeded} of {v.counted ?? v.tasks} confirmed{v.likely ? ` · ${v.likely} likely` : ""}{v.blocked ? ` · ${v.blocked} blocked` : ""}</div>
                <Bar value={(v.counted ?? v.tasks) ? v.succeeded / (v.counted ?? v.tasks) : 0} />
              </div>
            ))}
          </div>
        </Section>
      )}
      <Section title="Tasks" description="Done means confirmed. Likely means the page's words match, so check it by hand. Blocked means the site turned the agent away. Inconclusive means the test broke. Click a row for the steps. Forms are never sent.">
        <Table>
          <TableHeader><TableRow><TableHead className="w-28">Result</TableHead><TableHead>Goal</TableHead><TableHead>As</TableHead><TableHead className="text-right">Pages</TableHead><TableHead>Answer or cause</TableHead></TableRow></TableHeader>
          <TableBody>
            {d.results.map((r: any, i: number) => {
              const [tone, word] = VERDICT[verdictOf(r)];
              return (
                <Fragment key={i}>
                  <TableRow className="cursor-pointer" onClick={() => setOpen(open === i ? null : i)}>
                    <TableCell>
                      <button aria-expanded={open === i} className="text-left"><Verdict v={tone} label={word} /></button>
                      {r.runs > 1 && <div className="text-muted-foreground mt-0.5 text-xs tabular-nums">{r.passed} of {r.counted} tries</div>}
                    </TableCell>
                    <TableCell className="font-medium whitespace-normal">{r.goal}{r.type === "action" && <Badge variant="outline" className="ml-2">action</Badge>}</TableCell>
                    <TableCell className="text-xs">{UA_LABEL[r.user_agent] ?? r.user_agent}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.pages}</TableCell>
                    <TableCell className="max-w-96 text-xs whitespace-normal">
                      {r.success
                        ? <span className="text-muted-foreground">{r.answer ? r.answer.slice(0, 140) : r.type === "action" ? "The form can be completed and sent" : ""}{r.answer_url && <> · <span className="font-mono">{path(r.answer_url)}</span></>}</span>
                        : <>{r.cause_label && <div className="font-medium">{r.cause_label}</div>}<div className="text-muted-foreground">{r.reason}</div></>}
                      {r.sitemap_only && <div className="mt-1 font-medium">Only found through the sitemap: no page links to it</div>}
                      {r.flaky && <div className="mt-1 font-medium">Not reliable: results differed between tries</div>}
                    </TableCell>
                  </TableRow>
                  {open === i && <TableRow className="hover:bg-transparent"><TableCell colSpan={5} className="bg-muted/30 p-4 whitespace-normal"><TaskDetail r={r} media={d.media} /></TableCell></TableRow>}
                </Fragment>
              );
            })}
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
      {(d.standards || []).length > 0 && (
        <Section title="New standards for agents" description="Most of the checks in Cloudflare's Agent Readiness scan. They aren't scored: few agents use them yet, so a missing one isn't a fault.">
          <Table>
            <TableHeader><TableRow><TableHead className="w-28">Published</TableHead><TableHead>Standard</TableHead><TableHead>What it does</TableHead><TableHead>Finding</TableHead></TableRow></TableHeader>
            <TableBody>
              {d.standards.map((c: any) => (
                <TableRow key={c.check}><TableCell><Verdict v={c.found ? "pass" : "manual"} label={c.found ? "Yes" : "No"} /></TableCell><TableCell className="font-medium whitespace-normal">{c.check}</TableCell>
                  <TableCell className="text-xs whitespace-normal">{c.what}</TableCell><TableCell className="text-muted-foreground text-xs whitespace-normal">{c.detail}</TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>
      )}
    </div>
  );
}

function TaskDetail({ r, media }: { r: any; media?: string }) {
  const tries: any[] = r.attempts ?? [r];
  const [n, setN] = useState(() => Math.max(0, tries.findIndex((t) => t.verdict === r.verdict)));
  const t = tries[n];
  return (
    <div className="flex flex-col gap-4">
      {tries.length > 1 && (
        <div className="flex flex-wrap gap-1">
          {tries.map((x, i) => <Button key={i} size="sm" variant={i === n ? "secondary" : "ghost"} onClick={() => setN(i)}>Try {i + 1}<Verdict v={VERDICT[verdictOf(x)][0]} label={VERDICT[verdictOf(x)][1]} /></Button>)}
        </div>
      )}
      <div className={media ? "grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]" : ""}>
        {media && <Recording key={n} t={t} media={media} />}
        <div className="flex flex-col gap-3 text-xs">
          <ol className="flex flex-col gap-1.5">
            {t.steps.map((st: any, j: number) => (
              <li key={j} className="break-words">
                <span className="text-muted-foreground tabular-nums">{j + 1}. </span>{stepText(st)}
                {st.status >= 400 && <span className="text-destructive"> ({st.status})</span>}
                {st.result && <div className="text-muted-foreground pl-4">{st.result.ok ? st.result.proof ?? "The form would send" : [...(st.result.form_problems || []), ...(st.result.missing_required || [])].join("; ")}</div>}
              </li>
            ))}
          </ol>
          {(t.blockers || []).map((b: string) => <p key={b} className="text-destructive">{b}</p>)}
          {(t.notes || []).map((b: string) => <p key={b} className="text-muted-foreground">{b}</p>)}
          {t.unclear_controls && <p className="text-muted-foreground">Matching text that isn&apos;t a real link or button: {t.unclear_controls.join(", ")}</p>}
          {t.cause_fix && <p><span className="font-medium">How to fix: </span>{t.cause_fix}</p>}
        </div>
      </div>
    </div>
  );
}

function stepText(st: any): React.ReactNode {
  const where = <span className="font-mono">{path(st.url)}</span>;
  if (st.action === "fill_form") return <>Filled in the form on {where}{st.result?.pressed ? ` and pressed “${st.result.pressed}”` : ""}</>;
  if (st.action === "press") return <>Pressed “{st.via}” on {where}</>;
  if (st.action === "found") return <>Found “{st.text}” on {where}</>;
  if (st.action === "click") return <>Tried “{st.via}” on {where}: {st.note}</>;
  if (st.how === "clicked" && st.via) return <>Clicked “{st.via}” and read {where}</>;
  return <>Opened {where}{st.via === "sitemap" ? " from the sitemap" : st.how === "typed address" ? " by its address: no visible link on the page before" : st.via ? ` from “${st.via}”` : ""}</>;
}

function Recording({ t, media }: { t: any; media: string }) {
  const shots = t.steps.filter((x: any) => x.shot);
  const [i, setI] = useState(0);
  const [video, setVideo] = useState(false);
  const cur = shots[i];
  if (!cur && !t.video) return <p className="text-muted-foreground text-xs">No recording for this try.</p>;
  return (
    <div className="flex flex-col gap-2">
      {video && t.video
        ? <video controls autoPlay muted className="w-full rounded-md border bg-white" src={mediaUrl(media, t.video)} />
        // eslint-disable-next-line @next/next/no-img-element
        : cur && <img src={mediaUrl(media, cur.shot)} alt={`Screenshot ${i + 1}: ${path(cur.url)}`} className="w-full rounded-md border bg-white" />}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {!video && shots.length > 1 && <>
          <Button size="sm" variant="outline" aria-label="Previous screenshot" disabled={i === 0} onClick={() => setI(i - 1)}><ChevronLeft /></Button>
          <span className="tabular-nums">{i + 1} of {shots.length}</span>
          <Button size="sm" variant="outline" aria-label="Next screenshot" disabled={i === shots.length - 1} onClick={() => setI(i + 1)}><ChevronRight /></Button>
        </>}
        {t.video && <Button size="sm" variant="outline" className="ml-auto" onClick={() => setVideo(!video)}>{video ? "Show screenshots" : "Play video"}</Button>}
      </div>
    </div>
  );
}
