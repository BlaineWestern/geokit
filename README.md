# geokit

A toolkit for technical SEO, AI search and GEO (generative engine optimisation).
It covers what agencies such as Propellernet (Ebb), Reboot Online, Seer and
Brainlabs sell as audits and trackers, plus what SaaS tools such as Profound,
Peec AI, Scrunch and Semrush's AI toolkit charge for monthly.

| Command | What it does | Needs |
|---|---|---|
| `geokit audit URL` | Crawls the site. Checks click depth and inlinks, status codes, redirect chains, indexability, titles, descriptions, H1s, canonicals, hreflang return links, JSON-LD validity and completeness, thin and JavaScript-dependent pages, image alt text, sitemap coverage, orphan pages and slow responses. | nothing |
| `geokit ai-access URL` | robots.txt rules for 19 AI crawlers (training, search and live fetchers). Fetches the page as each crawler to catch CDN or WAF blocks that robots.txt doesn't show. Also checks llms.txt, whether content is in the raw HTML without JavaScript, Common Crawl presence and Organization schema. Gives a score and fixes. | nothing |
| `geokit entity URL` | Organization schema and sameAs links, whether those profiles resolve, and Wikidata and Wikipedia lookup. | nothing |
| `geokit content URL --query Q [--fanout]` | Scores how easy a page is for AI to quote: answer-first intro, question headings, lists, tables, author, dates, schema. With `--fanout`, Claude predicts the sub-queries an engine would run (or uses ones you captured) and grades whether the page answers each. | Claude for `--fanout` |
| `geokit visibility config.yaml` | Runs your prompt set through Claude, ChatGPT, Gemini and Perplexity with web search on. For the brand and each competitor it measures mention rate, position, citation rate and share of voice. It also records the fan-out queries each engine ran and where you rank in their results (an RRF score), the domains AI engines cite most (digital PR targets), and prompts where competitors win. Use `--judge` for sentiment. History is kept for trends. | an API key per engine |
| `geokit accuracy config.yaml` | Asks engines about the brand, then has Claude check each claim against your fact sheet. Lists wrong or outdated claims with the sources the engine cited. | Claude plus the engines |
| `geokit logs access.log[.gz] ...` | Counts AI bot hits in server logs by bot, purpose and day, with top paths and errors. | nothing |
| `geokit checklist URL [--cwv] [--render]` | Full GEO audit in one go, laid out like an agency LLM audit: technical, on-site, off-site authority and tracking. Each item is pass, warn, fail or manual, with the fix. | nothing (`--render` needs Playwright) |
| `geokit google login` | One-time Google sign-in (OAuth, read-only) so Search Console and GA4 data are pulled live. Also `google sites`, `google use --site --property`, `google status`. See [docs/google-setup.md](docs/google-setup.md). | a Google Cloud OAuth client |
| `geokit gsc-pull [SITE]` | Live Search Console: totals, daily, pages, queries, page+query, previous period, branded vs non-branded, AI Overviews / AI Mode performance (`scope=generativeAi`), sitemaps, and with `--inspect N` index status of the top pages. | Google sign-in |
| `geokit ga4-pull [PROPERTY]` | Live GA4: AI assistant sessions, key events and revenue, by assistant, by landing page and by day, against the previous period. | Google sign-in |
| `geokit opportunities [SITE or snapshot]` | Which pages to rewrite first: striking-distance pages (positions 5-20) with the extra clicks each would get at position 3 on a CTR curve calibrated to the site, top-5 rankings with low CTR (snippet fixes), decaying pages with the likely cause, queries split across pages, and pages in AI Overviews. With GA4, extra clicks become expected key events. | Google sign-in or a gsc-pull JSON |
| `geokit brief URL` | Rewrite brief: primary and secondary queries, topic gap against competing pages (`--competitor`, pages AI engines cited in `--visibility` runs, or Google's top 10 with `SERPAPI_KEY` / `BRAVE_SEARCH_API_KEY`), sections and questions to add, phrases, length, internal links, a page score with every lost point tied to a fix, and how to measure it. `--llm` adds Claude drafts of titles, description, opening and outline. Writes JSON and Markdown. | nothing (Claude for `--llm`) |
| `geokit page-score URL` | Just the page score out of 100 (query fit, topic coverage, answer structure, snippet, trust, technical), each deduction with its fix. Parts that can't be measured are shown, not scored as zero. | nothing |
| `geokit impact URL --changed DATE` | Before/after for a rewrite: clicks, impressions, CTR and position for the same number of days either side, lift against the rest of the site's trend, a permutation test, query-by-query movement, GA4 landing-page sessions and AI Overview clicks. | Google sign-in |
| `geokit plan` | The loop in one command: pull Search Console and GA4, rank the pages, write a brief for the top N. | Google sign-in |
| `geokit gsc queries.csv --brand-terms a,b` | Search Console prompt mining (leave the CSV out to pull live). Groups queries into question, how-to, what-is, comparison and long-tail, says what to do for each, suggests prompts to track, and lists high-impression queries nobody clicks. | a GSC export |
| `geokit pr-targets visibility-*.json [--fetch] [--brief]` | AiPR list: the sites AI engines cite for your prompts, minus you and competitors, typed (listicle, review, forum, publication...). `--fetch` checks which pages name competitors but not you; `--brief` has Claude draft a pitch angle per site. | Claude for `--brief` |
| `geokit compare before.json after.json` | Before/after GEO experiment. Compares mention and citation rates per engine with a two-proportion test and says improved, got worse or no clear change. | two visibility runs |
| `geokit referrals ga4.csv` | AI assistant referral sessions, conversions and revenue from a GA4 export, plus the regex for an "AI assistants" channel group. Leave the CSV out to pull live with `--property`. | a GA4 export or Google sign-in |
| `geokit logs ... --audit audit.json` | Adds an SEO log join: per bot, which indexable pages were never fetched and which fetched URLs aren't in the crawl. Logs also break hits down by folder. | an audit JSON |
| `geokit render URL` | Raw HTML vs the JavaScript-rendered page: words, links, headings, title, canonical, robots and schema. | Playwright |
| `geokit social URL ... [--sitemap N]` | Social and link previews. Reads Open Graph, X card, title, description, canonical, icon and theme-colour tags from the raw HTML, checks the share image (size, format, weight, HTTP status), and fetches the page as Facebook's, LinkedIn's, X's, Slack's, WhatsApp's, iMessage's and Discord's link crawlers. Shows what each platform and a Google result would display (large card, thumbnail, text only or nothing, with cut-off text), a fix list, and a score out of 100. | nothing |
| `geokit cwv URL ...` | Core Web Vitals (field LCP, INP, CLS at p75) and the lab score from PageSpeed Insights. | `PSI_API_KEY` for regular use |
| `geokit redirects map.csv` | Migration check: every old URL should 301 in one hop to the expected new URL, which returns 200. | a CSV of old,new |
| `geokit gen llms-txt audit.json` | Generators: an llms.txt from a crawl, Organization and WebSite JSON-LD from a config (`gen organization config.yaml`), and a draft FAQPage from a page's question headings (`gen faq URL`). | nothing |
| `geokit report *.json -o report.html` | Combines any of the outputs above into one HTML report. | nothing |
| `geokit serve` | Opens the dashboard at http://127.0.0.1:8000. You can run scans, browse results, see the visibility trend and edit brands and prompts. | nothing |

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[claude]"
```

## Dashboard

```bash
geokit serve                      # http://127.0.0.1:8000, data in ./geokit-data
geokit serve --data-dir ~/geokit-data --port 8080
```

The layout follows the AI visibility and technical SEO dashboard design: four core pages and an Improve group.

- **Overview**: five scores (AI visibility with a per-model split, share of voice with rank, answer accuracy, technical health, AI crawler access), each with its change, n and one sentence. A trend by model with scans and experiments marked, biggest movers by topic, a competitors by model matrix with Missing/Weak/Shared/Strong filters, the top 5 issues to fix, latest answers and GEO checklist progress. Click any score, bar, point or cell to see the answers behind it.
- **Run a scan**: one form for every module, with models, runs per prompt (default 3), schedule and an estimate of pages, answers and paid API calls before you start. Queue with live log, schedules, and compare, import and analysis tools.
- **Results**: Issues (one issue model across modules, with priority, why it matters, how to fix, change since the last scan, status and owner), Answers (run history grid by model and date, each answer with highlights, fan-out queries, sources by owner and accuracy flags), then one tab per module.
- **Brands & prompts**: brands with aliases and domains, facts with how often answers get them right, prompts with visibility, position and a 6-scan trend. Add prompts by hand, from CSV or from a Search Console import; the bar shows the change in answers per scan before you apply it.
- **Improve**: Experiments (baseline against a later scan, with a significance test), GEO checklist and Reports (pick scans, export HTML, CSV or JSONL with the current filters stated).

Filters (period or custom dates, compared with the previous scan or with the last scan before the period; models; topics; country; persona) live in the URL, so any view can be bookmarked, shared or saved under Views. The trend chart marks scans, experiments, fixed issues, model version changes and your own notes, and greys out scans with fewer than 8 answers per model. Reports carry your client's name, logo and colour (Reports › Client branding) and export as PDF when Playwright is installed.

**Personas.** Add `personas:` to a config (each with a `name` and a first-person `context`, such as "I'm a marketing director at a 200-person B2B company.") and list them on a prompt under `personas:` (or `all`). Each listed persona asks the prompt with its context first, so you can compare answers by buyer. Run a scan counts these answers in its estimate.

**Logs.** `geokit logs access.log --verify-ips` (or the Access log tool on Run a scan) checks each AI bot visit against the vendor's published IP ranges (OpenAI, Anthropic, Perplexity, Google, Bing, Apple) and counts visits from other IPs as spoofed. AI access then shows when each bot was last seen in your logs.

Filters (period, models, topics) live in the URL, so any view can be bookmarked or shared. To try it with made-up data: `python scripts/seed_demo.py ./demo-data` then `geokit serve --data-dir ./demo-data`.

The dashboard is a Next.js and shadcn/ui app, built ahead of time into `geokit/web`, so running it needs no Node.js. Its source is in `dashboard/`. To change it:

```bash
cd dashboard && npm install
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev   # live reload on :3000, with geokit serve running
npm run build && rm -rf ../geokit/web && cp -r out ../geokit/web
```

Data lives in the data directory: `runs/` (one JSON file per scan), `configs/` (brand and prompt YAML) and `history/` (visibility trend), plus `issue_state.json`, `experiments.json`, `schedules.json`, `annotations.json` and `branding.json`. Schedules run only while `geokit serve` is running. The dashboard listens only on 127.0.0.1 and has no login. Put it behind authentication before you expose it to a network.

The pages are:

- **Overview:** latest scores, the AI visibility trend by engine, and recent results.
- **Run a scan:** start any scan and watch its progress.
- **Results:** filter by type, import JSON files from the command line, and delete results. Each type has its own view, with charts and tables.
- **Brands and prompts:** create and edit configs.

## Google Search Console and GA4

Sign in once and the copy tools work from live data:

```bash
geokit google login --client-secret client_secret.json   # see docs/google-setup.md
geokit google use --site sc-domain:example.com --property 123456789
geokit plan --top 5                     # pull, rank pages, brief the top 5
geokit impact https://www.example.com/page --changed 2026-12-01   # 2-4 weeks after publishing
```

In the dashboard, **Search & rewrites** has the connect button, the ranked list with a
Brief button per page, briefs, before/after checks and AI traffic by landing page.
Experiments can be measured in Search Console as well as in AI answers.
## Agency parity (v0.9)

Each item matches a Propellernet GEO service or Lab tool.

| Command | Matches | What it does |
| --- | --- | --- |
| `geokit agents tasks.yaml --site URL --as browser,ChatGPT-User,Claude-User` | Magpie | Agents try each goal (find a fact, book, enquire). Explorer agent is free; `--agent claude` lets Claude browse with tools, and its answer is checked against `expect`. Forms are filled as a dry run, never sent. Also checks robots.txt for user-triggered bots, onclick divs, unlabelled fields, JS-only pages. See [Agent testing](#agent-testing). |
| `geokit prompts brand.yaml --site URL --tier light\|in-depth [--gsc q.csv] [--autocomplete] [--claude] [--yaml]` | Prompt Strategy, AnswerThePublic | 25 or 100 prompts, mixed by intent (discovery, comparison, problem, brand), from site topics, question headings, Search Console, Google autocomplete and personas. |
| `geokit persona-content brand.yaml URL [--visibility runs...] [--claude]` | AI Persona-Led Content | For each persona's prompt, the page that answers it (BM25), a 0 to 100 answer score, the fixes, and pages AI already cites. `--claude` drafts missing answers. |
| `geokit coverage urls.csv brand.yaml [--visibility runs...]` | CoverageBook | Live check of each coverage URL: brand mentioned, link followed/nofollow/sponsored/none, date, and whether AI answers cite that publication. |
| `geokit briefing --data-dir geokit-data` | The Invisible Concierge | What changed since the last scans, in plain sentences: visibility, competitors, sources, model changes, cost, issues fixed and new, agent scores. Schedule it daily. |

Set `topics:` in a brand config (what you sell, in customers' words) to steer the prompt builder; without it, topics come from page titles and headings, skipping navigation headings. Agent find tasks without `expect:` can only pass as "likely" (the page's title, headings and text cover the task) and are not counted in the score; add `expect:` to confirm the answer. If `topics:` is set, only those topics are used.

Every issue now carries `effort` (low, medium, high) and `impact`; Fix first is ranked by impact for the effort (the AI Readiness Audit's ranked fixes). Add `agent_tasks:` to a brand config to run agent tests from the dashboard.

## Objectives

Say what your site and wider web presence should do, and geokit tests whether they do it. Set them on the Objectives page, or in the brand config:

```yaml
objectives:
  - name: Funders can see who we've worked with
    tests:
      - {type: task, goal: Find past clients, expect: [Example Trust]}
  - name: AI assistants recommend us for charity websites
    area: web
    tests:
      - {type: mentioned, tag: charity websites, min: 50}
      - {type: beats, competitor: Rival Studio}
  - name: Our partner's directory links to us
    area: web
    tests:
      - {type: page, url: "https://www.example.org/directory", links: true}
```

```bash
geokit objectives brand.yaml                  # where each one stands, from scans you already have
geokit objectives brand.yaml --test           # run the free scans they need first
geokit objectives brand.yaml --test --paid    # also ask the AI models, with your API keys
```

| Test | Checks | Needs |
|---|---|---|
| `task` | An AI agent can find or do something on the site | free |
| `page` | Any page, yours or not, contains words or links to you | free |
| `crawlers` | The crawlers behind AI search can open the site: they fetch the start page, and robots.txt is checked for up to 211 pages. Training crawlers aren't counted | free |
| `score` | AI access, technical health, GEO checklist or social previews reach a score | free |
| `mentioned`, `cited`, `beats`, `known_for` | AI answers name you, link to you, name you more than a competitor, or connect you with a theme | paid AI calls |
| `accurate` | What AI says about you is right | paid AI calls |
| `google_position`, `google_clicks`, `ai_visits` | Search Console and GA4 numbers | a Google pull |

An objective is met when all its tests are, and partly met when some are. The brand needs `prompts:` only for the AI answer tests. A test that hasn't been run says Not tested, and never counts as a pass or a fail. Paid scans never run unless you ask for them, and the weekly test is always free. Each result links to the scan behind it.

## Agent testing

```bash
pip install -e ".[browser]" && playwright install chromium   # once, for --browser
geokit agents tasks.yaml --site https://www.example.org --browser --repeats 3 -o out/agents.json
geokit fix-prompt out/*.json -o fixes.md
```

- **Two ways to visit.** By default the agent reads the page's HTML: fast, and close to how most assistants fetch pages. `--browser` opens a real browser that runs scripts, opens menus, dismisses cookie banners and fills in forms. It saves a screenshot of each step and a video of each try.
- **Nothing is sent.** The browser presses the submit button to see whether the form would go, and geokit stops the request before it leaves. It also stops every other request that could change something (POST and similar), anything carrying a typed value, and WebSockets. A site that relies on such requests to show content may look emptier than it is.
- **Results.** Done (confirmed), Likely (words match, check by hand), Failed, Blocked (the site turned the agent away) and Inconclusive (the test itself broke, so it isn't scored). With `--repeats`, the result is the majority of the tries, and a task that only sometimes works is flagged.
- **Causes.** Each failure gets the most likely cause, such as a login wall, a bot check, a field with no label or a missing fact, and a fix for it.
- **New standards.** Markdown versions of pages, content signals, WebMCP, agent cards and similar: most of what Cloudflare's Agent Readiness scan covers. They are listed but not scored, because few agents use them yet.
- **Fix prompt.** `geokit fix-prompt`, or Copy fix prompt on the Issues page, turns the open issues into instructions for a coding agent such as Claude Code or Cursor. Text from the scanned site is marked as evidence, not instructions.
- **Proof.** The browser scrolls to the answer and outlines it, so the last screenshot shows why a task passed. It also checks whether the home page scrolls sideways at common screen widths.
- **Three kinds of AI visitor.** The Overview page shows how crawlers, answer engines and task agents each get on, and what to do next for each.

`--agent claude` works with both ways of visiting and uses paid API calls: one conversation per task, per try, per user agent. The dashboard keeps screenshots and videos in `<data dir>/agent-media`, and deletes them with the scan.

## Captures and snapshots

Every page geokit fetches can be saved to a local SQLite database: the raw response (bytes, so the charset is never guessed), status, headers (cookies removed), time and user agent. Failures, 403s and bot-challenge pages are saved too. Optionally each page's stylesheets, images and fonts are saved as well, so a snapshot looks as the site did rather than wearing today's CSS.

- Dashboard: on by default (`<data dir>/captures.db`). The Snapshots page picks a site and a moment, lists the pages as they were, compares two moments (pages added, removed, changed, with the sentences that changed), opens saved copies (scripts removed, sandboxed) and screenshots rendered from the database with the network off, and downloads a zip.
- CLI: `geokit --capture caps.db [--capture-assets] audit https://example.org/`, then:

```
geokit snapshot --db caps.db sites
geokit snapshot --db caps.db visits example.org
geokit snapshot --db caps.db show example.org --at 2026-12-19
geokit snapshot --db caps.db diff example.org --before 2026-12-19
geokit snapshot --db caps.db export example.org -o snap/ --screenshots
```

Screenshots replay each page's own saved scripts (analytics and consent pop-ups left out) in a browser whose every request is answered from the database or refused, so carousels, logo rows and effects lay out as on the live site; a page whose scripts weren't saved, or whose replay loses its text, is drawn from the script-free copy (`screens/modes.json` says which). `--no-scripts` always uses the script-free copy. Saved pages you click through never run the site's scripts; they run only geokit's own layout fix, pinned by hash in their security policy. With `--capture-assets`, each page is also opened once in a headless browser and scrolled through, and every file it asks for (more scripts, data files, the image size a 1280px window picks) is fetched by geokit and saved, so replays have what the scripts load later; `GEOKIT_CAPTURE_BROWSER=0` skips that step. Files are fetched four at a time; the site's own host gets at most 4 file requests a second, CDNs at most 10. Rendering screenshots never reaches the internet (a dead proxy catches what request routing misses). `screens/modes.json` also records words still hidden at the moment of each shot, and why a page wasn't replayed.

A snapshot is the latest saved copy of each page at or before the time asked for, as a browser saw it; AI crawler probes and the JavaScript-rendered DOM are kept apart. Turn capture off with `GEOKIT_NO_CAPTURE=1` or in the dashboard.

## Keys

- Claude: `ant auth login` (or set `ANTHROPIC_API_KEY`). The default model is `claude-opus-5-5`; set `GEOKIT_CLAUDE_MODEL` or `engines.claude.model` to change it. If Claude declines a request on safety grounds, the API retries it on a fallback model automatically.
- ChatGPT: `OPENAI_API_KEY` and a model name in the config.
- Gemini: `GEMINI_API_KEY` and a model name in the config.
- Perplexity: `PERPLEXITY_API_KEY` (default model `sonar`).

The audit, ai-access, entity, logs and report commands need no keys.

### Reliability and cost

- **Retries:** every model call retries rate limits (429), overload and server errors, and dropped connections, with backoff that honours `Retry-After`. Set `retries:` per engine (default 4).
- **Rate limits:** set `rpm:` per engine to cap requests a minute, for example `engines: {openai: {model: ..., rpm: 30}}`.
- **Cost:** each visibility run records tokens, searches and retries per answer, and totals them per engine under `cost` (shown in the CLI and on Results › Visibility). Claude prices are built in. Add other vendors' current list prices under `pricing:` (see `geokit/costs.py`); answers without a price are counted as unpriced instead of guessed. Perplexity's own reported charge is used as is. Claude judge calls (`--judge`, accuracy) are not yet counted.

### Social previews

`geokit social https://www.example.co.uk --sitemap 10` checks the home page plus 9 sitemap pages. Each page gets mock-ups of its link card on Facebook, LinkedIn, X, Slack, WhatsApp, iMessage, Discord and Google, problems with fixes (missing or duplicate tags, relative or broken images, images too small or heavy for a platform, crawlers blocked by the CDN or robots.txt, og:url not matching the canonical, tags outside `<head>`, missing icons), and the tags as crawlers read them. The rules follow each platform's published guidance and observed behaviour (December 2026); character limits are approximate, so confirm key pages in Facebook's Sharing Debugger and LinkedIn's Post Inspector. In the dashboard: Run a scan › Social previews, then Results › Social previews. Problems also appear in Issues.

### Crawling large sites

`geokit audit --workers 8 --delay 0.2 --max-pages 20000` fetches 8 pages at a time while keeping at least 0.2 s between any two requests. Results are identical whatever the worker count.

### Docker

```bash
docker build -t geokit .
docker run -p 127.0.0.1:8000:8000 -v "$PWD/geokit-data:/data" -e ANTHROPIC_API_KEY geokit
```

## Quick start

```bash
geokit audit https://www.example.co.uk --max-pages 300 -o out/audit.json
geokit ai-access https://www.example.co.uk -o out/ai-access.json
geokit entity https://www.example.co.uk -o out/entity.json
geokit visibility examples/agency-config.yaml --out-dir out --judge
geokit accuracy examples/agency-config.yaml -o out/accuracy.json
geokit report out/*.json -o out/report.html --title "Example Ltd: SEO and AI search"
```

Run `visibility` on a schedule (cron or a CI job, weekly) to build trend history in `visibility-history.jsonl`.

## Notes on method

- **Fan-out queries:** these are the searches an engine runs to build its answer. Claude and ChatGPT return them through the API, along with the ranked results for each. geokit scores where your domain sits with Reciprocal Rank Fusion (k=60), the same idea Propellernet's Ebb uses. Gemini returns the queries but not the ranked results. Perplexity returns neither.
- **API answers versus app answers:** API answers with web search are close to what people see in the consumer apps, but not the same. Run each prompt several times (`runs_per_prompt`) and track trends rather than single answers.
- **Experiments:** `geokit compare` pairs each prompt with itself across the two scans, then runs a sign-flip permutation test on the mean change in brand mention rate, with a bootstrap 95% interval and the smallest change the prompt set could detect. Per-row z-tests are kept for detail, with Benjamini-Hochberg q-values. With fewer than 5 shared prompts it falls back to a two-proportion z-test.
- **Crawler probes:** these send each bot's user agent from your IP, not the vendor's. A CDN that checks IP ranges may treat the real bot differently. Confirm with `geokit logs`.

## Tests

`pytest tests` runs against a local test site and saved answers, so it needs no network and no keys. GitHub Actions runs the tests on Python 3.10 and 3.12, and type-checks, lints and builds the dashboard, on every push.
