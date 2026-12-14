"use client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

export type Filters = { engines: string[]; tags: string[]; period: string; country: string; persona: string; compare: string };

// One filter bar, stored in the URL so a view can be bookmarked, shared or exported.
export function useFilters() {
  const sp = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const filters: Filters = {
    engines: (sp.get("engines") || "").split(",").filter(Boolean),
    tags: (sp.get("tags") || "").split(",").filter(Boolean),
    period: sp.get("period") || "all",
    country: sp.get("country") || "",
    persona: sp.get("persona") || "",
    compare: sp.get("compare_to") || "scan",
  };
  const set = (patch: Record<string, string | string[] | undefined>) => {
    const q = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) {
      const s = Array.isArray(v) ? v.join(",") : v;
      if (!s || s === "all" || (k === "compare_to" && s === "scan")) q.delete(k); else q.set(k, s);
    }
    router.replace(`${path}${q.toString() ? `?${q}` : ""}`, { scroll: false });
  };
  const query = new URLSearchParams();
  if (filters.engines.length) query.set("engines", filters.engines.join(","));
  if (filters.tags.length) query.set("tags", filters.tags.join(","));
  if (filters.period !== "all") query.set("period", filters.period);
  if (filters.country) query.set("country", filters.country);
  if (filters.persona) query.set("persona", filters.persona);
  if (filters.compare === "period" && filters.period !== "all") query.set("compare", "period");
  return { filters, set, query: query.toString(), param: (k: string) => sp.get(k) };
}
