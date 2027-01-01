# Polling Services including ffmpeg

CronJobs in `home-internal`, schedules in UTC (`helm-chart/values.yaml`); scripts compute dates in `TZ` from the `tz-config` secret.

| Job | Script | What |
|-----|--------|------|
| `cronjob-elenia` | `job_elenia.py` | Elenia energy polling |
| `cronjob-video` | init container (inline) + `job_ffmpeg.sh` | Frigate export of yesterday (yard, 1000x), rotate, upload |
| `cronjob-ffmpeg-monthly` | `job_monthly.sh` | Concat last month's dailies at 10x, upload |
| `cronjob-ring` | `job_ring.py` | Save each Ring camera's latest snapshot if it is new, every 5 minutes |
| `cronjob-ring-video` | `job_ring_video.py` | Weekly, monthly and yearly Ring timelapses that are due, daily |

The daily export is named `day90sec_YYYYMMDD.mp4`. The init container reuses an export with that name (finished, running or queued) instead of queuing a duplicate, so a failed daily run can be retried the same local day: `kubectl -n home-internal create job --from=cronjob/cronjob-video video-rerun`.

Local retention (`helm-chart/values.yaml`): the init container deletes our own `day90sec_*` Frigate exports older than `exportRetentionDays` (14), by the day in the name; manual UI exports are never touched. After a successful run, `job_ffmpeg.sh` deletes `DayIn1/` `OneMin_` files (and legacy `OneMinX_`/`A_` ones) older than `localRetentionDays` (49), by the date in the filename; `DayIn1/monthly/` is kept. The monthly job needs last month's `OneMin_*`, so keep `localRetentionDays` above ~35.

## Timelapse storage

Uploads go through `upload.py` (`r2` or `b2` target, explicit object key): Cloudflare R2 (bucket from `R2_BUCKET`, shared `static` bucket), plus B2 `yyyCam` during the transition.

- `timelapse/daily/YYYYMMDD.mp4`: R2 lifecycle rule deletes after 7 days
- `timelapse/monthly/YYYYMM.mp4`: R2 lifecycle rule deletes after 730 days (24 months)
- `..._lite.mp4` next to each (e.g. `timelapse/daily/YYYYMMDD_lite.mp4`): low-quality copy for mobile data (30 fps, at most 1280 px tall, capped at 1.5 Mbit/s), same prefix so the same rules expire it. Only in R2 (not B2 or local disk). The daily lite copy is encoded in the same ffmpeg run as the full one, so an encode failure fails the job; a failed lite upload, and anything failing in the monthly lite step, is non-fatal.

Retention lives in the R2 bucket's lifecycle rules, declared in `infra/terraform/r2.tf`. Only the poller writes under `timelapse/`. Credentials: `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` in `infra/credentials/poll.env` (token: Object Read & Write, scoped to the bucket).

## Catalog and viewer

After each upload, `catalog.py` lists `timelapse/` and rewrites `timelapse/index.json` (newest first, `{date, key, url, size_mb}` per `daily`/`monthly` entry, plus `lite: {key, url, size_mb}` when the lite copy exists, `Cache-Control: max-age=300`) and the viewer `timelapse/index.html` (`timelapse.html` here, no external scripts). Lifecycle-expired videos drop out on the next run; the viewer shows a note if one 404s in between.

- Viewer: `https://assets.yan.fi/timelapse/index.html`, deep link `#daily/YYYY-MM-DD` or `#monthly/YYYY-MM`. Works as a Home Assistant Webpage card. Its High/Low switch picks the full or lite copy: Low by default, the choice is remembered per browser, and videos without a lite copy play full quality.
- Consumers of `index.json`: the viewer and Home Assistant. Keep its shape backwards compatible.
- Public base URL: `ffmpeg.publicBaseUrl` in `helm-chart/values.yaml` (`R2_PUBLIC_URL`).

## Ring snapshots

Ring cameras take a picture on their own schedule (Snapshot Capture in the Ring app). `job_ring.py` collects them through Ring's unofficial API: it fetches the latest picture Ring already has and never asks for a new one, so battery cameras are not woken. It runs more often than Ring takes pictures and keeps each one once, by the time Ring gives it. Pictures missed during an outage cannot be fetched later. Ring's TAKE encryption can stay on; end-to-end encryption and a disabled motion detection would block the pictures.

Everything stays on the host, under `ring/` in the media folder, and nothing is uploaded to R2:

- `images/<camera>/YYYY/MM/DD/HHMMSS_<epoch>.jpg`, local time. Kept for good, and backed up by the Restic CronJob (`restic.hostPathRing` in `infra/helm-chart/values.yaml`).
- `videos/<camera>/weekly/2027-W01.mp4`: every picture, at 24 fps. The last 12 are kept (`ring.weeklyKeep`).
- `videos/<camera>/monthly/2027-01.mp4`: daylight pictures only, by the sun's height at `ring.latitude`/`longitude`.
- `videos/<camera>/yearly/2027.mp4`: the picture closest to noon of each day.

A video is made once its period is over, and only if the file is missing. To make one again, delete it and wait for the next run. Home Assistant shows the folder in its media browser.

**Sign-in**, once, on the host: `task poller:ring-login`. It asks for the Ring email, password and code in a short-lived pod and stores only the tokens, in `ring_state.json` under `ring.hostPathForData` (mode 600), together with the camera folder names. Ring replaces the refresh token each time it is used, so never copy that file to a second client. If Ring rejects the login, the job fails with the command to run; run it again.

**Monitoring**: each camera's latest picture time goes to MQTT (`ring/<camera>/last_image`, with Home Assistant discovery as `sensor.ring_last_image_<camera>`). The alert for a camera that stops is an automation in Home Assistant.

Tests: `uv run pytest apps/bash-poller/tests`.
