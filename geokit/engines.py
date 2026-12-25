"""AI answer engines. Each engine answers a prompt with live web search and
returns the answer text, cited URLs and, where the API exposes them, the
search ("fan-out") queries it ran.

  claude      Anthropic Messages API + web search tool   ANTHROPIC_API_KEY or `ant auth login`
  openai      OpenAI Responses API + web_search tool      OPENAI_API_KEY
  gemini      Gemini API + Google Search grounding        GEMINI_API_KEY
  perplexity  Perplexity Sonar API                        PERPLEXITY_API_KEY
  replay      Reads saved answers from a JSON file (tests, demos, manual captures)

Model names for openai, gemini and perplexity must be set in the config, since
those vendors rename models often.
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from dataclasses import dataclass, field, asdict

import requests


@dataclass
class Answer:
    engine: str
    model: str
    prompt: str
    text: str = ""
    citations: list = field(default_factory=list)       # [{"url", "title"}] in answer order
    queries: list = field(default_factory=list)         # fan-out search queries
    results: dict = field(default_factory=dict)         # query -> ranked [{"url","title"}]
    error: str | None = None
    usage: dict = field(default_factory=dict)           # input_tokens, output_tokens, searches[, cost_usd]
    attempts: int = 1

    def to_dict(self):
        return asdict(self)


RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class EngineError(Exception):
    def __init__(self, msg: str, attempts: int = 1):
        super().__init__(msg)
        self.attempts = attempts


class RateLimiter:
    """Spaces calls to at most `rpm` a minute, across threads. rpm None or 0 = no limit."""

    def __init__(self, rpm: float | None = None):
        self.gap = 60.0 / rpm if rpm else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self):
        if not self.gap:
            return
        with self._lock:
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + self.gap
        if at > now:
            time.sleep(at - now)


def _retry_after(r) -> float | None:
    v = (r.headers or {}).get("retry-after") or (r.headers or {}).get("Retry-After")
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def post_json(url: str, body: dict, headers: dict, label: str, retries: int = 4, timeout: float = 180,
              sleep=time.sleep, session=None) -> tuple[dict, int]:
    """POST with retries on rate limits (429), overload and server errors, and dropped connections.
    Waits for Retry-After when the API sends it, else exponential backoff with jitter (max 60s).
    Client errors such as 400 or 401 fail at once. Returns (json, attempts)."""
    post = (session or requests).post
    last = ""
    for attempt in range(1, retries + 2):
        try:
            r = post(url, json=body, headers=headers, timeout=timeout)
        except requests.RequestException as e:
            last, wait = f"{type(e).__name__}: {e}", None
        else:
            if r.status_code < 400:
                try:
                    return r.json(), attempt
                except ValueError as e:
                    raise EngineError(f"{label}: response was not JSON ({e})", attempt) from e
            detail = (r.text or "")[:300]
            last = f"HTTP {r.status_code} {detail}".strip()
            if r.status_code not in RETRY_STATUS:
                raise EngineError(f"{label}: {last}", attempt)
            wait = _retry_after(r)
        if attempt > retries:
            break
        if wait is None:
            wait = min(60.0, 2 ** (attempt - 1)) * (0.5 + random.random() / 2)
        sleep(min(wait, 120.0))
    raise EngineError(f"{label}: gave up after {retries + 1} attempts ({last})", retries + 1)


class Engine:
    name = "base"

    def __init__(self, model: str | None = None, **opts):
        self.model = model
        self.opts = opts
        self.limiter = RateLimiter(opts.get("rpm"))
        self.retries = int(opts.get("retries", 4))

    def ask(self, prompt: str) -> Answer:
        self.limiter.wait()
        return self._ask(prompt)

    def _ask(self, prompt: str) -> Answer:  # pragma: no cover
        raise NotImplementedError



class ClaudeEngine(Engine):
    name = "claude"

    def _ask(self, prompt):
        from . import claude
        model = self.model or claude.DEFAULT_MODEL
        try:
            text, cits, queries, results, used, usage = claude.ask_with_search(
                prompt, model=model, effort=self.opts.get("effort", "low"),
                max_uses=self.opts.get("max_searches", 5), location=self.opts.get("location"),
                retries=self.retries)
        except RuntimeError as e:
            return Answer(self.name, model, prompt, error=str(e))
        return Answer(self.name, used, prompt, text, cits, queries, results, usage=usage)


class OpenAIEngine(Engine):
    name = "openai"

    def _ask(self, prompt):
        key = os.environ.get("OPENAI_API_KEY")
        if not key or not self.model:
            return Answer(self.name, self.model or "?", prompt, error="Set OPENAI_API_KEY and engines.openai.model")
        tool = {"type": "web_search"}
        if self.opts.get("location"):
            tool["user_location"] = {"type": "approximate", **self.opts["location"]}
        body = {"model": self.model, "input": prompt, "tools": [tool],
                "include": ["web_search_call.action.sources"]}
        try:
            data, tries = post_json("https://api.openai.com/v1/responses", body,
                                    {"Authorization": f"Bearer {key}"}, "OpenAI", self.retries)
        except EngineError as e:
            return Answer(self.name, self.model, prompt, error=str(e), attempts=e.attempts)
        ans = Answer(self.name, data.get("model", self.model), prompt, attempts=tries)
        u = data.get("usage") or {}
        ans.usage = {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
                     "searches": sum(1 for i in data.get("output", []) if i.get("type") == "web_search_call")}
        for item in data.get("output", []):
            if item.get("type") == "web_search_call":
                action = item.get("action") or {}
                q = action.get("query")
                if q:
                    ans.queries.append(q)
                    ans.results[q] = [{"url": s.get("url"), "title": s.get("title", "")}
                                      for s in action.get("sources") or [] if s.get("url")]
            elif item.get("type") == "message":
                for part in item.get("content", []):
                    if part.get("type") == "output_text":
                        ans.text += part.get("text", "")
                        for a in part.get("annotations", []):
                            if a.get("type") == "url_citation" and a.get("url"):
                                ans.citations.append({"url": a["url"], "title": a.get("title", "")})
        return ans


class GeminiEngine(Engine):
    name = "gemini"

    def _ask(self, prompt):
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key or not self.model:
            return Answer(self.name, self.model or "?", prompt, error="Set GEMINI_API_KEY and engines.gemini.model")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}
        try:
            data, tries = post_json(url, body, {"x-goog-api-key": key}, "Gemini", self.retries)
        except EngineError as e:
            return Answer(self.name, self.model, prompt, error=str(e), attempts=e.attempts)
        ans = Answer(self.name, self.model, prompt, attempts=tries)
        u = data.get("usageMetadata") or {}
        cand = (data.get("candidates") or [{}])[0]
        ans.text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
        gm = cand.get("groundingMetadata") or {}
        ans.queries = list(gm.get("webSearchQueries") or [])
        # Grounded prompts are billed per request (or per query on newer models): count both.
        ans.usage = {"input_tokens": u.get("promptTokenCount", 0),
                     "output_tokens": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
                     "searches": len(ans.queries), "grounded_requests": 1 if ans.queries else 0}
        for ch in gm.get("groundingChunks") or []:
            web = ch.get("web") or {}
            # Gemini returns redirect URIs; the title holds the source domain.
            if web.get("uri"):
                ans.citations.append({"url": web["uri"], "title": web.get("title", ""),
                                      "domain": web.get("title", "")})
        return ans


class PerplexityEngine(Engine):
    name = "perplexity"

    def _ask(self, prompt):
        key = os.environ.get("PERPLEXITY_API_KEY")
        if not key:
            return Answer(self.name, self.model or "?", prompt, error="Set PERPLEXITY_API_KEY")
        model = self.model or "sonar"
        body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
        try:
            data, tries = post_json("https://api.perplexity.ai/chat/completions", body,
                                    {"Authorization": f"Bearer {key}"}, "Perplexity", self.retries)
        except EngineError as e:
            return Answer(self.name, model, prompt, error=str(e), attempts=e.attempts)
        ans = Answer(self.name, data.get("model", model), prompt, attempts=tries)
        u = data.get("usage") or {}
        ans.usage = {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                     "searches": 1}
        cost = (u.get("cost") or {}).get("total_cost") if isinstance(u.get("cost"), dict) else None
        if isinstance(cost, (int, float)):
            ans.usage["cost_usd"] = float(cost)  # Perplexity reports the exact charge
        ans.text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        results = data.get("search_results") or []
        if results:
            ans.citations = [{"url": s.get("url"), "title": s.get("title", "")} for s in results if s.get("url")]
        else:
            ans.citations = [{"url": u, "title": ""} for u in data.get("citations") or []]
        return ans


class ReplayEngine(Engine):
    """Replays saved answers: {"engine": ..., "answers": {prompt: {text, citations, queries, results}}}."""
    name = "replay"

    def __init__(self, model=None, path=None, **opts):
        super().__init__(model, **opts)
        with open(path) as f:
            self.data = json.load(f)
        self.name = self.data.get("engine", "replay")

    def _ask(self, prompt):
        a = self.data["answers"].get(prompt)
        if a is None and "\n\n" in prompt:  # a persona's context comes first
            a = self.data["answers"].get(prompt.split("\n\n")[-1])
        if a is None:
            return Answer(self.name, self.model or "replay", prompt, error="No saved answer for this prompt")
        return Answer(self.name, a.get("model", "replay"), prompt, a.get("text", ""), a.get("citations", []),
                      a.get("queries", []), a.get("results", {}), usage=dict(a.get("usage") or {}))


ENGINES = {"claude": ClaudeEngine, "openai": OpenAIEngine, "gemini": GeminiEngine,
           "perplexity": PerplexityEngine, "replay": ReplayEngine}


def build(name: str, cfg: dict | None) -> Engine:
    cfg = dict(cfg or {})
    cls = ENGINES[cfg.pop("type", name)]
    return cls(**cfg)
