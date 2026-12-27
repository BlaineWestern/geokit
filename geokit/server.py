"""Local web API and dashboard for geokit.

    geokit serve --data-dir ./geokit-data --port 8000

Runs jobs in background threads, saves each result as JSON in data-dir/runs,
keeps prompt/brand configs in data-dir/configs, and serves the built dashboard
(geokit/web) at /. Binds to 127.0.0.1 by default: it is a local tool with no login.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import traceback
import uuid
from pathlib import Path

import yaml
import secrets
import urllib.parse

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import insights
from .report import kind as detect_kind

WEB_DIR = Path(__file__).parent / "web"
URL_KINDS = ["checklist", "audit", "ai_access", "entity", "content", "cwv", "render", "social"]
CONFIG_KINDS = ["visibility", "accuracy"]
SITE_CONFIG_KINDS = ["magpie", "prompt_strategy", "persona_content"]   # a site URL plus a brand config
FILE_KINDS = ["gsc", "referrals", "redirects", "logs", "coverage"]       # CSV pasted or uploaded in the dashboard
RUN_KINDS = ["pr_targets", "compare"]                # built from saved visibility runs
GOOGLE_KINDS = ["search_console", "ga4", "opportunities", "brief", "impact", "plan"]   # live Google data
SAVE_AS = {"ga4": "referrals", "plan": "rewrite_plan"}   # job kind -> saved result kind
OBJECTIVE_KINDS = ["objectives"]                     # a brand config: tests what its objectives need, then judges them
DATA_KINDS = ["briefing"]                            # built from everything saved so far
KINDS = URL_KINDS + CONFIG_KINDS + SITE_CONFIG_KINDS + FILE_KINDS + RUN_KINDS + DATA_KINDS + GOOGLE_KINDS + OBJECTIVE_KINDS
SAFE_NAME = re.compile(r"^[\w.-]+$")
MEDIA_ID = re.compile(r"^[0-9a-f]{12}\Z")
MEDIA_NAME = re.compile(r"^t\d{3,6}(-\d{2,4})?\.(jpg|webm)\Z")


class JobRequest(BaseModel):
    kind: str
    url: str | None = None
    config: str | None = None          # config file name in data-dir/configs
    max_pages: int = 100
    query: str | None = None
    fanout: bool = False
    engines: list[str] | None = None
    runs: int | None = None
    judge: bool = False
    brand: str | None = None
    csv_text: str | None = None        # gsc, referrals, redirects
    brand_terms: list[str] | None = None
    run_ids: list[str] | None = None   # pr_targets (any number), compare (baseline, test)
    fetch: bool = False
    brief: bool = False
    label: str | None = None
    with_cwv: bool = False
    with_render: bool = False
    urls: list[str] | None = None      # social: extra pages to check
    sitemap_pages: int = 0             # social: also check up to N sitemap pages
    site: str | None = None            # Search Console site (default: saved Google settings)
    property: str | None = None        # GA4 property ID
    days: int = 28
    inspect: int = 0                   # URL Inspection on the top N pages
    changed: str | None = None         # impact: date the change went live
    competitors: list[str] | None = None
    llm: bool = False
    top: int = 5
    agent: str = "explorer"            # magpie: explorer (free) or claude (paid)
    user_agents: list[str] | None = None   # magpie: browser, ChatGPT-User, Claude-User, Perplexity-User
    live: bool = False                 # magpie: click through the site in a real browser and record it
    repeats: int = 1                   # magpie: tries per task
    paid: bool = False                 # objectives: also ask the AI models, through paid APIs
    tier: str = "light"                # prompt_strategy: light or in-depth
    autocomplete: bool = False         # prompt_strategy


class GoogleClientBody(BaseModel):
    text: str


class GoogleSettings(BaseModel):
    site: str | None = None
    property: str | None = None
    auto_refresh: bool | None = None


class CaptureSettings(BaseModel):
    enabled: bool | None = None
    assets: bool | None = None


class ExportBody(BaseModel):
    at: str | None = None
    screenshots: bool = False
    live_assets: bool = False


class TopicsBody(BaseModel):
    topics: list[str]


class FixPromptBody(BaseModel):
    ids: list[str] | None = None       # issue ids; default all open issues
    run: str | None = None
    project: str | None = None


class ObjectivesBody(BaseModel):
    objectives: list[dict]


class ConfigBody(BaseModel):
    text: str


class IssueState(BaseModel):
    id: str
    status: str | None = None
    owner: str | None = None


class ExperimentBody(BaseModel):
    name: str
    hypothesis: str | None = None
    issue_id: str | None = None
    urls: list[str] | None = None
    metric: str = "Brand mention rate"
    baseline_run: str | None = None
    test_run: str | None = None
    status: str | None = None
    changed: str | None = None    # Google metrics: date the change went live (default: experiment start)


class ScheduleBody(BaseModel):
    job: JobRequest
    every_days: int = 7


class BrandingBody(BaseModel):
    client: str | None = None
    agency: str | None = None
    logo: str | None = None     # data: URI
    color: str | None = None    # #rrggbb, used for the report's header rule only


class NoteBody(BaseModel):
    date: str
    label: str


class PromptEdit(BaseModel):
    add: list[dict] | None = None      # [{"text": ..., "tags": [...]}]
    remove: list[str] | None = None    # prompt texts


def with_country(tags: str | None, country: str | None, persona: str | None = None) -> list[str] | None:
    """Countries and personas travel to the insights filters as "country:XX" and "persona:name" tags."""
    t = [x.strip() for x in (tags or "").split(",") if x.strip()]
    t += [f"country:{c.strip()}" for c in (country or "").split(",") if c.strip()]
    t += [f"persona:{c.strip()}" for c in (persona or "").split(",") if c.strip()]
    return t or None


def headline(d: dict, k: str) -> dict:
    """A short label and number for lists and overview tiles."""
    s = d.get("summary", {})
    if k == "audit":
        return {"target": d.get("start_url"), "metric": "Health", "value": s.get("health_score"), "unit": "/100"}
    if k == "ai_access":
        return {"target": d.get("url"), "metric": "AI access", "value": d.get("score"), "unit": "/100"}
    if k == "entity":
        return {"target": d.get("url"), "metric": "Fixes", "value": len(d.get("recommendations", [])), "unit": ""}
    if k == "content":
        return {"target": d.get("url"), "metric": "Structure", "value": d.get("structure_score"), "unit": "/100"}
    if k == "visibility":
        brand = next((e for e in s.get("by_engine", {}).get("all", {}).get("entities", []) if e["is_brand"]), {})
        return {"target": d.get("brand"), "metric": "Mentioned",
                "value": round(100 * brand.get("mention_rate", 0)), "unit": "%"}
    if k == "accuracy":
        return {"target": d.get("brand"), "metric": "Accurate",
                "value": round(100 * s.get("accuracy_rate", 0)), "unit": "%"}
    if k == "checklist":
        return {"target": d.get("url"), "metric": "GEO checklist", "value": s.get("score"), "unit": "/100"}
    if k == "gsc":
        return {"target": "Search Console", "metric": "Prompts found", "value": len(d.get("suggested_prompts", [])), "unit": ""}
    if k == "pr_targets":
        return {"target": d.get("brand"), "metric": "PR targets", "value": len(d.get("targets", [])), "unit": ""}
    if k == "compare":
        return {"target": d.get("label"), "metric": d.get("verdict"), "value": None, "unit": ""}
    if k == "referrals":
        return {"target": "GA4", "metric": "AI share", "value": round(100 * d.get("ai_share", 0), 1), "unit": "%"}
    if k == "cwv":
        return {"target": (d.get("pages") or [{}])[0].get("url"), "metric": "Pass CWV",
                "value": d.get("passing_field_cwv"), "unit": f"/{len(d.get('pages', []))}"}
    if k == "render":
        return {"target": d.get("url"), "metric": d.get("verdict"), "value": None, "unit": ""}
    if k == "social":
        return {"target": d.get("url"), "metric": "Social previews", "value": d.get("summary", {}).get("score"), "unit": "/100"}
    if k == "redirects":
        return {"target": "redirect map", "metric": "Passing", "value": d.get("passed"), "unit": f"/{d.get('checked')}"}
    if k == "logs":
        return {"target": "server logs", "metric": "AI bot hits", "value": d.get("ai_bot_hits"), "unit": ""}
    if k == "search_console":
        return {"target": d.get("site"), "metric": "Google clicks", "value": (d.get("totals") or {}).get("clicks"), "unit": ""}
    if k == "opportunities":
        return {"target": d.get("site"), "metric": "Pages to rewrite", "value": len(d.get("rewrite_first", [])), "unit": ""}
    if k == "brief":
        return {"target": d.get("url"), "metric": "Page score", "value": (d.get("page_score") or {}).get("score"), "unit": "/100"}
    if k == "impact":
        return {"target": d.get("url"), "metric": d.get("verdict"), "value": None, "unit": ""}
    if k == "rewrite_plan":
        return {"target": d.get("site"), "metric": "Briefs", "value": len(d.get("briefs", [])), "unit": ""}
    if k == "magpie":
        return {"target": d.get("site"), "metric": "Agent tasks done", "value": s.get("score"), "unit": "%"}
    if k == "prompt_strategy":
        return {"target": d.get("site") or d.get("brand"), "metric": f"Prompts ({d.get('tier')})", "value": d.get("size"), "unit": ""}
    if k == "persona_content":
        return {"target": d.get("site"), "metric": "Answer score", "value": s.get("avg_score"), "unit": "/100"}
    if k == "coverage":
        return {"target": d.get("brand"), "metric": "Followed links", "value": s.get("followed_links"), "unit": f"/{d.get('checked')}"}
    if k == "objectives":
        return {"target": d.get("brand"), "metric": "Objectives met", "value": s.get("met"), "unit": f"/{s.get('objectives')}"}
    if k == "briefing":
        return {"target": d.get("date"), "metric": (d.get("headline") or [""])[0][:60], "value": None, "unit": ""}
    return {"target": None, "metric": None, "value": None, "unit": ""}


def create_app(data_dir: str | Path = "geokit-data", scheduler_thread: bool = True) -> FastAPI:
    data = Path(data_dir).resolve()
    runs_dir, cfg_dir = data / "runs", data / "configs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    example = Path(__file__).parent.parent / "examples" / "agency-config.yaml"
    if not any(cfg_dir.iterdir()) and example.exists():
        (cfg_dir / "example.yaml").write_text(example.read_text())

    from . import captures as capmod
    import os as _os
    import shutil as _shutil
    media_dir = data / "agent-media"
    cap_db = data / "captures.db"
    cap_cfg = data / "capture.json"

    def cap_settings() -> dict:
        try:
            st = json.loads(cap_cfg.read_text())
        except (OSError, json.JSONDecodeError):
            st = {}
        return {"enabled": st.get("enabled", not _os.environ.get("GEOKIT_NO_CAPTURE")),
                "assets": st.get("assets", _os.environ.get("GEOKIT_CAPTURE_ASSETS", "") not in ("", "0"))}

    def apply_capture():
        st = cap_settings()
        if st["enabled"]:
            capmod.start(cap_db, assets=st["assets"])   # every page a scan fetches is saved, for snapshots
        else:
            capmod.stop()
    apply_capture()
    snaps_dir = data / "snapshots"

    jobs: dict[str, dict] = {}
    lock = threading.Lock()
    app = FastAPI(title="geokit", version="0.3.0")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                       allow_methods=["*"], allow_headers=["*"])

    def cfg_path(name: str) -> Path:
        if not name or not SAFE_NAME.match(name) or not name.endswith((".yaml", ".yml")):
            raise HTTPException(400, "Config names must be simple file names ending in .yaml")
        return cfg_dir / name

    def run_path(run_id: str) -> Path:
        if not SAFE_NAME.match(run_id):
            raise HTTPException(400, "Bad run id")
        return runs_dir / f"{run_id}.json"

    def save_run(kind: str, result: dict, run_id: str | None = None) -> str:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        run_id = run_id or f"{stamp}-{kind}-{uuid.uuid4().hex[:6]}"
        result = {**result, "_meta": {"id": run_id, "kind": kind, "created": dt.datetime.now().isoformat(timespec="seconds")}}
        run_path(run_id).write_text(json.dumps(result, default=str))
        return run_id

    def recent_visibility(n: int) -> list[dict]:
        out = []
        for p in sorted(runs_dir.glob("*-visibility-*.json"), reverse=True)[:n]:
            try:
                out.append(json.loads(p.read_text()))
            except json.JSONDecodeError:
                pass
        return out

    def execute(job_id: str, req: JobRequest):
        def log(*parts):
            with lock:
                jobs[job_id]["log"].append(" | ".join(str(p) for p in parts if p is not None))
                jobs[job_id]["log"] = jobs[job_id]["log"][-200:]
        try:
            if req.kind == "audit":
                from . import audit
                res = audit.run(req.url, max_pages=req.max_pages, progress=lambda n, u, s: log(n, s, u))
            elif req.kind == "ai_access":
                from . import ai_access
                res = ai_access.run(req.url)
            elif req.kind == "entity":
                from . import entity
                res = entity.run(req.url, req.brand)
            elif req.kind == "content":
                from . import content
                res = content.run(req.url, req.query, req.fanout)
            elif req.kind == "checklist":
                from . import checklist
                res = checklist.run(req.url, req.brand, req.query, req.max_pages, req.with_cwv, req.with_render,
                                    progress=lambda step: log("running", step))
            elif req.kind == "cwv":
                from . import cwv
                res = cwv.run([req.url])
            elif req.kind == "render":
                from . import render
                res = render.run(req.url)
            elif req.kind == "social":
                from . import social
                urls = [req.url] + [u for u in (req.urls or []) if u and u != req.url]
                res = social.run(urls, sitemap=min(req.sitemap_pages, 50) if req.sitemap_pages > 1 else 0,
                                 progress=lambda n, u: log(n, u))
            elif req.kind in FILE_KINDS:
                up = data / "uploads"
                up.mkdir(exist_ok=True)
                f = up / f"{job_id}-{req.kind}.csv"
                f.write_text(req.csv_text or "")
                if req.kind == "gsc":
                    from . import gsc
                    res = gsc.run(str(f), req.brand_terms)
                elif req.kind == "referrals":
                    from . import referrals
                    res = referrals.run(str(f))
                elif req.kind == "logs":
                    from . import logs as logmod
                    res = logmod.run([str(f)], verify_ips=req.fetch)
                elif req.kind == "coverage":
                    from . import coverage, visibility
                    cfg = visibility.load_config(str(cfg_path(req.config or "")))
                    res = coverage.run(coverage.read_urls(req.csv_text or ""), cfg["brand"], recent_visibility(3),
                                       progress=lambda u, st: log(st, u))
                else:
                    from . import redirects
                    res = redirects.run(str(f))
            elif req.kind == "pr_targets":
                from . import pr_targets
                res = pr_targets.run([str(run_path(i)) for i in req.run_ids], req.fetch, req.brief)
            elif req.kind == "compare":
                from . import compare
                res = compare.run(str(run_path(req.run_ids[0])), str(run_path(req.run_ids[1])), req.label)
            elif req.kind in GOOGLE_KINDS:
                res = run_google(req, log)
                if res is None:
                    with lock:
                        jobs[job_id].update(status="done", finished=dt.datetime.now().isoformat(timespec="seconds"))
                    return
            elif req.kind == "magpie":
                from . import magpie, objectives, visibility
                cfg = visibility.load_config(str(cfg_path(req.config or "")))
                tasks = objectives.agent_tasks(cfg)
                if not tasks:
                    raise ValueError("Add agent_tasks to the config (Brands & prompts › YAML), or an objective with a task")
                media = uuid.uuid4().hex[:12] if req.live else None
                res = magpie.run(req.url, tasks, req.agent, req.user_agents or ["browser"], repeats=req.repeats, live=req.live,
                                 media_dir=str(media_dir / media) if media else None,
                                 progress=lambda ua, g, ok: log(ua, g[:70], "done" if ok else "failed"))
                res["media"] = media
            elif req.kind == "prompt_strategy":
                from . import prompts as pmod
                res = pmod.run(str(cfg_path(req.config or "")), req.url, req.tier, None, req.autocomplete, req.judge,
                               max_pages=min(req.max_pages, 80), progress=lambda n, u, st: log(n, st, u))
            elif req.kind == "persona_content":
                from . import persona_content, visibility
                cfg = visibility.load_config(str(cfg_path(req.config or "")))
                pages = persona_content.fetch_pages(req.url, min(req.max_pages, 80), progress=lambda n, u, st: log(n, st, u))
                res = persona_content.build(cfg, pages, recent_visibility(3), req.judge)
                res["site"] = req.url
            elif req.kind == "objectives":
                run_id = run_objectives(req, log)
                with lock:
                    jobs[job_id].update(status="done", run_id=run_id, finished=dt.datetime.now().isoformat(timespec="seconds"))
                return
            elif req.kind == "briefing":
                from . import briefing
                res = briefing.build(briefing.load_runs(runs_dir))
            elif req.kind in ("visibility", "accuracy"):
                from . import visibility
                cfg = visibility.load_config(str(cfg_path(req.config or "")))
                if req.kind == "visibility":
                    res = visibility.run(cfg, req.engines, req.runs, req.judge,
                                         progress=lambda e, p, err: log(e, p[:70], err))
                    visibility.save(res, str(data / "history"))
                else:
                    from . import accuracy
                    res = accuracy.run(cfg, req.engines, progress=lambda e, q, err: log(e, q[:70], err))
            else:
                raise ValueError(f"Unknown job kind {req.kind}")
            extra = res.pop("_extra_runs", None) if isinstance(res, dict) else None
            run_id = save_run(SAVE_AS.get(req.kind, req.kind), res)
            with lock:
                jobs[job_id].update(status="done", run_id=run_id, finished=dt.datetime.now().isoformat(timespec="seconds"),
                                    **({"extra_runs": extra} if extra else {}))
            if req.kind in URL_KINDS + CONFIG_KINDS:
                auto_refresh_google()
        except Exception as e:  # noqa: BLE001
            with lock:
                jobs[job_id].update(status="failed", error=f"{type(e).__name__}: {e}",
                                    trace=traceback.format_exc()[-2000:])


    # ---------- objectives ----------
    def only_brand() -> bool:
        return len(list(cfg_dir.glob("*.y*ml"))) == 1

    def run_objectives(req: JobRequest, log) -> str:
        """Test a brand's objectives. Each scan it needs runs as its own job, so its result is saved and listed like any other."""
        from . import objectives, visibility
        cfg = visibility.load_config(str(cfg_path(req.config or "")))
        url = req.url or objectives.site_of(cfg)

        def scan(kind: str):
            if kind not in CONFIG_KINDS and not url:
                raise ValueError("Add the site's address to the brand: a domains: entry, or site:")
            sub = JobRequest(**{**req.model_dump(), "kind": kind, "url": url})
            sid = uuid.uuid4().hex[:10]
            with lock:
                jobs[sid] = new_job(sid, sub)
            execute(sid, sub)
            if jobs[sid]["status"] == "failed":
                raise RuntimeError(jobs[sid]["error"])
        return objectives.test_all(cfg, runs, scan, lambda d, rid: save_run("objectives", d, rid), req.paid, only_brand(), log)

    # ---------- live Google data ----------
    from . import google as gmod
    pending_logins: dict[str, dict] = {}

    def gsettings() -> dict:
        return gmod.load_settings()

    def need_site(req: JobRequest) -> str:
        site = req.site or gsettings().get("site")
        if not site:
            raise HTTPException(400, "Connect Google and pick a Search Console site first (Search > Connect)")
        if not gmod.credential_source():
            raise HTTPException(400, "Google isn't connected yet. Use Search > Connect Google.")
        return site

    def latest(kind: str, max_age_h: float | None = None, where=None) -> dict | None:
        for m in runs.metas(kind):
            d = runs.load(m["id"])
            if where and not where(d):
                continue
            if max_age_h is not None:
                try:
                    age = (dt.datetime.now() - dt.datetime.fromisoformat(m.get("created") or "")).total_seconds() / 3600
                except ValueError:
                    continue
                if age > max_age_h:
                    return None
            return d
        return None

    def fresh_snapshot(site: str, days: int, log, max_age_h: float = 20) -> dict:
        snap = latest("search_console", max_age_h, lambda d: d.get("site") == site and d.get("days") == days)
        if snap:
            log("using Search Console data pulled", snap.get("pulled"))
            return snap
        from . import search_console as sc
        snap = sc.pull(site, days=days, progress=lambda st: log("search console", st))
        save_run("search_console", snap)
        return snap

    def fresh_ga4(prop: str | None, days: int, log) -> dict | None:
        if not prop:
            return None
        d = latest("referrals", 20, lambda d: d.get("live") and d.get("property") == gmod.normalise_property(prop) and d.get("days") == days)
        if d:
            return d
        from . import analytics
        try:
            d = analytics.pull(prop, days=days, progress=lambda st: log("GA4", st))
        except gmod.GoogleError as e:
            log("GA4 skipped", str(e))
            return None
        save_run("referrals", d)
        return d

    def run_google(req: JobRequest, log) -> dict | None:
        site = req.site or gsettings().get("site")
        prop = req.property or gsettings().get("property")
        if req.kind == "search_console":
            from . import search_console as sc
            return sc.pull(site, days=req.days, inspect_top=req.inspect, progress=lambda st: log("search console", st))
        if req.kind == "ga4":
            from . import analytics
            return analytics.pull(prop, days=req.days, progress=lambda st: log("GA4", st))
        if req.kind == "opportunities":
            from . import opportunities as opp
            return opp.analyse(fresh_snapshot(site, req.days, log), fresh_ga4(prop, req.days, log), req.brand_terms)
        if req.kind == "brief":
            from . import brief
            snap = fresh_snapshot(site, req.days, log) if site and gmod.credential_source() else None
            vis = [runs.load(i) for i in (req.run_ids or [m["id"] for m in runs.metas("visibility")[:3]])]
            return brief.build(req.url, snap, req.competitors, vis, True, req.query, req.llm, None,
                               fresh_ga4(prop, req.days, log) if snap else None, progress=lambda st: log(st))
        if req.kind == "impact":
            from . import impact
            return impact.run(site, req.url, req.changed, req.days, prop)
        if req.kind == "plan":
            from . import plan
            vis = [runs.load(m["id"]) for m in runs.metas("visibility")[:3]]
            res = plan.run(site, prop, req.days, req.top, req.brand_terms, vis, True, req.llm, None, None,
                           progress=lambda *p: log(*p))
            ids = [save_run("search_console", res.pop("_snapshot")), save_run("opportunities", res.pop("_opportunities"))]
            g = res.pop("_ga4")
            if g:
                ids.append(save_run("referrals", g))
            for item, b in zip(res["briefs"], res.pop("_briefs")):
                item["run_id"] = save_run("brief", b)
                ids.append(item["run_id"])
            res["_extra_runs"] = ids
            return res
        return None

    refresh_state = {"last": 0.0}

    def auto_refresh_google():
        """After a scan, pull fresh Google data if it's connected and the last pull is a day old."""
        s = gsettings()
        if not s.get("site") or not s.get("auto_refresh", True) or not gmod.credential_source():
            return
        import time as _t
        if _t.time() - refresh_state["last"] < 3600 or latest("search_console", 20, lambda d: d.get("site") == s["site"]):
            return
        refresh_state["last"] = _t.time()
        try:
            launch(JobRequest(kind="opportunities", site=s["site"], property=s.get("property")))
        except HTTPException:
            pass

    @app.get("/api/health")
    def health():
        return {"ok": True, "data_dir": str(data)}

    @app.get("/api/runs")
    def list_runs(kind: str | None = None, limit: int = 200):
        out = []
        for p in sorted(runs_dir.glob("*.json"), reverse=True):
            try:
                d = json.loads(p.read_text())
            except json.JSONDecodeError:
                continue
            meta = d.get("_meta") or {"id": p.stem, "kind": detect_kind(d), "created": None}
            if kind and meta["kind"] != kind:
                continue
            out.append({**meta, **headline(d, meta["kind"])})
            if len(out) >= limit:
                break
        return out

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        p = run_path(run_id)
        if not p.exists():
            raise HTTPException(404, "Run not found")
        return json.loads(p.read_text())

    @app.delete("/api/runs/{run_id}")
    def delete_run(run_id: str):
        p = run_path(run_id)
        if p.exists():
            try:
                media = json.loads(p.read_text()).get("media")
            except (json.JSONDecodeError, AttributeError):
                media = None
            p.unlink()
            if isinstance(media, str) and MEDIA_ID.match(media):     # its videos and screenshots go with it
                _shutil.rmtree(media_dir / media, ignore_errors=True)
        return {"deleted": run_id}

    @app.get("/api/agent-media/{media}/{name}")
    def agent_media(media: str, name: str):
        """A screenshot or video from a live browser agent test."""
        if not MEDIA_ID.match(media) or not MEDIA_NAME.match(name):
            raise HTTPException(400, "Bad file name")
        f = media_dir / media / name
        if not f.is_file():
            raise HTTPException(404, "That recording isn't here. Results imported from the command line come without one.")
        return FileResponse(f, media_type="video/webm" if name.endswith(".webm") else "image/jpeg")

    @app.post("/api/import")
    def import_run(body: dict):
        """Import a JSON file made with the geokit CLI."""
        k = detect_kind(body)
        if k == "unknown":
            raise HTTPException(400, "That file isn't a geokit result")
        return {"id": save_run(k, body)}

    @app.post("/api/jobs")
    def start_job(req: JobRequest):
        return launch(req)

    def new_job(job_id: str, req: JobRequest) -> dict:
        target = req.url or req.config or req.label or req.site or ", ".join(req.run_ids or []) or req.kind
        return {"id": job_id, "kind": req.kind, "target": target, "status": "running",
                "started": dt.datetime.now().isoformat(timespec="seconds"), "log": []}

    def launch(req: JobRequest) -> dict:
        if req.kind not in KINDS:
            raise HTTPException(400, f"kind must be one of {KINDS}")
        if req.kind in CONFIG_KINDS:
            if not cfg_path(req.config or "").exists():
                raise HTTPException(400, "Pick a config")
        elif req.kind in DATA_KINDS:
            pass
        elif req.kind in OBJECTIVE_KINDS:
            if not cfg_path(req.config or "").exists():
                raise HTTPException(400, "Pick a brand")
            if req.url and not req.url.startswith(("http://", "https://")):
                raise HTTPException(400, "Enter a full URL starting with https://")
            if not 1 <= req.repeats <= 10:
                raise HTTPException(400, "Tries per task must be between 1 and 10")
        elif req.kind in SITE_CONFIG_KINDS:
            if not cfg_path(req.config or "").exists():
                raise HTTPException(400, "Pick a config")
            if not (req.url or "").startswith(("http://", "https://")):
                raise HTTPException(400, "Enter a full URL starting with https://")
            if req.agent not in ("explorer", "claude"):
                raise HTTPException(400, "agent must be explorer or claude")
            if not 1 <= req.repeats <= 10:
                raise HTTPException(400, "Tries per task must be between 1 and 10")
        elif req.kind in FILE_KINDS:
            if req.kind == "coverage" and not cfg_path(req.config or "").exists():
                raise HTTPException(400, "Pick the brand config")
            if not (req.csv_text or "").strip():
                raise HTTPException(400, "Add a CSV file")
            if len(req.csv_text) > 50_000_000:
                raise HTTPException(400, "That file is too big (50 MB max)")
        elif req.kind in RUN_KINDS:
            ids = req.run_ids or []
            if not ids or (req.kind == "compare" and len(ids) != 2):
                raise HTTPException(400, "Pick visibility results" if req.kind == "pr_targets" else "Pick a baseline and a test run")
            for i in ids:
                if not run_path(i).exists():
                    raise HTTPException(400, f"Run not found: {i}")
        elif req.kind in GOOGLE_KINDS:
            if req.kind == "ga4":
                if not (req.property or gsettings().get("property")):
                    raise HTTPException(400, "Pick a GA4 property first")
                if not gmod.credential_source():
                    raise HTTPException(400, "Google isn't connected yet. Use Search > Connect Google.")
            elif req.kind != "brief":
                need_site(req)
            if req.kind in ("brief", "impact") and not (req.url or "").startswith(("http://", "https://")):
                raise HTTPException(400, "Enter the page's full URL")
            if req.kind == "impact":
                try:
                    dt.date.fromisoformat(req.changed or "")
                except ValueError as e:
                    raise HTTPException(400, "Give the date the change went live (YYYY-MM-DD)") from e
            if not 1 <= req.days <= 480:
                raise HTTPException(400, "days must be between 1 and 480")
        elif not (req.url or "").startswith(("http://", "https://")):
            raise HTTPException(400, "Enter a full URL starting with https://")
        job_id = uuid.uuid4().hex[:10]
        with lock:
            jobs[job_id] = new_job(job_id, req)
        threading.Thread(target=execute, args=(job_id, req), daemon=True).start()
        return jobs[job_id]

    @app.get("/api/jobs")
    def list_jobs():
        with lock:
            return sorted(({k: v for k, v in j.items() if k != "trace"} for j in jobs.values()),
                          key=lambda j: j["started"], reverse=True)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        with lock:
            if job_id not in jobs:
                raise HTTPException(404, "Job not found")
            return jobs[job_id]

    @app.get("/api/configs")
    def list_configs():
        out = []
        for p in sorted(cfg_dir.glob("*.y*ml")):
            try:
                cfg = yaml.safe_load(p.read_text()) or {}
                out.append({"name": p.name, "brand": (cfg.get("brand") or {}).get("name"),
                            "prompts": len(cfg.get("prompts") or []),
                            "competitors": len(cfg.get("competitors") or []),
                            "engines": list((cfg.get("engines") or {"claude": {}}).keys())})
            except yaml.YAMLError:
                out.append({"name": p.name, "error": "Invalid YAML"})
        return out

    @app.get("/api/configs/{name}")
    def get_config(name: str):
        p = cfg_path(name)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        return {"name": name, "text": p.read_text()}

    @app.put("/api/configs/{name}")
    def put_config(name: str, body: ConfigBody):
        try:
            cfg = yaml.safe_load(body.text) or {}
        except yaml.YAMLError as e:
            raise HTTPException(400, f"Invalid YAML: {e}") from e
        if not isinstance(cfg, dict) or "brand" not in cfg or "prompts" not in cfg:
            raise HTTPException(400, "A config needs at least 'brand' and 'prompts'")
        cfg_path(name).write_text(body.text)
        return {"saved": name}

    # ---------- dashboard read APIs ----------
    runs = insights.Runs(runs_dir)
    state_file, exp_file, sched_file = data / "issue_state.json", data / "experiments.json", data / "schedules.json"
    note_file = data / "annotations.json"
    brand_file = data / "branding.json"

    @app.get("/api/branding")
    def get_branding():
        return jload(brand_file, {})

    @app.put("/api/branding")
    def put_branding(body: BrandingBody):
        if body.logo and (not body.logo.startswith("data:image/") or len(body.logo) > 700_000):
            raise HTTPException(400, "Logo must be an image under 500 KB")
        if body.color and not re.fullmatch(r"#[0-9a-fA-F]{6}", body.color):
            raise HTTPException(400, "Colour must look like #1a2b3c")
        b = {k: v for k, v in body.model_dump().items() if v}
        with lock:
            jsave(brand_file, b)
        return b

    def jload(p: Path, default):
        try:
            return json.loads(p.read_text()) if p.exists() else default
        except json.JSONDecodeError:
            return default

    def jsave(p: Path, obj):
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, indent=2, default=str))
        tmp.replace(p)

    def csv_list(v: str | None):
        return [x for x in (v or "").split(",") if x] or None

    def project_match(project: str | None):
        if not project:
            return None
        p = cfg_path(project)
        if not p.exists():
            return None
        try:
            return insights.project_filter(yaml.safe_load(p.read_text()) or {})
        except yaml.YAMLError:
            return None

    # ---- captures and snapshots -------------------------------------------------------------------
    def cap_store():
        if not cap_db.exists():
            raise HTTPException(404, "No captures yet: run a scan first")
        return capmod.Store(cap_db)

    def safe_host(h: str) -> str:
        if not re.fullmatch(r"[a-z0-9.-]{1,253}", h or ""):
            raise HTTPException(400, "Bad host")
        return h

    # the saved page's own scripts are stripped; the only script allowed is geokit's layout fix, by hash
    VIEW_CSP = ("sandbox allow-scripts; default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                f"font-src 'self' data:; script-src {capmod.reveal_hash()}; connect-src 'none'; form-action 'none'; "
                "frame-ancestors 'self'")

    @app.get("/api/captures")
    def capture_sites():
        settings = cap_settings()
        if not cap_db.exists():
            return {"sites": [], **settings}
        st = cap_store()
        try:
            return {"sites": st.hosts(), **settings}
        finally:
            st.close()

    @app.put("/api/captures/settings")
    def capture_settings(body: CaptureSettings):
        cur = cap_settings()
        cur.update({k: v for k, v in body.model_dump().items() if v is not None})
        jsave(cap_cfg, cur)
        apply_capture()
        return cur

    @app.get("/api/captures/asset")
    def capture_asset(url: str, at: str | None = None):
        """A saved stylesheet, image or font, as it was at `at` (for saved pages viewed here)."""
        st = cap_store()
        try:
            a = st.asset(url, at)
        finally:
            st.close()
        if not a:
            raise HTTPException(404, "Not saved")
        ct = a["content_type"] or "application/octet-stream"
        if "html" in ct or "javascript" in ct:
            raise HTTPException(404, "Not an asset")
        data_ = a["data"]
        if "css" in ct:
            q = (lambda u: "/api/captures/asset?" + urllib.parse.urlencode({"url": u, **({"at": at} if at else {})}))
            data_ = capmod.rewrite_css(capmod.decode(data_, ct), a["final_url"], q).encode()
        # fonts are fetched with CORS, and the sandboxed saved page has no origin of its own
        return Response(data_, media_type=ct, headers={"X-Content-Type-Options": "nosniff",
                                                       "Access-Control-Allow-Origin": "*",
                                                       "Content-Security-Policy": "default-src 'none'; sandbox"})

    @app.get("/api/captures/{host}/visits")
    def capture_visits(host: str):
        st = cap_store()
        try:
            return st.visits(safe_host(host))
        finally:
            st.close()

    @app.get("/api/captures/{host}/snapshot")
    def capture_snapshot(host: str, at: str | None = None, bots: bool = False, rendered: bool = False):
        st = cap_store()
        try:
            return st.snapshot(safe_host(host), at, include_bots=bots, rendered=rendered)
        except ValueError as e:
            raise HTTPException(400, f"Bad time: {e}") from e
        finally:
            st.close()

    @app.get("/api/captures/{host}/diff")
    def capture_diff(host: str, before: str, after: str | None = None):
        st = cap_store()
        try:
            return st.diff(safe_host(host), before, after)
        except ValueError as e:
            raise HTTPException(400, f"Bad time: {e}") from e
        finally:
            st.close()

    @app.get("/api/captures/{host}/open")
    def capture_open(host: str, url: str, at: str | None = None):
        """The saved copy of `url` in the snapshot at `at` (used by links inside saved pages)."""
        st = cap_store()
        try:
            snap = st.snapshot(safe_host(host), at)
        finally:
            st.close()
        k = capmod.page_key(url)
        hit = next((p for p in snap["pages"] if p["key"] == k), None)
        if not hit:
            return PlainTextResponse(f"{url} wasn't captured in this snapshot.", 404)
        return RedirectResponse(f"/api/captures/page/{hit['id']}/view?at={urllib.parse.quote(snap['at'])}", 303)

    @app.get("/api/captures/page/{cid}")
    def capture_meta(cid: int):
        st = cap_store()
        try:
            c = st.capture(cid)
        finally:
            st.close()
        if not c:
            raise HTTPException(404, "Capture not found")
        body = c.pop("body")
        c["title"] = capmod._title(body)
        c["text"] = capmod._text(body)[:20000]
        return c

    @app.get("/api/captures/page/{cid}/view")
    def capture_view(cid: int, at: str | None = None, live_assets: bool = False):
        """The saved page, scripts stripped and sandboxed so it can't run code or call this API."""
        st = cap_store()
        try:
            c = st.capture(cid)
        finally:
            st.close()
        if not c:
            raise HTTPException(404, "Capture not found")
        if "html" not in (c["content_type"] or ""):
            return PlainTextResponse(c["body"][:200000], headers={"Content-Security-Policy": VIEW_CSP,
                                                                  "X-Content-Type-Options": "nosniff"})
        host = c["host"]

        def link_for(u: str):
            if capmod.host_of(u) != host:
                return None
            q = urllib.parse.urlencode({"url": u, **({"at": at} if at else {})})
            return f"/api/captures/{host}/open?{q}"
        banner = f"Saved copy · {c['final_url']} · captured {c['fetched_at']} · HTTP {c['status']} · {c['user_agent'][:60]}"
        st = cap_store()
        try:
            saved = bool(st._rows("SELECT 1 FROM captures WHERE source='asset' LIMIT 1"))
        finally:
            st.close()

        def asset_for(u: str):
            return "/api/captures/asset?" + urllib.parse.urlencode({"url": u, "at": at or c["fetched_at"]})
        html = capmod.safe_html(c["body"], c["final_url"], link_for, banner, live_assets,
                                asset_for=asset_for if saved and not live_assets else None)
        csp = VIEW_CSP if not live_assets else (
            "sandbox allow-scripts; default-src 'none'; style-src 'self' 'unsafe-inline' https: http:; "
            "img-src 'self' data: https: http:; font-src 'self' https: http: data:; "
            f"script-src {capmod.reveal_hash()}; connect-src 'none'; form-action 'none'; frame-ancestors 'self'")
        return Response(html, media_type="text/html; charset=utf-8",
                        headers={"Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer"})

    def screenshot_files(cid: int) -> list[Path]:
        """PNG part(s) of the saved page, rendered from the database with the network blocked (cached).
        Pages taller than 15,000px come in several parts."""
        st = cap_store()
        try:
            c = st.capture(cid)
            if not c or "html" not in (c["content_type"] or ""):
                raise HTTPException(404, "No saved HTML for this capture")
            out = data / "screens"
            stem = f"{c['body_sha'][:24]}-{re.sub(r'[^0-9]', '', c['fetched_at'])[:14]}"
            if not (out / f"{stem}.png").exists():
                from .render import browser_available
                if not browser_available():
                    raise HTTPException(501, "Screenshots need Chrome or Playwright's Chromium")
                snap = {"at": c["fetched_at"],      # styles and images as they were when the page was saved
                        "pages": [{"key": "p", "sha": c["body_sha"], "content_type": c["content_type"], "url": c["final_url"]}]}
                tmp = out / f"tmp-{uuid.uuid4().hex}"
                shots = capmod.render_screens(st, snap, tmp, limit=1)
                if not shots:
                    raise HTTPException(500, "Couldn't render this page")
                out.mkdir(parents=True, exist_ok=True)
                for f in sorted((tmp / "screens").glob("*.png")):
                    suffix = f.stem.split("-", 1)[1] if "-" in f.stem else ""
                    f.replace(out / (f"{stem}-{suffix}.png" if suffix else f"{stem}.png"))
                _shutil.rmtree(tmp, ignore_errors=True)
        finally:
            st.close()
        rest = sorted(out.glob(f"{stem}-*.png"), key=lambda f: int(f.stem.rsplit("-", 1)[1]))
        return [out / f"{stem}.png", *rest]

    @app.get("/api/captures/page/{cid}/screenshot.png")
    def capture_screenshot_png(cid: int, part: int = 1):
        files = screenshot_files(cid)
        if not 1 <= part <= len(files):
            raise HTTPException(404, "No such part")
        return FileResponse(files[part - 1], media_type="image/png")

    @app.get("/api/captures/page/{cid}/screenshot")
    def capture_screenshot(cid: int):
        """The whole screenshot: every part, one under the other."""
        files = screenshot_files(cid)
        imgs = "".join(f'<img src="/api/captures/page/{cid}/screenshot.png?part={i + 1}" alt="">' for i in range(len(files)))
        return Response("<!doctype html><meta charset=utf-8><title>Screenshot</title><style>body{margin:0;background:#eee}"
                        "img{display:block;max-width:100%;margin:0 auto}</style>" + imgs, media_type="text/html")

    @app.post("/api/captures/{host}/export")
    def capture_export(host: str, body: ExportBody):
        """Write a browsable offline copy of the snapshot (and a zip of it) under <data dir>/snapshots."""
        st = cap_store()
        try:
            at = capmod.norm_time(body.at)
            name = f"{safe_host(host)}-{re.sub(r'[^0-9]', '', at)[:14]}"
            out = snaps_dir / name
            res = capmod.export(st, host, out, at, screenshots=body.screenshots, live_assets=body.live_assets)
        except ValueError as e:
            raise HTTPException(400, f"Bad time: {e}") from e
        finally:
            st.close()
        _shutil.make_archive(str(out), "zip", out)
        return {**res, "name": name, "zip": f"/api/snapshots/{name}.zip"}

    @app.get("/api/snapshots/{name}.zip")
    def snapshot_zip(name: str):
        if not SAFE_NAME.match(name):
            raise HTTPException(400, "Bad name")
        z = snaps_dir / f"{name}.zip"
        if not z.exists():
            raise HTTPException(404, "Snapshot not found")
        return FileResponse(z, media_type="application/zip", filename=f"{name}.zip")

    @app.get("/api/status")
    def status(project: str | None = None):
        metas = runs.metas()
        with lock:
            running = sum(1 for j in jobs.values() if j["status"] == "running")
        scheds = jload(sched_file, [])
        nxt = min((x["next_run"] for x in scheds if x.get("active", True)), default=None)
        iss = insights.scan_issues(runs, match=project_match(project))
        open_issues = [i for i in iss["issues"] if i["change"] != "fixed"]
        by_kind = {}
        for m in metas:
            by_kind[m["kind"]] = by_kind.get(m["kind"], 0) + 1
        return {"last_scan": metas[0]["created"] if metas else None, "next_scan": nxt, "running": running,
                "runs_by_kind": by_kind, "open_issues": len(open_issues),
                "critical": sum(1 for i in open_issues if i["priority"] == "critical"),
                "experiments": len(jload(exp_file, []))}

    @app.get("/api/overview")
    def overview(engines: str | None = None, tags: str | None = None, period: str | None = None,
                 country: str | None = None, compare: str = "scan", persona: str | None = None):
        return insights.overview(runs, csv_list(engines), with_country(tags, country, persona), period, compare,
                                 jload(note_file, []))

    @app.get("/api/annotations")
    def list_notes():
        return jload(note_file, [])

    @app.post("/api/annotations")
    def add_note(body: NoteBody):
        try:
            dt.date.fromisoformat(body.date[:10])
        except ValueError as e:
            raise HTTPException(400, "date must be YYYY-MM-DD") from e
        with lock:
            notes = jload(note_file, [])
            n = {"id": uuid.uuid4().hex[:8], "date": body.date[:10], "label": body.label.strip()[:60]}
            notes.append(n)
            jsave(note_file, notes)
        return n

    @app.delete("/api/annotations/{nid}")
    def delete_note(nid: str):
        with lock:
            jsave(note_file, [x for x in jload(note_file, []) if x["id"] != nid])
        return {"deleted": nid}

    @app.get("/api/issues")
    def list_issues(run: str | None = None, compare: str | None = None, project: str | None = None):
        if run:
            run_path(run)
        if compare:
            run_path(compare)
        res = insights.scan_issues(runs, run, compare, match=None if run else project_match(project))
        st = jload(state_file, {})
        for i in res["issues"]:
            i["status"] = st.get(i["id"], {}).get("status", "fixed" if i["change"] == "fixed" else "open")
            i["owner"] = st.get(i["id"], {}).get("owner")
        return res

    @app.post("/api/fix-prompt")
    def fix_prompt(body: FixPromptBody):
        """Instructions for a coding agent, from the open issues or the ones picked."""
        from . import fixprompt
        iss = list_issues(run=body.run, project=body.project)["issues"]
        if body.ids is not None:
            iss = [i for i in iss if i["id"] in set(body.ids)]
        targets = sorted({insights.host(i["target"]) for i in iss if i.get("target")})
        return fixprompt.build(iss, targets[0] if len(targets) == 1 else None)

    @app.get("/api/audiences")
    def audiences_view(project: str | None = None):
        """How crawlers, answer engines and task agents each get on, from the latest scans."""
        from . import audiences
        match = project_match(project)
        metas = [m for m in runs.metas() if m["kind"] in ("ai_access", "visibility", "accuracy", "magpie") and (not match or match(m))]
        if not match:       # with no project picked, don't mix sites: use the one scanned last
            site = next((insights.host(m["target"]) for m in metas if m["kind"] in ("magpie", "ai_access")), None)
            metas = [m for m in metas if m["kind"] in ("visibility", "accuracy") or insights.host(m["target"]) == site]
        latest: dict = {}
        for m in metas:
            if m["kind"] not in latest:
                latest[m["kind"]] = {**runs.load(m["id"]), "_meta": m}
        return audiences.build(latest)

    @app.put("/api/issue-state")
    def set_issue_state(body: IssueState):
        if body.status and body.status not in ("open", "in progress", "fixed", "ignored"):
            raise HTTPException(400, "status must be open, in progress, fixed or ignored")
        with lock:
            st = jload(state_file, {})
            cur = st.get(body.id, {})
            if body.status:
                cur["status"] = body.status
            if body.owner is not None:
                cur["owner"] = body.owner[:60]
            st[body.id] = cur
            jsave(state_file, st)
        return cur

    @app.get("/api/answers")
    def answers(engines: str | None = None, tags: str | None = None, period: str | None = None,
                country: str | None = None, persona: str | None = None):
        return insights.answers_grid(runs, csv_list(engines), with_country(tags, country, persona), period)

    @app.get("/api/answers/{run_id}/{index}")
    def answer(run_id: str, index: int):
        run_path(run_id)
        try:
            return insights.answer_detail(runs, run_id, index)
        except (IndexError, FileNotFoundError, KeyError):
            raise HTTPException(404, "Answer not found") from None

    @app.get("/api/evidence")
    def evidence(run: str, engine: str | None = None, entity: str | None = None, tag: str | None = None,
                 mentioned: str | None = None):
        if not run_path(run).exists():
            raise HTTPException(404, "Run not found")
        return insights.evidence_for(runs, run, engine, entity, tag, mentioned)

    @app.get("/api/configs/{name}/parsed")
    def parsed_config(name: str):
        p = cfg_path(name)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        try:
            cfg = yaml.safe_load(p.read_text()) or {}
        except yaml.YAMLError as e:
            raise HTTPException(400, f"Invalid YAML: {e}") from e
        prompts = [x if isinstance(x, dict) else {"text": x} for x in cfg.get("prompts") or []]
        stats = insights.prompt_stats(runs, [x["text"] for x in prompts])
        acc = runs.metas("accuracy")
        fact_hits = {}
        if acc:
            for r in runs.load(acc[0]["id"]).get("records", []):
                for c in r.get("claims", []):
                    f = c.get("fact") or ""
                    if f:
                        h = fact_hits.setdefault(f, [0, 0])
                        h[0] += 1
                        h[1] += 1 if c["verdict"] == "correct" else 0
        facts = []
        for f in cfg.get("facts") or []:
            text = f if isinstance(f, str) else f.get("text") or f.get("fact") or json.dumps(f)
            src = None if isinstance(f, str) else f.get("source")
            h = fact_hits.get(text)
            facts.append({"text": text, "source": src, "checked": h[0] if h else 0,
                          "right_rate": round(h[1] / h[0], 3) if h and h[0] else None})
        engines_cfg = list((cfg.get("engines") or {"claude": {}}).keys())
        from . import visibility as vismod
        plist = vismod.persona_list(cfg)
        pstats = insights.persona_stats(runs, [x["name"] for x in plist])
        personas = [{**x, "prompts": sum(1 for q in prompts if x["name"] in vismod.prompt_personas(q, {y["name"]: y for y in plist})),
                     **pstats.get(x["name"], {})} for x in plist]
        return {"name": name, "personas": personas, "brand": cfg.get("brand") or {}, "competitors": cfg.get("competitors") or [],
                "engines": engines_cfg, "runs": cfg.get("runs_per_prompt", cfg.get("runs", 1)), "facts": facts,
                "agent_tasks": cfg.get("agent_tasks") or [], "topics": cfg.get("topics") or [],
                "prompts": [{**x, **stats.get(x["text"], {})} for x in prompts]}


    @app.post("/api/configs/{name}/topics")
    def set_topics(name: str, body: TopicsBody):
        """Set the config's topics: (what the brand sells, in customers' words). Rewrites the YAML."""
        p = cfg_path(name)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        cfg = yaml.safe_load(p.read_text()) or {}
        topics = list(dict.fromkeys(str(t).strip().lower()[:80] for t in body.topics if str(t).strip()))[:40]
        if topics:
            cfg["topics"] = topics
        else:
            cfg.pop("topics", None)
        p.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
        return {"topics": topics}

    @app.get("/api/objectives")
    def objectives_view(config: str):
        """A brand's objectives, each judged on the newest scans, and what testing them again would take."""
        from . import objectives, visibility
        p = cfg_path(config)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        try:
            cfg = visibility.load_config(str(p))
            tags = sorted({str(t) for q in cfg["prompts"] for t in q.get("tags") or []})
            return {"config": config, **objectives.evaluate(cfg, runs, only_brand()), "plan": objectives.plan(cfg),
                    "suggestions": objectives.suggest(cfg), "areas": objectives.AREAS,
                    "types": [{"type": k, **v} for k, v in objectives.TYPES.items()],
                    "options": {"tag": tags, "prompt": [q["text"] for q in cfg["prompts"]],
                                "competitor": [c["name"] for c in cfg["competitors"]],
                                "task": [t["goal"] for t in objectives.agent_tasks(cfg)]}}
        except (yaml.YAMLError, KeyError, TypeError, AttributeError) as e:
            raise HTTPException(400, f"This brand's config has a mistake in it: {type(e).__name__} {e}") from e

    @app.post("/api/configs/{name}/objectives")
    def set_objectives(name: str, body: ObjectivesBody):
        """Replace the config's objectives. Rewrites the YAML (comments are not kept)."""
        from . import objectives
        p = cfg_path(name)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        cfg = yaml.safe_load(p.read_text()) or {}
        rows, problems = objectives.clean(body.objectives[:100], cfg)
        if problems:
            raise HTTPException(400, ". ".join(problems))
        if rows:
            cfg["objectives"] = rows
        else:
            cfg.pop("objectives", None)
        p.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
        return {"objectives": rows}

    @app.post("/api/configs/{name}/prompts")
    def edit_prompts(name: str, body: PromptEdit):
        """Bulk add or remove prompts. Rewrites the YAML (comments are not kept)."""
        p = cfg_path(name)
        if not p.exists():
            raise HTTPException(404, "Config not found")
        cfg = yaml.safe_load(p.read_text()) or {}
        prompts = [x if isinstance(x, dict) else {"text": x} for x in cfg.get("prompts") or []]
        drop = set(body.remove or [])
        prompts = [x for x in prompts if x.get("text") not in drop]
        have = {x.get("text") for x in prompts}
        added = 0
        for x in body.add or []:
            t = str(x.get("text") or "").strip()[:500]
            if t and t not in have:
                prompts.append({"text": t, **({"tags": [str(g)[:40] for g in x.get("tags") or []][:10]} if x.get("tags") else {})})
                have.add(t)
                added += 1
        cfg["prompts"] = prompts
        p.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
        return {"prompts": len(prompts), "added": added, "removed": len(drop)}


    # ---------- Google connection ----------

    @app.get("/api/google/status")
    def google_status():
        s = gmod.status()
        s["auto_refresh"] = gsettings().get("auto_refresh", True)
        return s

    @app.post("/api/google/client")
    def google_client(body: GoogleClientBody):
        try:
            obj = json.loads(body.text)
            c = gmod.save_client_secret(obj)
        except (json.JSONDecodeError, gmod.GoogleError) as e:
            raise HTTPException(400, str(e)) from e
        return {"saved": True, "client_id": c["client_id"][:12] + "…"}

    @app.get("/api/google/login")
    def google_login(request: Request):
        c = gmod.stored_client()
        if not c:
            raise HTTPException(400, "Upload the OAuth client JSON from Google Cloud first")
        host_hdr = request.headers.get("host") or "127.0.0.1:8000"
        hostname = host_hdr.split(":")[0]
        if hostname not in ("127.0.0.1", "localhost", "[::1]"):
            raise HTTPException(400, "Sign in from http://127.0.0.1 on the machine running geokit")
        redirect = f"http://{host_hdr}/"
        state = secrets.token_urlsafe(24)
        verifier, challenge = gmod.pkce_pair()
        pending_logins.clear()
        pending_logins[state] = {"verifier": verifier, "redirect": redirect, "at": dt.datetime.now().timestamp()}
        return RedirectResponse(gmod.auth_url(c["client_id"], redirect, state, challenge), status_code=307)

    def google_callback(code: str, state: str):
        p = pending_logins.pop(state, None)
        if not p or dt.datetime.now().timestamp() - p["at"] > 900:
            return RedirectResponse("/search?google=expired", status_code=303)
        try:
            gmod.exchange_code(gmod.stored_client(), code, p["redirect"], p["verifier"])
        except gmod.GoogleError as e:
            return RedirectResponse("/search?google=failed&reason=" + urllib.parse.quote(str(e)[:200]), status_code=303)
        return RedirectResponse("/search?google=connected", status_code=303)

    @app.post("/api/google/logout")
    def google_logout():
        return {"signed_out": gmod.logout()}

    @app.get("/api/google/sites")
    def google_sites():
        try:
            c = gmod.Client(retries=1)
            return {"sites": c.sites(), "properties": c.properties()}
        except gmod.GoogleError as e:
            raise HTTPException(400, str(e)) from e

    @app.put("/api/google/settings")
    def google_settings(body: GoogleSettings):
        return gmod.save_settings(site=body.site, property=gmod.normalise_property(body.property) if body.property else body.property,
                                  auto_refresh=body.auto_refresh)

    @app.get("/api/search")
    def search_overview():
        """Latest Google data for the Search page: search totals, AI traffic, opportunities, briefs, impact checks."""
        s = gsettings()
        out = {"site": s.get("site"), "property": s.get("property")}
        for kind, key in (("search_console", "search"), ("opportunities", "opportunities")):
            m = next((m for m in runs.metas(kind) if not s.get("site") or runs.load(m["id"]).get("site") == s.get("site")), None)
            out[key + "_run"] = m["id"] if m else None
        if out["search_run"]:
            from . import search_console as sc
            d = runs.load(out["search_run"])
            out["search"] = {**sc.summary(d), "start": d.get("start"), "end": d.get("end"), "daily": d.get("daily", []),
                             "ai_daily": (d.get("generative_ai") or {}).get("daily", []), "branded": d.get("branded"),
                             "devices": d.get("devices", []), "inspections": d.get("inspections", []),
                             "sitemaps": d.get("sitemaps", []), "errors": d.get("errors", []), "pulled": d.get("pulled")}
        ref = next((m for m in runs.metas("referrals") if runs.load(m["id"]).get("live")), None) or next(iter(runs.metas("referrals")), None)
        out["ga4_run"] = ref["id"] if ref else None
        if ref:
            d = runs.load(ref["id"])
            out["ga4"] = {k: d.get(k) for k in ("ai_sessions", "total_sessions", "ai_share", "ai_conversions", "ai_revenue",
                                                 "assistants", "ai_landing_pages", "daily", "previous", "ai_sessions_change",
                                                 "live", "start", "end", "property")}
        out["opportunities"] = runs.load(out["opportunities_run"]) if out["opportunities_run"] else None
        out["briefs"] = [{"id": m["id"], "url": m["target"], "created": m.get("created"),
                          "score": (runs.load(m["id"]).get("page_score") or {}).get("score"),
                          "query": (runs.load(m["id"]).get("target") or {}).get("primary_query")} for m in runs.metas("brief")[:50]]
        out["impacts"] = [{"id": m["id"], "url": m["target"], "created": m.get("created"), "verdict": runs.load(m["id"]).get("verdict"),
                           "explain": runs.load(m["id"]).get("explain")} for m in runs.metas("impact")[:50]]
        return out

    # ---------- experiments ----------

    @app.get("/api/experiments")
    def list_experiments():
        exps = jload(exp_file, [])
        vis = runs.metas("visibility")
        for e in exps:
            e["later_runs"] = [{"id": m["id"], "created": m.get("created")} for m in vis
                               if not e.get("baseline_run") or (m.get("created") or "") > (e.get("started") or "")][:10]
            if e.get("result_run") and run_path(e["result_run"]).exists():
                r = runs.load(e["result_run"])
                e["verdict"] = r.get("verdict")
                brand = next((x for x in r.get("rows", []) if x["is_brand"] and x["engine"] == "all"), None)
                e["result"] = brand
                if r.get("explain"):
                    e["explain"] = r["explain"]
        return exps

    @app.post("/api/experiments")
    def create_experiment(body: ExperimentBody):
        with lock:
            exps = jload(exp_file, [])
            vis = runs.metas("visibility")
            e = {"id": uuid.uuid4().hex[:8], "name": body.name[:120], "hypothesis": body.hypothesis,
                 "issue_id": body.issue_id, "urls": (body.urls or [])[:200], "metric": body.metric,
                 "baseline_run": body.baseline_run or (vis[0]["id"] if vis else None), "changed": body.changed,
                 "started": dt.datetime.now().isoformat(timespec="seconds"), "status": "running"}
            exps.insert(0, e)
            jsave(exp_file, exps)
        return e

    @app.post("/api/experiments/{exp_id}/measure")
    def measure_experiment(exp_id: str, body: ExperimentBody):
        exps = jload(exp_file, [])
        e = next((x for x in exps if x["id"] == exp_id), None)
        if not e:
            raise HTTPException(404, "Experiment not found")
        if (e.get("metric") or "").startswith("Google"):
            if not e.get("urls"):
                raise HTTPException(400, "Google experiments need the changed page URL")
            from . import impact
            site = gsettings().get("site")
            if not site or not gmod.credential_source():
                raise HTTPException(400, "Connect Google and pick a Search Console site first")
            changed = body.changed or e.get("changed") or (e.get("started") or "")[:10]
            res = impact.run(site, e["urls"][0], changed, 28, gsettings().get("property"))
            rid = save_run("impact", res)
            with lock:
                exps = jload(exp_file, [])
                for x in exps:
                    if x["id"] == exp_id:
                        x.update(result_run=rid, status="measured", verdict=res["verdict"], changed=changed)
                jsave(exp_file, exps)
            return {"run_id": rid, "verdict": res["verdict"]}
        if not e.get("baseline_run") or not body.test_run:
            raise HTTPException(400, "Needs a baseline and a test visibility run")
        from . import compare as cmp
        res = cmp.run(str(run_path(e["baseline_run"])), str(run_path(body.test_run)), e["name"])
        rid = save_run("compare", res)
        with lock:
            exps = jload(exp_file, [])
            for x in exps:
                if x["id"] == exp_id:
                    x.update(result_run=rid, test_run=body.test_run, status="measured", verdict=res["verdict"])
            jsave(exp_file, exps)
        return {"run_id": rid, "verdict": res["verdict"]}

    # ---------- schedules ----------

    @app.get("/api/schedules")
    def list_schedules():
        return jload(sched_file, [])

    @app.post("/api/schedules")
    def add_schedule(body: ScheduleBody):
        if body.job.kind not in KINDS or not 1 <= body.every_days <= 90:
            raise HTTPException(400, "Bad schedule")
        with lock:
            sc = jload(sched_file, [])
            item = {"id": uuid.uuid4().hex[:8], "job": body.job.model_dump(), "every_days": body.every_days,
                    "next_run": (dt.datetime.now() + dt.timedelta(days=body.every_days)).isoformat(timespec="minutes"),
                    "active": True}
            sc.append(item)
            jsave(sched_file, sc)
        return item

    @app.delete("/api/schedules/{sid}")
    def delete_schedule(sid: str):
        with lock:
            jsave(sched_file, [x for x in jload(sched_file, []) if x["id"] != sid])
        return {"deleted": sid}

    def scheduler():
        import time
        while True:
            time.sleep(60)
            now = dt.datetime.now().isoformat(timespec="minutes")
            with lock:
                sc = jload(sched_file, [])
            due = [x for x in sc if x.get("active", True) and x["next_run"] <= now]
            for x in due:
                try:
                    launch(JobRequest(**x["job"]))
                except HTTPException:
                    pass
                x["next_run"] = (dt.datetime.now() + dt.timedelta(days=x["every_days"])).isoformat(timespec="minutes")
            if due:
                with lock:
                    jsave(sched_file, sc)

    if scheduler_thread:
        threading.Thread(target=scheduler, daemon=True).start()

    # ---------- export: the report is a saved view ----------
    @app.get("/api/export")
    def export(what: str, ids: str | None = None, engines: str | None = None, tags: str | None = None,
               period: str | None = None, title: str | None = None, country: str | None = None,
               persona: str | None = None):
        id_list = csv_list(ids) or []
        for i in id_list:
            if not run_path(i).exists():
                raise HTTPException(404, f"Run not found: {i}")
        eng, tg = csv_list(engines), with_country(tags, country, persona)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
        filt = (f"filters: engines={engines or 'all'} tags={tags or 'all'} period={period or 'all'}"
                + (f" country={country}" if country else "") + (f" persona={persona}" if persona else ""))
        if what == "issues":
            iss = [i for i in insights.scan_issues(runs)["issues"] if i["change"] != "fixed"]
            body = f"# geokit issues export {stamp}\n" + insights.export_issues_csv(iss)
            return Response(body, media_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="geokit-issues-{stamp}.csv"'})
        if what in ("answers", "visibility"):
            if not id_list:
                id_list = [m["id"] for m in runs.metas("visibility")[:1]]
            if what == "answers":
                body = insights.export_answers_jsonl(runs, id_list, eng, tg)
                return Response(body, media_type="application/x-ndjson",
                                headers={"Content-Disposition": f'attachment; filename="geokit-answers-{stamp}.jsonl"'})
            body = f"# {filt}\n" + insights.export_visibility_csv(runs, id_list, eng, tg)
            return Response(body, media_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="geokit-visibility-{stamp}.csv"'})
        if what in ("report", "pdf"):
            from . import report
            import tempfile
            if not id_list:  # latest of each kind
                seen, id_list = set(), []
                for m in runs.metas():
                    if m["kind"] not in seen:
                        seen.add(m["kind"])
                        id_list.append(m["id"])
            brand = jload(brand_file, {})
            with tempfile.TemporaryDirectory() as tmp:
                out = report.build([str(run_path(i)) for i in id_list], f"{tmp}/r.html", title,
                                   branding=brand, filters=filt[9:] if (engines or tags or period or country or persona) else None)
                if what == "pdf":
                    try:
                        pdf = report.to_pdf(str(out), f"{tmp}/r.pdf").read_bytes()
                    except Exception as e:  # noqa: BLE001 - Playwright missing or browser failed
                        raise HTTPException(501, f"PDF needs Playwright and Chromium ({type(e).__name__}). "
                                                 "Download the HTML report and print it to PDF instead.") from e
                    return Response(pdf, media_type="application/pdf",
                                    headers={"Content-Disposition": f'attachment; filename="geokit-report-{stamp}.pdf"'})
                html = Path(out).read_text()
            return Response(html, media_type="text/html",
                            headers={"Content-Disposition": f'attachment; filename="geokit-report-{stamp}.html"'})
        raise HTTPException(400, "what must be report, pdf, issues, answers or visibility")

    @app.get("/api/history")
    def history(brand: str | None = None):
        p = data / "history" / "visibility-history.jsonl"
        rows = []
        if p.exists():
            for line in p.read_text().splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not brand or r.get("brand") == brand:
                    rows.append(r)
        return rows

    @app.api_route("/", methods=["GET", "HEAD"])
    def root(request: Request):
        # Google's sign-in comes back to the loopback root with ?code=&state=
        q = request.query_params
        if q.get("state") in pending_logins:
            if q.get("error"):
                pending_logins.pop(q["state"], None)
                return RedirectResponse("/search?google=failed&reason=" + urllib.parse.quote(q["error"]), status_code=303)
            if q.get("code"):
                return google_callback(q["code"], q["state"])
        if (WEB_DIR / "index.html").exists():
            return FileResponse(WEB_DIR / "index.html")
        return {"geokit": "API running; the dashboard isn't built"}

    if WEB_DIR.exists():
        app.mount("/_next", StaticFiles(directory=WEB_DIR / "_next"), name="next")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"])
        def spa(path: str):
            # Static export: /results -> results.html, / -> index.html
            for cand in (WEB_DIR / path, WEB_DIR / f"{path}.html", WEB_DIR / path / "index.html"):
                if path and cand.is_file() and WEB_DIR in cand.resolve().parents:
                    return FileResponse(cand)
            return FileResponse(WEB_DIR / "index.html")

    return app


def serve(data_dir: str, host: str = "127.0.0.1", port: int = 8000):
    import uvicorn
    uvicorn.run(create_app(data_dir), host=host, port=port)
