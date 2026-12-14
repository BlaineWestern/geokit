"use client";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Bookmark, CalendarRange, Globe, Tags, Trash2, UserRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ModelDot } from "@/components/kit";
import { modelLabel, sortModels } from "@/lib/models";
import { useFilters } from "@/lib/filters";

const PERIODS = [["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"], ["all", "All time"], ["custom", "Custom dates"]];
const VIEWS_KEY = "geokit.views";
type View = { name: string; path: string; query: string };

function useViews() {
  const [views, setViews] = useState<View[]>([]);
  useEffect(() => {
    try { setViews(JSON.parse(localStorage.getItem(VIEWS_KEY) || "[]")); } catch { /* ignore */ } // eslint-disable-line react-hooks/set-state-in-effect
  }, []);
  const save = (v: View[]) => { setViews(v); localStorage.setItem(VIEWS_KEY, JSON.stringify(v)); };
  return { views, save };
}

/** Pattern 2: one sticky filter row, stored in the URL, with saved views. */
export function FilterBar({ engines, tags, countries = [], personas = [] }: { engines: string[]; tags: string[]; countries?: string[]; personas?: string[] }) {
  const { filters, set } = useFilters();
  const path = usePathname();
  const { views, save } = useViews();
  const allEng = sortModels(engines);
  const custom = filters.period.includes("..");
  const [from, to] = custom ? filters.period.split("..") : ["", ""];
  const [showCustom, setShowCustom] = useState(false);
  const periodValue = custom || showCustom ? "custom" : filters.period;
  const active = filters.engines.length > 0 || filters.tags.length > 0 || filters.period !== "all" || !!filters.country || !!filters.persona;

  function saveView() {
    const parts = [
      PERIODS.find(([v]) => v === filters.period)?.[1] ?? (custom ? `${from} to ${to}` : ""),
      filters.engines.length ? filters.engines.map(modelLabel).join(" + ") : "",
      filters.tags.length ? filters.tags.join(", ") : "", filters.country, filters.persona,
    ].filter(Boolean);
    const v = { name: parts.join(" · ") || "All data", path, query: window.location.search };
    save([v, ...views.filter((x) => !(x.path === v.path && x.query === v.query))].slice(0, 20));
    toast.success(`Saved view: ${v.name}`);
  }

  return (
    <div className="bg-background/95 supports-[backdrop-filter]:bg-background/80 sticky top-14 z-20 -mx-6 mb-6 flex flex-wrap items-center gap-2 border-b px-6 py-2.5 backdrop-blur">
      <Select value={periodValue} onValueChange={(v) => { if (v === "custom") setShowCustom(true); else { setShowCustom(false); set({ period: v }); } }}>
        <SelectTrigger className="h-8 w-40"><CalendarRange className="size-4" /><SelectValue /></SelectTrigger>
        <SelectContent>{PERIODS.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent>
      </Select>
      {(custom || showCustom) && (
        <span className="flex items-center gap-1 text-xs">
          <Input type="date" className="h-8 w-36" value={from} aria-label="From" onChange={(e) => set({ period: `${e.target.value}..${to}` })} />
          <span className="text-muted-foreground">to</span>
          <Input type="date" className="h-8 w-36" value={to} aria-label="To" onChange={(e) => set({ period: `${from}..${e.target.value}` })} />
        </span>
      )}
      <Select value={filters.period === "all" ? "scan" : filters.compare} onValueChange={(v) => set({ compare_to: v })} disabled={filters.period === "all"}>
        <SelectTrigger className="h-8 w-44 text-xs"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="scan">vs previous scan</SelectItem>
          <SelectItem value="period">vs before this period</SelectItem>
        </SelectContent>
      </Select>
      {allEng.length > 0 && (
        <ToggleGroup type="multiple" value={filters.engines.length ? filters.engines : allEng}
          onValueChange={(v) => set({ engines: v.length === allEng.length || !v.length ? [] : v })} aria-label="Models">
          {allEng.map((e) => <ToggleGroupItem key={e} value={e} aria-label={modelLabel(e)}><ModelDot engine={e} />{modelLabel(e)}</ToggleGroupItem>)}
        </ToggleGroup>
      )}
      {tags.length > 0 && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" variant="outline"><Tags />{filters.tags.length ? `Topics: ${filters.tags.join(", ")}` : "All topics"}</Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuLabel>Topics and tags</DropdownMenuLabel>
            {tags.map((t) => (
              <DropdownMenuCheckboxItem key={t} checked={filters.tags.includes(t)}
                onCheckedChange={(c) => set({ tags: c ? [...filters.tags, t] : filters.tags.filter((x) => x !== t) })}>{t}</DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      {countries.length > 0 && (
        <Select value={filters.country || "all"} onValueChange={(v) => set({ country: v === "all" ? "" : v })}>
          <SelectTrigger className="h-8 w-40"><Globe className="size-4" /><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All countries</SelectItem>
            {countries.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
          </SelectContent>
        </Select>
      )}
      {personas.length > 0 && (
        <Select value={filters.persona || "all"} onValueChange={(v) => set({ persona: v === "all" ? "" : v })}>
          <SelectTrigger className="h-8 w-48"><UserRound className="size-4" /><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All personas</SelectItem>
            <SelectItem value="none">Asked as written</SelectItem>
            {personas.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
          </SelectContent>
        </Select>
      )}
      {active && <Button size="sm" variant="ghost" onClick={() => { setShowCustom(false); set({ engines: [], tags: [], period: "all", country: "", persona: "", compare_to: "" }); }}>Reset</Button>}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline" className="ml-auto"><Bookmark />Views{views.length ? <span className="text-muted-foreground tabular-nums">{views.length}</span> : null}</Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-72">
          <DropdownMenuItem onSelect={saveView}><Bookmark />Save this view</DropdownMenuItem>
          {views.length > 0 && <DropdownMenuSeparator />}
          {views.map((v) => (
            <DropdownMenuItem key={v.path + v.query} onSelect={() => { window.location.href = v.path + v.query; }} className="justify-between">
              <span className="truncate">{v.name}<span className="text-muted-foreground"> · {v.path === "/" ? "Overview" : v.path.slice(1)}</span></span>
              <button type="button" aria-label="Delete view" className="text-muted-foreground hover:text-foreground"
                onClick={(e) => { e.preventDefault(); e.stopPropagation(); save(views.filter((x) => x !== v)); }}><Trash2 className="size-3.5" /></button>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
