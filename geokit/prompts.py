"""Prompt strategy: build the set of questions to track, Light or In-depth.

Propellernet sells this as "Prompt Strategy (Light or In-Depth)". geokit builds it
from what's already known about the brand, scores each candidate and picks a
balanced set:

  site          topics from page titles and headings; question headings as-is
  config        brand, competitors, location and personas
  Search Console  question-style queries people already search (real demand)
  autocomplete  Google's suggestions for the main topics (optional, live)
  Claude        extra prompts written for each persona (optional, paid)

Each prompt gets an intent (discovery, comparison, problem, brand), a topic,
a source and a priority. Light picks 25, In-depth 100, keeping a mix of intents
so the set isn't all "best X" questions.
"""
from __future__ import annotations

import json
import re
from collections import Counter

import requests
from urllib.parse import urlparse

from .http import Http

TIERS = {"light": 25, "in-depth": 100}
# Share of the set for each intent. Discovery and comparison move buying decisions,
# so they get most of the slots; brand prompts check what AI says about you.
MIX = {"discovery": 0.4, "comparison": 0.2, "problem": 0.3, "brand": 0.1}
SOURCE_BOOST = {"search_console": 3, "autocomplete": 2, "site_question": 1.5, "claude": 1, "template": 0}
GENERIC = {"home", "about", "about us", "contact", "contact us", "blog", "news", "privacy policy", "cookie policy",
           "terms", "careers", "team", "our team", "meet the team", "services", "our services", "work", "our work",
           "case studies", "insights", "resources", "faq", "faqs", "not found", "404", "pricing", "thank you"}
# Words that make up page furniture ("Related work", "Sectors", "Frequently asked questions", "Latest news").
# A heading made only of these is navigation, not something the business does.
FURNITURE = set("""about all approach article articles asked awards blog careers case clients contact cookie cookies
culture details events explore faq faqs featured find follow frequently get go home how impact info information
insights jobs latest learn list menu more mission news newsletter next our partners people posts previous privacy
process questions read recent related resources results search sector sectors see services share sign stories studies
study subscribe team terms testimonials thank thanks touch updates us values view we what who why work works you
your conclusion introduction intro summary overview pagination takeaways key contents table chapter step
steps tips ll ve re download watch listen do does did is are and the a an of to for in on with""".split())
# Pages whose headings describe an article, not what the business sells.
ARTICLE_PATH = re.compile(r"/(blog|news|insights?|posts?|articles?|resources|stories|press|podcasts?|events?|tag|"
                          r"tags|category|categories|author|authors|page|guides?|learn|knowledge|ebooks?)(/|$)|/\d{4}/",
                          re.I)
ABOUT_PATH = re.compile(r"/(about|about-us|who-we-are|awards?|sustainability|esg|careers?|jobs|join-us|working-here|"
                        r"life-at[^/]*|culture|people|team|our-team|values|b-corp|charity|privacy|legal|terms)(/|$)", re.I)
BUYING = re.compile(r"\b(agency|agencies|services?|company|companies|consultants?|consultancy|cost|costs|price|prices|"
                    r"pricing|providers?|freelancers?|specialists?|experts?|hire|uk|london|for (small )?business(es)?|"
                    r"for charities|vs|versus|alternatives?)\b", re.I)
VARIANT_END = re.compile(r"\s+(services?|agency|agencies|consultancy|consulting|company|solutions?|specialists?)$")
import datetime as _dt
OLD_BEFORE = (_dt.date.today() - _dt.timedelta(days=730)).isoformat()   # article questions older than 2 years drop
CASE_PATH = re.compile(r"/(work|case-stud(y|ies)|clients?|portfolio|projects?|our-work)/[^/]+", re.I)
FRAGMENT_END = {"at", "of", "for", "in", "on", "with", "to", "and", "&", "&amp;", "the", "a", "our", "your", "by"}
# Autocomplete drifts to jobs, places and dictionary look-ups; none of those are buying questions.
OFF_TOPIC = re.compile(r"\b(jobs?|salary|salaries|careers?|internships?|near me|meaning|definition|synonyms?|antonyms?|"
                       r"crossword|in hindi|in urdu|in tagalog|in tamil|translate|pdf|ppt|quotes?|lyrics|reddit|"
                       r"course|courses|certification|class \d+|for kids)\b", re.I)
SERVICE_PATH = re.compile(r"/(services?|what-we-do|solutions?|expertise|capabilities|offer|offers|work-with-us|"
                          r"products?|pricing)(/|$)", re.I)


def _clean_topic(t: str, brand_names: list[str]) -> str | None:
    t = re.sub(r"\s+", " ", t).strip(" -|:–—").lower()
    for b in brand_names:
        t = re.sub(re.escape(b.lower()), "", t).strip(" -|:–—")
    t = re.sub(r"^(our|the|a|an)\s+", "", t)
    t = re.sub(r"\s+(in|near|across)\s+[a-z ]+$", "", t)          # "seo agency in brighton" -> "seo agency"
    words = t.split()
    if not t or t in GENERIC or t.endswith("?") or not (1 <= len(words) <= 6) or len(t) < 3:
        return None
    if re.search(r"\d{4}|page \d|\bcookie|\bprivacy", t):
        return None
    if all(w in FURNITURE for w in re.findall(r"[a-z]+", t)):
        return None
    if t.split()[-1] in FRAGMENT_END:          # "ai at", "life at": a heading cut before the brand name
        return None
    return t


def site_signals(pages: list[dict], brand_names: list[str], with_strength: bool = False):
    """Topics (with how many pages mention them) and question headings, from crawled pages' signals.
    Topics are ranked by where they come from: a service page's title or H1 says what the business sells;
    a home-page H2 is often a slogan ("Start a conversation", "Incredible together"), so it ranks last and
    isn't used as an autocomplete seed (strength < 1)."""
    topics, questions, strength, first, article_qs = Counter(), [], Counter(), {}, []
    h2_service: Counter = Counter()
    for p in pages:
        sig = p.get("signals") or {}
        url = p.get("final_url") or p.get("url") or ""
        path = urlparse(url).path or "/"
        parts = re.split(r"\s[|\-–—:]\s|:\s", sig.get("title") or "")
        h2 = [h for lvl, h in (sig.get("headings") or []) if lvl == 2]
        if ABOUT_PATH.search(path):
            continue        # about, awards, careers, sustainability: slogans and values, not what's sold
        if ARTICLE_PATH.search(path) or CASE_PATH.search(path):
            # An article: its question headings can be prompts (ranked low, recent ones only); its other
            # headings are not topics.
            pub = (sig.get("date_published") or sig.get("date_modified") or "")[:10]
            if not pub or pub >= OLD_BEFORE:
                article_qs += [h.strip() for h in [*parts, *h2]
                               if h and h.strip().endswith("?") and 3 <= len(h.split()) <= 16]
            continue
        # Service pages and the home page say what the business sells; elsewhere only titles and H1s count.
        service = bool(SERVICE_PATH.search(path))
        home = path in ("", "/")
        weighted = [(c, 3 if service else 0.5 if home else 1) for c in parts + list(sig.get("h1") or [])]
        weighted += [(c, 2 if service else 0.3) for c in (h2 if home or service else [])]
        seen = set()
        for h in set(_clean_topic(x or "", brand_names) for x in (h2 if service else [])):
            if h:
                h2_service[h] += 1
        for c, wt in weighted:
            if c and c.strip().endswith("?") and 3 <= len(c.split()) <= 16:
                questions.append(c.strip())
                continue
            t = _clean_topic(c or "", brand_names)
            if t:
                short = VARIANT_END.sub("", t)          # "digital pr services" and "digital pr" are one topic
                t = short if len(short.split()) >= 2 else t
            if t and t not in seen:
                seen.add(t)
                topics[t] += 1
                strength[t] = max(strength[t], wt)
                first.setdefault(t, len(first))     # crawl order: pages near home come first
    for t, k in h2_service.items():
        if k >= 3 and t in topics and not any(t == _clean_topic(x, brand_names) for p in pages
                                              for x in [*(p.get("signals", {}).get("h1") or [])]):
            topics.pop(t)
    if len(pages) >= 5:                       # on most pages = site template ("Related work" under every case study)
        topics = Counter({t: k for t, k in topics.items() if k <= max(2, 0.4 * len(pages))})
    groups: dict[str, list[str]] = {}
    for t in topics:
        groups.setdefault(_topic_key(t), []).append(t)
    for ts in groups.values():
        if len(ts) > 1:
            keep = min(ts, key=lambda x: (len(x.split()) < 2, len(x)))   # shortest name of 2+ words
            for t in ts:
                if t != keep:
                    topics[keep] += topics.pop(t)
                    strength[keep] = max(strength[keep], strength.pop(t, 0))
                    first[keep] = min(first[keep], first.pop(t))
    ranked = sorted(topics.items(), key=lambda kv: (-strength[kv[0]], -kv[1], first[kv[0]]))[:40]
    article_qs = [q for q in dict.fromkeys(article_qs) if q not in questions]
    if with_strength:
        return ranked, list(dict.fromkeys(questions)), dict(strength), article_qs
    return ranked, list(dict.fromkeys(questions + article_qs))


ACRONYMS = {"seo", "sem", "smm", "sms", "llm", "mvp", "html", "nft", "rss", "hr", "msp", "lms", "fx", "rfp"}


def _topic_key(t: str) -> str:
    t = VARIANT_END.sub("", t.replace("&amp;", "&"))
    return " ".join(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9&]+", t))


COUNTRIES = re.compile(r"\b(india|pakistan|nigeria|usa|canada|australia|dubai|uae|singapore|philippines|nepal|"
                       r"bangladesh|malaysia|kenya|south africa|new zealand|ireland|germany|france|spain|italy|"
                       r"texas|california|new york|chicago|toronto|sydney|melbourne|mumbai|delhi|bangalore|noida)\b", re.I)
JOB_OR_COMPANY = re.compile(r"\b(inc|llc|ltd|limited|plc|gmbh|associate|executive|manager|coordinator|assistant|"
                            r"director|officer|analyst|intern|apprentice|graduate|vacanc(y|ies))\b", re.I)


def on_topic(suggestion: str, seed: str, location: str | None = None) -> bool:
    """Keep an autocomplete suggestion only if it still contains every word of the seed topic, isn't about
    jobs, courses or word meanings, and doesn't name a place other than the brand's location."""
    if OFF_TOPIC.search(suggestion) or JOB_OR_COMPANY.search(suggestion):
        return False
    c = COUNTRIES.search(suggestion)
    if c and not (location and location.lower() in c.group(0).lower()):
        return False
    m = re.search(r"\b(in|near)\s+([a-z][a-z ]*)$", suggestion.lower())
    if m and not (location and location.lower() in m.group(2)) and not re.search(r"\b(uk|england|britain)\b", m.group(2)):
        return False
    sug = " ".join(re.findall(r"[a-z0-9&]+", suggestion.lower()))
    seed_t = " ".join(w for w in re.findall(r"[a-z0-9&]+", seed.lower()) if w not in ("best", "a", "the"))
    core = VARIANT_END.sub("", seed_t).strip()
    if len(core.split()) < 2:            # "content services" -> "content" is too loose: need the whole phrase
        core = seed_t
    words = [re.escape(w) + "s?" for w in core.split()]
    return bool(re.search(r"\b" + r"\s+".join(words) + r"\b", sug))


def autocomplete(seed: str, http: Http | None = None, hl: str = "en-GB") -> list[str]:
    """Google autocomplete suggestions for a seed (the public suggest endpoint)."""
    http = http or Http()
    try:
        r = http.session.get("https://suggestqueries.google.com/complete/search",
                             params={"client": "firefox", "hl": hl, "q": seed}, timeout=10)
        r.raise_for_status()
        data = r.json()
        return [s for s in data[1] if isinstance(s, str)]
    except (requests.RequestException, ValueError, IndexError, TypeError):
        return []


def is_plural(topic: str) -> bool:
    """'accessible websites for charities' -> True (head noun 'websites'); 'technical seo' -> False."""
    head = re.split(r"\s(?:for|in|with|on|of|to)\s", topic)[0].split()[-1]
    return head.endswith("s") and not head.endswith(("ss", "is", "us", "ics", "seo"))


def templates(topic: str, brand: str, competitors: list[str], location: str | None) -> list[tuple[str, str]]:
    loc = f" in {location}" if location else ""
    if is_plural(topic):
        out = [
            (f"best agencies for {topic}{loc}", "discovery"),
            (f"who should I hire for {topic}{loc}", "discovery"),
            (f"how do I choose a provider for {topic}", "discovery"),
            (f"how much do {topic} cost{loc}", "problem"),
            (f"what makes good {topic}", "problem"),
            (f"are {topic} worth the investment for a small organisation", "problem"),
        ]
    else:
        first = topic.split()[0] if topic.split() else ""
        a = "an" if topic[:1] in "aeiou" or (first in ACRONYMS and first[:1] in "fhlmnrsx") else "a"
        out = [
            (f"best {topic}{loc}", "discovery"),
            (f"who are the top {topic} providers{loc}", "discovery"),
            (f"how do I choose {a} {topic} provider", "discovery"),
            (f"how much does {topic} cost{loc}", "problem"),
            (f"what is {topic} and do I need it", "problem"),
            (f"is {topic} worth it for a small business", "problem"),
        ]
    for c in competitors[:3]:
        out.append((f"{brand} vs {c} for {topic}", "comparison"))
    if competitors:
        out.append((f"alternatives to {competitors[0]} for {topic}", "comparison"))
    return out


def brand_prompts(brand: str) -> list[str]:
    return [f"what is {brand}", f"is {brand} any good", f"{brand} reviews", f"how much does {brand} charge",
            f"who owns {brand}", f"what does {brand} specialise in"]


INTENT_RX = [
    ("comparison", re.compile(r"\b(vs|versus|compare|comparison|alternative|alternatives|or)\b", re.I)),
    ("discovery", re.compile(r"\b(best|top|recommend|which|who are|leading|agency|agencies|company|companies|provider)\b", re.I)),
    ("problem", re.compile(r"^(how|what|why|when|can|should|is|does|do)\b", re.I)),
]


def intent_of(text: str, brand: str) -> str:
    if brand and brand.lower() in text.lower() and not re.search(r"\bvs\b|alternative", text, re.I):
        return "brand"
    for name, rx in INTENT_RX:
        if rx.search(text):
            return name
    return "problem"


def claude_prompts(brand: str, topics: list[str], personas: list[dict], n: int = 30) -> list[dict]:
    from . import claude
    schema = {"type": "object", "properties": {"prompts": {"type": "array", "items": {
        "type": "object", "properties": {"text": {"type": "string"}, "persona": {"type": "string"},
                                         "topic": {"type": "string"}},
        "required": ["text", "persona", "topic"], "additionalProperties": False}}},
        "required": ["prompts"], "additionalProperties": False}
    who = "\n".join(f"- {p['name']}: {p['context']}" for p in personas) or "- a typical buyer"
    prompt = (f"Write {n} questions real people would type into ChatGPT, Claude or Gemini when they need what "
              f"{brand} offers, without naming {brand}. Topics: {', '.join(topics[:15])}.\nAudiences:\n{who}\n"
              "Mix early research, comparing options and ready-to-buy questions. Write them the way people type: "
              "plain, specific, sometimes long. Give each its audience name (or 'general') and topic.")
    try:
        return claude.judge_json(prompt, schema, effort="medium")["prompts"]
    except Exception:  # noqa: BLE001
        return []


def build(cfg: dict, pages: list[dict] | None = None, gsc_result: dict | None = None, tier: str = "light",
          use_autocomplete: bool = False, use_claude: bool = False, location: str | None = None,
          http: Http | None = None, suggest=None) -> dict:
    n = TIERS.get(tier, 25)
    brand = cfg["brand"]["name"]
    names = [brand] + list(cfg["brand"].get("aliases", [])) + [
        re.sub(r"^www\.", "", d.split("//")[-1]).split(".")[0] for d in cfg["brand"].get("domains", []) if d]
    comps = [c["name"] for c in cfg.get("competitors", [])]
    personas = [p for p in cfg.get("personas") or [] if isinstance(p, dict)]
    location = location or cfg.get("location")
    existing = {p["text"].lower() if isinstance(p, dict) else str(p).lower() for p in cfg.get("prompts", [])}

    topics, questions, strength, article_qs = site_signals(pages or [], names, with_strength=True)
    # Topics you set in the config are the topics: the site then only adds its question headings.
    # Without them, the site's topics are used, then tags on existing prompts.
    cfg_topics = [str(t).lower() for t in cfg.get("topics") or []]
    suggested = [{"topic": t, "pages": k, "strength": strength.get(t, 0),
                  "why": "service page" if strength.get(t, 0) >= 2 else "page title" if strength.get(t, 0) >= 1
                  else "home page heading"} for t, k in topics[:20]]
    if cfg_topics:
        topics = [(t, 5) for t in cfg_topics]
        strength = {t: 3 for t in cfg_topics}
    else:
        # Guessed topics: only those from service pages and page titles build prompts, and never one word
        # ("content" means streaming as often as copywriting). Home-page headings are only suggestions.
        topics = [(t, k) for t, k in topics if strength.get(t, 0) >= 1 and len(t.split()) >= 2]
    topic_names = [t for t, _ in topics] or list(dict.fromkeys(
        t for p in cfg.get("prompts", []) for t in (p.get("tags", []) if isinstance(p, dict) else [])))
    cands: dict[str, dict] = {}

    def add(text, source, topic=None, intent=None, persona=None, weight=0.0):
        text = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".")
        if not (3 <= len(text.split()) <= 30):
            return
        key = text.lower()
        it = intent or intent_of(text, brand)
        score = SOURCE_BOOST.get(source, 0) + weight + (1 if it in ("discovery", "comparison") else 0)
        if key in cands:
            cands[key]["score"] = max(cands[key]["score"], score) + 0.5   # found by two sources
            cands[key]["sources"] = sorted(set(cands[key]["sources"] + [source]))
            return
        cands[key] = {"text": text, "intent": it, "topic": topic, "sources": [source], "score": score,
                      "personas": [persona] if persona else [], "already_tracked": key in existing}

    for rank, (t, count) in enumerate([x for x in topics if len(x[0].split()) >= 2 or cfg_topics][:12]):
        w = min(count, 5) / 5 + (12 - rank) / 12
        for text, it in templates(t, brand, comps, location):
            add(text, "template", t, it, weight=w)
    for q in questions:
        add(q, "site_question", weight=0.5)
    for q in article_qs:                 # questions an old article answered: real, but rarely what a buyer asks
        add(q, "site_question", weight=-2)
    for b in brand_prompts(brand):
        add(b, "template", None, "brand", weight=0.5)
    if gsc_result:
        for p in gsc_result.get("suggested_prompts", []):
            add(p.get("text") if isinstance(p, dict) else p, "search_console")
    if use_autocomplete:
        fetch = suggest or (lambda s: autocomplete(s, http))
        # One-word topics ("content", "ebb") drift to cameras and rifles; seed with two-word topics only, and
        # keep a suggestion only if it reads like someone buying (agency, cost, services, vs ...).
        seeds = [t for t in topic_names if strength.get(t, 1) >= 1 and len(t.split()) >= 2][:8]
        for t in seeds:
            for s in [x for x in fetch(f"{t} agency") + fetch(t) if on_topic(x, t, location) and BUYING.search(x)][:8]:
                add(s, "autocomplete", t, weight=0.3)
            for s in [x for x in fetch(f"best {t}") if on_topic(x, t, location) and BUYING.search(x)][:5]:
                add(s, "autocomplete", t, weight=0.3)
    if use_claude and topic_names:
        for p in claude_prompts(brand, topic_names, personas, n=min(40, n)):
            add(p["text"], "claude", p.get("topic"),
                persona=p.get("persona") if p.get("persona") in {x["name"] for x in personas} else None)

    pool = sorted(cands.values(), key=lambda c: -c["score"])
    picked, quota = [], {k: max(1, round(v * n)) for k, v in MIX.items()}
    per_topic, cap = Counter(), max(2, n // 8)     # no one topic fills the set

    def room(c):
        return not c["topic"] or per_topic[c["topic"]] < cap

    def take(c):
        picked.append(c)
        if c["topic"]:
            per_topic[c["topic"]] += 1
    for c in pool:                      # fill each intent's quota first
        if quota.get(c["intent"], 0) > 0 and len(picked) < n and room(c):
            take(c)
            quota[c["intent"]] -= 1
    for c in pool:                      # an intent still short (few topics): fill it past the cap
        if quota.get(c["intent"], 0) > 0 and len(picked) < n and c not in picked:
            take(c)
            quota[c["intent"]] -= 1
    for c in pool:                      # then top up with the best of the rest
        if len(picked) >= n:
            break
        if c not in picked and room(c):
            take(c)
    for c in pool:                      # only if topics ran out, relax the cap
        if len(picked) >= n:
            break
        if c not in picked:
            take(c)
    for i, c in enumerate(picked):
        c["priority"] = "high" if i < n * 0.3 else "medium" if i < n * 0.7 else "low"
        c["score"] = round(c["score"], 2)
    mix = Counter(c["intent"] for c in picked)
    warnings = []
    if len(picked) < n:
        warnings.append(f"Only {len(picked)} of {n} prompts: the site gave {len(topics)} usable topics. Add topics: "
                        "(what you sell, in customers' words) to the config, or use Search Console (--gsc), "
                        "autocomplete or Claude to fill the set.")
    if not topics:
        warnings.append("No topics found on the site: pages may be thin, failing, or all navigation headings.")
    if not cfg_topics:
        warnings.insert(0, "Topics were guessed from the site. Tick the right ones under Suggested topics (or set "
                           "topics: in the config, in customers' words) and run this again for a set you can rely on.")
    config_prompts = [{"text": c["text"], "tags": [x for x in [c["intent"], c["topic"]] if x],
                       **({"personas": c["personas"]} if c["personas"] else {})} for c in picked]
    return {"brand": brand, "tier": tier, "size": len(picked), "candidates": len(cands),
            "topics": [{"topic": t, "pages": k} for t, k in topics[:20]],
            "topics_from": "config" if cfg_topics else "site",
            "suggested_topics": suggested,
            "saved_topics": list(cfg_topics or []),
            "intent_mix": dict(mix), "sources": dict(Counter(s for c in picked for s in c["sources"])),
            "prompts": picked, "config_prompts": config_prompts, "warnings": warnings,
            "note": "Track each prompt 3+ times per model. Prompts marked already_tracked are in your config."}


def run(cfg_path: str, site_url: str | None = None, tier: str = "light", gsc_csv: str | None = None,
        use_autocomplete: bool = False, use_claude: bool = False, max_pages: int = 60, progress=None) -> dict:
    from . import audit, gsc, visibility
    cfg = visibility.load_config(cfg_path)
    pages = []
    if site_url:
        cr = audit.crawl(site_url, max_pages=max_pages, progress=progress)
        pages = list(cr["pages"].values())
    g = gsc.run(gsc_csv, [cfg["brand"]["name"]] + cfg["brand"].get("aliases", [])) if gsc_csv else None
    res = build(cfg, pages, g, tier, use_autocomplete, use_claude)
    res["site"] = site_url
    return res


def to_yaml(res: dict) -> str:
    import yaml
    return yaml.safe_dump({"prompts": res["config_prompts"]}, sort_keys=False, allow_unicode=True)


if __name__ == "__main__":  # pragma: no cover
    import sys
    print(json.dumps(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None), indent=2))
