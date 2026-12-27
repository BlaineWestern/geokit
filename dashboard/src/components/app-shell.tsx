"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  Bot, ChevronsLeft, Goal, ChevronsRight, ClipboardCheck, Download, FileCog, FileText, FlaskConical, LayoutDashboard,
  Link2, ListChecks, MessageSquareText, Play, Radar, ScrollText, Search, Share2, ShieldCheck, Target, TriangleAlert, History } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EvidenceProvider } from "@/components/evidence";
import { api, exportUrl, when } from "@/lib/api";
import { useData } from "@/lib/use-data";

type Item = { href: string; label: string; icon: typeof Radar; count?: (s: any) => number | undefined; match?: (p: string, q: URLSearchParams) => boolean }; // eslint-disable-line @typescript-eslint/no-explicit-any

const tabMatch = (tab: string) => (p: string, q: URLSearchParams) => p.startsWith("/results") && (q.get("tab") || "issues") === tab;
const CORE: Item[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, match: (p) => p === "/" },
  { href: "/objectives", label: "Objectives", icon: Goal },
  { href: "/run", label: "Run a scan", icon: Play, count: (s) => s?.running || undefined },
];
const RESULTS: Item[] = [
  { href: "/results?tab=issues", label: "Issues", icon: TriangleAlert, count: (s) => s?.open_issues, match: tabMatch("issues") },
  { href: "/results?tab=ai_access", label: "AI access", icon: ShieldCheck, count: (s) => s?.runs_by_kind?.ai_access, match: tabMatch("ai_access") },
  { href: "/results?tab=visibility", label: "Visibility", icon: Target, count: (s) => s?.runs_by_kind?.visibility, match: tabMatch("visibility") },
  { href: "/results?tab=answers", label: "Answers", icon: MessageSquareText, match: tabMatch("answers") },
  { href: "/results?tab=accuracy", label: "Accuracy", icon: ClipboardCheck, count: (s) => s?.runs_by_kind?.accuracy, match: tabMatch("accuracy") },
  { href: "/results?tab=social", label: "Social previews", icon: Share2, count: (s) => s?.runs_by_kind?.social, match: tabMatch("social") },
  { href: "/results?tab=logs", label: "Logs", icon: Bot, count: (s) => s?.runs_by_kind?.logs, match: tabMatch("logs") },
];
const AFTER: Item[] = [{ href: "/brands", label: "Brands & prompts", icon: FileCog }];
const IMPROVE: Item[] = [
  { href: "/search", label: "Search & rewrites", icon: Search },
  { href: "/snapshots", label: "Snapshots", icon: History },
  { href: "/experiments", label: "Experiments", icon: FlaskConical, count: (s) => s?.experiments || undefined },
  { href: "/checklist", label: "GEO checklist", icon: ListChecks },
  { href: "/reports", label: "Reports", icon: FileText },
];
const TITLES: Record<string, string> = {
  "/": "Overview", "/objectives": "Objectives", "/run": "Run a scan", "/results": "Results", "/brands": "Brands & prompts",
  "/experiments": "Experiments", "/search": "Search & rewrites", "/snapshots": "Snapshots", "/checklist": "GEO checklist", "/reports": "Reports",
};

export function AppShell({ children }: { children: React.ReactNode }) {
  return <Suspense><Shell>{children}</Shell></Suspense>;
}

function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const q = useSearchParams();
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => { setCollapsed(localStorage.getItem("geokit.sidebar") === "icons"); }, []); // eslint-disable-line react-hooks/set-state-in-effect
  const toggle = () => { localStorage.setItem("geokit.sidebar", collapsed ? "full" : "icons"); setCollapsed(!collapsed); };
  const status = useData(() => api.status(), [path], 5000);
  const s = status.data;

  const link = (it: Item, indent = false) => {
    const active = it.match ? it.match(path, q) : path.startsWith(it.href);
    const n = it.count?.(s);
    const Icon = it.icon;
    return (
      <Link key={it.href} href={it.href} title={collapsed ? it.label : undefined}
        className={cn("flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm transition-colors",
          indent && !collapsed && "ml-3", active ? "bg-background text-foreground font-medium shadow-xs" : "text-muted-foreground hover:bg-background/60 hover:text-foreground")}>
        <Icon className="size-4 shrink-0" />
        {!collapsed && <><span className="truncate">{it.label}</span>{n ? <span className="text-muted-foreground ml-auto text-xs tabular-nums">{n}</span> : null}</>}
      </Link>
    );
  };
  const group = (label: string) => !collapsed && <div className="text-muted-foreground px-2.5 pt-4 pb-1 text-xs font-medium">{label}</div>;

  return (
    <EvidenceProvider>
      <div className="flex min-h-screen">
        <aside className={cn("bg-muted/40 sticky top-0 hidden h-screen shrink-0 flex-col border-r md:flex", collapsed ? "w-14" : "w-60")}>
          <div className="flex h-14 items-center gap-2 border-b px-3.5 font-semibold">
            <Radar className="size-5 shrink-0" /> {!collapsed && "geokit"}
          </div>
          {!collapsed && <ProjectSwitcher />}
          <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto p-2">
            {CORE.map((i) => link(i))}
            {link({ href: "/results?tab=issues", label: "Results", icon: ScrollText, match: (p) => p.startsWith("/results") && false })}
            {RESULTS.map((i) => link(i, true))}
            {AFTER.map((i) => link(i))}
            {group("Improve")}
            {collapsed && <div className="my-1 border-t" />}
            {IMPROVE.map((i) => link(i))}
          </nav>
          <button type="button" onClick={toggle} className="text-muted-foreground hover:text-foreground flex items-center gap-2 border-t p-3 text-xs">
            {collapsed ? <ChevronsRight className="size-4" /> : <><ChevronsLeft className="size-4" /> Collapse</>}
          </button>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="bg-background sticky top-0 z-30 flex h-14 items-center gap-3 border-b px-6">
            <Breadcrumb path={path} tab={q.get("tab")} />
            <div className="text-muted-foreground ml-auto hidden items-center gap-4 text-xs lg:flex">
              <span>Last scan {s?.last_scan ? when(s.last_scan) : "never"}</span>
              <span>Next {s?.next_scan ? when(s.next_scan) : "not scheduled"}</span>
              {s?.running ? <Link href="/run" className="text-foreground font-medium">{s.running} running</Link> : null}
            </div>
            <ExportMenu />
          </header>
          <main className="mx-auto w-full max-w-[1400px] flex-1 px-6 pt-6 pb-16">{children}</main>
        </div>
      </div>
    </EvidenceProvider>
  );
}

function Breadcrumb({ path, tab }: { path: string; tab: string | null }) {
  const base = "/" + (path.split("/")[1] || "");
  const extra: Record<string, string> = { technical: "Technical", logs: "Logs & traffic", more: "More" };
  const tabLabel = extra[tab ?? ""] ?? RESULTS.find((r) => r.href.endsWith(`=${tab || "issues"}`))?.label ?? tab;
  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm">
      <span className="text-muted-foreground">geokit</span><span className="text-muted-foreground">/</span>
      <span className={cn(base === "/results" ? "text-muted-foreground" : "font-medium")}>{TITLES[base] ?? base}</span>
      {base === "/results" && <><span className="text-muted-foreground">/</span><span className="font-medium">{tabLabel}</span></>}
    </nav>
  );
}

export function ProjectSwitcher() {
  const configs = useData(() => api.configs());
  const [cur, setCur] = useState<string>("");
  useEffect(() => { setCur(localStorage.getItem("geokit.project") || ""); }, []); // eslint-disable-line react-hooks/set-state-in-effect
  const list = (configs.data || []).filter((c) => !c.error);
  const value = cur && list.some((c) => c.name === cur) ? cur : list[0]?.name;
  if (!list.length) return null;
  return (
    <div className="border-b p-2">
      <Select value={value} onValueChange={(v) => { localStorage.setItem("geokit.project", v); setCur(v); window.dispatchEvent(new Event("geokit-project")); }}>
        <SelectTrigger className="bg-background h-9" aria-label="Project"><SelectValue /></SelectTrigger>
        <SelectContent>{list.map((c) => <SelectItem key={c.name} value={c.name}>{c.brand} <span className="text-muted-foreground">({c.name})</span></SelectItem>)}</SelectContent>
      </Select>
    </div>
  );
}

/** Pattern 10: the report is a saved view. Exports carry the filters in the URL. */
function ExportMenu() {
  const q = useSearchParams();
  const f = { engines: q.get("engines"), tags: q.get("tags"), period: q.get("period"), country: q.get("country"), persona: q.get("persona") };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild><Button size="sm" variant="outline"><Download />Export</Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>{f.engines || f.tags || f.period ? "With the filters on screen" : "All models, all topics"}</DropdownMenuLabel>
        <DropdownMenuItem asChild><a href={exportUrl("pdf", f)}><FileText />Report (PDF)</a></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={exportUrl("report", f)}><FileText />Report (HTML)</a></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={exportUrl("issues")}><TriangleAlert />Open issues (CSV)</a></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={exportUrl("visibility", f)}><Target />Visibility by model (CSV)</a></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={exportUrl("answers", f)}><MessageSquareText />Raw answers (JSONL)</a></DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => { navigator.clipboard?.writeText(window.location.href); toast.success("Link to this view copied"); }}>
          <Link2 />Copy link to this view
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-muted-foreground mt-1 text-sm">{description}</p>}
      </div>
      {action}
    </div>
  );
}
