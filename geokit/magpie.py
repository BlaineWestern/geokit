"""Agent tests: can an AI agent find information and complete tasks on a site?

Give it tasks in plain words, for example "Find the price of a GEO audit" or
"Book a discovery call". An agent starts on the home page and works the site the
way an assistant's browsing agent would: it reads pages, follows links and fills
in forms. Forms are never submitted; the agent only shows what it would send,
and geokit checks the form could be completed (every field labelled, the
required ones fillable, a real submit button).

Two agents:
  explorer  No AI. A best-first search that follows the links whose words best
            match the task. Free, repeatable, and a fair floor: if it succeeds,
            a real agent almost certainly can.
  claude    Claude drives the browsing through tools. Closer to what ChatGPT
            agent, Claude and Perplexity actually do. Needs a Claude key.

Two ways of visiting: reading each page's HTML (fast, no browser needed), or a live browser that clicks,
types and records every attempt (agent_browser.py; needs Playwright). Tasks can be tried several times,
because agents don't always take the same route. Every attempt gets a verdict and, when it didn't
work, one named cause (outcomes.py).

Each task can be run as a normal browser or as an AI user agent (ChatGPT-User,
Claude-User, Perplexity-User), which shows whether robots.txt or a firewall
stops assistants that fetch pages on a user's behalf.

Task config (YAML or JSON):

    site: https://www.example.co.uk
    tasks:
      - goal: Find the price of a GEO audit
        expect: ["£2,000"]          # optional: words a correct answer contains
      - goal: Book a discovery call
        type: action                # find (default) or action
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from . import outcomes
from .bots import AI_BOTS, BROWSER_UA
from .http import Http, normalise, origin, same_site

STOP = set("a an the of to in on for and or with my your our we i is are be can do how what where when who "
           "which find get book make page site their them this that it as at by from".split())
AGENT_UAS = {b["token"]: b["ua"] for b in AI_BOTS if b["purpose"] == "user" and b["ua"]}
TEXT_LIMIT = 6000


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9£$€]+", (text or "").lower()) if w not in STOP and len(w) > 1}


# ---------------------------------------------------------------- the site, as an agent sees it

@dataclass
class Form:
    action: str
    method: str
    fields: list            # [{name, type, label, required, options}]
    submit: str | None      # text of the submit control, or None if there isn't one
    problems: list = field(default_factory=list)

    def to_dict(self):
        return {"action": self.action, "method": self.method, "fields": self.fields, "submit": self.submit,
                "problems": self.problems}


@dataclass
class View:
    url: str
    status: int | None
    title: str = ""
    text: str = ""
    links: list = field(default_factory=list)   # [(text, url)]
    forms: list = field(default_factory=list)   # [Form]
    blockers: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    headings: list = field(default_factory=list)
    contacts: list = field(default_factory=list)   # [(kind, value)] from mailto: and tel: links
    fake_controls: list = field(default_factory=list)   # text of clickable elements that aren't links or buttons
    shot: str | None = None      # screenshot file (live browser only)
    how: str | None = None       # how the live browser got here: clicked, typed address
    presses: list = field(default_factory=list)   # steps: menus, tabs and buttons pressed on this page (live browser only)


def page_key(url: str) -> str:
    """One key per page: www and non-www, trailing slash and fragment don't make a new page."""
    u = urlparse(url)
    host = (u.hostname or "").lower().removeprefix("www.")
    return f"{host}{u.path.rstrip('/') or '/'}" + (f"?{u.query}" if u.query else "")


SPA_ROOT = re.compile(r'<div[^>]+id=["\'](root|app|__next|__nuxt|svelte)["\'][^>]*>\s*</div>', re.I)
NOSCRIPT_JS = re.compile(r"<noscript[^>]*>[^<]{0,300}(enable|requires?|turn on)[^<]{0,40}javascript", re.I)


def _label_for(soup, el) -> str:
    if el.get("id"):
        lab = soup.find("label", attrs={"for": el["id"]})
        if lab and lab.get_text(strip=True):
            return lab.get_text(" ", strip=True)
    parent = el.find_parent("label")
    if parent and parent.get_text(strip=True):
        return parent.get_text(" ", strip=True)
    return el.get("aria-label") or ""


def parse_forms(base: str, soup) -> list[Form]:
    out = []
    for f in soup.find_all("form"):
        fields, problems = [], []
        for el in f.find_all(["input", "select", "textarea"]):
            t = (el.get("type") or ("text" if el.name == "input" else el.name)).lower()
            if t in ("hidden", "submit", "button", "image", "reset"):
                continue
            label = _label_for(soup, el)
            placeholder = el.get("placeholder") or ""
            name = el.get("name") or el.get("id") or ""
            req = el.has_attr("required") or el.get("aria-required") == "true"
            opts = [o.get_text(strip=True) for o in el.find_all("option")] if el.name == "select" else []
            if not label:
                problems.append(f"Field '{name or t}' has no label" + (" (placeholder only)" if placeholder else ""))
            if not name:
                problems.append(f"A {t} field has no name, so its value is never sent")
            fields.append({"name": name, "type": t, "label": label or placeholder, "required": req, "options": opts})
        sub = f.find(lambda x: (x.name == "button" and (x.get("type") or "submit") == "submit")
                     or (x.name == "input" and x.get("type") in ("submit", "image")))
        submit = None
        if sub:
            submit = sub.get_text(" ", strip=True) or sub.get("value") or sub.get("aria-label") or "Submit"
        else:
            problems.append("No submit button inside the form (only script-driven controls)")
        out.append(Form(urljoin(base, f.get("action") or base), (f.get("method") or "get").lower(),
                        fields, submit, problems))
    return out


class Site:
    """Fetches pages as a given user agent and turns them into what an agent reads."""

    def __init__(self, start: str, user_agent: str | None = None, http: Http | None = None,
                 respect_robots: bool = True, fetched: dict | None = None):
        self.start = normalise(start)
        self.ua_token = user_agent if user_agent in AGENT_UAS else None
        ua = AGENT_UAS.get(user_agent or "", BROWSER_UA)
        self.http = http or Http(user_agent=ua)
        self.http.user_agent = ua
        self.cache: dict[str, View] = {}   # pages this attempt has read, keyed by page_key
        self.fetched = fetched if fetched is not None else {}   # pages fetched earlier, shared between attempts
        self.rp = None
        if self.ua_token and respect_robots:
            r = self.http.get(origin(self.start) + "/robots.txt")
            if r.ok and r.text:
                self.rp = RobotFileParser()
                self.rp.parse(r.text.splitlines())
        self.fetches = 0
        self._map = None

    def map_urls(self) -> list[str]:
        """Page URLs from llms.txt and the XML sitemap (same site only)."""
        if self._map is None:
            urls = []
            ll = self.http.get(origin(self.start) + "/llms.txt")
            if ll.ok and ll.text:
                urls += re.findall(r"\((https?://[^)\s]+)\)", ll.text)
            try:
                from .audit import load_sitemap_urls
                r = self.http.get(origin(self.start) + "/robots.txt")
                urls += load_sitemap_urls(self.http, self.start, r.text if r.ok else "")[1]
            except Exception:  # noqa: BLE001
                pass
            self._map = [u for u in dict.fromkeys(urls) if same_site(u, self.start)][:2000]
        return self._map

    def try_form(self, form: "Form", values: dict) -> dict:
        """Would this form go through? The live browser overrides this with a real attempt."""
        return check_fill(form, values)

    def show(self, needle: str) -> dict | None:
        """A step that points at the answer on the page. Only the live browser can."""
        return None

    def close(self) -> dict:
        """Finish the attempt. Returns extra fields for its result, such as the video file."""
        return {}

    def view(self, url: str) -> View:
        url = normalise(url, self.start)
        key = page_key(url)
        if key in self.cache:
            return self.cache[key]
        if key in self.fetched:
            self.cache[key] = self.fetched[key]
            return self.cache[key]
        if self.rp is not None and not self.rp.can_fetch(self.ua_token, url):
            v = View(url, None, blockers=[f"robots.txt disallows {self.ua_token}"])
            self.cache[key] = v
            return v
        f = self.http.get(url)
        self.fetches += 1
        v = View(f.final_url or url, f.status)
        if f.status is None:
            v.blockers.append(f"Could not fetch: {f.error}")
        elif f.status in (401, 403, 429, 503):
            v.blockers.append(f"HTTP {f.status}: the server refused this agent")
        elif f.status >= 500:
            v.blockers.append(f"HTTP {f.status}: the server failed (an error page, not content)")
        elif f.status >= 400:
            v.blockers.append(f"HTTP {f.status}")
        if f.ok and f.is_html and f.text:
            soup = BeautifulSoup(f.text, "lxml")
            v.title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
            v.forms = parse_forms(v.url, soup)
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if href.startswith(("mailto:", "tel:")):
                    kind_, val = href.split(":", 1)
                    val = val.split("?")[0].strip()
                    c = ("email" if kind_ == "mailto" else "phone", val)
                    if val and c not in v.contacts:
                        v.contacts.append(c)
                    continue
                if href.startswith(("javascript:", "#")):
                    continue
                absu = normalise(href, v.url)
                if same_site(absu, self.start):
                    text = a.get_text(" ", strip=True) or a.get("aria-label") or a.get("title") or ""
                    v.links.append((text, absu))
            fake = soup.find_all(lambda t: t.name in ("div", "span") and t.has_attr("onclick"))
            if fake:
                v.fake_controls = [t.get_text(" ", strip=True)[:80] for t in fake[:30]]
                v.notes.append(f"{len(fake)} clickable elements are divs or spans with onclick, "
                               "which agents can't see as links or buttons")
            v.headings = [h.get_text(" ", strip=True) for h in soup.find_all(["h1", "h2", "h3"])][:40]
            for t in soup(["script", "style", "noscript", "template", "svg"]):
                t.decompose()
            v.text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
            if outcomes.is_challenge(f.text, v.text):
                v.blockers.append("Bot check: the site asked the agent to prove it's human")
            elif len(v.text) < 200:
                if SPA_ROOT.search(f.text) or NOSCRIPT_JS.search(f.text):
                    v.blockers.append("Almost no text without JavaScript: the content needs a browser to render")
                else:
                    v.notes.append(f"Very little text on {urlparse(v.url).path or '/'} ({len(v.text.split())} words)")
        self.cache[key] = self.fetched[key] = v
        return v


# ---------------------------------------------------------------- checking results

def found(expect: list[str], text: str) -> bool:
    t = (text or "").lower()
    return bool(expect) and all(e.lower() in t for e in expect)


GOAL_STOP = set("find out see look show tell me us about details information info any some does offer offers "
                "provide provides list past previous recent example examples".split())
PHRASES = {"case studies": "casestudy", "case study": "casestudy"}


def _phrases(goal: str) -> str:
    g = goal.lower()
    for k, v in PHRASES.items():
        g = g.replace(k, v)
    return g
SYNONYMS = {
    "price": {"price", "prices", "pricing", "cost", "costs", "fee", "fees", "£", "$", "€", "budget"},
    "cost": {"price", "prices", "pricing", "cost", "costs", "fee", "fees", "£", "$", "€", "budget"},
    "contact": {"contact", "email", "phone", "call", "enquiry", "enquiries", "touch", "hello"},
    "services": {"services", "service", "what we do", "offer", "expertise", "capabilities"},
    "case": {"case", "study", "studies", "work", "projects", "project", "portfolio", "clients"},
    "who": {"founder", "founders", "founded", "director", "owner", "people", "team", "about"},
    "runs": {"founder", "founders", "founded", "director", "owner", "led", "runs", "run", "team", "about"},
    "owns": {"founder", "owner", "director", "team"},
    "project": {"project", "projects", "work", "portfolio", "case study", "case studies"},
    "casestudy": {"case study", "case studies", "work", "projects", "project", "portfolio", "clients"},
}


def _expand(w: str) -> set[str]:
    return SYNONYMS.get(w, set()) | {w, w.rstrip("s"), w + "s"}


PERSON_GOAL = {"runs", "owns", "owner", "founded", "founder", "leads", "manages", "director", "ceo"}
ROLE = re.compile(r"\b(founder|co-founder|founded by|director|owner|ceo|chief executive|managing partner|principal|"
                  r"head of studio|run by|led by)\b", re.I)
PRICE_WORDS = {"price", "prices", "pricing", "cost", "costs", "fee", "fees", "charge", "charges", "rate", "rates"}
# Wants to speak on the phone: "find the phone number", "call the studio", "who to ring". Not "a mobile app",
# "a phone case" or "a call for proposals".
WANTS_PHONE = re.compile(r"\b(tele)?phone\b(?! (app|apps|case|cases|shop|repair|game))|\bmobile (number|no)\b|"
                         r"^(call|ring)\b(?! for)|\b(to|and|or) (call|ring)\b|\b(call|ring) (the|us|them|someone)\b", re.I)
BOOKING_WORDS = {"book", "booking", "schedule", "arrange", "callback", "appointment", "meeting", "demo"}
PHONE_NUMBER = re.compile(r"(?<![\d.])(\+|\(?0)[\d\s().-]{8,18}\d")


def contact_route(goal: str, contacts: list) -> tuple[list, bool]:
    """(the contact links that serve this goal, whether they settle it). Someone who wants a phone number
    isn't helped by an email address, and an email link might lead to a booked call but doesn't book it."""
    g = set(re.findall(r"[a-z]+", goal.lower()))
    kinds = ({"phone"} if WANTS_PHONE.search(goal) else set()) | ({"email"} if g & {"email", "mail"} else set())
    if g & BOOKING_WORDS:
        return contacts, False
    if kinds:
        return [c for c in contacts if c[0] in kinds], True
    return contacts, True


AMOUNT = re.compile(r"[£$€]\s?\d|\b\d[\d,.]*\s?(gbp|usd|eur|pounds|k\b)|\bper (hour|day|month|year)\b", re.I)


def alternatives(goal: str) -> list[str]:
    """'Find the price or cost of a GEO audit' -> 'Find the price of a GEO audit', 'Find the cost of a GEO audit'.
    Only the words either side of 'or' are swapped; the rest of the goal stays."""
    toks_ = goal.split()
    for i, w in enumerate(toks_):
        if w.lower() == "or" and 0 < i < len(toks_) - 1:
            left = toks_[:i] + toks_[i + 2:]
            right = toks_[:i - 1] + toks_[i + 1:]
            return alternatives(" ".join(left)) + alternatives(" ".join(right))
    return [goal]


def has_word(text: str, w: str) -> bool:
    if not re.match(r"^[a-z0-9 ]+$", w):          # currency signs and the like: plain substring
        return w in text
    return re.search(rf"\b{re.escape(w)}\b", text) is not None


def answer_score(goal: str, v: View, ignore: set[str] = frozenset()) -> float:
    """0-1: how well a page answers a find goal with no expected words. Each content word of the goal
    (or a synonym) must appear in the page as a whole word; in the title or a heading it counts fully,
    in the body half. A price question also needs an actual amount on the page."""
    return max(_answer_score(a, v, ignore) for a in alternatives(goal))


def _names(goal: str) -> list[str]:
    """Capitalised words after the first ("Find what Magpie is" -> ["magpie"]): product or person names."""
    return [w.lower() for w in re.findall(r"[A-Za-z][\w'-]*", goal)[1:] if w[0].isupper() and w.lower() not in STOP]


def closeness(goal: str, v: View, ignore: set[str] = frozenset()) -> float:
    """0-1: is this the page the task is about, whether or not it holds the answer?"""
    return max(_answer_score(a, v, ignore, strict=False) for a in alternatives(goal))


def _answer_score(goal: str, v: View, ignore: set[str] = frozenset(), strict: bool = True) -> float:
    terms = [w for w in words(_phrases(goal)) if w not in GOAL_STOP and w not in ignore]
    if not terms or not v.text or (v.status or 0) >= 400:
        return 0.0
    if strict and set(terms) & PRICE_WORDS and not AMOUNT.search(v.text):
        return 0.0
    if strict and WANTS_PHONE.search(goal) and not PHONE_NUMBER.search(v.text):
        return 0.0
    if strict and set(terms) & PERSON_GOAL and not ROLE.search(v.text):
        return 0.0
    head = (v.title + " " + " ".join(v.headings) + " " + v.url.replace("-", " ").replace("/", " ")).lower()
    body = v.text.lower()
    got = 0.0
    for t in terms:
        syn = _expand(t)
        if any(has_word(head, x) for x in syn):
            got += 1
        elif any(has_word(body, x) for x in syn):
            got += 0.5
    score = got / len(terms)
    names = [n for n in _names(goal) if n not in ignore]
    if names and not set(terms) - set(names) and all(has_word(head, n) or has_word(body, n) for n in names):
        # The goal is about a named thing and the page talks about it: likely, even if the other words differ.
        score = max(score, 1.0 if all(has_word(head, n) for n in names) else 0.75)
    return score


def _section(url: str) -> str:
    parts = [x for x in urlparse(url).path.split("/") if x]
    return parts[0].lower() if parts else ""


def link_score(goal_words: set[str], link_words: set[str], link: str, visited_sections: set[str]) -> float:
    """How promising a link is for the goal: goal words (or synonyms) in its text or path. A small bonus for
    a section of the site not yet looked at is added each step in _priority, so a search doesn't read every
    page of one section first."""
    sc = 0.0
    for w in goal_words - GOAL_STOP:
        if w in link_words:
            sc += 1
        elif _expand(w) & link_words:
            sc += 0.7
    if sc == 0 and link_words & HUBS:
        sc += 0.3            # nothing matches the goal: product and tool hubs are where unknown names live
    return sc


HUBS = {"labs", "lab", "tools", "tool", "products", "product", "platform", "technology", "innovation", "software"}


def _priority(entry, visited_sections) -> tuple:
    base, depth, link, _ = entry
    return (-(base + (0.2 if _section(link) not in visited_sections else 0)), depth)


def form_fit(form: Form, goal: str) -> float:
    """How well a form matches an action goal (0-1), from its labels, submit text and action URL."""
    g = words(goal)
    if not g:
        return 0.0
    w = words(" ".join([form.submit or "", form.action] + [f["label"] + " " + f["name"] for f in form.fields]))
    return len(g & w) / len(g)


def check_fill(form: Form, values: dict) -> dict:
    """Would this submission work? Never sends anything."""
    missing = [f["label"] or f["name"] for f in form.fields if f["required"] and not str(values.get(f["name"], "")).strip()]
    unknown = [k for k in values if k not in {f["name"] for f in form.fields}]
    ok = not missing and form.submit is not None and not any("no name" in p for p in form.problems)
    return {"ok": ok, "missing_required": missing, "unknown_fields": unknown, "form_problems": form.problems,
            "would_send": {"action": form.action, "method": form.method.upper(), "values": values}}


# ---------------------------------------------------------------- explorer agent (no AI)

def explore(site: Site, task: dict, max_steps: int = 15) -> dict:
    goal, kind, expect = task["goal"], task.get("type", "find"), task.get("expect") or []
    g = words(_phrases(goal))
    start = normalise(task.get("start") or site.start, site.start)
    frontier = [(0.0, 0, start, None)]   # (score, depth, url, via link text); ranked afresh each step
    seen, steps, blockers, notes = set(), [], [], []
    brand = words(urlparse(site.start).hostname.removeprefix("www.").split(".")[0]) if urlparse(site.start).hostname else set()
    contact_goal = kind == "action" and bool(words(goal) & SYNONYMS["contact"]) or bool(words(goal) & {"email", "phone"})
    best_contact = None      # a contact link that might serve the task, if no page offers anything better
    best_find = (0.0, None, 0)
    sitemap_added = False
    visited_sections: set[str] = set()
    t0 = time.monotonic()

    def passed(v, depth, needle=None, **extra):
        shown = site.show(needle) if needle else None
        if shown:
            steps.append({"action": "found", "url": v.url, **shown})
        return _result(task, "explorer", True, steps, blockers, notes, t0, answer_url=v.url, clicks=depth,
                       **_orphan(site, v, notes), **extra)

    def opened():
        return sum(s["action"] == "open" for s in steps)

    while frontier and opened() < max_steps:
        frontier.sort(key=lambda x: _priority(x, visited_sections))
        _, depth, url, via = frontier.pop(0)
        if page_key(url) in seen:
            continue
        seen.add(page_key(url))
        v = site.view(url)
        visited_sections.add(_section(v.url))
        if page_key(v.url) != page_key(url):       # redirected to a page already read
            if page_key(v.url) in seen:
                continue
            seen.add(page_key(v.url))
        steps += [_open_step(v, via=via, depth=depth), *v.presses]
        blockers += [b for b in v.blockers if b not in blockers]
        notes += [n for n in v.notes if n not in notes]
        if kind == "find" and expect and found(expect, v.text):
            return passed(v, depth, expect[0], answer=_snippet(v.text, expect[0]))
        if kind == "find" and not expect:
            sc = answer_score(goal, v, brand)
            if sc >= 0.99 or (sc >= 0.75 and _names(goal)):      # a page about the named thing: stop here
                return passed(v, depth, answer=(v.title or "") + ": " + v.text[:160], confidence=round(sc, 2), verified=False,
                              note="No expected answer set: judged by the page's title, headings and text. "
                                   "Add expect: to check the answer itself.")
            if sc > best_find[0]:
                best_find = (sc, v, depth)
        if kind == "action":
            best = max(v.forms, key=lambda f: form_fit(f, goal), default=None)
            if best and form_fit(best, goal) >= 0.34:
                values = {f["name"]: _sample_value(f) for f in best.fields if f["name"]}
                fill = site.try_form(best, values)
                steps.append({"action": "fill_form", "url": v.url, "shot": fill.pop("shot", None), "result": fill})
                return _result(task, "explorer", fill["ok"], steps, blockers, notes, t0, answer_url=v.url,
                               clicks=depth, form=best.to_dict(),
                               reason=None if fill["ok"] else "; ".join(fill["form_problems"] or fill["missing_required"]) or "Form can't be completed")
        for text, link in v.links:
            if link not in seen:
                lw = words(text) | words(urlparse(link).path.replace("-", " ").replace("/", " "))
                score = link_score(g, lw, link, visited_sections)
                score += 0.5 if any(x in lw for x in ("contact", "book", "pricing", "prices")) and kind == "action" else 0
                frontier.append((score, depth + 1, link, text))
        # Nothing linked from here matches the task: look at the sitemap's URLs, as an agent reading
        # sitemap.xml or llms.txt would.
        if not sitemap_added and (not frontier or max(f[0] for f in frontier) < 0.7):
            sitemap_added = True
            for link in site.map_urls():
                if page_key(link) not in seen:
                    lw = words(urlparse(link).path.replace("-", " ").replace("/", " "))
                    # Pages that don't look related come last, but are still read before saying the site lacks something.
                    frontier.append((link_score(g, lw, link, visited_sections) or -1.0, depth + 1, link, "sitemap"))
        route, settles = contact_route(goal, v.contacts) if contact_goal else ([], False)
        if route:
            answer = "Contact by " + " or ".join(sorted({k for k, _ in route})) + ": " + ", ".join(x for _, x in route[:3])
            if settles:
                return passed(v, depth, route[0][1], answer=answer,
                              note="No form: the contact route is a link an agent can hand to the user, not complete itself.")
            best_contact = best_contact or (v, depth, answer)
    if best_contact:
        v, depth, answer = best_contact
        return passed(v, depth, answer=answer, verified=False,
                      note="No booking form found. A contact link may lead to a booking, so check this by hand.")
    if kind == "find" and not expect and best_find[0] >= 0.75:
        sc, v, depth = best_find
        return passed(v, depth, answer=(v.title or "") + ": " + v.text[:160], confidence=round(sc, 2), verified=False,
                      note="Likely answer: most of the task's words are on this page. Add expect: to check it.")
    read_all = not frontier
    reason = f"Read {opened()} page{'s' * (opened() != 1)}, every one it could find" if read_all else \
        f"Stopped after {opened()} pages, with more left to read"
    if kind == "find" and not expect and best_find[1] is not None and best_find[0] > 0:
        reason += f"; closest page {urlparse(best_find[1].url).path or '/'} covers {round(100 * best_find[0])}% of the task's words"
    if blockers:
        reason += f"; blocked: {blockers[0]}"
    return _result(task, "explorer", False, steps, blockers, notes, t0, reason=reason, read_all=read_all)


def _orphan(site: Site, v: View, notes: list) -> dict:
    """Flag an answer on a page that only the sitemap mentions: people and most agents would miss it."""
    key = page_key(v.url)
    others = [p for p in site.cache.values() if page_key(p.url) != key]      # a page's own menu links to itself
    if key == page_key(site.start) or any(page_key(u) == key for p in others for _, u in p.links):
        return {}
    notes.append(f"No page the agent read links to {urlparse(v.url).path}. It was only found in the sitemap or llms.txt.")
    return {"sitemap_only": True}


def _open_step(v: View, **extra) -> dict:
    s = {"action": "open", "url": v.url, "status": v.status, **extra}
    for k in ("blockers", "shot", "how"):
        if getattr(v, k):
            s[k] = list(v.blockers) if k == "blockers" else getattr(v, k)
    return s


def _sample_value(f: dict) -> str:
    t, lab = f["type"], (f["label"] or f["name"]).lower()
    if t == "email" or "email" in lab:
        return "agent.test@example.com"
    if t == "tel" or "phone" in lab:
        return "+44 1234 567890"
    if t in ("date",) or "date" in lab:
        return "2027-01-15"
    if f.get("options"):
        return next((o for o in f["options"] if o), "")
    if t == "checkbox":
        return "on"
    return "Agent test"


def _snippet(text: str, needle: str, width: int = 140) -> str:
    i = text.lower().find(needle.lower())
    if i < 0:
        return text[:width]
    a, b = max(0, i - width // 2), min(len(text), i + max(width // 2, len(needle)))
    if a:                                      # start and end on whole words, without cutting the needle
        gap = text.find(" ", a, i)
        a = gap + 1 if gap >= 0 else i
    if b < len(text):
        gap = text.rfind(" ", i + len(needle), b + 1)
        b = gap if gap >= 0 else i + len(needle)
    return text[a:b].strip()


def _result(task, agent, ok, steps, blockers, notes, t0, reason=None, verified=True, **extra):
    return {"goal": task["goal"], "type": task.get("type", "find"), "agent": agent, "success": bool(ok),
            "verified": bool(ok) and verified,
            "steps": steps, "pages": len([s for s in steps if s["action"] == "open"]),
            "seconds": round(time.monotonic() - t0, 1), "blockers": blockers, "notes": notes,
            "reason": None if ok else reason, **extra}


# ---------------------------------------------------------------- Claude agent

TOOLS = [
    {"name": "open_url", "description": "Open a page on the site and read it. Returns the title, text, "
     "numbered links and numbered forms.", "input_schema": {"type": "object", "properties": {
         "url": {"type": "string", "description": "Absolute URL or a path on this site"}}, "required": ["url"]}},
    {"name": "follow_link", "description": "Follow link number n from the page you last opened.",
     "input_schema": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}},
    {"name": "fill_form", "description": "Fill in form number n on the current page and press its submit "
     "button. This is a test: nothing is sent, you get back whether the submission would work.",
     "input_schema": {"type": "object", "properties": {
         "n": {"type": "integer"}, "values": {"type": "object", "description": "field name -> value",
                                              "additionalProperties": {"type": "string"}}},
         "required": ["n", "values"]}},
    {"name": "finish", "description": "End the task. Give the answer (for find tasks) or say what you did, "
     "or explain why you couldn't.", "input_schema": {"type": "object", "properties": {
         "success": {"type": "boolean"}, "answer": {"type": "string"},
         "evidence_url": {"type": "string"}}, "required": ["success", "answer"]}},
]

AGENT_SYSTEM = (
    "You are a browsing agent working for a user on one website. Use only what the site shows you; "
    "don't use outside knowledge. Work like a real assistant would: open pages, follow links, and use forms. "
    "Forms are test-only, so use realistic made-up details (name 'Agent Test', email agent.test@example.com). "
    "Finish as soon as you have the answer or have completed the action, or when you are stuck. "
    "In your answer, quote the exact words from the page."
)


def _render(v: View) -> str:
    out = [f"URL: {v.url}", f"Status: {v.status}", f"Title: {v.title}"]
    if v.blockers:
        out.append("Problems: " + "; ".join(v.blockers))
    out.append("Text: " + (v.text[:TEXT_LIMIT] + (" …" if len(v.text) > TEXT_LIMIT else "")))
    out.append("Links:")
    out += [f"  [{i}] {t or '(no text)'} -> {u}" for i, (t, u) in enumerate(v.links[:80])]
    for i, f in enumerate(v.forms):
        out.append(f"Form [{i}] {f.method.upper()} {f.action}, submit button: {f.submit or 'none'}")
        out += [f"    field {x['name'] or '(no name)'} ({x['type']}{', required' if x['required'] else ''}): "
                f"label '{x['label']}'" + (f" options {x['options'][:10]}" if x['options'] else "") for x in f.fields]
    return "\n".join(out)


class HtmlTools:
    """What Claude can do when it reads the site's HTML: open pages, follow links, check a form."""
    system = AGENT_SYSTEM
    tools = TOOLS

    def __init__(self, site: Site):
        self.site, self.current = site, None

    def call(self, name: str, inp: dict, steps: list) -> tuple[str, bool]:
        """(what Claude sees, whether it's an error). Adds what happened to steps."""
        site, current = self.site, self.current
        if name == "open_url" and isinstance(inp.get("url"), str):
            url = normalise(inp["url"], site.start)
            if not same_site(url, site.start):
                return "That URL is on another site; stay on this one.", True
            self.current = site.view(url)
            steps.append(_open_step(self.current))
            return _render(self.current), False
        if name == "follow_link" and isinstance(inp.get("n"), int):
            if current and 0 <= inp["n"] < len(current.links):
                text, link = current.links[inp["n"]]
                self.current = site.view(link)
                steps += [_open_step(self.current, via=text), *self.current.presses]
                return _render(self.current), False
            return "No link with that number on the current page.", True
        if name == "fill_form" and isinstance(inp.get("n"), int):
            if current and 0 <= inp["n"] < len(current.forms):
                form = current.forms[inp["n"]]
                vals = inp.get("values") if isinstance(inp.get("values"), dict) else {}
                res = site.try_form(form, vals)
                steps.append({"action": "fill_form", "url": current.url, "result": res})
                if res["ok"]:
                    return "The form is complete. (Test mode: it was not sent.)", False
                return ("The form can't be submitted: "
                        + "; ".join(res["form_problems"] + [f"missing {m}" for m in res["missing_required"]])), True
            return "No form with that number on the current page.", True
        return "Bad arguments.", True


def claude_agent(site: Site, task: dict, max_steps: int = 15, model: str | None = None, client=None) -> dict:
    from . import claude as cl
    c = client or cl.client()
    env = site.tools() if hasattr(site, "tools") else HtmlTools(site)
    goal, kind = task["goal"], task.get("type", "find")
    t0 = time.monotonic()
    steps: list = []
    messages = [{"role": "user", "content": f"Website: {site.start}\nTask ({kind}): {goal}\nStart by opening the home page."}]
    usage = {"input_tokens": 0, "output_tokens": 0}
    final, error = None, None
    for _ in range(max_steps + 3):
        resp = cl._create(c, model=model or cl.DEFAULT_MODEL, max_tokens=4000, system=env.system,
                          tools=env.tools, messages=messages, output_config={"effort": "low"})
        u = getattr(resp, "usage", None)
        if u:
            usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
        if resp.stop_reason == "refusal":
            error = "The model declined this task."
            final = {"success": False, "answer": error}
            break
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        if not calls:
            final = {"success": False, "answer": " ".join(getattr(b, "text", "") for b in resp.content).strip()
                     or "Stopped without finishing."}
            break
        results = []
        for b in calls:
            inp = b.input if isinstance(b.input, dict) else {}
            if b.name == "finish":
                final = {"success": bool(inp.get("success")), "answer": str(inp.get("answer") or ""),
                         "evidence_url": inp.get("evidence_url")}
                out, err = "ok", False
            elif sum(s["action"] != "press" for s in steps) >= max_steps:
                out, err = "Step limit reached. Call finish now.", True
            else:
                out, err = env.call(b.name, inp, steps)
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, **({"is_error": True} if err else {})})
        messages.append({"role": "user", "content": results})
        if final:
            break
    final = final or {"success": False, "answer": "Ran out of steps."}
    pages = list(site.cache.values())
    blockers = list(dict.fromkeys(x for v in pages for x in v.blockers))
    notes = list(dict.fromkeys(x for v in pages for x in v.notes))
    ok = final["success"]
    expect = task.get("expect") or []
    if kind == "find" and expect:
        ok = found(expect, final["answer"])                 # the agent's claim is checked, not trusted
    elif kind == "find" and ok:
        # No expected words: the answer must at least be on a page the agent read, and a price needs an amount.
        read = " ".join(v.text for v in pages).lower()
        amount = AMOUNT.search(final["answer"] or "")
        if set(words(task["goal"])) & PRICE_WORDS and not (amount and amount.group(0).lower() in read):
            ok, final["answer"] = False, "No price amount found on the pages read. " + (final["answer"] or "")
    if kind == "action":
        fills = [s for s in steps if s["action"] == "fill_form"]
        ok = bool(fills) and fills[-1]["result"]["ok"] and final["success"]
    shown = site.show(expect[0]) if ok and kind == "find" and expect else None
    if shown:
        steps.append({"action": "found", **shown})
    clicks = len([s for s in steps if s["action"] == "open"]) - 1
    return _result(task, "claude", ok, steps, blockers, notes, t0, verified=kind != "find" or bool(expect),
                   reason=None if ok else final["answer"][:400], answer=final["answer"][:1000],
                   answer_url=final.get("evidence_url"), clicks=max(clicks, 0), usage=usage,
                   wrong_answer=kind == "find" and final["success"] and not ok, error=error)


# ---------------------------------------------------------------- site checks and the run

def site_checks(site: Site) -> list[dict]:
    """Static agent-readiness checks on the start page and robots.txt."""
    home = site.view(site.start)
    checks = []
    ok = home.status is not None and home.status < 400
    checks.append({"check": "Home page loads", "status": "pass" if ok else "fail",
                   "detail": "" if ok else (home.blockers[0] if home.blockers else f"HTTP {home.status}")
                   + ". Every agent task starts here, so nothing else on this page can be judged."})
    r = site.http.get(origin(site.start) + "/robots.txt")
    rp = RobotFileParser()
    rp.parse((r.text if r.ok else "").splitlines())
    for token in AGENT_UAS:
        allowed = rp.can_fetch(token, site.start)
        checks.append({"check": f"robots.txt lets {token} fetch pages", "status": "pass" if allowed else "fail",
                       "detail": "" if allowed else f"{token} fetches pages when a user asks an assistant about you."})
    ll = site.http.get(origin(site.start) + "/llms.txt")
    has_llms = ll.ok and bool(ll.text.strip())
    checks.append({"check": "llms.txt present", "status": "pass" if has_llms else "warn",
                   "detail": "" if has_llms else "There is no /llms.txt file. It's optional: a short map of the key pages for agents."})
    unlabeled = [p for f in home.forms for p in f.problems]
    checks.append({"check": "Home page forms are labelled and submittable",
                   "status": "pass" if not unlabeled else "fail", "detail": "; ".join(unlabeled[:5])})
    thin = [n for n in home.notes if n.startswith("Very little text")]
    other = [n for n in home.notes if n not in thin]
    checks.append({"check": "Links and buttons are real elements",
                   "status": "pass" if not other else "warn", "detail": "; ".join(other)})
    if ok:
        needs_js = any("JavaScript" in b for b in home.blockers)
        checks.append({"check": "Main content readable without JavaScript",
                       "status": "fail" if needs_js else "warn" if thin else "pass", "detail": "; ".join(thin)})
    else:
        for c in checks:
            if c["check"].startswith(("Home page forms", "Links and buttons")):
                c.update(status="manual", detail="Not checked: the home page didn't load.")
    return checks


def load_tasks(path: str) -> dict:
    import yaml
    with open(path) as f:
        cfg = yaml.safe_load(f)
    cfg["tasks"] = [t if isinstance(t, dict) else {"goal": t} for t in cfg.get("tasks") or []]
    return cfg


def _attempt(site: Site, task: dict, agent: str, max_steps: int, model, client) -> dict:
    """One try at one task, with its verdict and cause."""
    t0 = time.monotonic()
    try:
        r = claude_agent(site, task, max_steps, model, client) if agent == "claude" else explore(site, task, max_steps)
    except Exception as e:  # noqa: BLE001  (an API or browser failure is reported, and the other tasks still run)
        msg = f"{type(e).__name__}: {e}"[:300]
        r = _result(task, agent, False, [], [], [], t0, reason=f"The test broke: {msg}", error=msg)
    r.update(site.close())
    host = urlparse(site.start).hostname or ""
    brand = words(host.removeprefix("www.").split(".")[0])
    goal_words = words(_phrases(task["goal"])) - GOAL_STOP - brand
    pages = [v for v in site.cache.values() if not v.blockers]
    near = max(pages, key=lambda v: closeness(task["goal"], v, brand), default=None)
    close = closeness(task["goal"], near, brand) if near else 0.0
    if not r["success"] and near and close >= 0.5:
        r["closest_url"] = near.url
    wanted = set().union(*(_expand(w) for w in goal_words)) if goal_words else set()
    fakes = [t for v in pages for t in v.fake_controls if words(t) & wanted]
    if fakes:
        r["unclear_controls"] = list(dict.fromkeys(fakes))[:5]

    def relevant(step):
        text = f"{step.get('via') or ''} {urlparse(step['url']).path.replace('-', ' ').replace('/', ' ')}"
        return bool(words(text) & wanted)
    return outcomes.classify(r, close, relevant)


def run(site_url: str, tasks: list[dict], agent: str = "explorer", user_agents: list[str] | None = None,
        max_steps: int = 15, model: str | None = None, progress=None, client=None, repeats: int = 1,
        live: bool = False, media_dir: str | None = None, standards: bool = True) -> dict:
    """Try every task as every user agent, `repeats` times each.

    live: use a real browser that clicks and types, and save a video and screenshots to media_dir."""
    user_agents = user_agents or ["browser"]
    repeats = max(1, min(int(repeats or 1), 10))
    rows = []
    checks = site_checks(Site(site_url))
    browser = None
    if live:
        from . import agent_browser
        browser = agent_browser.Browser(media_dir)
        checks.append(agent_browser.fits_screen(browser, site_url))
    try:
        for ua in user_agents:
            fetched: dict = {}      # pages already read as this agent, so a second task doesn't fetch them again
            for t in tasks:
                t = t if isinstance(t, dict) else {"goal": t}
                tries = []
                for n in range(repeats):
                    token = None if ua == "browser" else ua
                    site = browser.site(site_url, token, t) if browser else \
                        Site(site_url, token, fetched=fetched if n == 0 else None)     # a repeat fetches everything again
                    tries.append(_attempt(site, t, agent, max_steps, model, client))
                r = outcomes.combine(tries)
                r.update(user_agent=ua, expect=t.get("expect") or [])
                rows.append(r)
                if progress:
                    progress(ua, t["goal"], r["success"])
    finally:
        if browser:
            browser.close()
    # The score counts confirmed passes: an expected answer found, a form that would submit, a contact
    # link. Passes judged only on matching words are "likely" and listed separately for a person to check.
    s = outcomes.summarise(rows)
    s["by_user_agent"] = {ua: {k: v for k, v in outcomes.summarise([r for r in rows if r["user_agent"] == ua]).items()
                               if k != "causes"} for ua in user_agents}
    s["avg_pages"] = round(sum(r["pages"] for r in rows) / len(rows), 1) if rows else None
    usage = [a["usage"] for r in rows for a in r.get("attempts") or [r] if a.get("usage")]
    if usage:
        from . import claude as cl, costs
        total = {k: sum(u.get(k, 0) for u in usage) for k in ("input_tokens", "output_tokens")}
        s.update(usage=total, cost_usd=costs.cost_of("claude", model or cl.DEFAULT_MODEL, total))
    return {"site": normalise(site_url), "agent": agent, "user_agents": user_agents, "repeats": repeats,
            "mode": "live" if live else "html", "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "video_note": browser.video_note if browser else None,
            "summary": s, "site_checks": checks,
            "standards": _standards(site_url) if standards else [], "results": rows}


def _standards(url: str) -> list[dict]:
    from . import standards
    return standards.run(url)
