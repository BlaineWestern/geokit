import type { Draft, ObjectivesView } from "@/lib/objectives";

// Talks to the geokit API. In production the dashboard is served by `geokit serve`
// on the same origin; in `npm run dev` set NEXT_PUBLIC_API_URL=http://127.0.0.1:8000.
export const API = process.env.NEXT_PUBLIC_API_URL ?? "";

export type Kind = "audit" | "ai_access" | "entity" | "content" | "visibility" | "accuracy" | "logs"
  | "checklist" | "gsc" | "pr_targets" | "compare" | "referrals" | "cwv" | "render" | "redirects" | "social"
  | "search_console" | "opportunities" | "brief" | "impact" | "rewrite_plan"
  | "magpie" | "prompt_strategy" | "persona_content" | "coverage" | "briefing" | "objectives";

export const KIND_LABEL: Record<string, string> = {
  checklist: "GEO checklist",
  audit: "Technical audit",
  ai_access: "AI crawler access",
  entity: "Entity",
  content: "On-page GEO",
  visibility: "AI visibility",
  accuracy: "AI accuracy",
  logs: "AI bot logs",
  gsc: "Search Console prompts",
  pr_targets: "AiPR targets",
  compare: "GEO experiment",
  referrals: "AI referral traffic",
  cwv: "Core Web Vitals",
  render: "JavaScript render",
  redirects: "Migration redirects",
  social: "Social previews",
  search_console: "Search Console data",
  opportunities: "Pages to rewrite",
  brief: "Rewrite brief",
  impact: "Before/after check",
  rewrite_plan: "Rewrite plan",
  magpie: "Agent tasks",
  prompt_strategy: "Prompt strategy",
  persona_content: "Persona content",
  coverage: "PR coverage",
  briefing: "Briefing",
  objectives: "Objectives",
};

export type RunSummary = {
  id: string; kind: Kind; created: string | null;
  target: string | null; metric: string | null; value: number | null; unit: string;
};

export type Job = {
  id: string; kind: Kind; target: string; status: "running" | "done" | "failed";
  started: string; finished?: string; run_id?: string; error?: string; log: string[];
};

export type ConfigSummary = {
  name: string; brand?: string; prompts?: number; competitors?: number; engines?: string[]; error?: string;
};

/** The brand config picked in the sidebar's project switcher ("" = all). */
export function currentProject(): string {
  return typeof window === "undefined" ? "" : localStorage.getItem("geokit.project") || "";
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    cache: "no-store",
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export const api = {
  runs: (kind?: string) => req<RunSummary[]>(`/api/runs${kind ? `?kind=${kind}` : ""}`),
  run: <T = any>(id: string) => req<T>(`/api/runs/${encodeURIComponent(id)}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  deleteRun: (id: string) => req(`/api/runs/${encodeURIComponent(id)}`, { method: "DELETE" }),
  importRun: (body: unknown) => req<{ id: string }>(`/api/import`, { method: "POST", body: JSON.stringify(body) }),
  jobs: () => req<Job[]>(`/api/jobs`),
  startJob: (body: Record<string, unknown>) => req<Job>(`/api/jobs`, { method: "POST", body: JSON.stringify(body) }),
  configs: () => req<ConfigSummary[]>(`/api/configs`),
  config: (name: string) => req<{ name: string; text: string }>(`/api/configs/${encodeURIComponent(name)}`),
  saveConfig: (name: string, text: string) =>
    req(`/api/configs/${encodeURIComponent(name)}`, { method: "PUT", body: JSON.stringify({ text }) }),
  history: () => req<any[]>(`/api/history`), // eslint-disable-line @typescript-eslint/no-explicit-any
  status: () => req<Status>(`/api/status${currentProject() ? `?project=${encodeURIComponent(currentProject())}` : ""}`),
  overview: (q: string) => req<any>(`/api/overview${q ? `?${q}` : ""}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  issues: (run?: string | null, compare?: string | null) => {
    const q = new URLSearchParams();
    if (run) q.set("run", run);
    if (compare) q.set("compare", compare);
    if (!run && currentProject()) q.set("project", currentProject());
    return req<IssuesResponse>(`/api/issues${q.toString() ? `?${q}` : ""}`);
  },
  setIssueState: (id: string, patch: { status?: string; owner?: string }) =>
    req(`/api/issue-state`, { method: "PUT", body: JSON.stringify({ id, ...patch }) }),
  fixPrompt: (body: { ids?: string[]; run?: string | null; project?: string }) =>
    req<{ prompt: string; included: number; left_out: number; not_code: number }>(`/api/fix-prompt`, { method: "POST", body: JSON.stringify(body) }),
  audiences: () => req<Audiences>(`/api/audiences${currentProject() ? `?project=${encodeURIComponent(currentProject())}` : ""}`),
  objectives: (config: string) => req<ObjectivesView>(`/api/objectives?config=${encodeURIComponent(config)}`),
  saveObjectives: (config: string, objectives: Draft[]) =>
    req(`/api/configs/${encodeURIComponent(config)}/objectives`, { method: "POST", body: JSON.stringify({ objectives }) }),
  job: (id: string) => req<Job>(`/api/jobs/${encodeURIComponent(id)}`),
  answers: (q: string) => req<any>(`/api/answers${q ? `?${q}` : ""}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  answer: (run: string, i: number) => req<any>(`/api/answers/${encodeURIComponent(run)}/${i}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  evidence: (p: Record<string, string | undefined | null>) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(p)) if (v) q.set(k, v);
    return req<any>(`/api/evidence?${q}`); // eslint-disable-line @typescript-eslint/no-explicit-any
  },
  parsedConfig: (name: string) => req<any>(`/api/configs/${encodeURIComponent(name)}/parsed`), // eslint-disable-line @typescript-eslint/no-explicit-any
  captures: () => req<any>(`/api/captures`), // eslint-disable-line @typescript-eslint/no-explicit-any
  captureSettings: (patch: { enabled?: boolean; assets?: boolean }) =>
    req<any>(`/api/captures/settings`, { method: "PUT", body: JSON.stringify(patch) }), // eslint-disable-line @typescript-eslint/no-explicit-any
  visits: (host: string) => req<any[]>(`/api/captures/${encodeURIComponent(host)}/visits`), // eslint-disable-line @typescript-eslint/no-explicit-any
  snapshot: (host: string, at?: string | null) =>
    req<any>(`/api/captures/${encodeURIComponent(host)}/snapshot${at ? `?at=${encodeURIComponent(at)}` : ""}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  snapshotDiff: (host: string, before: string, after?: string | null) =>
    req<any>(`/api/captures/${encodeURIComponent(host)}/diff?before=${encodeURIComponent(before)}${after ? `&after=${encodeURIComponent(after)}` : ""}`), // eslint-disable-line @typescript-eslint/no-explicit-any
  exportSnapshot: (host: string, body: { at?: string | null; screenshots?: boolean }) =>
    req<any>(`/api/captures/${encodeURIComponent(host)}/export`, { method: "POST", body: JSON.stringify(body) }), // eslint-disable-line @typescript-eslint/no-explicit-any
  setTopics: (name: string, topics: string[]) =>
    req<{ topics: string[] }>(`/api/configs/${encodeURIComponent(name)}/topics`, { method: "POST", body: JSON.stringify({ topics }) }),
  editPrompts: (name: string, body: { add?: { text: string; tags?: string[] }[]; remove?: string[] }) =>
    req<{ prompts: number; added: number; removed: number }>(`/api/configs/${encodeURIComponent(name)}/prompts`, { method: "POST", body: JSON.stringify(body) }),
  branding: () => req<{ client?: string; agency?: string; logo?: string; color?: string }>(`/api/branding`),
  saveBranding: (b: { client?: string; agency?: string; logo?: string; color?: string }) =>
    req(`/api/branding`, { method: "PUT", body: JSON.stringify(b) }),
  notes: () => req<{ id: string; date: string; label: string }[]>(`/api/annotations`),
  addNote: (date: string, label: string) => req(`/api/annotations`, { method: "POST", body: JSON.stringify({ date, label }) }),
  deleteNote: (id: string) => req(`/api/annotations/${id}`, { method: "DELETE" }),
  experiments: () => req<any[]>(`/api/experiments`), // eslint-disable-line @typescript-eslint/no-explicit-any
  createExperiment: (body: Record<string, unknown>) => req<any>(`/api/experiments`, { method: "POST", body: JSON.stringify(body) }), // eslint-disable-line @typescript-eslint/no-explicit-any
  measureExperiment: (id: string, test_run: string) =>
    req<{ run_id: string; verdict: string }>(`/api/experiments/${id}/measure`, { method: "POST", body: JSON.stringify({ name: "x", test_run }) }),
  schedules: () => req<any[]>(`/api/schedules`), // eslint-disable-line @typescript-eslint/no-explicit-any
  addSchedule: (job: Record<string, unknown>, every_days: number) =>
    req(`/api/schedules`, { method: "POST", body: JSON.stringify({ job, every_days }) }),
  deleteSchedule: (id: string) => req(`/api/schedules/${id}`, { method: "DELETE" }),
  googleStatus: () => req<GoogleStatus>(`/api/google/status`),
  googleClient: (text: string) => req<{ saved: boolean }>(`/api/google/client`, { method: "POST", body: JSON.stringify({ text }) }),
  googleSites: () => req<{ sites: { site: string; permission: string }[]; properties: { property: string; name: string; account: string }[] }>(`/api/google/sites`),
  googleSettings: (b: { site?: string; property?: string; auto_refresh?: boolean }) =>
    req(`/api/google/settings`, { method: "PUT", body: JSON.stringify(b) }),
  googleLogout: () => req(`/api/google/logout`, { method: "POST" }),
  search: () => req<any>(`/api/search`), // eslint-disable-line @typescript-eslint/no-explicit-any
};

export const mediaUrl = (media: string, name: string) => `${API}/api/agent-media/${media}/${name}`;

export type Audience = {
  id: string; name: string; what: string; value: number | null; unit: string; metric: string | null;
  status: "good" | "warn" | "bad" | "unknown"; facts: { label: string; value: string; status: string }[];
  fix: string | null; needs: Kind | null; runs: string[];
};
export type Audiences = { groups: Audience[]; headline: string };

export const googleLoginUrl = () => `${API}/api/google/login`;

export type GoogleStatus = {
  connected: boolean; method: string | null; email: string | null; site: string | null; property: string | null;
  client_saved: boolean; error?: string; auto_refresh: boolean;
};

export function exportUrl(what: string, extra: Record<string, string | undefined | null> = {}) {
  const q = new URLSearchParams({ what });
  for (const [k, v] of Object.entries(extra)) if (v) q.set(k, v);
  return `${API}/api/export?${q}`;
}

export type Status = {
  last_scan: string | null; next_scan: string | null; running: number; runs_by_kind: Record<string, number>;
  open_issues: number; critical: number; experiments: number;
};

export type Priority = "critical" | "serious" | "warning" | "notice";
export type Issue = {
  id: string; module: string; code: string; title: string; priority: Priority; urls: string[]; count: number;
  detail: string; why: string; fix: string; evidence: Record<string, unknown>; change: string; delta: number | null;
  fixed_urls?: string[]; run_id: string; compared_with: string | null; target: string | null; scanned: string | null;
  status: string; owner: string | null;
  effort?: "low" | "medium" | "high"; impact?: number; fix_order?: number;
};
export type IssuesResponse = {
  issues: Issue[]; counts: { priority: Record<string, number>; module: Record<string, number>; change: Record<string, number> };
  scans: { id: string; kind: string; target: string | null; created: string | null; compared_with: string | null }[];
};

export const pct = (x?: number | null) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);

/** Signed change in percentage points, e.g. "+4 pts". */
export const pts = (x?: number | null) => (x === null || x === undefined ? null : `${x > 0 ? "+" : x < 0 ? "−" : "±"}${Math.abs(Math.round(x * 100))} pts`);

export const MODULE_LABEL: Record<string, string> = {
  audit: "Technical", ai_access: "AI access", entity: "Entity", content: "On-page", accuracy: "Accuracy",
  render: "JS render", cwv: "Web Vitals", redirects: "Redirects", checklist: "GEO checklist", social: "Social previews",
  search: "Google Search", page: "Page score",
  agents: "AI agents", magpie: "AI agents",
};

export function when(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
