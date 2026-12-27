# Connect Google Search Console and GA4

geokit reads Search Console and GA4 through Google's APIs, read-only. You sign in once;
the refresh token stays on your computer (`~/.config/geokit/google-token.json`, mode 600).
After that every `gsc-pull`, `ga4-pull`, `opportunities`, `brief`, `impact` and `plan`
pulls fresh data, and the dashboard refreshes it after each scan.

It takes about ten minutes, once.

## 1. A Google Cloud project with the three APIs on

1. Go to https://console.cloud.google.com/ and create a project (for example `geokit`).
2. In **APIs & Services > Library**, enable:
   - **Google Search Console API**
   - **Google Analytics Data API**
   - **Google Analytics Admin API** (only used to list your GA4 properties)

## 2. The consent screen

In **Google Auth Platform** (APIs & Services > OAuth consent screen):

1. User type **External** (or **Internal** if you're on Google Workspace and only your team uses it).
2. App name `geokit`, your email as support and developer contact.
3. Scopes: you can leave this empty; geokit asks for `webmasters.readonly`,
   `analytics.readonly`, `openid` and `email` when you sign in.
4. **Audience / Publishing status: set it to "In production".** In "Testing", Google
   expires the refresh token after 7 days and you'd have to sign in every week. An
   unverified app in production is fine for your own use: Google shows a "Google hasn't
   verified this app" screen; click **Advanced > Go to geokit**.

## 3. An OAuth client for a desktop app

1. **APIs & Services > Credentials > Create credentials > OAuth client ID**.
2. Application type **Desktop app**, name `geokit`.
3. Download the JSON (`client_secret_….json`).

## 4. Sign in

Terminal:

```bash
geokit google login --client-secret ~/Downloads/client_secret_XXXX.json
geokit google sites                     # sites and properties you can read
geokit google use --site sc-domain:example.com --property 123456789
geokit google status
```

The browser opens Google's consent page and comes back to a page on `127.0.0.1`
that says geokit is connected. The client JSON is saved too, so next time
`geokit google login` is enough.

Or in the dashboard (`geokit serve`, open **http://127.0.0.1:8000**, not a LAN address):
**Search & rewrites > Upload client JSON > Connect Google**, then pick the site and property.

On a machine without a browser, `geokit google login --no-browser` prints the link;
open it anywhere, and if the final page can't load, paste its address back into the terminal.

## Other ways to authenticate

- **Service account** (servers, schedules): create a service account and a JSON key, add
  the service account's email as a user in Search Console (Settings > Users and
  permissions, Restricted is enough) and in GA4 (Admin > Property access management,
  Viewer). Then `export GEOKIT_GOOGLE_SERVICE_ACCOUNT=/path/key.json`. Needs
  `pip install cryptography`.
- **gcloud**: `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/webmasters.readonly,https://www.googleapis.com/auth/analytics.readonly,https://www.googleapis.com/auth/cloud-platform`
  and geokit will use those credentials if nothing else is set.

## Defaults by environment variable

`GEOKIT_GSC_SITE`, `GEOKIT_GA4_PROPERTY`, `GEOKIT_GOOGLE_TOKEN` (token path),
`GEOKIT_CONFIG_DIR` (where geokit keeps the token, client and defaults).

## What it pulls, and quotas

| Pull | API | Notes |
|---|---|---|
| Totals, daily, pages, queries, page+query, devices, countries, search appearance | Search Analytics | 25,000 rows a request, paged; default window ends 3 days ago, when data has settled |
| Branded vs non-branded | Search Analytics `brandedClassification` filter | Google's own classification, data from 21 Feb 2026 |
| AI Overviews and AI Mode | Search Analytics `scope: generativeAi` | data from 18 May 2026; no position is reported |
| Index status of top pages | URL Inspection (`gsc-pull --inspect N`) | 2,000 a day and 600 a minute per site |
| Sitemaps | Sitemaps | |
| AI assistant traffic, landing pages, key events | GA4 Data API runReport | sessions, users, engaged sessions, key events, revenue |

Nothing here uses AI tokens. Only `brief --llm` (Claude drafts) does.

## Troubleshooting

- **`invalid_grant`**: the token expired or was revoked. Run `geokit google login` again. If it
  happens weekly, the consent screen is still in Testing (step 2.4).
- **403 on a site or property**: that Google account can't see it, or the API isn't enabled in
  the project you made the client in.
- **`redirect_uri_mismatch`** in the dashboard: the client isn't a *Desktop app* client, or the
  dashboard was opened on a LAN address. Use http://127.0.0.1:8000.
