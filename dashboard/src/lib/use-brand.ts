"use client";
import { api, currentProject } from "@/lib/api";
import { useData } from "@/lib/use-data";

/** The config file of the brand shown in the sidebar: the one picked there, or the first. */
export function useBrand(): { brand: string | null; loading: boolean } {
  const list = useData(async () => {
    const ok = (await api.configs()).filter((c) => !c.error);
    return ok.find((c) => c.name === currentProject())?.name ?? ok[0]?.name ?? "";
  });
  return { brand: list.data || null, loading: list.data === null && !list.error };
}
