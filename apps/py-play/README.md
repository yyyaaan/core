# play

Personal utilities on the home cluster: a daily digest email (football, S-Bonus campaigns, Migri citizenship processing time), a Nordpool spot price chart and a water meter camera crop for Home Assistant, and the Kindle e-ink lock screen and wake panel (controls). See `AGENTS.md` for routes and upstreams.

Run locally (port 7999):

- `ALLOW_LOCAL_AUTH=true LOCAL_AUTH_EMAIL=t@t.dev uv run play-dev`
- or `INTERNAL_TOKEN=dev uv run play-dev` and `curl -H 'Authorization: Bearer dev' http://localhost:7999/view`

Tests: `uv run pytest apps/py-play/tests/`
