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

    def to_dict(self):
        return asdict(self)


class Engine:
    name = "base"

    def __init__(self, model: str | None = None, **opts):
        self.model = model
        self.opts = opts

    def ask(self, prompt: str) -> Answer:  # pragma: no cover
        raise NotImplementedError


class ClaudeEngine(Engine):
    name = "claude"

    def ask(self, prompt):
        from . import claude
        model = self.model or claude.DEFAULT_MODEL
        try:
            text, cits, queries, results, used = claude.ask_with_search(
                prompt, model=model, effort=self.opts.get("effort", "low"),
                max_uses=self.opts.get("max_searches", 5), location=self.opts.get("location"))
        except RuntimeError as e:
            return Answer(self.name, model, prompt, error=str(e))
        return Answer(self.name, used, prompt, text, cits, queries, results)


class OpenAIEngine(Engine):
    name = "openai"

    def ask(self, prompt):
        key = os.environ.get("OPENAI_API_KEY")
        if not key or not self.model:
            return Answer(self.name, self.model or "?", prompt, error="Set OPENAI_API_KEY and engines.openai.model")
        tool = {"type": "web_search"}
        if self.opts.get("location"):
            tool["user_location"] = {"type": "approximate", **self.opts["location"]}
        body = {"model": self.model, "input": prompt, "tools": [tool],
                "include": ["web_search_call.action.sources"]}
        try:
            r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=180,
                              headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            return Answer(self.name, self.model, prompt, error=f"OpenAI: {e}")
        ans = Answer(self.name, data.get("model", self.model), prompt)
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

    def ask(self, prompt):
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key or not self.model:
            return Answer(self.name, self.model or "?", prompt, error="Set GEMINI_API_KEY and engines.gemini.model")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}
        try:
            r = requests.post(url, json=body, timeout=180, headers={"x-goog-api-key": key})
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            return Answer(self.name, self.model, prompt, error=f"Gemini: {e}")
        ans = Answer(self.name, self.model, prompt)
        cand = (data.get("candidates") or [{}])[0]
        ans.text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
        gm = cand.get("groundingMetadata") or {}
        ans.queries = list(gm.get("webSearchQueries") or [])
        for ch in gm.get("groundingChunks") or []:
            web = ch.get("web") or {}
            # Gemini returns redirect URIs; the title holds the source domain.
            if web.get("uri"):
                ans.citations.append({"url": web["uri"], "title": web.get("title", ""),
                                      "domain": web.get("title", "")})
        return ans


class PerplexityEngine(Engine):
    name = "perplexity"

    def ask(self, prompt):
        key = os.environ.get("PERPLEXITY_API_KEY")
        if not key:
            return Answer(self.name, self.model or "?", prompt, error="Set PERPLEXITY_API_KEY")
        model = self.model or "sonar"
        body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
        try:
            r = requests.post("https://api.perplexity.ai/chat/completions", json=body, timeout=180,
                              headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            return Answer(self.name, model, prompt, error=f"Perplexity: {e}")
        ans = Answer(self.name, data.get("model", model), prompt)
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

    def ask(self, prompt):
        a = self.data["answers"].get(prompt)
        if a is None and "\n\n" in prompt:  # a persona's context comes first
            a = self.data["answers"].get(prompt.split("\n\n")[-1])
        if a is None:
            return Answer(self.name, self.model or "replay", prompt, error="No saved answer for this prompt")
        return Answer(self.name, a.get("model", "replay"), prompt, a.get("text", ""), a.get("citations", []),
                      a.get("queries", []), a.get("results", {}))


ENGINES = {"claude": ClaudeEngine, "openai": OpenAIEngine, "gemini": GeminiEngine,
           "perplexity": PerplexityEngine, "replay": ReplayEngine}


def build(name: str, cfg: dict | None) -> Engine:
    cfg = dict(cfg or {})
    cls = ENGINES[cfg.pop("type", name)]
    return cls(**cfg)
