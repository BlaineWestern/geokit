"""Claude API helpers: web-search answers (for visibility tracking) and JSON judging."""
from __future__ import annotations

import json
import os

DEFAULT_MODEL = os.environ.get("GEOKIT_CLAUDE_MODEL", "claude-opus-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def client(retries: int = 4):
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Install the Claude extra: pip install 'geokit[claude]'") from e
    # The SDK retries 429, 5xx and connection errors with backoff and honours Retry-After.
    return anthropic.Anthropic(max_retries=retries)  # ANTHROPIC_API_KEY or an `ant auth login` profile


def _create(c, **kw):
    # Server-side refusal fallback: if a safety classifier declines, the API reruns
    # the request on a fallback model inside the same call.
    return c.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kw)


def ask_with_search(prompt: str, model: str = DEFAULT_MODEL, effort: str = "low", max_uses: int = 5,
                    location: dict | None = None, system: str | None = None, retries: int = 4):
    """Ask Claude a question with web search on, the way a consumer would.

    Returns (text, citations, queries, results_by_query, model_used, usage).
    """
    import anthropic

    c = client(retries)
    usage = {"input_tokens": 0, "output_tokens": 0, "searches": 0}

    def add_usage(resp):
        u = getattr(resp, "usage", None)
        if not u:
            return
        usage["input_tokens"] += (getattr(u, "input_tokens", 0) or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) \
            + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
        stu = getattr(u, "server_tool_use", None)
        usage["searches"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0

    tool = {"type": "web_search_20260318", "name": "web_search", "max_uses": max_uses}
    if location:
        tool["user_location"] = {"type": "approximate", **location}
    messages = [{"role": "user", "content": prompt}]
    kw = dict(model=model, max_tokens=16000, tools=[tool], messages=messages,
              output_config={"effort": effort})
    if system:
        kw["system"] = system
    blocks, container = [], None
    try:
        resp = _create(c, **kw)
        add_usage(resp)
        for _ in range(5):
            blocks.extend(resp.content)
            if getattr(resp, "container", None):
                container = resp.container.id
            if resp.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": resp.content})
            if container:
                kw["container"] = container
            resp = _create(c, **kw)
            add_usage(resp)
    except anthropic.RateLimitError as e:
        raise RuntimeError(f"Claude rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError(f"Could not reach the Claude API: {e}") from e

    if resp.stop_reason == "refusal":
        return "", [], [], {}, resp.model, usage

    text_parts, citations, queries, by_id, results = [], [], [], {}, {}
    for b in blocks:
        t = getattr(b, "type", None)
        if t == "server_tool_use" and getattr(b, "name", "") == "web_search":
            q = (b.input or {}).get("query") if isinstance(b.input, dict) else None
            if q:
                queries.append(q)
                by_id[b.id] = q
        elif t == "web_search_tool_result":
            content = b.content
            if isinstance(content, list):  # error results are a single object
                q = by_id.get(b.tool_use_id, f"query-{len(results) + 1}")
                results[q] = [{"url": r.url, "title": getattr(r, "title", "")} for r in content
                              if getattr(r, "type", "") == "web_search_result"]
        elif t == "text":
            text_parts.append(b.text)
            for cit in getattr(b, "citations", None) or []:
                url = getattr(cit, "url", None)
                if url:
                    citations.append({"url": url, "title": getattr(cit, "title", "") or ""})
    return "".join(text_parts), citations, queries, results, resp.model, usage


def judge_json(prompt: str, schema: dict, model: str = DEFAULT_MODEL, effort: str = "low") -> dict:
    """Ask Claude for JSON that matches `schema` (structured outputs)."""
    c = client()
    resp = _create(
        c, model=model, max_tokens=8000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to judge this answer.")
    text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "{}")
    return json.loads(text)
