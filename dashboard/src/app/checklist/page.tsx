"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { toast } from "sonner";
import { Loader2, Play } from "lucide-react";
import { PageHeader } from "@/components/app-shell";
import { Empty } from "@/components/bits";
import { ChecklistView } from "@/components/views/agency";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { api, when } from "@/lib/api";
import { useData } from "@/lib/use-data";

export default function ChecklistPage() {
  const runs = useData(() => api.runs("checklist"), []);
  const [pick, setPick] = useState<string | null>(null);
  const id = pick ?? runs.data?.[0]?.id ?? null;
  const run = useData<any>(() => (id ? api.run(id) : Promise.resolve(null)), [id]);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const target = url || runs.data?.find((r) => r.id === id)?.target || "";

  async function start() {
    if (!/^https?:\/\//.test(target)) return toast.error("Enter the site URL, starting https://");
    setBusy(true);
    try { await api.startJob({ kind: "checklist", url: target, max_pages: 100 }); toast.success("GEO checklist started. It appears here when done."); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <>
      <PageHeader title="GEO checklist" description="Technical, on-site, off-site and tracking checks, each pass, warn or fail with the evidence behind it."
        action={
          <div className="flex items-center gap-2">
            {(runs.data?.length ?? 0) > 1 && (
              <Select value={id ?? undefined} onValueChange={setPick}>
                <SelectTrigger className="h-9 w-56"><SelectValue /></SelectTrigger>
                <SelectContent>{runs.data!.map((r) => <SelectItem key={r.id} value={r.id}>{when(r.created)} · {r.value}{r.unit}</SelectItem>)}</SelectContent>
              </Select>
            )}
            <Input className="h-9 w-64" placeholder="https://www.example.co.uk" value={target} onChange={(e) => setUrl(e.target.value)} />
            <Button onClick={start} disabled={busy}>{busy ? <Loader2 className="animate-spin" /> : <Play />} Run checklist</Button>
          </div>
        } />
      {!runs.data ? <Skeleton className="h-96 w-full" /> : !id ? <Empty>No checklist yet. Enter a site and run one.</Empty>
        : !run.data ? <Skeleton className="h-96 w-full" /> : <ChecklistView d={run.data} />}
    </>
  );
}
