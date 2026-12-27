import type { Kind } from "@/lib/api";

export type ObjStatus = "met" | "partly" | "not_met" | "check" | "untested";
export type TestSpec = { type: string } & Record<string, unknown>;
export type TestResult = {
  type: string; test: TestSpec; label: string; status: ObjStatus; measured: string | null; detail: string | null;
  fix: string | null; scan: Kind | "objectives"; run_id: string | null; scanned: string | null;
};
export type Objective = { id: string; name: string; area: "site" | "web"; tests: TestResult[]; status: ObjStatus; before: ObjStatus | null };
export type Draft = { id?: string; name: string; area: "site" | "web"; tests: TestSpec[] };
export type Field = {
  key: string; label: string; hint?: string; required?: boolean; min?: number; max?: number; default?: number;
  kind: "number" | "text" | "url" | "list" | "bool" | "select" | "tag" | "prompt" | "competitor" | "task";
  options?: { value: string; label: string }[];
};
export type TestType = { type: string; label: string; area: "site" | "web"; scan: string | null; fields: Field[] };
export type Counts = { objectives: number } & Record<ObjStatus, number>;
export type ObjectivesView = {
  config: string; brand: string; site: string | null; objectives: Objective[]; summary: Counts; problems: string[]; last_tested: string | null;
  history: ({ created: string } & Counts)[]; areas: Record<"site" | "web", string>; types: TestType[]; suggestions: Draft[];
  plan: { free: string[]; pages: number; paid: { scan: string; answers: number }[]; connect: string[] };
  options: Record<"tag" | "prompt" | "competitor" | "task", string[]>;
};

/** An untested objective mustn't read as a failure, so it isn't in the total. */
export function headline(s: Counts, noun = "") {
  const tested = s.objectives - s.untested;
  const what = noun && ` ${(tested || s.objectives) === 1 ? noun.replace(/s$/, "") : noun}`;
  return tested ? `${s.met} of ${tested}${s.untested ? " tested" : ""}${what} met` : `${s.objectives}${what}, none tested yet`;
}

export const STATUS_WORD: Record<ObjStatus, [string, string]> = {
  met: ["pass", "Met"], partly: ["warn", "Partly met"], not_met: ["fail", "Not met"], check: ["warn", "Check by hand"], untested: ["manual", "Not tested"],
};
