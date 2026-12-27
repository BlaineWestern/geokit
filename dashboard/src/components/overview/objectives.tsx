"use client";
import Link from "next/link";
import { Verdict } from "@/components/bits";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { STATUS_WORD } from "@/lib/objectives";
import { useBrand } from "@/lib/use-brand";
import { useData } from "@/lib/use-data";

const ORDER = { not_met: 0, partly: 1, check: 2, untested: 3, met: 4 };

/** How many objectives are met, and the ones that aren't. */
export function ObjectivesCard() {
  const { brand } = useBrand();
  const v = useData(() => (brand ? api.objectives(brand) : Promise.resolve(null)), [brand]);
  if (!v.data) return null;
  const { objectives, summary } = v.data;
  const top = [...objectives].sort((a, b) => ORDER[a.status] - ORDER[b.status]).slice(0, 4);
  return (
    <Card className="mt-4">
      <CardHeader>
        <CardTitle>{objectives.length ? `${summary.met} of ${summary.objectives} objectives met` : "What should your site and web presence do?"}</CardTitle>
        <CardDescription>
          {objectives.length ? <Link className="underline" href="/objectives">See every objective and its evidence</Link>
            : <><Link className="underline" href="/objectives">Set objectives</Link> and geokit tests whether each one is true.</>}
        </CardDescription>
      </CardHeader>
      {top.length > 0 && (
        <CardContent className="grid gap-2 text-sm">
          {top.map((o) => (
            <Link key={o.id} href="/objectives" className="flex items-start gap-3 hover:underline">
              <span className="w-28 shrink-0 pt-0.5"><Verdict v={STATUS_WORD[o.status][0]} label={STATUS_WORD[o.status][1]} /></span>{o.name}
            </Link>
          ))}
        </CardContent>
      )}
    </Card>
  );
}
