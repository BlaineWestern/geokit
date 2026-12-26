"""Daily (or weekly) AI briefing from the scans you already have.

Propellernet Labs' "Invisible Concierge" is a daily AI briefing for marketers.
geokit's briefing is about your own brand: what changed since the last scans,
in a few plain sentences, ready to read in the dashboard or paste into an email.

It compares the two latest scans of each kind:
  visibility  mention rate and share of voice, overall and per model; competitor
              moves; prompts won and lost; sources newly cited or dropped;
              model version changes
  issues      new and fixed technical / GEO issues (audit, checklist, AI access)
  agents      agent task success (Magpie-style runs)
  cost        what the latest visibility scan cost
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path

from . import issues as issue_model


def _latest(runs: list[dict], kind: str, n: int = 2) -> list[dict]:
    rs = [r for r in runs if (r.get("_meta") or {}).get("kind") == kind]
    rs.sort(key=lambda r: r["_meta"].get("created") or "", reverse=True)
    return rs[:n]


def _brand_row(run: dict, engine: str = "all") -> dict:
    return next((e for e in run["summary"]["by_engine"].get(engine, {}).get("entities", []) if e["is_brand"]), {})


def _prompt_hits(run: dict) -> dict[str, float]:
    brand, hits = run["brand"], defaultdict(list)
    for r in run.get("records", []):
        if "analysis" in r:
            hits[r["prompt"]].append(r["analysis"]["entities"].get(brand, {}).get("mentioned", False))
    return {p: sum(v) / len(v) for p, v in hits.items() if v}


def _domains(run: dict) -> Counter:
    return Counter(d for r in run.get("records", []) if "analysis" in r for d in set(r["analysis"]["cited_domains"]))


def _models(run: dict) -> dict[str, set]:
    out = defaultdict(set)
    for r in run.get("records", []):
        m = (r.get("answer") or {}).get("model")
        if m:
            out[r["engine"]].add(m)
    return out


def pts(x: float) -> str:
    v = round(100 * x)
    return f"{'+' if v > 0 else ''}{v} pts"


def build(runs: list[dict], now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now()
    items, headline = [], []

    vis = _latest(runs, "visibility")
    if vis:
        cur = vis[0]
        b = _brand_row(cur)
        sec = {"section": "AI visibility", "lines": []}
        if len(vis) == 2:
            prev = vis[1]
            pb = _brand_row(prev)
            dm = b.get("mention_rate", 0) - pb.get("mention_rate", 0)
            ds = b.get("share_of_voice", 0) - pb.get("share_of_voice", 0)
            line = (f"Mentioned in {round(100 * b.get('mention_rate', 0))}% of answers ({pts(dm)}), share of voice "
                    f"{round(100 * b.get('share_of_voice', 0))}% ({pts(ds)}), from {cur['summary']['by_engine']['all']['answers']} answers.")
            sec["lines"].append(line)
            if abs(dm) >= 0.05:
                headline.append(f"Visibility {'up' if dm > 0 else 'down'} {pts(abs(dm)).lstrip('+')} since the last scan.")
            moves = []
            for eng in cur["summary"]["by_engine"]:
                if eng == "all" or eng not in prev["summary"]["by_engine"]:
                    continue
                d = _brand_row(cur, eng).get("mention_rate", 0) - _brand_row(prev, eng).get("mention_rate", 0)
                if abs(d) >= 0.1:
                    moves.append((d, eng))
            for d, eng in sorted(moves, key=lambda x: -abs(x[0]))[:3]:
                sec["lines"].append(f"{eng}: {pts(d)} in mentions.")
            comp = []
            prev_rows = {e["name"]: e for e in prev["summary"]["by_engine"]["all"]["entities"]}
            for e in cur["summary"]["by_engine"]["all"]["entities"]:
                if not e["is_brand"] and e["name"] in prev_rows:
                    comp.append((e["share_of_voice"] - prev_rows[e["name"]]["share_of_voice"], e["name"]))
            if comp:
                d, name = max(comp, key=lambda x: abs(x[0]))
                if abs(d) >= 0.03:
                    sec["lines"].append(f"Biggest competitor move: {name}, {pts(d)} share of voice.")
                    if d > 0.05:
                        headline.append(f"{name} gained {pts(d).lstrip('+')} share of voice.")
            ph, pp = _prompt_hits(cur), _prompt_hits(prev)
            won = [p for p in ph if ph[p] >= 0.5 and pp.get(p, 0) < 0.5]
            lost = [p for p in ph if ph[p] < 0.5 and pp.get(p, 1) >= 0.5]
            if won:
                sec["lines"].append(f"Now mentioned for: {'; '.join(won[:3])}" + (f" (+{len(won) - 3} more)" if len(won) > 3 else ""))
            if lost:
                sec["lines"].append(f"No longer mentioned for: {'; '.join(lost[:3])}" + (f" (+{len(lost) - 3} more)" if len(lost) > 3 else ""))
                headline.append(f"Lost mentions on {len(lost)} prompt{'s' if len(lost) > 1 else ''}.")
            dc, dp = _domains(cur), _domains(prev)
            new = [d for d, n in dc.most_common() if d not in dp][:5]
            gone = [d for d, n in dp.most_common() if d not in dc][:5]
            if new:
                sec["lines"].append(f"Newly cited sources: {', '.join(new)}.")
            if gone:
                sec["lines"].append(f"Sources no longer cited: {', '.join(gone)}.")
            mc, mp = _models(cur), _models(prev)
            for eng, ms in mc.items():
                if mp.get(eng) and ms != mp[eng]:
                    sec["lines"].append(f"{eng} model changed: {', '.join(sorted(mp[eng]))} → {', '.join(sorted(ms))}. "
                                        "Treat changes on this model with care.")
        else:
            sec["lines"].append(f"First visibility scan: mentioned in {round(100 * b.get('mention_rate', 0))}% of answers. "
                                "Changes appear from the next scan.")
        cost = (cur.get("cost") or {}).get("all")
        if cost and cost.get("answers"):
            sec["lines"].append(f"Last scan cost ${cost['cost_usd']:.2f} for {cost['answers']} answers.")
        sec["as_of"] = cur["_meta"].get("created")
        items.append(sec)

    sec = {"section": "Site issues", "lines": []}
    for kind in ("checklist", "audit", "ai_access"):
        rs = _latest(runs, kind)
        if not rs:
            continue
        cur_i = issue_model.from_run(rs[0], kind)
        prev_i = issue_model.from_run(rs[1], kind) if len(rs) == 2 else None
        cmp = issue_model.compare([dict(i) for i in cur_i], prev_i)
        new = [i for i in cmp if i.get("change") == "new"]
        fixed = [i for i in cmp if i.get("change") == "fixed"]
        crit = [i for i in cur_i if i["priority"] in ("critical", "serious")]
        label = {"checklist": "GEO checklist", "audit": "Technical audit", "ai_access": "AI access"}[kind]
        if prev_i is None:
            sec["lines"].append(f"{label}: {len(cur_i)} open issues, {len(crit)} serious or critical.")
        else:
            sec["lines"].append(f"{label}: {len(fixed)} fixed, {len(new)} new, {len(cur_i)} open.")
            if new and any(i["priority"] == "critical" for i in new):
                headline.append(f"New critical issue: {next(i['title'] for i in new if i['priority'] == 'critical')}.")
            if fixed:
                headline.append(f"{len(fixed)} {label.lower()} issue{'s' if len(fixed) > 1 else ''} fixed.")
    if sec["lines"]:
        items.append(sec)

    ag = _latest(runs, "magpie")
    if ag:
        s = ag[0]["summary"]
        line = f"Agents completed {s['succeeded']} of {s.get('counted', s['tasks'])} tasks ({s['score']}%)."
        if len(ag) == 2 and ag[1]["summary"].get("score") is not None and s.get("score") is not None:
            d = s["score"] - ag[1]["summary"]["score"]
            line += f" {'+' if d > 0 else ''}{d} pts since the last run."
            if d <= -20:
                headline.append("AI agents are failing more tasks on the site.")
        fails = list(dict.fromkeys(r["goal"] for r in ag[0]["results"] if not r["success"] and r.get("verdict") != "inconclusive"))[:3]
        if fails:
            line += f" Failing: {'; '.join(fails)}."
        items.append({"section": "AI agents", "lines": [line]})

    if not headline:
        headline.append("No big changes since the last scans." if items else "No scans yet: run a scan to start the briefing.")
    md = [f"# AI briefing, {now.strftime('%a %d %b %Y')}", ""] + [f"- {h}" for h in headline[:4]] + [""]
    for s in items:
        md += [f"## {s['section']}", ""] + [f"- {l}" for l in s["lines"]] + [""]
    return {"date": now.date().isoformat(), "headline": headline[:4], "sections": items, "markdown": "\n".join(md)}


def load_runs(runs_dir: str | Path) -> list[dict]:
    out = []
    for p in Path(runs_dir).glob("*.json"):
        try:
            d = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        if d.get("_meta"):
            out.append(d)
    return out


def run(data_dir: str) -> dict:
    return build(load_runs(Path(data_dir) / "runs"))
