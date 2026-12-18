"""One page score out of 100, where every lost point names the fix that wins it back.

Six parts, each with a fixed number of points:

    Query fit         25  primary query in the title, H1 and opening; other queries covered
    Topic coverage    20  phrases and subtopics the competing pages share
    Answer structure  20  answer-first opening, question headings, lists, tables, FAQ, depth
    Snippet           10  title and meta description length, CTR against the position's norm
    Trust             15  named author, dates, schema
    Technical         10  indexable, canonical, readable without JavaScript, response time

A part that can't be measured (no Search Console data, no competitor pages) is shown as
"not measured" and the score is rescaled over the parts that were, so the number never
rewards missing data. Every deduction has {points, reason, fix}, sorted by points.
"""
from __future__ import annotations

import re

from .topics import covers, covers_query, key_terms, stem_doc as tdoc

PARTS = {"query_fit": ("Query fit", 25), "topic_coverage": ("Topic coverage", 20),
         "structure": ("Answer structure", 20), "snippet": ("Snippet", 10), "trust": ("Trust", 15),
         "technical": ("Technical", 10)}


def _first_words(text: str, n: int = 100) -> str:
    return " ".join(text.split()[:n])


def score(sig, d: dict, gsc: dict | None = None, gap: dict | None = None, fetch: dict | None = None,
          curve: dict | None = None) -> dict:
    """sig: page.PageSignals; d: topics.doc(); gsc: {primary_query, queries[], position, ctr};
    gap: topics.gap(); fetch: {status, elapsed_ms, final_url}."""
    parts: dict[str, dict] = {}

    def part(key):
        name, pts = PARTS[key]
        parts[key] = {"name": name, "max": pts, "got": float(pts), "measured": True, "deductions": []}
        return parts[key]

    def lose(p, points, reason, fix):
        points = round(min(points, p["got"]), 1)
        if points <= 0:
            return
        p["got"] -= points
        p["deductions"].append({"points": points, "part": p["name"], "reason": reason, "fix": fix})

    title = sig.title or ""
    h1 = " ".join(sig.h1)
    opening = _first_words(d["text"], 100)

    # ---- query fit ----
    p = part("query_fit")
    pq = (gsc or {}).get("primary_query")
    if not pq:
        p["measured"] = False
    else:
        terms = key_terms(pq)
        if not covers(tdoc(title), terms, 0.75)[0]:
            lose(p, 7, f"The title doesn't contain the main query \"{pq}\".",
                 f"Put \"{pq}\" (or its words) near the start of the title.")
        if not covers(tdoc(h1), terms, 0.75)[0]:
            lose(p, 5, f"The H1 doesn't contain \"{pq}\".", f"Rewrite the H1 around \"{pq}\".")
        if not covers(tdoc(opening), terms, 0.75)[0]:
            lose(p, 5, "The first 100 words don't answer the main query.",
                 f"Open with a one- or two-sentence direct answer to \"{pq}\", then go deeper.")
        qs = [q for q in (gsc or {}).get("queries") or [] if q.get("query") != pq][:15]
        if qs:
            missing = [q for q in qs if not covers_query(d, q["query"])[0]]
            if missing:
                share = len(missing) / len(qs)
                lose(p, round(8 * share, 1), f"{len(missing)} of {len(qs)} other queries this page is shown for aren't covered in the copy.",
                     "Add a section or sentence for each: " + "; ".join(f"\"{q['query']}\"" for q in missing[:5]) + ".")

    # ---- topic coverage ----
    p = part("topic_coverage")
    cov = (gap or {}).get("phrase_coverage")
    if cov is None:
        p["measured"] = False
    else:
        lose(p, round(12 * (1 - cov), 1), f"The page uses {cov:.0%} of the phrases most competing pages share.",
             "Work in the missing phrases where they're true for you: " +
             ", ".join(m["phrase"] for m in (gap.get("missing_phrases") or [])[:8]) + ".")
        subs = gap.get("missing_subtopics") or []
        n = len(gap.get("competitors") or [])
        big = [s for s in subs if s["competitors"] >= max(2, n // 2)]
        if big:
            lose(p, min(8, 2 * len(big)), f"{len(big)} subtopics that most competing pages cover are missing.",
                 "Add sections for: " + "; ".join(s["subtopic"] for s in big[:5]) + ".")

    # ---- answer structure ----
    p = part("structure")
    if not pq and len(opening.split()) < 40:  # with a query, the opening is charged under query fit
        lose(p, 4, "The page has no clear opening paragraph.", "Start with a short paragraph that answers the page's main question.")
    if sig.question_headings < 3:
        lose(p, 4, f"Only {sig.question_headings} question-style subheadings.",
             "Turn 3 or more subheadings into the questions people search for, each answered in its first sentence.")
    if sig.lists < 1:
        lose(p, 3, "No lists.", "Use a numbered list for steps and a bulleted list for options or features.")
    if sig.tables < 1:
        lose(p, 2, "No table.", "Add a table for comparisons, prices or specs: AI answers lift these whole.")
    if not sig.faq_like:
        lose(p, 2, "No FAQ block.", "Add 4 to 6 FAQs drawn from the question queries in Search Console.")
    if not any(l == 2 for l, _ in sig.headings):
        lose(p, 2, "No H2 subheadings.", "Break the copy into H2 sections, one per subtopic.")
    med = (gap or {}).get("competitor_words_median")
    if med and d["words"] < 0.6 * med:
        lose(p, 3, f"{d['words']} words against a competitor median of {med}.",
             f"Expand to around {int(med * 0.9)}-{int(med * 1.1)} words by covering the missing subtopics, not padding.")
    elif d["words"] < 300:
        lose(p, 3, f"Only {d['words']} words.", "Expand the page to answer the query fully (300 words or more).")

    # ---- snippet ----
    p = part("snippet")
    tl = len(title)
    if not title:
        lose(p, 4, "No title.", "Write a title of 30 to 60 characters that leads with the main query.")
    elif tl > 62 or tl < 25:
        lose(p, 2, f"Title is {tl} characters.", "Keep the title between about 30 and 60 characters so it isn't cut off.")
    md = sig.meta_description or ""
    if not md:
        lose(p, 3, "No meta description.", "Write a 120-155 character description that answers the query and gives a reason to click.")
    elif not 70 <= len(md) <= 165:
        lose(p, 1, f"Meta description is {len(md)} characters.", "Aim for 120-155 characters.")
    pos, ctr = (gsc or {}).get("position"), (gsc or {}).get("ctr")
    if curve and pos is not None and ctr is not None and (gsc or {}).get("impressions", 0) >= 100:
        from .opportunities import expected_ctr
        exp = expected_ctr(curve, pos)
        if exp and ctr < 0.7 * exp:
            lose(p, 3, f"CTR is {ctr:.1%} at position {pos:.1f}, where this site usually gets {exp:.1%}.",
                 "Rewrite the title and description to match the searcher's intent; test it with `geokit impact` after 4 weeks.")

    # ---- trust ----
    p = part("trust")
    if not sig.author:
        lose(p, 5, "No named author.", "Add a visible author with a short bio and link, and author in the Article schema.")
    if not (sig.date_published or sig.date_modified):
        lose(p, 4, "No published or updated date in schema.", "Show an updated date on the page and add dateModified to the schema.")
    types = set(sig.schema_types)
    if not types:
        lose(p, 4, "No structured data.", "Add Article (or Service/Product) plus Organization schema.")
    elif not types & {"Article", "BlogPosting", "NewsArticle", "Product", "Service", "FAQPage", "HowTo", "WebPage",
                      "LocalBusiness", "Organization", "Recipe", "Course", "Event"}:
        lose(p, 2, f"Schema types are only {', '.join(sorted(types))}.", "Add the schema type that matches the page.")
    if not re.search(r"\b(source|study|according|research|data|survey|report)\b", d["text"], re.I):
        lose(p, 2, "No sources or data cited in the copy.", "Back key claims with a named source, statistic or your own data.")

    # ---- technical ----
    p = part("technical")
    f = fetch or {}
    if f.get("status") and f["status"] != 200:
        lose(p, 10, f"The page answered HTTP {f['status']}.", "Make the URL return 200, or point links at the live URL.")
    if "noindex" in (sig.meta_robots or ""):
        lose(p, 10, "The page is noindex.", "Remove noindex if this page should rank.")
    if sig.canonical and f.get("final_url") and sig.canonical.rstrip("/") != f["final_url"].rstrip("/"):
        lose(p, 4, f"The canonical points elsewhere ({sig.canonical}).", "Make the canonical point at this URL, or rewrite the canonical page instead.")
    if sig.has_noscript_shell or sig.word_count < 100:
        lose(p, 4, "Most text needs JavaScript to show.", "Render the main copy in the HTML (server-side or static) so crawlers and AI bots can read it.")
    if f.get("elapsed_ms") and f["elapsed_ms"] > 1500:
        lose(p, 2, f"The server took {f['elapsed_ms']} ms to answer.", "Cache the page or speed up the server (aim for under 800 ms).")

    measured = [x for x in parts.values() if x["measured"]]
    total_max = sum(x["max"] for x in measured) or 1
    got = sum(max(0.0, x["got"]) for x in measured)
    final = round(100 * got / total_max)
    scale = 100 / total_max
    deductions = []
    for x in measured:
        x["got"] = round(max(0.0, x["got"]), 1)
        for dd in x["deductions"]:
            deductions.append({**dd, "points": round(dd["points"] * scale, 1)})
    deductions.sort(key=lambda x: -x["points"])
    not_measured = [{"part": x["name"], "points": x["max"],
                     "how": ("Connect Search Console (geokit google login) so the page's queries are known."
                             if k == "query_fit" else
                             "Give competitor URLs, saved visibility runs or a SERP API key to compare against.")}
                    for k, x in parts.items() if not x["measured"]]
    return {"score": final, "grade": "A" if final >= 85 else "B" if final >= 70 else "C" if final >= 55 else "D" if final >= 40 else "E",
            "parts": list(parts.values()), "fixes": deductions, "not_measured": not_measured,
            "lost_points": round(100 - final, 1)}
