"""Objectives: what a brand's site and its wider web presence should achieve, and whether they do.

An objective is a plain sentence ("Funders can see who we've worked with") with one or more tests that
would show it's true. Each test reads the newest scan that can answer it, so a result always comes with
its number, its date and the scan behind it. Only page tests fetch anything of their own.

In the brand config:

    objectives:
      - name: AI assistants recommend us for nature mapping
        area: web                       # site, or web for everything beyond it
        tests:
          - {type: mentioned, tag: mapping, min: 50}
          - {type: beats, competitor: Rivalco}
      - name: Funders can get in touch
        area: site
        tests:
          - {type: task, goal: Contact the studio, action: true}

A test that hasn't been run is never counted as a pass or a fail.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from . import insights, issues, outcomes
from .http import Http
from .visibility import _matches_domain, domain_of, entities, persona_list, prompt_personas

AREAS = {"site": "Your site", "web": "Your wider web presence"}
STATUSES = ("met", "partly", "not_met", "check", "untested")
FEW_ANSWERS = 10        # below this, one answer moves the number by more than 10 points

_PCT = {"kind": "number", "min": 1, "max": 100, "required": True}
_WHICH = [{"key": "tag", "label": "Only questions about (topic)", "kind": "tag"},
          {"key": "prompt", "label": "Or one question", "kind": "prompt"}]

# What can be tested. The dashboard builds its form from this, so a new test type needs no new screen.
TYPES: dict[str, dict] = {
    "task": {"label": "A visitor's AI agent can do a task", "area": "site", "scan": "magpie", "fields": [
        {"key": "goal", "label": "The task", "kind": "task", "required": True, "hint": "For example: Find the price of a workshop"},
        {"key": "expect", "label": "Words the right answer contains", "kind": "list", "hint": "Comma separated. Without them, a find task can only be Likely."},
        {"key": "action", "label": "It's something to do, not find (book, contact, buy)", "kind": "bool"}]},
    "page": {"label": "A page says something, or links to you", "area": "site", "scan": "objectives", "fields": [
        {"key": "url", "label": "Page address", "kind": "url", "required": True, "hint": "On your site, or anywhere else: a directory, a partner, an article"},
        {"key": "says", "label": "Words it must contain", "kind": "list", "hint": "Comma separated"},
        {"key": "links", "label": "It must link to your site", "kind": "bool"}]},
    "crawlers": {"label": "AI search tools can open the site", "area": "site", "scan": "ai_access", "fields": []},
    "score": {"label": "A geokit score is high enough", "area": "site", "scan": None, "fields": [
        {"key": "of", "label": "Score", "kind": "select", "required": True, "options": []},
        {"key": "min", "label": "At least (out of 100)", "default": 90, **_PCT}]},
    "mentioned": {"label": "AI answers mention you", "area": "web", "scan": "visibility", "fields": [
        {"key": "min", "label": "In at least this % of answers", "default": 50, **_PCT}, *_WHICH]},
    "cited": {"label": "AI answers link to your site", "area": "web", "scan": "visibility", "fields": [
        {"key": "min", "label": "In at least this % of answers", "default": 20, **_PCT}, *_WHICH]},
    "beats": {"label": "AI mentions you more than a competitor", "area": "web", "scan": "visibility", "fields": [
        {"key": "competitor", "label": "Competitor", "kind": "competitor", "required": True}, *_WHICH]},
    "known_for": {"label": "AI connects you with a theme", "area": "web", "scan": "visibility", "fields": [
        {"key": "words", "label": "Words that show it", "kind": "list", "required": True, "hint": "Comma separated. Any one counts, in the same sentence as your name."},
        {"key": "min", "label": "In at least this % of the answers that name you", "default": 50, **_PCT}, *_WHICH]},
    "accurate": {"label": "What AI says about you is right", "area": "web", "scan": "accuracy", "fields": [
        {"key": "min", "label": "At least this % of claims", "default": 90, **_PCT}]},
    "google_position": {"label": "Google ranks you for a search", "area": "web", "scan": "search_console", "fields": [
        {"key": "query", "label": "Search", "kind": "text", "required": True},
        {"key": "max", "label": "Average position no lower than", "kind": "number", "min": 1, "max": 100, "default": 10, "required": True}]},
    "google_clicks": {"label": "Google sends you visitors", "area": "web", "scan": "search_console", "fields": [
        {"key": "min", "label": "At least this many clicks every 28 days", "kind": "number", "min": 1, "max": 10_000_000, "default": 100, "required": True}]},
    "ai_visits": {"label": "AI assistants send you visitors", "area": "web", "scan": "referrals", "fields": [
        {"key": "min", "label": "At least this many visits every 28 days", "kind": "number", "min": 1, "max": 10_000_000, "default": 20, "required": True}]},
}

# Scores: name -> (label, saved result kind, where the number is)
SCORES = {
    "ai_access": ("AI crawler access", "ai_access", lambda d: d.get("score")),
    "health": ("Technical health", "audit", lambda d: (d.get("summary") or {}).get("health_score")),
    "checklist": ("GEO checklist", "checklist", lambda d: (d.get("summary") or {}).get("score")),
    "social": ("Social previews", "social", lambda d: (d.get("summary") or {}).get("score")),
}
TYPES["score"]["fields"][0]["options"] = [{"value": k, "label": v[0]} for k, v in SCORES.items()]

FREE = ("magpie", "ai_access", "audit", "checklist", "social")     # scans geokit can run itself, at no cost
PAID = ("visibility", "accuracy")                                  # these ask the AI models, through paid APIs
FIX = {
    "mentioned": "Answer these questions on your own pages, then get named on the sites AI already cites.",
    "cited": "Give AI a page worth linking to: one clear page per question, with the answer near the top.",
    "beats": "Read the answers that name them and not you, and see which sources they come from.",
    "known_for": "Say this plainly on your home and about pages, and in your profiles elsewhere. Use the same words each time.",
    "accurate": "Correct the pages behind the wrong claims, starting with your own.",
    "score": "Work through this scan's issues, most serious first.",
    "crawlers": "Allow these in robots.txt, and in your firewall or CDN's bot settings.",
    "google_position": "Improve the page that ranks for it: use Search & rewrites for a brief.",
    "google_clicks": "Start with the pages just off the top of Google, listed in Search & rewrites.",
    "ai_visits": "Raise how often AI answers link to you: more links come before more visits.",
}


# ---------------------------------------------------------------- reading the config

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "objective"


def _list(v) -> list[str]:
    v = v.split(",") if isinstance(v, str) else v if isinstance(v, list) else [] if v is None else [v]
    return [str(x).strip()[:200] for x in v if str(x).strip()][:20]


def clean(raw, cfg: dict | None = None) -> tuple[list[dict], list[str]]:
    """(objectives, problems). Drops what can't be tested and says why, so one typo doesn't lose the rest."""
    out, problems, ids = [], [], Counter()
    if raw and not isinstance(raw, list):
        return [], ["objectives: must be a list"]
    rivals = [str(c.get("name") if isinstance(c, dict) else c) for c in (cfg or {}).get("competitors") or []]
    for n, o in enumerate(raw or [], 1):
        o = {"name": o} if isinstance(o, str) else o
        if not isinstance(o, dict) or not str(o.get("name") or "").strip():
            problems.append(f"Objective {n} needs a name")
            continue
        name = " ".join(str(o["name"]).split())[:200]
        tests = []
        for t in o.get("tests") if isinstance(o.get("tests"), list) else []:
            if not isinstance(t, dict) or t.get("type") not in TYPES:
                problems.append(f"“{name}”: unknown test type {t.get('type') if isinstance(t, dict) else t!r}")
                continue
            row, bad = _clean_test(t, rivals if cfg else None)
            if bad:
                problems.append(f"“{name}”: {bad}")
            else:
                tests.append(row)
        first = TYPES[tests[0]["type"]]["area"] if tests else "site"
        oid = _slug(str(o.get("id") or name))
        ids[oid] += 1
        out.append({"id": oid if ids[oid] == 1 else f"{oid}-{ids[oid]}", "name": name,
                    "area": o["area"] if o.get("area") in AREAS else first, "tests": tests})
    return out, problems


def _clean_test(t: dict, rivals: list[str] | None) -> tuple[dict, str | None]:
    spec, row = TYPES[t["type"]], {"type": t["type"]}
    for f in spec["fields"]:
        k, v = f["key"], t.get(f["key"])
        if f["kind"] == "number":
            v = f["default"] if v in (None, "") else v
            try:
                v = float(v)
            except (TypeError, ValueError):
                return row, f"{f['label']}: {v!r} isn't a number"
            if not f["min"] <= v <= f["max"]:
                return row, f"{f['label']}: must be between {f['min']} and {f['max']}"
            row[k] = int(v) if v == int(v) else v
            continue
        if f["kind"] == "list":
            v = _list(v)
        elif f["kind"] == "bool":
            v = v is True or str(v).lower() in ("true", "yes", "1")
        else:
            v = " ".join(str(v or "").split())[:500]
        if f.get("required") and not v:
            return row, f"{spec['label']}: fill in “{f['label']}”"
        if v and f["kind"] == "url" and not re.match(r"https?://[^\s/]+", v):
            return row, "The page address must start with https://"
        if f["kind"] == "select" and v not in [x["value"] for x in f["options"]]:
            return row, f"{f['label']}: pick one of {', '.join(x['value'] for x in f['options'])}"
        if f["kind"] == "competitor" and rivals is not None and v.lower() not in [r.lower() for r in rivals]:
            return row, f"{v} isn't in your competitors list, so AI answers aren't checked for it"
        if v:
            row[k] = v
    if t["type"] == "page" and not row.get("says") and not row.get("links"):
        return row, "A page test needs words to look for, a link to look for, or both"
    return row, None


def agent_tasks(cfg: dict) -> list[dict]:
    """The config's agent tasks, plus any that only an objective mentions."""
    tasks = [t if isinstance(t, dict) else {"goal": t} for t in cfg.get("agent_tasks") or []]
    have = {(str(t.get("goal")).lower(), tuple(t.get("expect") or [])) for t in tasks}
    for o in clean(cfg.get("objectives"))[0]:
        for t in o["tests"]:
            key = (t.get("goal", "").lower(), tuple(t.get("expect") or []))
            if t["type"] != "task" or key in have or (not key[1] and key[0] in {k[0] for k in have}):
                continue
            have.add(key)
            tasks.append({"goal": t["goal"], **({"expect": t["expect"]} if t.get("expect") else {}),
                          **({"type": "action"} if t.get("action") else {})})
    return tasks


def site_of(cfg: dict) -> str | None:
    s = cfg.get("site") or next(iter((cfg.get("brand") or {}).get("domains") or []), None)
    return None if not s else s if "://" in str(s) else f"https://{s}/"


# ---------------------------------------------------------------- finding the scan that answers a test

class Results:
    """The brand's saved scans, newest first."""

    def __init__(self, runs: insights.Runs, cfg: dict, only_brand: bool = False):
        self.runs, self.cfg, self.only_brand = runs, cfg, only_brand
        self.match = insights.project_filter(cfg)
        self._metas = runs.metas()

    def metas(self, kind: str) -> list[dict]:
        return [m for m in self._metas if m["kind"] == kind and self._ours(m)]

    def _ours(self, m: dict) -> bool:
        if m["kind"] == "referrals":        # a GA4 export doesn't name the site, so only trust it when there's one brand
            return self.only_brand
        t = str(m.get("target") or "")
        return self.match({**m, "target": "https://" + t[10:] if t.startswith("sc-domain:") else t})

    def find(self, kind: str, read):
        """The newest scan of a kind where read(scan) gives something: (scan's details, what it gave)."""
        for m in self.metas(kind):
            try:
                got = read(self.runs.load(m["id"]))
            except (KeyError, TypeError, AttributeError, ValueError):      # a hand-made or older file
                continue
            if got is not None:
                return m, got
        return None, None


def _target(t: dict) -> str:
    about = f" for “{t['prompt']}”" if t.get("prompt") else f" on {t['tag']}" if t.get("tag") else ""
    return {
        "task": lambda: f"An AI agent can: {t['goal']}",
        "page": lambda: f"{re.sub(r'^https?://(www[.])?', '', t['url']).rstrip('/')} " + " and ".join(
            ([f"says {' and '.join('“' + s + '”' for s in t['says'])}"] if t.get("says") else [])
            + (["links to your site"] if t.get("links") else [])),
        "crawlers": lambda: "AI search tools can open the site",
        "score": lambda: f"{SCORES[t['of']][0]} scores at least {t['min']}",
        "mentioned": lambda: f"AI answers{about} mention you at least {t['min']}% of the time",
        "cited": lambda: f"AI answers{about} link to your site at least {t['min']}% of the time",
        "beats": lambda: f"AI answers{about} mention you more than {t['competitor']}",
        "known_for": lambda: f"When AI names you{about}, it says {' or '.join('“' + w + '”' for w in t['words'])} at least {t['min']}% of the time",
        "accurate": lambda: f"At least {t['min']}% of what AI says about you is right",
        "google_position": lambda: f"Google ranks you {t['max']} or better for “{t['query']}”",
        "google_clicks": lambda: f"Google sends at least {t['min']:,} clicks every 28 days",
        "ai_visits": lambda: f"AI assistants send at least {t['min']:,} visits every 28 days",
    }[t["type"]]()


def _answers(d: dict, t: dict) -> list[dict] | None:
    recs = [r for _, r in insights._records(d, None, None)
            if (not t.get("tag") or t["tag"].lower() in [str(x).lower() for x in r.get("tags") or []])
            and (not t.get("prompt") or r["prompt"].strip().lower() == t["prompt"].lower())]
    return recs or None


def _rate(recs: list[dict], name: str, field: str) -> float:
    return sum(bool((r["analysis"]["entities"].get(name) or {}).get(field)) for r in recs) / len(recs)


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _n(recs) -> str:
    return f"{len(recs)} answer{'s' * (len(recs) != 1)}"


def _known_for(recs: list[dict], cfg: dict, t: dict) -> tuple[int, int]:
    """(answers where a sentence naming the brand has one of the words, answers naming the brand)."""
    names = entities({"brand": cfg["brand"], "competitors": []})[0]["patterns"]
    theme = [re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.I) for w in t["words"]]
    hit = named = 0
    for r in recs:
        lines = [s for s in re.split(r"(?<=[.!?])\s+|\n+", r["answer"].get("text") or "") if any(p.search(s) for p in names)]
        named += bool(lines)
        hit += any(p.search(s) for s in lines for p in theme)
    return hit, named


def page_key(t: dict) -> str:
    return json.dumps([t["url"], t.get("says") or [], bool(t.get("links"))])


def run_test(t: dict, res: Results) -> dict:
    """One test's result: status, what was measured, when, and what to do if it isn't met."""
    kind, spec = t["type"], TYPES[t["type"]]
    scan = SCORES[t["of"]][1] if kind == "score" else spec["scan"]
    out = {"type": kind, "test": t, "label": _target(t), "status": "untested", "measured": None, "detail": None, "fix": None,
           "scan": scan, "run_id": None, "scanned": None}
    brand = res.cfg["brand"]["name"]

    def done(meta, ok, measured, detail=None, fix=None, status=None):
        st = status or ("met" if ok else "not_met")
        out.update(status=st, measured=measured, detail=detail, run_id=meta["id"], scanned=meta.get("created"),
                   fix=(fix or FIX.get(kind)) if st == "not_met" else None)
        return out

    if kind == "task":
        want = sorted(t.get("expect") or [])

        def rows(d):
            rs = [r for r in d["results"] if r["goal"].strip().lower() == t["goal"].lower()
                  and (not want or "expect" not in r or sorted(r["expect"] or []) == want)]
            return rs or None
        m, rs = res.find("magpie", rows)
        return _task(rs, done, m) if m else out
    if kind == "page":
        m, p = res.find("objectives", lambda d: d["pages"].get(page_key(t)))
        return done(m, p["status"] == "met", p["measured"], p.get("detail"), p.get("fix"), p["status"]) if m else out
    if kind == "score":
        m, v = res.find(scan, SCORES[t["of"]][2])
        if not m:
            return out
        top = [i["title"] for i in sorted(issues.from_run(res.runs.load(m["id"]), scan), key=issues.sort_key)[:3]] if v < t["min"] else []
        return done(m, v >= t["min"], f"{v}/100", f"Biggest issues: {'; '.join(top)}" if top else None)
    if kind == "crawlers":
        m, got = res.find("ai_access", _crawlers)
        if not m:
            return out
        names, shut, unsure, d = got
        if shut:
            return done(m, False, f"{len(names) - len(shut)} of {len(names)} can", "Kept out, or shown under half the page: " + ", ".join(shut))
        if unsure:
            return done(m, False, "Couldn't tell", "The site didn't answer properly for: " + ", ".join(unsure), status="untested")
        n = d.get("robots_pages")
        return done(m, True, f"All {len(names)} can", "Each opened the page you test from"
                    + (f", and robots.txt lets them into {'that page' if n == 1 else f'all {n} pages checked'}." if n else "."))
    if kind in ("mentioned", "cited", "beats", "known_for"):
        m, recs = res.find("visibility", lambda d: _answers(d, t))
        if not m:
            if not res.cfg.get("prompts"):
                out["detail"] = "This brand has no prompts yet, so there is nothing to ask AI. Add some in Brands & prompts."
            elif t.get("prompt") and t["prompt"].lower() not in [_text(p).lower() for p in res.cfg.get("prompts") or []]:
                out["detail"] = "This question isn't in your prompts, so AI isn't asked it. Add it in Brands & prompts."
            return out
        few = f"Only {_n(recs)}, so this could change by chance. More runs per prompt make it steadier." if len(recs) < FEW_ANSWERS else None
        if kind == "known_for":
            hit, named = _known_for(recs, res.cfg, t)
            if not named:
                return done(m, False, f"Not named in any of {_n(recs)}", "AI has to name you before it can connect you with anything.")
            few = f"Only {named} answer{'s' * (named != 1)} named you, so this could change by chance." if named < FEW_ANSWERS else None
            return done(m, 100 * hit / named >= t["min"], f"{_pct(hit / named)} of the {named} that name you", few)
        me = _rate(recs, brand, "cited" if kind == "cited" else "mentioned")
        if kind == "beats":
            them = next((n for n in recs[0]["analysis"]["entities"] if n.lower() == t["competitor"].lower()), None)
            if not them:
                out["detail"] = f"The last scan didn't track {t['competitor']}. Run AI visibility again."
                return out
            r = _rate(recs, them, "mentioned")
            return done(m, me > r, f"You {_pct(me)}, {them} {_pct(r)}, in {_n(recs)}", few)
        return done(m, 100 * me >= t["min"], f"{_pct(me)} of {_n(recs)}", few)
    if kind == "accurate":
        m, s = res.find("accuracy", lambda d: d["summary"] if d["summary"].get("claims_checked") else None)
        if not m:
            return out
        wrong = [p["claim"] for p in res.runs.load(m["id"]).get("problems") or [] if p.get("claim")]
        return done(m, 100 * s["accuracy_rate"] >= t["min"], f"{_pct(s['accuracy_rate'])} of {s['claims_checked']} claims",
                    f"Wrong or out of date: “{wrong[0]}”" if wrong else None)
    if kind == "google_position":
        def row(d):
            return next((q for q in d["queries"] if q["query"].lower() == t["query"].lower()), {}) if d.get("queries") else None
        m, q = res.find("search_console", row)
        if not m:
            return out
        if not q.get("position"):
            return done(m, False, "Not shown for it", "Google didn't show your site for this search in the period. Google also hides very rare searches.")
        return done(m, q["position"] <= t["max"], f"Position {q['position']:.1f}", f"{q.get('impressions', 0):,} times shown, {q.get('clicks', 0):,} clicks")
    if kind in ("google_clicks", "ai_visits"):
        def total(d):
            n = (d.get("totals") or {}).get("clicks") if kind == "google_clicks" else d.get("ai_sessions")
            return None if n is None or not d.get("days") else (n, d["days"])      # a CSV export doesn't say how long it covers
        m, got = res.find(scan, total)
        if not m:
            return out
        n, days = got
        return done(m, n * 28 / days >= t["min"], f"{round(n * 28 / days):,} every 28 days", None if days == 28 else f"{n:,} over {days} days")
    return out


def _crawlers(d: dict):
    """(crawlers that search or fetch pages for people, those kept out, those the test couldn't settle, the scan). Training crawlers are left
    out: blocking them is a choice, and doesn't stop AI search."""
    rules = {r["bot"]: r["allowed_all"] for r in d.get("robots") or [] if r["purpose"] in ("search", "user")}
    if not rules:
        return None
    seen = {p["bot"]: p["verdict"] for p in d.get("probes") or []}
    pages = {r["bot"]: r.get("blocked_urls") or [] for r in d["robots"]}
    shut = {b: f"{b} (robots.txt, e.g. {pages[b][0]})" if pages[b] else b
            for b, ok in rules.items() if not ok or seen.get(b) in ("blocked", "reduced")}
    return list(rules), list(shut.values()), [b for b in rules if b not in shut and seen.get(b, "ok") != "ok"], d


def _text(p) -> str:
    return str(p.get("text") if isinstance(p, dict) else p)


def _task(rs: list[dict], done, meta) -> dict:
    who = lambda xs: ", ".join(dict.fromkeys(str(x.get("user_agent") or "browser") for x in xs))  # noqa: E731
    v = {k: [r for r in rs if (r.get("verdict") or ("done" if r.get("verified") else "likely" if r["success"] else "failed")) == k]
         for k in outcomes.VERDICTS}
    bad = v["failed"] + v["blocked"]
    many = len(rs) > 1
    if bad:
        r = bad[0]
        why = r.get("cause_label") or r.get("reason") or "The agent couldn't finish"
        return done(meta, False, (f"Failed for {who(bad)}" if many and len(bad) < len(rs) else "Failed"), f"{why}. {r.get('reason') or ''}".strip(),
                    r.get("cause_fix"))
    if v["inconclusive"]:
        return done(meta, False, "The test broke", v["inconclusive"][0].get("reason"), status="untested")
    if v["likely"]:
        return done(meta, False, "Likely", "The page's words match, but nobody has confirmed it's the right answer. "
                    "Add the words the right answer contains, or check it by hand.", status="check")
    r = rs[0]
    flaky = [x for x in rs if x.get("flaky")]
    return done(meta, True, "Done" + (f" as {who(rs)}" if many else ""),
                "It worked on most tries, not all" if flaky else ". ".join(x.rstrip(". ") for x in ((r.get("answer") or "")[:160], r.get("note")) if x) or None)


# ---------------------------------------------------------------- the view

def _status(tests: list[dict]) -> str:
    st = [t["status"] for t in tests]
    if not st or set(st) == {"untested"}:
        return "untested"
    if "not_met" in st:
        return "partly" if "met" in st else "not_met"
    if set(st) == {"met"}:
        return "met"
    return "check" if "check" in st else "partly"


def evaluate(cfg: dict, runs: insights.Runs, only_brand: bool = False) -> dict:
    """Every objective with its tests' newest results, and how it did the time before."""
    objectives, problems = clean(cfg.get("objectives"), cfg)
    res = Results(runs, cfg, only_brand)
    past = [runs.load(m["id"]) for m in res.metas("objectives")]
    before = {o["id"]: o["status"] for o in past[1].get("objectives", [])} if len(past) > 1 else {}
    rows = []
    for o in objectives:
        tests = [run_test(t, res) for t in o["tests"]]
        rows.append({**o, "tests": tests, "status": _status(tests), "before": before.get(o["id"])})
    return {"brand": cfg["brand"]["name"], "site": site_of(cfg), "objectives": rows, "summary": summarise(rows), "problems": problems,
            "last_tested": past[0]["_meta"].get("created") if past else None,
            "history": [{"created": d["_meta"].get("created"), **d["summary"]} for d in past[:12]][::-1]}


def summarise(rows: list[dict]) -> dict:
    by = {s: sum(r["status"] == s for r in rows) for s in STATUSES}
    return {"objectives": len(rows), **by}


def headline(s: dict) -> str:
    """'3 of 5 tested objectives met, 1 not tested': an untested one mustn't read as a failure."""
    tested = s["objectives"] - s["untested"]
    if not tested:
        return f"{s['objectives']} objective{'s' * (s['objectives'] != 1)}, none tested yet"
    return f"{s['met']} of {tested}{' tested' * bool(s['untested'])} objective{'s' * (tested != 1)} met" + (f", {s['untested']} not tested" if s["untested"] else "")


def plan(cfg: dict) -> dict:
    """What testing the objectives takes: free scans, paid AI answers, and what needs connecting first."""
    tests = [t for o in clean(cfg.get("objectives"), cfg)[0] for t in o["tests"]]
    scans = list(dict.fromkeys(SCORES[t["of"]][1] if t["type"] == "score" else TYPES[t["type"]]["scan"] for t in tests))
    engines = len(cfg.get("engines") or {"claude": {}})
    people = {x["name"]: x for x in persona_list(cfg)}
    asks = sum(len(prompt_personas(p if isinstance(p, dict) else {"text": p}, people)) for p in cfg.get("prompts") or [])
    from .accuracy import DEFAULT_QUESTIONS
    paid = {"visibility": asks * engines * int(cfg.get("runs_per_prompt") or 1),
            "accuracy": len(cfg.get("accuracy_questions") or DEFAULT_QUESTIONS) * engines}
    return {"free": [s for s in scans if s in FREE], "pages": sum(t["type"] == "page" for t in tests),
            "paid": [{"scan": s, "answers": paid[s]} for s in scans if s in PAID],
            "connect": [s for s in scans if s in ("search_console", "referrals")]}


# ---------------------------------------------------------------- testing

def check_page(t: dict, domains: list[str], http: Http) -> dict:
    """Does this page say these words, and link to the brand's site?"""
    from bs4 import BeautifulSoup
    f = http.browser_get(t["url"])
    if f.status is None:
        return {"status": "untested", "measured": "Couldn't open the page", "detail": (f.error or "")[:160]}
    if f.status in (404, 410):
        return {"status": "not_met", "measured": f"The page is gone ({f.status})", "fix": "Restore the page, or test the address that replaced it."}
    if not f.ok:
        return {"status": "untested", "measured": f"The site refused the test ({f.status})", "detail": "Open the page and check it by hand."}
    soup = BeautifulSoup(f.text or "", "lxml")
    links = any(_matches_domain(domain_of(a["href"]), domains) for a in soup.find_all("a", href=True) if "://" in a["href"])
    for x in soup(["script", "style", "noscript", "template", "svg"]):
        x.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    if outcomes.is_challenge(f.text or "", text):
        return {"status": "untested", "measured": "A bot check stopped the test", "detail": "Open the page and check it by hand."}
    flat = text.lower().replace("’", "'")
    missing = [s for s in t.get("says") or [] if " ".join(s.lower().split()).replace("’", "'") not in flat]
    if missing and len(text) < 200:
        return {"status": "untested", "measured": "Almost no text without JavaScript", "detail": "AI crawlers will see an empty page too. Check it by hand."}
    lacks = [f"doesn't say “{s}”" for s in missing] + (["doesn't link to your site"] if t.get("links") and not links else [])
    if not lacks:
        return {"status": "met", "measured": " and ".join((["Says it"] if t.get("says") else []) + (["links to you"] if t.get("links") else [])).capitalize()}
    ours = _matches_domain(domain_of(f.final_url or t["url"]), domains)
    return {"status": "not_met", "measured": "The page " + " and ".join(lacks),
            "fix": "Add it to the page, in plain text." if ours else "Ask whoever runs this page to add it, or update your profile there."}


def test_all(cfg: dict, runs: insights.Runs, scan, save, paid: bool = False, only_brand: bool = False, log=None, http: Http | None = None) -> str:
    """Run what the objectives need, then judge them. Returns the saved result's id.

    scan(kind) runs and saves one scan. save(result, run_id) saves the outcome, over run_id if given, and returns its id.
    Paid scans only run with paid=True. A scan that fails is reported and the rest carry on."""
    say = log or (lambda *a: None)
    objectives, problems = clean(cfg.get("objectives"), cfg)
    if not any(o["tests"] for o in objectives):
        raise ValueError("Add an objective with at least one test first" + (f" ({problems[0]})" if problems else ""))
    todo, http, errors, pages = plan(cfg), http or Http(), [], {}
    for t in (t for o in objectives for t in o["tests"] if t["type"] == "page"):
        if page_key(t) not in pages:
            say("page", t["url"])
            pages[page_key(t)] = check_page(t, [domain_of(d) for d in cfg["brand"].get("domains") or []], http)
    for kind in todo["free"] + ([p["scan"] for p in todo["paid"]] if paid else []):
        say("running", kind)
        try:
            scan(kind)
        except Exception as e:  # noqa: BLE001  (one scan must not lose the others)
            errors.append({"scan": kind, "error": f"{type(e).__name__}: {e}"[:300]})
            say("failed", kind, e)
    # Saved first with its page checks, so judging reads them the way it reads every other scan.
    out = {"brand": cfg["brand"]["name"], "pages": pages, "objectives": [], "summary": summarise([]), "errors": errors}
    rid = save(out, None)
    d = evaluate(cfg, runs, only_brand)
    return save({**out, **{k: d[k] for k in ("objectives", "summary", "problems")}}, rid)


# ---------------------------------------------------------------- a starting point

def suggest(cfg: dict) -> list[dict]:
    """Objectives most brands want, filled in from the config. Suggestions only: nothing is saved until a person adds it."""
    b, out = cfg["brand"], []
    tags = Counter(str(t) for p in cfg.get("prompts") or [] if isinstance(p, dict) for t in p.get("tags") or [])
    rivals = [c.get("name") if isinstance(c, dict) else c for c in cfg.get("competitors") or []]
    tasks = [t if isinstance(t, dict) else {"goal": t} for t in cfg.get("agent_tasks") or []]
    acts = [t for t in tasks if t.get("type") == "action"]
    contact = acts[0]["goal"] if acts else f"Contact {b['name']}"
    out.append({"name": "People can get in touch, even through an AI assistant", "area": "site", "tests": [{"type": "task", "goal": contact, "action": True}]})
    finds = [t for t in tasks if t.get("type") != "action"][:3]
    if finds:
        out.append({"name": "Visitors can find the facts they need to decide", "area": "site",
                    "tests": [{"type": "task", "goal": t["goal"], **({"expect": t["expect"]} if t.get("expect") else {})} for t in finds]})
    out.append({"name": "AI search tools can read the site", "area": "site", "tests": [{"type": "crawlers"}]})
    top = tags.most_common(1)[0][0] if tags else None
    out.append({"name": f"AI assistants recommend {b['name']}" + (f" for {top}" if top else ""), "area": "web",
                "tests": [{"type": "mentioned", "min": 50, **({"tag": top} if top else {})}]})
    if rivals:
        out.append({"name": f"{b['name']} comes up more than {rivals[0]}", "area": "web", "tests": [{"type": "beats", "competitor": rivals[0]}]})
    if cfg.get("facts"):
        out.append({"name": "AI gets our facts right", "area": "web", "tests": [{"type": "accurate", "min": 90}]})
    have = {o["name"].lower() for o in clean(cfg.get("objectives"))[0]}
    return [o for o in clean(out, cfg)[0] if o["name"].lower() not in have]
