"use client";
import { useState } from "react";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ModelName } from "@/components/kit";
import { useEvidence } from "@/components/evidence";
import { SEQ, seqColor, seqInk, sortModels } from "@/lib/models";
import { pct } from "@/lib/api";
import { cn } from "@/lib/utils";

type Cell = { rate: number | null; n: number; mentions: number };
type Row = { name: string; is_brand: boolean; cells: Record<string, Cell> };

// Gap filters compare your brand's rate with the best competitor on each model.
function gap(brand: number, best: number) {
  if (brand === 0) return "missing";
  if (brand < best - 0.2) return "weak";
  if (brand > best + 0.2) return "strong";
  return "shared";
}

/** Pattern 4: brands × models, sequential blue, with gap filters. */
export function CompetitorMatrix({ matrix }: { matrix: { engines: string[]; rows: Row[]; run_id: string } }) {
  const [filter, setFilter] = useState("all");
  const open = useEvidence();
  const eng = sortModels(matrix.engines);
  const brand = matrix.rows.find((r) => r.is_brand);
  const gaps: Record<string, string> = {};
  for (const e of eng) {
    const best = Math.max(0, ...matrix.rows.filter((r) => !r.is_brand).map((r) => r.cells[e]?.rate ?? 0));
    gaps[e] = gap(brand?.cells[e]?.rate ?? 0, best);
  }
  const shown = (e: string) => filter === "all" || gaps[e] === filter;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Competitors by model</CardTitle>
        <CardDescription>Share of answers that mention each brand. Click a cell for the answers.</CardDescription>
        <CardAction>
          <ToggleGroup type="single" value={filter} onValueChange={(v) => v && setFilter(v)} aria-label="Gap filter">
            {["all", "missing", "weak", "shared", "strong"].map((f) => (
              <ToggleGroupItem key={f} value={f} className="capitalize">{f}{f !== "all" && <span className="text-muted-foreground tabular-nums">{eng.filter((e) => gaps[e] === f).length}</span>}</ToggleGroupItem>
            ))}
          </ToggleGroup>
        </CardAction>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table className="w-full border-separate border-spacing-0.5 text-sm">
            <thead><tr><th className="text-muted-foreground pb-1 text-left text-xs font-medium">Brand</th>
              {eng.map((e) => <th key={e} className={cn("pb-1 text-xs font-medium", !shown(e) && "opacity-30")}><span className="flex justify-center"><ModelName engine={e} /></span></th>)}</tr></thead>
            <tbody>
              {matrix.rows.map((r) => (
                <tr key={r.name}>
                  <td className={cn("pr-3 whitespace-nowrap", r.is_brand && "font-semibold")}>{r.name}{r.is_brand && <span className="text-muted-foreground ml-1 text-xs font-normal">(you)</span>}</td>
                  {eng.map((e) => {
                    const c = r.cells[e];
                    return (
                      <td key={e} className={cn("p-0", !shown(e) && "opacity-30")}>
                        <button type="button" className={cn("h-9 w-full min-w-16 rounded text-center text-xs tabular-nums hover:ring-2 hover:ring-foreground/30", r.is_brand && "font-semibold")}
                          style={{ background: seqColor(c?.rate), color: seqInk(c?.rate) }}
                          title={`${r.name} on ${e}: ${c?.mentions ?? 0} of ${c?.n ?? 0} answers`}
                          onClick={() => open({ title: `${r.name} · ${e}`, run: matrix.run_id, engine: e, entity: r.name })}>
                          {pct(c?.rate)}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
              {brand && (
                <tr><td className="text-muted-foreground pt-1 text-xs">Your gap</td>
                  {eng.map((e) => <td key={e} className="text-muted-foreground pt-1 text-center text-xs capitalize">{gaps[e]}</td>)}</tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="text-muted-foreground mt-3 flex items-center gap-2 text-xs">0%
          <span className="flex">{SEQ.map((c) => <span key={c} className="h-2 w-5" style={{ background: c }} />)}</span>100% · n = {matrix.rows[0] ? Object.values(matrix.rows[0].cells)[0]?.n : 0} answers per model</div>
      </CardContent>
    </Card>
  );
}
