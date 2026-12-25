"""What a scan cost, from the token and search counts each API returned.

Prices change often, so only Claude prices ship as defaults (Anthropic list prices,
December 2026). Add the others to a config under `pricing:`, keyed by engine or model:

    pricing:
      openai:     {input_per_mtok: 2.0, output_per_mtok: 8.0, per_search: 0.01}
      gemini:     {input_per_mtok: 0.3, output_per_mtok: 2.5, per_grounded_request: 0.035}
      claude-opus-5-5: {input_per_mtok: 4, output_per_mtok: 20}

A model key wins over an engine key. Answers with no price are counted as "unpriced"
instead of being guessed. Perplexity reports its exact charge, which is used as is.
"""
from __future__ import annotations

from collections import defaultdict

DEFAULT_PRICES = {
    "claude-fable-5-2": {"input_per_mtok": 8.0, "output_per_mtok": 40.0},
    "claude-opus-5-5": {"input_per_mtok": 4.0, "output_per_mtok": 20.0},
    "claude-opus-5": {"input_per_mtok": 5.0, "output_per_mtok": 25.0},
    "claude-sonnet-5-5": {"input_per_mtok": 2.0, "output_per_mtok": 10.0},
    "claude-sonnet-5": {"input_per_mtok": 2.0, "output_per_mtok": 10.0},
    "claude-haiku-5-5": {"input_per_mtok": 0.10, "output_per_mtok": 0.50},
    "claude": {"per_search": 0.01},  # web search: $10 per 1,000 searches
}


def price_for(engine: str, model: str | None, pricing: dict | None) -> dict | None:
    table = {**DEFAULT_PRICES, **(pricing or {})}
    out = {}
    for key in (engine, _base_model(model, table)):
        if key and key in table:
            out.update(table[key])
    return out if any(k in out for k in ("input_per_mtok", "output_per_mtok")) else None


def _base_model(model: str | None, table: dict) -> str | None:
    if not model:
        return None
    if model in table:
        return model
    # Dated or suffixed names ("gpt-x-2026-05-01", "claude-opus-5-5-fast") match their base.
    best = max((k for k in table if model.startswith(k)), key=len, default=None)
    return best


def cost_of(engine: str, model: str | None, usage: dict | None, pricing: dict | None = None) -> float | None:
    usage = usage or {}
    if isinstance(usage.get("cost_usd"), (int, float)):
        return float(usage["cost_usd"])
    p = price_for(engine, model, pricing)
    if not p:
        return None
    c = usage.get("input_tokens", 0) / 1e6 * p.get("input_per_mtok", 0)
    c += usage.get("output_tokens", 0) / 1e6 * p.get("output_per_mtok", 0)
    c += usage.get("searches", 0) * p.get("per_search", 0)
    c += usage.get("grounded_requests", 0) * p.get("per_grounded_request", 0)
    c += p.get("per_request", 0)
    return c


def summarise(records: list[dict], pricing: dict | None = None) -> dict:
    """Totals per engine: answers, tokens, searches, retries, cost (USD) and unpriced answers."""
    per = defaultdict(lambda: {"answers": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0, "searches": 0,
                               "retries": 0, "cost_usd": 0.0, "unpriced": 0})
    for r in records:
        a = r.get("answer") or {}
        for key in (r.get("engine", "?"), "all"):
            b = per[key]
            b["answers"] += 1
            b["errors"] += 1 if a.get("error") else 0
            u = a.get("usage") or {}
            for k in ("input_tokens", "output_tokens", "searches"):
                b[k] += int(u.get(k, 0) or 0)
            b["retries"] += max(0, int(a.get("attempts", 1) or 1) - 1)
            if not u:
                if not a.get("error"):  # failed calls with no usage are not billed
                    b["unpriced"] += 1
                continue
            c = cost_of(r.get("engine", ""), a.get("model"), u, pricing)
            if c is None:
                b["unpriced"] += 1
            else:
                b["cost_usd"] += c
    for b in per.values():
        b["cost_usd"] = round(b["cost_usd"], 4)
        b["cost_per_answer"] = round(b["cost_usd"] / max(1, b["answers"] - b["unpriced"]), 5)
    return dict(per)
