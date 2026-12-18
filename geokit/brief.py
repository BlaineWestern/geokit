"""Rewrite brief for one page: what to change, in what order, and how we'll know it worked.

    geokit brief https://example.com/page --site sc-domain:example.com
    geokit brief https://example.com/page --snapshot search-console.json --competitor https://rival.com/x

It joins the page's Search Console queries (primary query, the others it's shown for,
the question queries), the topic gap against competing or AI-cited pages, the page score
and its fixes, internal link sources, and a measurement plan. All of that is free. With
--llm, Claude also drafts titles, a meta description, an answer-first opening and an
outline from the brief (marked as drafts; facts are left as [fact needed]).
"""
from __future__ import annotations

import datetime as dt
import re

from . import opportunities as opp
from . import page_score, topics
from .http import Http
from .page import parse

INTENT = [("transactional", re.compile(r"\b(buy|price|prices|pricing|cost|costs|quote|hire|near me|book|order|cheap|deal)\b", re.I)),
          ("commercial", re.compile(r"\b(best|top|vs|versus|review|reviews|compare|comparison|alternative|alternatives|agency|agencies|"
                            r"services|company|companies|consultant|consultancy|provider|providers|software|tool|tools)\b", re.I)),
          ("informational", re.compile(r"^(who|what|when|where|why|how|which|can|does|do|is|are|should)\b|\?$", re.I))]

LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "meta_descriptions": {"type": "array", "items": {"type": "string"}},
        "h1": {"type": "string"},
        "opening_paragraph": {"type": "string"},
        "outline": {"type": "array", "items": {"type": "object", "properties": {
            "h2": {"type": "string"}, "points": {"type": "array", "items": {"type": "string"}}},
            "required": ["h2", "points"], "additionalProperties": False}},
        "faqs": {"type": "array", "items": {"type": "object", "properties": {
            "question": {"type": "string"}, "answer_outline": {"type": "string"}},
            "required": ["question", "answer_outline"], "additionalProperties": False}},
    },
    "required": ["titles", "meta_descriptions", "h1", "opening_paragraph", "outline", "faqs"],
    "additionalProperties": False,
}


def intent_of(q: str) -> str:
    return next((name for name, rx in INTENT if rx.search(q or "")), "informational" if len((q or "").split()) >= 5 else "navigational or broad")


def _title_case(q: str) -> str:
    small = {"a", "an", "and", "or", "the", "of", "for", "to", "in", "on", "vs", "with"}
    upper = {"ai", "seo", "geo", "aeo", "uk", "us", "usa", "eu", "faq", "api", "crm", "b2b", "b2c", "saas", "llm", "ppc", "ux"}
    return " ".join(w.upper() if w.lower() in upper else w if (i and w in small) else w[:1].upper() + w[1:]
                    for i, w in enumerate(q.split()))


def _suffix(title: str) -> str:
    m = re.search(r"\s[|\-–—]\s([^|\-–—]{2,40})$", title or "")
    return m.group(1).strip() if m else ""


def internal_links(snap: dict, url: str, pq: str | None, limit: int = 6) -> list[dict]:
    """Your other pages shown for related queries: good places to link from, with the primary query as anchor."""
    if not pq:
        return []
    want = set(topics._stem(t) for t in topics.key_terms(pq))
    seen, out = set(), []
    me = opp.path_of(url)
    for r in sorted(snap.get("page_queries") or [], key=lambda r: -r["impressions"]):
        if opp.path_of(r["page"]) == me or r["page"] in seen:
            continue
        qt = set(topics._stem(t) for t in topics.key_terms(r["query"]))
        if want and len(want & qt) / len(want) >= 0.5:
            seen.add(r["page"])
            out.append({"from": r["page"], "because": r["query"], "impressions": r["impressions"], "anchor": pq})
            if len(out) >= limit:
                break
    return out


def build(url: str, snap: dict | None = None, competitors: list[str] | None = None, visibility_runs: list[dict] | None = None,
          use_serp: bool = True, primary_query: str | None = None, llm: bool = False, model: str | None = None,
          ga4: dict | None = None, max_competitors: int = 6, progress=None) -> dict:
    say = progress or (lambda *a: None)
    http = Http()
    say("fetching page")
    f = http.browser_get(url)
    if not f.ok:
        return {"url": url, "error": f.error or f"HTTP {f.status}"}
    sig = parse(f.final_url, f.text)
    d = topics.doc(f.final_url, f.text)
    snap = snap or {}
    queries = opp.queries_for(snap, url)
    pages = {opp.path_of(p["page"]): p for p in snap.get("pages") or []}
    row = pages.get(opp.path_of(url), {})
    curve = opp.ctr_curve(snap.get("page_queries") or snap.get("queries") or []) if snap else None

    if not primary_query and queries:
        band = [q for q in queries if q.get("position") and 4.5 <= q["position"] <= 20]
        pick = max(band, key=lambda q: opp.expected_ctr(curve, 3) * q["impressions"] - q["clicks"]) if band else queries[0]
        primary_query = pick["query"]
    pq_row = next((q for q in queries if q["query"] == primary_query), {})

    # competitor pages
    sources, notes = [], []
    urls = list(competitors or [])
    if urls:
        sources.append("given")
    if len(urls) < max_competitors and visibility_runs:
        more = topics.from_visibility(visibility_runs, url, [primary_query] + [q["query"] for q in queries[:5]] if primary_query else None,
                                      max_competitors - len(urls))
        if more:
            sources.append("ai_citations")
            urls += [u for u in more if u not in urls]
    if len(urls) < 3 and use_serp and primary_query:
        more, src = topics.from_serp(primary_query, url, max_competitors - len(urls))
        if src and src.startswith("SERP lookup failed"):
            notes.append(src)
        elif src:
            sources.append(src)
            urls += [u for u in more if u not in urls]
    comps, errs = [], []
    if urls:
        say(f"fetching {len(urls)} competitor pages")
        comps, errs = topics.fetch_docs(urls[:max_competitors])
    if not comps:
        notes.append("No competitor pages to compare against: topic coverage isn't scored. Pass --competitor URLs, "
                     "saved visibility runs (--visibility) or set SERPAPI_KEY / BRAVE_SEARCH_API_KEY.")
    gap = topics.gap(d, comps, queries[:25] if queries else None)

    gsc_ctx = {"primary_query": primary_query, "queries": queries[:20], "position": row.get("position"),
               "ctr": row.get("ctr"), "impressions": row.get("impressions"), "clicks": row.get("clicks")} if (queries or primary_query) else None
    sc = page_score.score(sig, d, gsc_ctx, gap if comps else None,
                          {"status": f.status, "elapsed_ms": f.elapsed_ms, "final_url": f.final_url}, curve)

    # outline: keep what's there, add what's missing
    existing = [t for l, t in d["headings"] if l == 2]
    add = []
    for s in (gap.get("missing_subtopics") or [])[:8]:
        add.append({"h2": s["subtopic"], "why": f"covered by {s['competitors']} competing page(s)", "source": s["urls"][:2]})
    for q in (gap.get("uncovered_queries") or [])[:6]:
        add.append({"h2": q["query"][:1].upper() + q["query"][1:], "why": f"Search Console: {q['impressions']} impressions, position {q['position']}", "source": []})
    questions = [q["query"] for q in queries if topics.QUESTION.search(q["query"])][:8]
    questions += [s["subtopic"] for s in (gap.get("missing_questions") or []) if s["subtopic"] not in questions][:4]

    title = sig.title or ""
    title_ok = primary_query and topics.covers(topics.stem_doc(title), topics.key_terms(primary_query), 0.75)[0]
    suffix = _suffix(title)
    title_draft = None
    if primary_query and not title_ok:
        title_draft = _title_case(primary_query) + (f" | {suffix}" if suffix else "")
    med = gap.get("competitor_words_median")
    target_words = None
    if med:
        target_words = [max(d["words"], int(med * 0.9)), max(d["words"], int(med * 1.15))]
    elif d["words"] < 600:
        target_words = [600, 1000]

    brief = {
        "url": url, "final_url": f.final_url, "created": dt.datetime.now().isoformat(timespec="seconds"),
        "target": {"primary_query": primary_query, "intent": intent_of(primary_query or ""),
                   "position": pq_row.get("position"), "impressions": pq_row.get("impressions"), "clicks": pq_row.get("clicks"),
                   "potential_clicks": round(max(0.0, opp.expected_ctr(curve, 3) * pq_row["impressions"] - pq_row["clicks"]))
                   if pq_row and curve else None,
                   "secondary": [{k: q.get(k) for k in ("query", "position", "impressions", "clicks")} for q in queries
                                 if q["query"] != primary_query][:12],
                   "page": {k: row.get(k) for k in ("clicks", "impressions", "ctr", "position")} if row else None,
                   "period": [snap.get("start"), snap.get("end")] if snap else None},
        "current": {"title": title, "title_length": len(title), "meta_description": sig.meta_description,
                    "h1": sig.h1, "words": d["words"], "h2s": existing, "schema": sig.schema_types,
                    "author": sig.author, "updated": sig.date_modified or sig.date_published},
        "page_score": sc,
        "topic_gap": {k: v for k, v in gap.items() if k != "competitors"},
        "competitors": gap.get("competitors", []), "competitor_sources": sources, "competitor_errors": errs,
        "recommendations": {
            "title": {"keep": bool(title_ok), "draft": title_draft,
                      "rules": ["Lead with the primary query or its words", "30-60 characters", "Say what makes this page the best answer"]},
            "meta_description": {"current_length": len(sig.meta_description or ""),
                                 "rules": ["120-155 characters", "Answer the query in the first sentence", "Give a reason to click"]},
            "opening": f"Answer \"{primary_query}\" directly in the first one or two sentences, then expand." if primary_query else None,
            "add_sections": add, "faq": questions, "phrases": [m["phrase"] for m in (gap.get("missing_phrases") or [])[:15]],
            "target_words": target_words, "internal_links": internal_links(snap, url, primary_query) if snap else [],
        },
        "ai_features": next(({"ai_impressions": p["impressions"], "ai_clicks": p["clicks"]} for p in (snap.get("generative_ai") or {}).get("pages") or []
                             if opp.path_of(p["page"]) == opp.path_of(url)), None),
        "ai_sessions": next((p for p in (ga4 or {}).get("ai_landing_pages") or [] if p["page"] == opp.path_of(url)), None),
        "measure": {"how": "Note the date you publish the rewrite, wait 28 days, then run: geokit impact "
                           f"{url} --changed YYYY-MM-DD", "metrics": ["clicks", "impressions", "CTR", "position", "AI feature impressions"]},
        "notes": notes,
    }
    if llm:
        say("drafting with Claude")
        brief["draft"] = draft(brief, d, model)
    return brief


def draft(brief: dict, d: dict, model: str | None = None) -> dict:
    from . import claude
    t, r = brief["target"], brief["recommendations"]
    prompt = (
        "You are an SEO and GEO editor. Using only the brief and the current page below, draft: 3 title options "
        "(30-60 characters, leading with the primary query), 2 meta descriptions (120-155 characters), an H1, an "
        "answer-first opening paragraph (40-70 words) that answers the primary query directly, an outline of H2 "
        "sections with 2-4 bullet points each (keep the page's useful existing sections, add the missing ones), and "
        "4-6 FAQs with an outline of each answer. Never invent facts, prices, numbers or claims: where one is needed, "
        "write [fact needed: ...]. British English.\n\n"
        f"Primary query: {t['primary_query']} (intent: {t['intent']})\n"
        f"Other queries: {', '.join(q['query'] for q in t['secondary'][:10])}\n"
        f"Sections to add: {'; '.join(a['h2'] for a in r['add_sections'])}\n"
        f"Questions: {'; '.join(r['faq'])}\nPhrases competitors use: {', '.join(r['phrases'])}\n"
        f"Target length: {r['target_words']}\n\n<current_page title=\"{brief['current']['title']}\">\n{d['text'][:12000]}\n</current_page>"
    )
    kw = {"model": model} if model else {}
    try:
        out = claude.judge_json(prompt, LLM_SCHEMA, effort="medium", **kw)
        out["model"] = model or claude.DEFAULT_MODEL
        return out
    except Exception as e:  # noqa: BLE001 - the free brief is still useful without the draft
        return {"error": f"{type(e).__name__}: {e}"}


def to_markdown(b: dict) -> str:
    if b.get("error"):
        return f"# Rewrite brief: {b['url']}\n\nCouldn't fetch the page: {b['error']}\n"
    t, r, sc, cur = b["target"], b["recommendations"], b["page_score"], b["current"]
    L = [f"# Rewrite brief: {b['url']}", "",
         f"**Page score {sc['score']}/100 ({sc['grade']})**" + (f" · primary query **{t['primary_query']}**" if t["primary_query"] else ""), ""]
    if t["primary_query"]:
        L += ["## Target", "",
              f"- Primary query: **{t['primary_query']}** ({t['intent']}), position {t['position']}, "
              f"{t['impressions']} impressions, {t['clicks']} clicks" + (f", about {t['potential_clicks']} more clicks at position 3" if t.get("potential_clicks") else ""),
              ]
        if t["secondary"]:
            L.append("- Also shown for: " + "; ".join(f"{q['query']} (pos {q['position']}, {q['impressions']} impr.)" for q in t["secondary"][:8]))
        L.append("")
    L += ["## Fixes, biggest first", "", "| Points | Part | Problem | Fix |", "|---:|---|---|---|"]
    for x in sc["fixes"]:
        L.append(f"| {x['points']} | {x['part']} | {x['reason']} | {x['fix']} |")
    for x in sc["not_measured"]:
        L.append(f"| – | {x['part']} | Not measured | {x['how']} |")
    L += ["", "## Title and description", "", f"- Current title ({cur['title_length']} chars): {cur['title']}"]
    if r["title"]["draft"]:
        L.append(f"- Starting point: **{r['title']['draft']}**")
    L.append(f"- Current description ({r['meta_description']['current_length']} chars): {cur['meta_description'] or 'none'}")
    if r["opening"]:
        L += ["", "## Opening", "", r["opening"]]
    if r["add_sections"]:
        L += ["", "## Sections to add", ""] + [f"- **{a['h2']}**: {a['why']}" for a in r["add_sections"]]
    if r["faq"]:
        L += ["", "## Questions to answer", ""] + [f"- {q}" for q in r["faq"]]
    if r["phrases"]:
        L += ["", "## Phrases competing pages share that this page doesn't use", "", ", ".join(r["phrases"])]
    if r["target_words"]:
        L += ["", f"**Length:** {cur['words']} words now; aim for {r['target_words'][0]}-{r['target_words'][1]}."]
    if r["internal_links"]:
        L += ["", "## Internal links to add", ""] + [f"- From {x['from']} (shown for \"{x['because']}\") with anchor \"{x['anchor']}\"" for x in r["internal_links"]]
    if b.get("competitors"):
        L += ["", "## Compared with", ""] + [f"- {c['url']} ({c['words']} words)" for c in b["competitors"]]
    dr = b.get("draft")
    if dr and not dr.get("error"):
        L += ["", "## Draft (Claude, check every line)", "", "Titles:"] + [f"- {x}" for x in dr["titles"]]
        L += ["", "Descriptions:"] + [f"- {x}" for x in dr["meta_descriptions"]]
        L += ["", f"H1: {dr['h1']}", "", dr["opening_paragraph"], ""]
        for s in dr["outline"]:
            L += [f"### {s['h2']}"] + [f"- {p}" for p in s["points"]] + [""]
        L += ["FAQs:"] + [f"- **{q['question']}** {q['answer_outline']}" for q in dr["faqs"]]
    L += ["", "## Measure", "", b["measure"]["how"]]
    for n in b.get("notes") or []:
        L += ["", f"_Note: {n}_"]
    return "\n".join(L) + "\n"
