# apps/py-play (personal utilities)

FastAPI app in the `web` namespace. No browser: every upstream is fetched with httpx.

## Auth

- Cloudflare Access gates `/view` and `/scheduled` at the edge (`play_private` app in `infra/terraform/access.tf`); the rest of the host (`/`, `/docs`, `/public/*`) is public.
- `auth.py` (`require_user`) verifies the `Cf-Access-Jwt-Assertion` token itself: RS256 against the team's keys, issuer, and `aud` of that Access app. There is no email allowlist; the Access policy is the user list. Never trust `Cf-Access-Authenticated-User-Email` or any other plain header.
- A new private route needs both `Depends(require_user)` and its path in `play_private`'s `destinations`. Without the second, the edge sends no token and the route returns 401.
- In-cluster callers (the mailing CronJob) send `Authorization: Bearer $INTERNAL_TOKEN`.
- LAN routes use `lan_or_user`: a direct call (the Kindle via the `play-lan` NodePort, 30799) passes; a request carrying any proxy header (`X-Forwarded-*`, `X-Real-Ip`, `Forwarded`, `Cf-*`, which Traefik and Cloudflare always add) falls back to `require_user`. So on the public hostname these routes return 401 unless the path is also added to `play_private`.
- `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD` and `INTERNAL_TOKEN` come from the `play-credentials` secret (`infra/credentials/play.env`). An unset value disables that path, so a missing secret fails closed.

## Routes

| Route | What | Consumer |
|-------|------|----------|
| `GET /view` | Today's digest HTML (cached in memory) | Browser |
| `POST /scheduled?audience=N` | Rebuild digest, email first N of `email_recipients` (0 = refresh only) | `play-mailing` CronJob, 09:39 Europe/Helsinki |
| `GET /public/spot` | Nordpool FI 15-min spot price chart (Plotly, plotly.js inlined) | Home Assistant |
| `GET /public/water.jpg` | Water meter crop of Frigate's `tech` camera | Home Assistant |
| `GET /kindle.png?batt=N` | Kindle lock screen, 758×1024 8-bit gray, rendered per request from HA (LAN only, see Auth); `batt` is also written to HA as `sensor.kindle_battery` | Kindle Online Screensaver, every 15 min; wake panel after it closes |
| `GET /kindle/panel.png?batt=N` | Kindle wake panel with live state (LAN only). Written without PNG row filters: the Kindle diffs rows to redraw only what changed, so keep it that way | Kindle wake panel daemon; Online Screensaver caches it |
| `GET /kindle/panel.json` | Fixed tap areas `{action: [x0, y0, x1, y1]}` for the panel (LAN only) | Kindle wake panel daemon, once |
| `POST /kindle/action/{name}` | Runs one panel action (204); needs header `X-Panel-Key` = `KINDLE_PANEL_KEY` (403 wrong, 503 unset, 404 unknown) | Kindle wake panel daemon |

`/public/*` paths are configured in HA by hand (see `infra/README.md`); don't rename them. Upstream `httpx` failures map to 502.

## Layout (`src/play/`)

- `config.py`: all settings (`pydantic-settings`, env vars). `TZ` comes from the `tz-config` secret, `SMTP2GO_API_KEY` from `email-credentials`, the auth settings from `play-credentials`.
- `digest/`: `bbc.py` (fixtures), `hok.py` (Bonus tuplana), `migri.py` (citizenship processing time), `build.py` (assemble + cache), rendered with `templates/digest.html` (email-safe inline styles).
- `kindle/`: `ha.py` (HA states + daily forecast -> `Snapshot`; entity IDs live here), `render.py` (Pillow drawing, vendored Liberation Sans in `fonts/` because the slim image has no fonts), `panel.py` (wake panel: entities, fixed tap targets, render, and `resolve()` mapping a target name to an HA service call; the request picks only a name, never an entity or service). Preview without HA: `uv run python -m play.kindle.render out.png`, `uv run python -m play.kindle.panel out.png`. Entities, layout and design decisions: `kindle/AGENTS.md`.
- `energy/`: `spot.py` (Elering prices + chart, cached per quarter-hour), `water.py` (Pillow crop).
- `mail.py`: SMTP2GO MIME endpoint. `httpclient.py`: shared `httpx.AsyncClient` factory.

## Upstreams

- BBC: JSON API `web-cdn.api.bbci.co.uk/wc-poll-data/container/sport-data-scores-fixtures` (what the scores page itself calls). Times are UTC ISO; convert with `zoneinfo`.
- HOK-Elanto `hok-elanto.fi/ajankohtaista/ajankohtaista-asiakasomistajalle` (moved from `/s-etukortti/...` in Dec 2026; the old URL 404s): Next.js server-rendered page. The section is the siblings after the `h2` containing "tuplana", up to the next `h2`. Campaigns are the lines after "Ajankohtaiset Bonus tuplana -kampanjat:", written as `<li>` items, `- ` lines or plain lines. A label ending in ":" (e.g. "Mukana olevat ravintolat:") starts a dash sub-list, which is skipped. "Ei kampanjoita" or nothing means no campaign. The parser raises if the heading or the "-kampanjat:" line disappears, so a layout change shows up as "failed to load content" instead of a silent "no offer".
- Migri `migri.fi/en/processing-times`: Liferay server-rendered. Find the `.tabPanel` whose `.heading` is "Citizenship application for an adult", then the "Electronic application" column by header text. Values are shown as published (Jan 2025 used ranges like "9–31 months"); the "in most cases" estimate can be longer than "minority", so keep Migri's labels. The legal maximum row is deliberately not shown. Estimates change every ~2 months. HOK and Migri failures are soft: the email still goes out.
- Home Assistant REST (`HA_URL`, default the in-cluster `ha-service`; `HA_TOKEN` from `play-credentials`): `GET /api/states` once per render, `POST /api/services/<domain>/<service>` for panel actions, `POST /api/states/sensor.kindle_battery` (soft, a failure only logs), plus `POST /api/services/weather/get_forecasts?return_response` (daily; met.no's list starts with today, so days are picked by local date). States failing is a 502 and a missing token a 503, so the Kindle's `curl -f` keeps its last image; a missing entity or forecast renders as "–". Locally: `HA_URL=http://192.168.4.81:8123` with the token from `infra/credentials/play.env`.
- Elering `api/nps/price`: 15-min resolution since Nordpool's 2025 switch; the `end` bound is inclusive.

## Tests

`uv run pytest apps/py-play/tests/`. Parsers are tested against trimmed real responses in `tests/fixtures/` (HOK and Migri ones come from Wayback snapshots covering each format seen). When a site changes, add a new fixture instead of editing old ones.
