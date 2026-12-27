"""What an agent attempt amounted to: one verdict, one named cause, and how repeat attempts add up.

Verdicts
  done          confirmed: the expected answer was found, or the form would have been sent
  likely        the page's words match the task, but nobody has said what the right answer is
  failed        the site let the agent in and the agent still couldn't do it
  blocked       the site turned the agent away (robots.txt, a bot check, a login)
  inconclusive  the test itself broke (network, API, browser), so it says nothing about the site

Causes come from a short fixed list, so failures can be counted and compared between scans. A cause
is worked out from what the agent met on the way; it's the most likely one, not proof.
"""
from __future__ import annotations

import re

VERDICTS = ("done", "likely", "failed", "blocked", "inconclusive")

# code: (label, how to fix it)
CAUSES = {
    "robots_blocked": ("robots.txt blocks the agent",
                       "Allow this agent in robots.txt. It fetches pages because a user asked about you, not to train a model."),
    "bot_check": ("A bot check stopped the agent",
                  "Let verified AI assistants through your firewall or bot protection (Cloudflare, Akamai and others have a "
                  "setting for this), or keep the check off pages that only give information."),
    "login_wall": ("A login is needed", "Put the information or the first step on a public page, before the login."),
    "server_error": ("The page returned a server error", "Fix the error on this page, then run the task again."),
    "needs_javascript": ("The content needs JavaScript",
                         "Render the main content on the server, so it is in the HTML before any script runs."),
    "page_not_reached": ("The agent never reached the right page",
                         "Link to the page from the home page or main menu, with link text that says what it is."),
    "not_on_site": ("No page the agent could find says this",
                    "If a page does say it, link to that page from the home page or main menu. If none does and visitors ask, "
                    "state it in plain text. If you leave it out on purpose, ignore this."),
    "fact_missing": ("The page doesn't state the fact",
                     "State the fact in plain text on this page, near the top or under a heading that names it."),
    "wrong_answer": ("The agent gave a wrong answer",
                     "State the correct fact once, clearly, and remove or update pages that say something else."),
    "no_action_route": ("No form or contact route for this task",
                        "Add a form, or an email or phone link, on the page where this task belongs."),
    "no_submit": ("The form has no real submit button",
                  "Use <button type=\"submit\"> inside the <form>, not a styled div or a button outside it."),
    "unlabelled_field": ("Form fields have no label",
                         "Give every field a <label for> and a name. A placeholder is not a label."),
    "form_error": ("The form rejected the agent's entries",
                   "Check the required fields and error messages: say what format each field needs, in text next to it."),
    "unclear_control": ("A button or link isn't a real control",
                        "Use <button> or <a href> with clear text instead of a clickable div or an icon with no name."),
    "test_error": ("The test broke, not the site", "Run the task again. If it keeps happening, check the network or API key."),
}
REFUSALS = {"robots_blocked", "bot_check", "login_wall"}


def blocker_kind(text: str) -> str | None:
    """The cause behind one of a page's blocker messages."""
    t = text.lower()
    if t.startswith("robots.txt disallows"):
        return "robots_blocked"
    if t.startswith("http 401") or "login" in t:
        return "login_wall"
    if "server refused" in t or "bot check" in t:
        return "bot_check"
    if t.startswith("could not fetch"):
        return "test_error"
    if "server failed" in t:
        return "server_error"
    if "without javascript" in t:
        return "needs_javascript"
    return None


def _form_cause(problems: list[str], missing: list[str]) -> str:
    text = " ".join(problems).lower()
    if "bot check" in text:
        return "bot_check"
    if "no submit button" in text or "did nothing" in text:
        return "no_submit"
    if "no label" in text or "no name" in text:
        return "unlabelled_field"
    return "form_error"


def classify(r: dict, closeness: float = 0.0, relevant=lambda step: False) -> dict:
    """Add verdict, cause, cause_label and cause_fix to one attempt.

    closeness: 0-1, how well the best page the agent read matches the task's words.
    relevant: says whether a step was heading for the page the task is about."""
    cause = None
    if r.get("error"):
        verdict, cause = "inconclusive", "test_error"
    elif r["success"]:
        verdict = "done" if r.get("verified") else "likely"
    else:
        verdict, cause = _failure(r, closeness, relevant)
    label, fix = CAUSES[cause] if cause else (None, None)
    r.update(verdict=verdict, cause=cause, cause_label=label, cause_fix=fix)
    return r


def _failure(r: dict, closeness: float, relevant) -> tuple[str, str]:
    opens = [s for s in r["steps"] if s["action"] == "open"]
    kinds = [next((k for k in map(blocker_kind, s.get("blockers") or []) if k), None) for s in opens]
    # Nothing was readable: whatever stopped the first page is the reason.
    if opens and all(kinds):
        k = kinds[0]
        return ("inconclusive" if k == "test_error" else "blocked" if k in REFUSALS else "failed"), k
    fills = [s["result"] for s in r["steps"] if s["action"] == "fill_form" and s.get("result")]
    if fills and not fills[-1].get("ok"):
        k = _form_cause(fills[-1].get("form_problems") or [], fills[-1].get("missing_required") or [])
        return ("blocked" if k in REFUSALS else "failed"), k
    # The page the task is about was the one that refused or broke.
    for s, k in zip(opens, kinds):
        if k and k != "test_error" and relevant(s):
            return ("blocked" if k in REFUSALS else "failed"), k
    if r.get("wrong_answer"):
        return "failed", "wrong_answer"
    if r.get("unclear_controls"):
        return "failed", "unclear_control"
    if r.get("type") == "action" and closeness >= 0.5:
        return "failed", "no_action_route"
    if r.get("type") != "action" and closeness >= 0.75:
        return "failed", "fact_missing"
    if "needs_javascript" in kinds:
        return "failed", "needs_javascript"
    # Every page was read, and none of them was refused or broken: there is nothing left to reach.
    if r.get("read_all") and not any(kinds):
        return "failed", "no_action_route" if r.get("type") == "action" else "not_on_site"
    return "failed", "page_not_reached"


def combine(attempts: list[dict]) -> dict:
    """One row for a task tried several times. More than half of the attempts that counted must
    succeed for the task to pass; inconclusive attempts don't count either way."""
    n = {v: sum(a["verdict"] == v for a in attempts) for v in VERDICTS}
    counted = len(attempts) - n["inconclusive"]
    if not counted:
        verdict = "inconclusive"
    elif n["done"] * 2 > counted:
        verdict = "done"
    elif (n["done"] + n["likely"]) * 2 > counted:
        verdict = "likely"
    else:
        verdict = "blocked" if n["blocked"] > n["failed"] else "failed"
    # Show the first attempt that ended the way the task did.
    pick = next((a for a in attempts if a["verdict"] == verdict),
                next((a for a in attempts if a["verdict"] in ("failed", "blocked", "likely")), attempts[0]))
    row = {**pick, "verdict": verdict, "success": verdict in ("done", "likely"), "verified": verdict == "done"}
    passed = n["done"] + n["likely"]
    row.update(runs=len(attempts), counted=counted, passed=passed, flaky=0 < passed < counted)
    if row["flaky"] and row["success"]:
        bad = next(a for a in attempts if a["verdict"] in ("failed", "blocked"))
        row.update(cause=bad["cause"], cause_label=bad["cause_label"], cause_fix=bad["cause_fix"])
    if row["success"]:
        row["reason"] = None
    if len(attempts) > 1:
        row["attempts"] = attempts
    return row


def summarise(rows: list[dict]) -> dict:
    """Counts by verdict and cause. The score leaves out inconclusive tasks: a broken test isn't a failed site."""
    by = {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS}
    counted = len(rows) - by["inconclusive"]
    causes: dict[str, int] = {}
    for r in rows:
        if r["verdict"] in ("failed", "blocked") and r.get("cause"):
            causes[r["cause"]] = causes.get(r["cause"], 0) + 1
    return {"tasks": len(rows), "succeeded": by["done"], "likely": by["likely"], "failed": by["failed"],
            "blocked": by["blocked"], "inconclusive": by["inconclusive"], "counted": counted,
            "flaky": sum(bool(r.get("flaky")) for r in rows),
            "score": round(100 * by["done"] / counted) if counted else None,
            "causes": [{"cause": c, "label": CAUSES[c][0], "count": k}
                       for c, k in sorted(causes.items(), key=lambda x: -x[1])]}


CHALLENGE = re.compile(r"just a moment|attention required|verify(ing)? (that )?you are (a )?human|are you a robot|"
                       r"checking your browser|_incapsula_resource|cf-browser-verification|px-captcha", re.I)


def is_challenge(html: str, text: str) -> bool:
    """A bot check served instead of the page. Real pages can embed a CAPTCHA in a form, so the page
    must also have next to no text of its own."""
    return len(text) < 1500 and bool(CHALLENGE.search(html[:60000]))
