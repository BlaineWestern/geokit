"use client";
import Link from "next/link";
import { createContext, useContext, useState } from "react";
import { ExternalLink } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { ModelName, N } from "@/components/kit";
import { api, pct, when } from "@/lib/api";
import { useData } from "@/lib/use-data";

export type EvidenceQuery = { title: string; run: string; engine?: string; entity?: string; tag?: string; mentioned?: "yes" | "no" };

const Ctx = createContext<(q: EvidenceQuery) => void>(() => {});
export const useEvidence = () => useContext(Ctx);

/** Pattern 1: every number opens the answers behind it. */
export function EvidenceProvider({ children }: { children: React.ReactNode }) {
  const [q, setQ] = useState<EvidenceQuery | null>(null);
  return (
    <Ctx.Provider value={setQ}>
      {children}
      <Sheet open={!!q} onOpenChange={(o) => !o && setQ(null)}>
        <SheetContent className="sm:max-w-2xl">
          {q && <EvidenceBody q={q} />}
        </SheetContent>
      </Sheet>
    </Ctx.Provider>
  );
}

function EvidenceBody({ q }: { q: EvidenceQuery }) {
  const ev = useData<any>(() => api.evidence({ run: q.run, engine: q.engine, entity: q.entity, tag: q.tag, mentioned: q.mentioned }), [q]); // eslint-disable-line @typescript-eslint/no-explicit-any
  const d = ev.data;
  const params = new URLSearchParams({ tab: "answers", run: q.run });
  if (q.engine) params.set("engines", q.engine);
  return (
    <>
      <SheetHeader className="border-b">
        <SheetTitle>{q.title}</SheetTitle>
        <SheetDescription>
          {d ? <>{d.entity} mentioned in {d.mentioned} of {d.n} answers ({pct(d.n ? d.mentioned / d.n : null)}) · run {when(d.ran_at)}</> : "Loading answers…"}
        </SheetDescription>
        <div className="flex gap-2 pt-1">
          <Button size="sm" variant="outline" asChild><Link href={`/results?${params}`}>Open in Results › Answers <ExternalLink /></Link></Button>
        </div>
      </SheetHeader>
      <div className="flex-1 overflow-y-auto px-4 pb-6">
        {ev.error && <p className="text-destructive text-sm">{ev.error}</p>}
        {!d && !ev.error && <Skeleton className="h-64 w-full" />}
        {d && (
          <ul className="divide-y">
            {d.answers.map((a: any) => ( // eslint-disable-line @typescript-eslint/no-explicit-any
              <li key={a.index} className="py-3">
                <Link href={`/results?tab=answers&run=${q.run}&i=${a.index}`} className="group block">
                  <div className="mb-1 flex flex-wrap items-center gap-2 text-xs">
                    <ModelName engine={a.engine} />
                    <span className="text-muted-foreground">·</span>
                    {a.mentioned ? <span className="font-medium">Position {a.position ?? "?"}</span> : <span className="text-muted-foreground border-b border-dashed">not mentioned</span>}
                    {a.cited && <span className="text-muted-foreground">· cited</span>}
                  </div>
                  <div className="text-sm font-medium group-hover:underline">{a.prompt}</div>
                  <p className="text-muted-foreground mt-1 line-clamp-2 text-xs">{a.snippet}</p>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {d && d.n > d.answers.length && <p className="text-muted-foreground pt-2 text-xs">Showing {d.answers.length} of {d.n}. <N n={d.n} /></p>}
      </div>
    </>
  );
}
