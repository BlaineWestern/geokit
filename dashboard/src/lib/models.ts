// Fixed model colours: identity follows the engine, never its rank (dataviz + design skill).
export const MODEL: Record<string, { label: string; color: string }> = {
  openai: { label: "ChatGPT", color: "#257de0" },
  claude: { label: "Claude", color: "#f47230" },
  gemini: { label: "Gemini", color: "#00b894" },
  perplexity: { label: "Perplexity", color: "#f2a600" },
};
export const MODEL_ORDER = ["openai", "claude", "gemini", "perplexity"];
export function modelLabel(e: string) { return MODEL[e]?.label ?? e; }
export function modelColor(e: string) { return MODEL[e]?.color ?? "#8a8f98"; }
export function sortModels(list: string[]) {
  return [...list].sort((a, b) => (MODEL_ORDER.indexOf(a) + 99 * +!MODEL[a]) - (MODEL_ORDER.indexOf(b) + 99 * +!MODEL[b]));
}

// Status colours are reserved and always shown with an icon and a word.
export const STATUS = {
  good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d",
} as const;

// Sequential blue for matrices, light to dark.
export const SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac"];
export function seqColor(v: number | null | undefined) {
  if (v === null || v === undefined) return "transparent";
  return SEQ[Math.min(SEQ.length - 1, Math.floor(v * SEQ.length))];
}
export function seqInk(v: number | null | undefined) { return v !== null && v !== undefined && v >= 0.5 ? "#fff" : "var(--foreground)"; }
