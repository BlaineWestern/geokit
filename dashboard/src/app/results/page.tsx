"use client";
import Link from "next/link";
import { Suspense, useEffect } from "react";
import { Play } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { IssuesTab } from "@/components/results/issues";
import { AnswersTab } from "@/components/results/answers";
import { AiAccessView } from "@/components/views/ai-access";
import { AuditView } from "@/components/views/audit";
import { VisibilityView } from "@/components/views/visibility";
import { AccuracyView, ContentView, EntityView, LogsView } from "@/components/views/other";
import { SocialView } from "@/components/views/social";
import { ChecklistView, CompareView, CwvView, GscView, PrTargetsView, RedirectsView, ReferralsView, RenderView } from "@/components/views/agency";
import { BriefView, ImpactView, OpportunitiesView, PlanView, SearchConsoleView } from "@/components/views/search";
import { BriefingView, CoverageView, PersonaContentView, PromptStrategyView } from "@/components/views/parity";
import { MagpieView } from "@/components/views/agents";
import { api, KIND_LABEL, when, type RunSummary } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { useData } from "@/lib/use-data";

/* eslint-disable @typescript-eslint/no-explicit-any */
const VIEWS: Record<string, (p: { d: any }) => React.ReactNode> = {
  ai_access: AiAccessView, audit: AuditView, visibility: VisibilityView,
  accuracy: AccuracyView, entity: EntityView, content: ContentView, logs: LogsView,
  checklist: ChecklistView, gsc: GscView, pr_targets: PrTargetsView, compare: CompareView,
  referrals: ReferralsView, cwv: CwvView, render: RenderView, redirects: RedirectsView, social: SocialView,
  search_console: SearchConsoleView, opportunities: OpportunitiesView, brief: BriefView, impact: ImpactView, rewrite_plan: PlanView,
  magpie: MagpieView, prompt_strategy: PromptStrategyView, persona_content: PersonaContentView,
  coverage: CoverageView, briefing: BriefingView,
};

// Modules are tabs inside Results (avoid report sprawl). Each module tab lists the scans of its kinds.
const TABS: { id: string; label: string; kinds?: string[] }[] = [
  { id: "issues", label: "Issues" },
  { id: "answers", label: "Answers" },
  { id: "visibility", label: "Visibility", kinds: ["visibility"] },
  { id: "ai_access", label: "AI access", kinds: ["ai_access"] },
  { id: "technical", label: "Technical", kinds: ["audit", "render", "cwv", "redirects"] },
  { id: "social", label: "Social previews", kinds: ["social"] },
  { id: "accuracy", label: "Accuracy", kinds: ["accuracy", "entity"] },
  { id: "agents", label: "AI agents", kinds: ["magpie"] },
  { id: "content_plan", label: "Prompts & content", kinds: ["prompt_strategy", "persona_content"] },
  { id: "logs", label: "Logs & traffic", kinds: ["logs", "referrals"] },
  { id: "google", label: "Google", kinds: ["search_console", "opportunities", "brief", "impact", "rewrite_plan"] },
  { id: "more", label: "More", kinds: ["briefing", "content", "gsc", "pr_targets", "coverage", "compare", "checklist"] },
];
const tabForKind = (k: string) => TABS.find((t) => t.kinds?.includes(k))?.id ?? "more";

function ModuleTab({ kinds, runs }: { kinds: string[]; runs: RunSummary[] }) {
  const { param, set } = useFilters();
  const list = runs.filter((r) => kinds.includes(r.kind));
  const kindParam = param("kind");
  const kind = kindParam && kinds.includes(kindParam) ? kindParam : (list[0]?.kind ?? kinds[0]);
  const ofKind = list.filter((r) => r.kind === kind);
  const idParam = param("id");
  const id = idParam && ofKind.some((r) => r.id === idParam) ? idParam : ofKind[0]?.id;
  const run = useData<any>(() => (id ? api.run(id) : Promise.resolve(null)), [id]);
  const View = VIEWS[kind];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        {kinds.length > 1 && (
          <div className="flex flex-wrap gap-1">
            {kinds.map((k) => {
              const n = list.filter((r) => r.kind === k).length;
              return (
                <Button key={k} size="sm" variant={k === kind ? "secondary" : "ghost"} onClick={() => set({ kind: k, id: undefined })}>
                  {KIND_LABEL[k] ?? k}<span className="text-muted-foreground tabular-nums">{n}</span>
                </Button>
              );
            })}
          </div>
        )}
        {ofKind.length > 0 && (
          <div className="ml-auto flex items-center gap-2 text-sm">
            <span className="text-muted-foreground">Scan</span>
            <Select value={id} onValueChange={(v) => set({ id: v, kind })}>
              <SelectTrigger className="h-8 w-72"><SelectValue /></SelectTrigger>
              <SelectContent>
                {ofKind.map((r) => (
                  <SelectItem key={r.id} value={r.id}>
                    {when(r.created)} · {r.target ?? ""}{r.value !== null && r.value !== undefined ? ` · ${r.value}${r.unit ?? ""}` : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}
      </div>
      {!id ? (
        <Empty>
          No {KIND_LABEL[kind] ?? kind} scans yet.{" "}
          <Link className="underline" href={`/run?modules=${kind}`}>Run one</Link>
        </Empty>
      ) : run.error ? <Empty>{run.error}</Empty>
        : !run.data ? <Skeleton className="h-96 w-full" />
        : View ? <View key={id} d={run.data} /> : <Empty>Unknown result type.</Empty>}
    </div>
  );
}

function Results() {
  const { param, set } = useFilters();
  const runs = useData(() => api.runs(), []);
  const idParam = param("id");
  const tabParam = param("tab");
  // Old deep links (/results?id=…) open the tab of that scan's module.
  const linked = idParam ? runs.data?.find((r) => r.id === idParam) : undefined;
  useEffect(() => {
    if (!tabParam && linked) set({ tab: tabForKind(linked.kind), kind: linked.kind });
  }, [tabParam, linked]); // eslint-disable-line react-hooks/exhaustive-deps
  const tab = tabParam || (linked ? tabForKind(linked.kind) : "issues");

  return (
    <>
      <PageHeader title="Results" description="Every module's latest scan, with the evidence behind each number."
        action={<Button asChild><Link href="/run"><Play /> Run a scan</Link></Button>} />
      <Tabs value={tab} onValueChange={(v) => set({ tab: v, id: undefined, kind: undefined, run: undefined, compare: undefined, i: undefined })}>
        <TabsList className="flex-wrap h-auto">
          {TABS.map((t) => {
            const n = t.kinds ? runs.data?.filter((r) => t.kinds!.includes(r.kind)).length : undefined;
            return (
              <TabsTrigger key={t.id} value={t.id}>
                {t.label}{n ? <span className="text-muted-foreground tabular-nums text-xs">{n}</span> : null}
              </TabsTrigger>
            );
          })}
        </TabsList>
        <TabsContent value="issues" className="mt-2"><IssuesTab /></TabsContent>
        <TabsContent value="answers" className="mt-2"><AnswersTab /></TabsContent>
        {TABS.filter((t) => t.kinds).map((t) => (
          <TabsContent key={t.id} value={t.id} className="mt-2">
            {runs.error ? <Empty>{runs.error}</Empty> : !runs.data ? <Skeleton className="h-96 w-full" /> : <ModuleTab kinds={t.kinds!} runs={runs.data} />}
          </TabsContent>
        ))}
      </Tabs>
    </>
  );
}

export default function ResultsPage() {
  return <Suspense fallback={<Skeleton className="h-96 w-full" />}><Results /></Suspense>;
}
