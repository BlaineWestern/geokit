"""Read-side logic for the dashboard: overview, issues across scans, answers and evidence.

Everything here works on the saved run files in data-dir/runs. Every number it
returns carries n (answers or URLs) and enough references (run id, record index)
for the dashboard to open the evidence behind it.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import issues as issue_model
from .report import kind as detect_kind
from .visibility import domain_of

MODEL_LABEL = {"openai": "ChatGPT", "claude": "Claude", "gemini": "Gemini", "perplexity": "Perplexity"}
REVIEW_SITES = ("g2.com", "capterra", "trustpilot", "clutch.co", "trustradius", "goodfirms", "designrush", "sortlist")
COMMUNITY_SITES = ("reddit.com", "quora.com", "stackexchange", "stackoverflow", "medium.com", "linkedin.com",
                   "youtube.com", "x.com", "twitter.com", "facebook.com")


# ---------- run loading ----------

class Runs:
    def __init__(self, runs_dir: Path):
        self.dir = runs_dir
        self._cache: dict[str, tuple[float, dict]] = {}

    def load(self, run_id: str) -> dict:
        p = self.dir / f"{run_id}.json"
        m = p.stat().st_mtime
        hit = self._cache.get(run_id)
        if hit and hit[0] == m:
            return hit[1]
        d = json.loads(p.read_text())
        self._cache[run_id] = (m, d)
        return d

    def metas(self, kind: str | None = None) -> list[dict]:
        """Newest first."""
        out = []
        for p in sorted(self.dir.glob("*.json"), reverse=True):
            try:
                d = self.load(p.stem)
            except (json.JSONDecodeError, OSError):
                continue
            meta = d.get("_meta") or {"id": p.stem, "kind": detect_kind(d), "created": None}
            if kind and meta["kind"] != kind:
                continue
            out.append({**meta, "target": target_of(d, meta["kind"])})
        return out


def target_of(d: dict, kind: str) -> str | None:
    if kind == "audit":
        return d.get("start_url")
    if kind in ("visibility", "accuracy", "pr_targets", "objectives"):
        return d.get("brand")
    if kind in ("search_console", "opportunities", "rewrite_plan", "magpie", "prompt_strategy", "persona_content"):
        return d.get("site")
    return d.get("url") or d.get("label") or d.get("source")


def host(u: str | None) -> str:
    return domain_of(u or "") if u and "://" in (u or "") else (u or "")


def window(period: str | None) -> tuple[dt.datetime | None, dt.datetime | None]:
    """(start, end) for "7d", "30d", "90d", "180d" or a custom "YYYY-MM-DD..YYYY-MM-DD"."""
    p = period or ""
    if ".." in p:
        a, b = p.split("..", 1)
        try:
            start = dt.datetime.fromisoformat(a).replace(tzinfo=dt.timezone.utc) if a else None
            end = (dt.datetime.fromisoformat(b).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1)) if b else None
        except ValueError:
            return None, None
        return start, end
    days = {"7d": 7, "30d": 30, "90d": 90, "180d": 180}.get(p)
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days) if days else None), None


def since_date(period: str | None) -> dt.datetime | None:
    return window(period)[0]


def in_window(created: str | None, period: str | None) -> bool:
    start, end = window(period)
    t = _ts(created)
    if t is None:
        return True
    return (not start or t >= start) and (not end or t < end)


def _ts(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


# ---------- visibility maths with filters ----------

def _records(d: dict, engines: list[str] | None, tags: list[str] | None):
    for i, r in enumerate(d.get("records", [])):
        if r["answer"].get("error") or not r.get("analysis"):
            continue
        if engines and r["engine"] not in engines:
            continue
        if tags:
            plain = [t for t in tags if not t.startswith(("country:", "persona:"))]
            ctry = [t[8:] for t in tags if t.startswith("country:")]
            pers = [t[8:] for t in tags if t.startswith("persona:")]
            if plain and not set(plain) & set(r.get("tags") or []):
                continue
            if ctry and (r.get("country") or "").upper() not in {c.upper() for c in ctry}:
                continue
            if pers and (r.get("persona") or "none") not in pers:
                continue
        yield i, r


def entity_stats(d: dict, engines=None, tags=None) -> dict:
    """Mention rate, citation rate, share of voice and average position per entity, with n."""
    recs = list(_records(d, engines, tags))
    n = len(recs)
    names = [e["name"] for e in d.get("entities", [])] or \
        (list(recs[0][1]["analysis"]["entities"]) if recs else [])
    rows = []
    total_mentions = sum(sum(1 for e in r["analysis"]["entities"].values() if e["mentioned"]) for _, r in recs) or 1
    for name in names:
        m = [r["analysis"]["entities"].get(name, {}) for _, r in recs]
        ment = sum(1 for e in m if e.get("mentioned"))
        cit = sum(1 for e in m if e.get("cited"))
        pos = [e["position"] for e in m if e.get("position")]
        rows.append({"name": name, "is_brand": name == d["brand"], "n": n, "mentions": ment, "citations": cit,
                     "mention_rate": round(ment / n, 3) if n else None,
                     "citation_rate": round(cit / n, 3) if n else None,
                     "share_of_voice": round(ment / total_mentions, 3),
                     "avg_position": round(sum(pos) / len(pos), 2) if pos else None})
    rows.sort(key=lambda r: (-(r["mention_rate"] or 0), r["avg_position"] or 99))
    for rank, r in enumerate(rows, 1):
        r["rank"] = rank
    return {"n": n, "entities": rows}


def engines_in(d: dict) -> list[str]:
    return sorted({r["engine"] for r in d.get("records", [])})


def brand_row(stats: dict) -> dict:
    return next((e for e in stats["entities"] if e["is_brand"]), {})


# ---------- issues ----------

def project_filter(cfg: dict | None):
    """Match runs to a brand config: target on one of its domains, or naming the brand or an alias."""
    if not cfg:
        return None
    b = cfg.get("brand") or {}
    hosts = {host(d if "://" in d else "https://" + d) for d in b.get("domains", []) if d}
    names = {str(x).lower() for x in [b.get("name"), *b.get("aliases", [])] if x}

    def ok(m: dict) -> bool:
        t = m.get("target")
        if not t:
            return False
        return host(t) in hosts or str(t).lower() in names
    return ok


def scan_issues(runs: Runs, run_id: str | None = None, compare_id: str | None = None,
                kinds=("audit", "ai_access", "entity", "content", "accuracy", "render", "cwv", "redirects", "social",
                       "opportunities", "search_console", "brief", "magpie"), match=None) -> dict:
    """Issues from one scan (compared with another), or from the latest scan of each module
    (each compared with the previous scan of the same module and target)."""
    metas = runs.metas()
    if match:
        metas = [m for m in metas if match(m)]
    picked = []
    if run_id:
        m = next((x for x in metas if x["id"] == run_id), None)
        if m:
            prev = next((x for x in metas if x["id"] == compare_id), None) if compare_id else \
                _previous(metas, m)
            picked.append((m, prev))
    else:
        seen = set()
        for m in metas:
            key = (m["kind"], m["target"] if m["kind"] == "brief" else host(m["target"]))
            if m["kind"] in kinds and key not in seen:
                seen.add(key)
                picked.append((m, _previous(metas, m)))
    out = []
    for m, prev in picked:
        cur = issue_model.from_run(runs.load(m["id"]), m["kind"])
        old = issue_model.from_run(runs.load(prev["id"]), prev["kind"]) if prev else None
        for i in issue_model.compare(cur, old):
            i.update(run_id=m["id"], compared_with=prev["id"] if prev else None, target=m["target"],
                     scanned=m.get("created"), id=f"{host(m['target'])}|{i['id']}")
            out.append(i)
    out.sort(key=issue_model.sort_key)
    counts = {"priority": {}, "module": {}, "change": {}}
    for i in out:
        if i["change"] == "fixed":
            counts["change"]["fixed"] = counts["change"].get("fixed", 0) + 1
            continue
        for k in ("priority", "module", "change"):
            counts[k][i[k]] = counts[k].get(i[k], 0) + 1
    return {"issues": out, "counts": counts, "scans": [{"id": m["id"], "kind": m["kind"], "target": m["target"],
                                                       "created": m.get("created"),
                                                       "compared_with": p["id"] if p else None} for m, p in picked]}


def _previous(metas, m):
    return next((x for x in metas if x["kind"] == m["kind"] and host(x["target"]) == host(m["target"])
                 and (x.get("created") or "") < (m.get("created") or "") and x["id"] != m["id"]), None)


# ---------- overview ----------

MODULE_LABEL_SHORT = {"audit": "technical", "ai_access": "AI access", "entity": "entity", "content": "on-page",
                      "accuracy": "accuracy", "render": "render", "cwv": "web vitals", "redirects": "redirects"}


def fixed_events(runs: Runs, kinds=("audit", "ai_access", "entity", "content", "render", "cwv", "redirects")) -> list[dict]:
    """For each scan, how many issues from the previous scan of the same module and site were gone."""
    out = []
    metas = [m for m in runs.metas() if m["kind"] in kinds and m.get("created")]
    for m in metas:
        prev = _previous(metas, m)
        if not prev:
            continue
        cur = issue_model.from_run(runs.load(m["id"]), m["kind"])
        old = issue_model.from_run(runs.load(prev["id"]), prev["kind"])
        n = sum(1 for i in issue_model.compare(cur, old) if i["change"] == "fixed")
        n += sum(len(i.get("fixed_urls") or []) for i in issue_model.compare(cur, old) if i["change"] != "fixed")
        if n:
            out.append({"run_id": m["id"], "kind": m["kind"], "created": m["created"], "count": n})
    return out


def overview(runs: Runs, engines=None, tags=None, period=None, compare: str = "scan", annotations=None) -> dict:
    """compare="scan": deltas against the scan before the latest one.
    compare="period": deltas against the newest scan before the period starts."""
    since = since_date(period)
    all_vis = runs.metas("visibility")
    vis = [m for m in all_vis if in_window(m.get("created"), period)]
    out: dict = {"kpis": {}, "trend": [], "events": [], "movers": [], "matrix": None, "latest_answers": [],
                 "engines": [], "tags": [], "has_data": bool(runs.metas())}

    if vis:
        latest = runs.load(vis[0]["id"])
        prev_meta = None
        if compare == "period" and since:
            prev_meta = next((m for m in all_vis if (_ts(m.get("created")) or since) < since), None)
        elif len(vis) > 1:
            prev_meta = vis[1]
        prev = runs.load(prev_meta["id"]) if prev_meta else None
        out["compare"] = {"mode": compare if compare == "period" and since else "scan",
                          "with": prev_meta["id"] if prev_meta else None,
                          "with_date": prev_meta.get("created") if prev_meta else None}
        out["countries"] = sorted({r["country"] for r in latest.get("records", []) if r.get("country")})
        out["personas"] = sorted({r["persona"] for r in latest.get("records", []) if r.get("persona")})
        eng_all = engines_in(latest)
        out["engines"] = eng_all
        out["tags"] = sorted({t for r in latest.get("records", []) for t in (r.get("tags") or [])})
        use_eng = [e for e in (engines or eng_all) if e in eng_all]
        cur = entity_stats(latest, use_eng, tags)
        old = entity_stats(prev, use_eng, tags) if prev else None
        b, pb = brand_row(cur), (brand_row(old) if old else {})
        per_model = []
        for e in use_eng:
            s = brand_row(entity_stats(latest, [e], tags))
            ps = brand_row(entity_stats(prev, [e], tags)) if prev else {}
            per_model.append({"engine": e, "label": MODEL_LABEL.get(e, e), "rate": s.get("mention_rate"), "n": s.get("n"),
                              "delta": _delta(s.get("mention_rate"), ps.get("mention_rate"))})
        out["kpis"]["visibility"] = {
            "value": b.get("mention_rate"), "n": b.get("n"), "delta": _delta(b.get("mention_rate"), pb.get("mention_rate")),
            "run_id": vis[0]["id"], "previous": prev_meta["id"] if prev_meta else None, "per_model": per_model,
            "sentence": _vis_sentence(latest["brand"], b, per_model)}
        out["kpis"]["share_of_voice"] = {
            "value": b.get("share_of_voice"), "n": b.get("n"), "rank": b.get("rank"), "of": len(cur["entities"]),
            "delta": _delta(b.get("share_of_voice"), pb.get("share_of_voice")), "run_id": vis[0]["id"],
            "sentence": f"Ranked {b.get('rank')} of {len(cur['entities'])} brands by mentions"
                        + (f"; {cur['entities'][0]['name']} leads." if cur["entities"] and not cur["entities"][0]["is_brand"] else ".")}
        # competitor x model matrix
        mx = []
        for ent in cur["entities"]:
            row = {"name": ent["name"], "is_brand": ent["is_brand"], "cells": {}}
            for e in use_eng:
                s = next(x for x in entity_stats(latest, [e], tags)["entities"] if x["name"] == ent["name"])
                row["cells"][e] = {"rate": s["mention_rate"], "n": s["n"], "mentions": s["mentions"]}
            mx.append(row)
        out["matrix"] = {"engines": use_eng, "rows": mx, "run_id": vis[0]["id"]}
        # movers by topic (tag)
        if prev:
            for t in out["tags"]:
                a, p = brand_row(entity_stats(latest, use_eng, [t])), brand_row(entity_stats(prev, use_eng, [t]))
                if a.get("n") and p.get("n") and a.get("mention_rate") is not None and p.get("mention_rate") is not None:
                    out["movers"].append({"topic": t, "rate": a["mention_rate"], "previous": p["mention_rate"],
                                          "delta": round(a["mention_rate"] - p["mention_rate"], 3), "n": a["n"]})
            out["movers"].sort(key=lambda x: -abs(x["delta"]))
        # trend (oldest first), noting when the model behind an engine changes (a model release)
        last_model: dict = {}
        for m in reversed(vis[:26]):
            d = runs.load(m["id"])
            point = {"date": (m.get("created") or d.get("ran_at") or "")[:10], "run_id": m["id"], "models": {}}
            versions: dict = {}
            for r in d.get("records", []):
                mv = (r.get("answer") or {}).get("model")
                if mv and r["engine"] in use_eng:
                    versions.setdefault(r["engine"], mv)
            for e, mv in versions.items():
                if e in last_model and last_model[e] != mv:
                    out["events"].append({"date": point["date"], "kind": "model", "run_id": m["id"],
                                          "label": f"{MODEL_LABEL.get(e, e)}: {last_model[e]} → {mv}"})
                last_model[e] = mv
            for e in use_eng:
                s = brand_row(entity_stats(d, [e], tags))
                if s.get("n"):
                    point["models"][e] = {"visibility": s["mention_rate"], "sov": s["share_of_voice"],
                                          "position": s["avg_position"], "n": s["n"]}
            out["trend"].append(point)
        # latest answers
        shown = set()
        for i, r in _records(latest, use_eng, tags):
            if (r["engine"], r["prompt"]) in shown or len(shown) >= 6:
                continue
            shown.add((r["engine"], r["prompt"]))
            a = r["analysis"]["entities"].get(latest["brand"], {})
            out["latest_answers"].append({"run_id": vis[0]["id"], "index": i, "engine": r["engine"], "prompt": r["prompt"],
                                          "mentioned": a.get("mentioned"), "position": a.get("position"),
                                          "snippet": r["answer"]["text"][:180]})

    acc = runs.metas("accuracy")
    if acc:
        d = runs.load(acc[0]["id"])
        p = runs.load(acc[1]["id"]) if len(acc) > 1 else None
        s = d["summary"]
        out["kpis"]["accuracy"] = {"value": s.get("accuracy_rate"), "n": s.get("claims_checked"),
                                   "delta": _delta(s.get("accuracy_rate"), p["summary"].get("accuracy_rate") if p else None),
                                   "run_id": acc[0]["id"],
                                   "sentence": f"{len(d.get('problems', []))} wrong or outdated claims found."}
    au = runs.metas("audit")
    if au:
        d = runs.load(au[0]["id"])
        p = runs.load(au[1]["id"]) if len(au) > 1 and host(au[1]["target"]) == host(au[0]["target"]) else None
        s = d["summary"]
        out["kpis"]["health"] = {"value": s["health_score"], "n": s["html_pages"], "run_id": au[0]["id"],
                                 "delta": s["health_score"] - p["summary"]["health_score"] if p else None,
                                 "sentence": f"{s['issues'].get('error', 0)} errors and {s['issues'].get('warning', 0)} "
                                             f"warnings across {s['html_pages']} pages."}
    ac = runs.metas("ai_access")
    if ac:
        d = runs.load(ac[0]["id"])
        p = runs.load(ac[1]["id"]) if len(ac) > 1 and host(ac[1]["target"]) == host(ac[0]["target"]) else None
        blocked = [r["bot"] for r in d.get("probes", []) if r.get("verdict") in ("blocked", "reduced")]
        rb = [r["bot"] for r in d.get("robots", []) if r["purpose"] in ("search", "user") and not r["allowed_all"]]
        out["kpis"]["ai_access"] = {"value": d.get("score"), "n": len(d.get("probes", [])), "run_id": ac[0]["id"],
                                    "blocked": sorted(set(blocked + rb)), "target": ac[0].get("target"),
                                    "delta": d["score"] - p["score"] if p else None,
                                    "sentence": ("Blocked: " + ", ".join(sorted(set(blocked + rb)))) if blocked or rb
                                    else "All AI search and user bots can fetch the site."}
    ck = runs.metas("checklist")
    if ck:
        d = runs.load(ck[0]["id"])
        out["checklist"] = {"run_id": ck[0]["id"], "target": ck[0]["target"], **d["summary"]}

    # events for the trend chart: scans, experiments
    for m in runs.metas():
        if m["kind"] in ("visibility",) or not m.get("created"):
            continue
        if not in_window(m["created"], period):
            continue
        out["events"].append({"date": m["created"][:10], "kind": m["kind"], "run_id": m["id"],
                              "label": {"compare": "Experiment", "audit": "Audit", "checklist": "GEO checklist",
                                        "ai_access": "AI access scan", "accuracy": "Accuracy check", "entity": "Entity check",
                                        "content": "On-page check", "logs": "Log import", "render": "Render test",
                                        "cwv": "Web Vitals", "redirects": "Redirect check", "gsc": "Search Console import",
                                        "referrals": "Referral import", "pr_targets": "PR targets"}.get(m["kind"], m["kind"])})
    # fixes: issues that disappeared between consecutive scans of the same module and site
    for f in fixed_events(runs):
        if in_window(f["created"], period):
            out["events"].append({"date": f["created"][:10], "kind": "fix", "run_id": f["run_id"],
                                  "label": f"{f['count']} fixed ({MODULE_LABEL_SHORT.get(f['kind'], f['kind'])})"})
    for a in annotations or []:
        if in_window(a.get("date"), period):
            out["events"].append({"date": a["date"][:10], "kind": "note", "label": a.get("label", "")[:60], "id": a.get("id")})
    out["events"].sort(key=lambda e: e["date"])
    iss = scan_issues(runs)
    # Fix first = best impact for the effort, not just the most severe.
    out["fix_first"] = sorted([i for i in iss["issues"] if i["change"] != "fixed"],
                              key=lambda i: -i.get("fix_order", 0))[:5]
    out["issue_counts"] = iss["counts"]
    return out


def _delta(a, b):
    return round(a - b, 3) if a is not None and b is not None else None


def _vis_sentence(brand, b, per_model):
    if not b.get("n"):
        return "No answers yet."
    ranked = sorted([m for m in per_model if m["rate"] is not None], key=lambda m: m["rate"])
    s = f"{brand} appears in {b['mentions']} of {b['n']} answers."
    if len(ranked) > 1 and ranked[-1]["rate"] - ranked[0]["rate"] >= 0.15:
        s += f" Weakest on {ranked[0]['label']}, strongest on {ranked[-1]['label']}."
    return s


# ---------- answers (evidence) ----------

def answers_grid(runs: Runs, engines=None, tags=None, period=None, limit_runs: int = 12) -> dict:
    vis = [m for m in runs.metas("visibility") if in_window(m.get("created"), period)][:limit_runs]
    prompts: dict[str, dict] = {}
    dates = []
    for m in reversed(vis):
        d = runs.load(m["id"])
        date = (m.get("created") or d.get("ran_at") or "")[:16]
        dates.append({"run_id": m["id"], "date": date})
        for i, r in _records(d, engines, tags):
            p = prompts.setdefault(r["prompt"], {"prompt": r["prompt"], "tags": r.get("tags") or [], "cells": {}, "n": 0,
                                                 "mentions": 0})
            a = r["analysis"]["entities"].get(d["brand"], {})
            key = f"{r['engine']}|{m['id']}"
            cell = p["cells"].setdefault(key, {"engine": r["engine"], "run_id": m["id"], "answers": []})
            cell["answers"].append({"index": i, "mentioned": bool(a.get("mentioned")), "position": a.get("position"),
                                    "cited": bool(a.get("cited"))})
            p["n"] += 1
            p["mentions"] += 1 if a.get("mentioned") else 0
    rows = sorted(prompts.values(), key=lambda p: p["mentions"] / max(p["n"], 1))
    for p in rows:
        p["mention_rate"] = round(p["mentions"] / p["n"], 3) if p["n"] else None
    return {"runs": dates, "prompts": rows,
            "engines": sorted({c["engine"] for p in rows for c in p["cells"].values()})}


def owner_of(domain: str, d: dict) -> str:
    for e in d.get("entities", []):
        if any(domain == x or domain.endswith("." + x) for x in e.get("domains", [])):
            return "you" if e["is_brand"] else "competitor"
    if any(s in domain for s in REVIEW_SITES):
        return "review"
    if any(s in domain for s in COMMUNITY_SITES):
        return "community"
    return "other"


def answer_detail(runs: Runs, run_id: str, index: int) -> dict:
    d = runs.load(run_id)
    r = d["records"][index]
    names = {e["name"]: e for e in d.get("entities", [])}
    cited = []
    for c in r["answer"].get("citations", []):
        dom = domain_of(c.get("domain") or c.get("url") or "")
        cited.append({**c, "domain": dom, "owner": owner_of(dom, d)})
    cited_urls = {c.get("url") for c in r["answer"].get("citations", [])}
    read = []
    for q, results in (r["answer"].get("results") or {}).items():
        for res in results:
            if res.get("url") and res["url"] not in cited_urls:
                cited_urls.add(res["url"])
                dom = domain_of(res["url"])
                read.append({"url": res["url"], "query": q, "domain": dom, "owner": owner_of(dom, d)})
    # spans for highlighting brand and competitor names
    spans = []
    for name, ent in (r.get("analysis") or {}).get("entities", {}).items():
        pats = [name] + (names.get(name, {}).get("aliases") or [])
        for pat in pats:
            for mm in re.finditer(rf"(?<![\w-]){re.escape(pat)}(?![\w-])", r["answer"]["text"], re.I):
                spans.append({"start": mm.start(), "end": mm.end(), "name": name, "is_brand": name == d["brand"]})
    spans.sort(key=lambda s: s["start"])
    clean, last = [], -1
    for s in spans:
        if s["start"] >= last:
            clean.append(s)
            last = s["end"]
    flags = []
    acc = runs.metas("accuracy")
    if acc:
        for ar in runs.load(acc[0]["id"]).get("records", []):
            if ar.get("engine") == r["engine"] and ar.get("question") == r["prompt"] and \
                    (ar.get("answer") or {}).get("text") == r["answer"]["text"]:
                flags += [{**c, "accuracy_run": acc[0]["id"]} for c in ar.get("claims", [])
                          if c["verdict"] in ("incorrect", "outdated")]
    return {"run_id": run_id, "index": index, "ran_at": d.get("ran_at"), "brand": d["brand"], "record": r, "flags": flags,
            "label": MODEL_LABEL.get(r["engine"], r["engine"]), "spans": clean, "sources": cited, "read_not_cited": read[:50]}


def evidence_for(runs: Runs, run_id: str, engine: str | None = None, entity: str | None = None,
                 tag: str | None = None, mentioned: str | None = None, limit: int = 60) -> dict:
    """The answers behind a number: all records of a run, filtered."""
    d = runs.load(run_id)
    who = entity or d["brand"]
    rows = []
    for i, r in _records(d, [engine] if engine else None, [tag] if tag else None):
        a = r["analysis"]["entities"].get(who, {})
        if mentioned == "yes" and not a.get("mentioned"):
            continue
        if mentioned == "no" and a.get("mentioned"):
            continue
        rows.append({"index": i, "engine": r["engine"], "label": MODEL_LABEL.get(r["engine"], r["engine"]),
                     "prompt": r["prompt"], "run": r.get("run"), "mentioned": bool(a.get("mentioned")),
                     "position": a.get("position"), "cited": bool(a.get("cited")),
                     "snippet": r["answer"]["text"][:240]})
    return {"run_id": run_id, "ran_at": d.get("ran_at"), "entity": who, "n": len(rows),
            "mentioned": sum(1 for x in rows if x["mentioned"]), "answers": rows[:limit]}


def prompt_stats(runs: Runs, prompts: list[str], limit_runs: int = 6) -> dict:
    """Per prompt: visibility, average position and a sparkline over recent runs."""
    vis = runs.metas("visibility")[:limit_runs]
    out = {p: {"spark": [], "n": 0, "mentions": 0, "positions": [], "engines": set(), "last_run": None} for p in prompts}
    for m in reversed(vis):
        d = runs.load(m["id"])
        per = {}
        for _, r in _records(d, None, None):
            if r["prompt"] not in out:
                continue
            a = r["analysis"]["entities"].get(d["brand"], {})
            x = per.setdefault(r["prompt"], [0, 0])
            x[0] += 1
            x[1] += 1 if a.get("mentioned") else 0
            o = out[r["prompt"]]
            o["engines"].add(r["engine"])
            o["last_run"] = m.get("created")
            if m is vis[0]:
                o["n"] += 1
                o["mentions"] += 1 if a.get("mentioned") else 0
                if a.get("position"):
                    o["positions"].append(a["position"])
        for p, (n, k) in per.items():
            out[p]["spark"].append(round(k / n, 3))
    return {p: {"visibility": round(o["mentions"] / o["n"], 3) if o["n"] else None, "n": o["n"],
                "avg_position": round(sum(o["positions"]) / len(o["positions"]), 2) if o["positions"] else None,
                "spark": o["spark"], "engines": sorted(o["engines"]), "last_run": o["last_run"]} for p, o in out.items()}


def persona_stats(runs: Runs, names: list[str]) -> dict:
    """Brand mention rate per persona in the latest visibility scan, plus prompts asked as written."""
    vis = runs.metas("visibility")
    if not vis:
        return {}
    d = runs.load(vis[0]["id"])
    out = {}
    for n in names + ["none"]:
        b = brand_row(entity_stats(d, None, [f"persona:{n}"]))
        if b.get("n"):
            out[n] = {"visibility": b.get("mention_rate"), "n": b.get("n"), "avg_position": b.get("avg_position")}
    return out


# ---------- export ----------

def export_answers_jsonl(runs: Runs, ids: list[str], engines=None, tags=None) -> str:
    lines = []
    for rid in ids:
        d = runs.load(rid)
        for i, r in _records(d, engines, tags):
            lines.append(json.dumps({"run_id": rid, "ran_at": d.get("ran_at"), "index": i, **r}, default=str))
    return "\n".join(lines) + "\n"


def export_issues_csv(iss: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["priority", "module", "issue", "urls", "change", "delta", "target", "why", "fix", "example_urls"])
    for i in iss:
        w.writerow([i["priority"], i["module"], i["title"], i["count"], i.get("change"), i.get("delta"),
                    i.get("target"), i["why"], i["fix"], " ".join(i["urls"][:20])])
    return buf.getvalue()


def export_visibility_csv(runs: Runs, ids: list[str], engines=None, tags=None) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["run_id", "ran_at", "engine", "entity", "is_brand", "answers", "mentions", "mention_rate",
                "citation_rate", "share_of_voice", "avg_position"])
    for rid in ids:
        d = runs.load(rid)
        for e in [None] + engines_in(d):
            if engines and e and e not in engines:
                continue
            s = entity_stats(d, [e] if e else engines, tags)
            for r in s["entities"]:
                w.writerow([rid, d.get("ran_at"), e or "all", r["name"], r["is_brand"], r["n"], r["mentions"],
                            r["mention_rate"], r["citation_rate"], r["share_of_voice"], r["avg_position"]])
    return buf.getvalue()
