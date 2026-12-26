"""One view of the three kinds of AI visitor, which can do well or badly on the same site:

  crawlers        collect pages for training and search indexes (GPTBot, OAI-SearchBot, Googlebot...)
  answer engines  read pages and answer people's questions about you (ChatGPT, Claude, Perplexity...)
  task agents     try to do something on the site for a user (book, buy, enquire)

It adds no measurements of its own: every number comes from the latest scan of its kind.
"""
from __future__ import annotations

GROUPS = [("crawlers", "Crawlers", "Collect your pages for AI training and search"),
          ("answer_engines", "Answer engines", "Answer people's questions using your pages"),
          ("task_agents", "Task agents", "Try to do things on your site for a user")]


def _status(value: float | None, good: float, warn: float) -> str:
    return "unknown" if value is None else "good" if value >= good else "warn" if value >= warn else "bad"


def _bots(access: dict, purposes: tuple) -> tuple[int, int, list[str]]:
    """(can get in, checked, names of the ones that can't): robots.txt and the live fetch must both let it in."""
    live = {p["bot"]: p.get("verdict") for p in access.get("probes", [])}
    rows = [r for r in access.get("robots", []) if r["purpose"] in purposes]
    # A probe that errored says nothing about the bot, so only robots.txt counts for it.
    shut = [r["bot"] for r in rows if not r["allowed_all"] or live.get(r["bot"]) in ("blocked", "reduced")
            or str(live.get(r["bot"], "")).startswith("http_")]
    return len(rows) - len(shut), len(rows), shut


def _fact(label: str, value: str, status: str = "info") -> dict:
    return {"label": label, "value": value, "status": status}


def _pct(x) -> str:
    return f"{round(100 * x)}%"


def build(latest: dict[str, dict]) -> dict:
    """latest: {kind: run} with the newest ai_access, visibility, accuracy and magpie results, where they exist."""
    access, vis, acc, ag = (latest.get(k) for k in ("ai_access", "visibility", "accuracy", "magpie"))
    out = {k: {"id": k, "name": n, "what": w, "value": None, "unit": "", "metric": None, "status": "unknown",
               "facts": [], "fix": None, "needs": None, "runs": []} for k, n, w in GROUPS}

    def used(g, d):
        if d and (rid := (d.get("_meta") or {}).get("id")):
            g["runs"].append(rid)

    g = out["crawlers"]
    if access:
        used(g, access)
        ok, n, shut = _bots(access, ("search",))
        t_ok, t_n, t_shut = _bots(access, ("training",))
        g.update(value=ok, unit=f"/{n}", metric="search crawlers can get in", status=_status(ok / n if n else None, 1, 0.7))
        # Blocking training crawlers is a business choice, so it's shown and never marked down.
        g["facts"].append(_fact("Training crawlers let in", f"{t_ok} of {t_n}"))
        wc = (access.get("raw_html") or {}).get("word_count")
        if wc is not None:
            g["facts"].append(_fact("Words without JavaScript", f"{wc:,}", "good" if wc >= 150 else "bad"))
            if wc < 150:
                g.update(status="bad", fix="Put the main content in the page's HTML. Most AI crawlers don't run JavaScript.")
        if shut:
            g["fix"] = f"Let these search crawlers in: {', '.join(shut[:4])}."
    else:
        g["needs"] = "ai_access"

    g = out["answer_engines"]
    if vis or acc or access:
        for d in (vis, acc, access):
            used(g, d)
        if vis:
            row = next((e for e in ((vis.get("summary") or {}).get("by_engine") or {}).get("all", {}).get("entities", [])
                        if e.get("is_brand")), None)
            if row:
                g.update(value=round(100 * row["mention_rate"]), unit="%", metric="of tracked answers mention you",
                         status=_status(row["mention_rate"], 0.5, 0.2))
                g["facts"].append(_fact("Answers that cite your site", _pct(row["citation_rate"])))
                if row["mention_rate"] < 0.5:
                    g["fix"] = "Answer the prompts where competitors appear and you don't, on pages of your own."
        else:
            g["needs"] = "visibility"
        rate = ((acc or {}).get("summary") or {}).get("accuracy_rate")
        if rate is not None:
            g["facts"].append(_fact("Claims about you that are right", _pct(rate), _status(rate, 0.9, 0.7)))
            if rate < 0.7:
                g.update(status="bad", fix="Correct the pages behind the wrong claims, starting with your own.")
        if access:
            ok, n, shut = _bots(access, ("user",))
            g["facts"].append(_fact("Assistants that can open your pages", f"{ok} of {n}", "good" if ok == n else "bad"))
            if shut:
                g["fix"] = f"Let these assistants open your pages: {', '.join(shut[:4])}."
                g["status"] = "bad" if ok < n / 2 else "warn" if g["status"] in ("good", "unknown") else g["status"]
    else:
        g["needs"] = "visibility"

    g = out["task_agents"]
    if ag:
        used(g, ag)
        s = ag["summary"]
        g.update(value=s.get("score"), unit="%", metric="of tasks completed and confirmed", status=_status(s.get("score"), 80, 50))
        g["facts"].append(_fact("Tasks done", f"{s['succeeded']} of {s.get('counted', s['tasks'])}"))
        if s.get("likely"):
            g["facts"].append(_fact("Likely, check by hand", str(s["likely"])))
        if s.get("blocked"):
            g["facts"].append(_fact("Turned away", str(s["blocked"]), "bad"))
        if s.get("causes"):
            c = s["causes"][0]
            g["facts"].append(_fact("Most common cause", c["label"]))
            from .outcomes import CAUSES
            g["fix"] = CAUSES[c["cause"]][1] if c["cause"] in CAUSES else None
    else:
        g["needs"] = "magpie"

    groups = [out[k] for k, _, _ in GROUPS]
    return {"groups": groups, "headline": _headline(groups)}


def _headline(groups: list[dict]) -> str:
    known = [g for g in groups if g["status"] != "unknown"]
    if not known:
        return "Run AI crawler access, AI visibility and Agent tasks to see how each kind of AI visitor gets on."
    names = lambda st: [g["name"].lower() for g in known if g["status"] in st]  # noqa: E731
    join = lambda xs: " and ".join([", ".join(xs[:-1]), xs[-1]] if len(xs) > 1 else xs)  # noqa: E731
    good, poor = names(("good",)), names(("warn", "bad"))
    text = f"Works well for {join(good)}, but not for {join(poor)}." if good and poor else \
        f"Works well for {join(good)}." if good else f"Needs work for {join(poor)}."
    missing = [g["name"].lower() for g in groups if g["status"] == "unknown"]
    return text + (f" Not tested yet for {join(missing)}." if missing else "")
