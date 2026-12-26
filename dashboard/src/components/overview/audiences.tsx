"use client";
import Link from "next/link";
import { Verdict } from "@/components/bits";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, KIND_LABEL, type Audience } from "@/lib/api";
import { useData } from "@/lib/use-data";

const WORD = { good: "Good", warn: "Needs work", bad: "Poor", unknown: "Not tested" };
const TONE = { good: "pass", warn: "warn", bad: "fail", unknown: "manual" };
const TAB: Record<string, string> = { crawlers: "ai_access", answer_engines: "visibility", task_agents: "agents" };

/** Crawlers, answer engines and task agents side by side: a site can suit one and fail another. */
export function AudiencesCard() {
  const a = useData(() => api.audiences(), []);
  if (!a.data) return null;
  return (
    <Card className="mt-4">
      <CardHeader>
        <CardTitle>How each kind of AI visitor gets on</CardTitle>
        <CardDescription>{a.data.headline}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 md:grid-cols-3 md:gap-0 md:divide-x">
        {a.data.groups.map((g) => <Group key={g.id} g={g} />)}
      </CardContent>
    </Card>
  );
}

function Group({ g }: { g: Audience }) {
  return (
    <section className="flex flex-col gap-3 text-sm md:px-6 md:first:pl-0 md:last:pr-0">
      <div>
        <div className="flex items-center justify-between gap-2"><h3 className="font-medium">{g.name}</h3><Verdict v={TONE[g.status]} label={WORD[g.status]} /></div>
        <p className="text-muted-foreground text-xs">{g.what}</p>
      </div>
      {g.value !== null && <div><span className="text-2xl font-semibold tabular-nums">{g.value}</span><span className="text-muted-foreground">{g.unit} {g.metric}</span></div>}
      {g.facts.length > 0 && (
        <dl className="flex flex-col gap-1 text-xs">
          {g.facts.map((f) => <div key={f.label} className="flex justify-between gap-4"><dt className="text-muted-foreground">{f.label}</dt><dd className="text-right font-medium tabular-nums">{f.value}</dd></div>)}
        </dl>
      )}
      {g.fix && <p className="text-xs"><span className="font-medium">Next: </span>{g.fix}</p>}
      <p className="mt-auto text-xs">
        {g.needs ? <Link className="underline" href={`/run?modules=${g.needs}`}>Run {KIND_LABEL[g.needs]}</Link>
          : <Link className="underline" href={`/results?tab=${TAB[g.id]}`}>See the detail</Link>}
      </p>
    </section>
  );
}
