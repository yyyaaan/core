import asyncio
import logging
from hmac import compare_digest
from datetime import datetime
from json import dumps

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from uvicorn import run

from play.auth import lan_or_user, require_user
from play.config import get_settings
from play.digest.build import get_digest
from play.energy.spot import spot_chart
from play.energy.water import meter_snapshot
from play.kindle import panel
from play.kindle.ha import (
    HAConfigError,
    call_service,
    fetch_snapshot,
    fetch_states,
    report_battery,
)
from play.kindle.render import png
from play.mail import send_email
from play.templating import templates

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)

app = FastAPI(title="play")


@app.exception_handler(httpx.HTTPError)
async def upstream_error(request: Request, exc: httpx.HTTPError):
    log.error("upstream error on %s: %r", request.url.path, exc)
    return JSONResponse({"detail": f"upstream error: {exc}"}, status_code=502)


@app.exception_handler(HAConfigError)
async def ha_config_error(request: Request, exc: HAConfigError):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.get("/")
async def root(request: Request):
    payload = {
        "message": "server is up",
        "paths": [
            "/view",
            "/public/spot",
            "/public/water.jpg",
            "/kindle.png (LAN only)",
            "/kindle/panel.png, /kindle/panel.json, POST /kindle/action/NAME (LAN only)",
            "POST /scheduled?audience=N",
        ],
    }
    if "text/html" not in request.headers.get("accept", "").lower():
        return JSONResponse(payload)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "Server is up",
            "payload": dumps(payload, indent=2),
            "redirect_url": "https://yan.fi",
            "delay": 10,
        },
    )


@app.get("/public/spot", response_class=HTMLResponse)
async def spot():
    return await spot_chart.html(datetime.now(get_settings().zone))


@app.get(
    "/public/water.jpg",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def water_jpg():
    return Response(content=await meter_snapshot(), media_type="image/jpeg")


@app.get(
    "/kindle.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
async def kindle_png(
    batt: int | None = Query(None, ge=0, le=100), _: str = Depends(lan_or_user)
):
    """Kindle lock screen; `batt` = Kindle battery %, also stored in HA."""
    snap = await fetch_snapshot(datetime.now(get_settings().zone))
    snap.kindle_batt = batt
    if batt is not None:
        await report_battery(batt)
    return _png(await asyncio.to_thread(png, snap))


@app.get(
    "/kindle/panel.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
async def kindle_panel_png(
    batt: int | None = Query(None, ge=0, le=100), _: str = Depends(lan_or_user)
):
    """Kindle wake panel with live state; tap areas in /kindle/panel.json."""
    state = panel.build(await fetch_states(), datetime.now(get_settings().zone))
    state.kindle_batt = batt
    return _png(await asyncio.to_thread(panel.png, state))


@app.get("/kindle/panel.json")
async def kindle_panel_json(_: str = Depends(lan_or_user)):
    """Tap areas [x0, y0, x1, y1] per action name; fixed, so fetch once."""
    return {"size": [panel.W, panel.H], "targets": panel.TARGETS}


@app.post("/kindle/action/{name}", status_code=204)
async def kindle_action(
    name: str,
    x_panel_key: str = Header(""),
    _: str = Depends(lan_or_user),
):
    """Run one panel action; needs `X-Panel-Key`."""
    key = get_settings().kindle_panel_key.get_secret_value()
    if not key:
        raise HTTPException(503, "KINDLE_PANEL_KEY is not set")
    if not compare_digest(x_panel_key.encode(), key.encode()):
        raise HTTPException(403, "bad panel key")
    if name not in panel.TARGETS:
        raise HTTPException(404, f"unknown action {name!r}")
    await call_service(*panel.resolve(name, await fetch_states()))
    return Response(status_code=204)


def _png(content: bytes) -> Response:
    return Response(
        content=content, media_type="image/png", headers={"Cache-Control": "no-store"}
    )


@app.get("/view", response_class=HTMLResponse)
async def view(_: str = Depends(require_user)):
    return (await get_digest()).html


@app.post("/scheduled")
async def scheduled(audience: int = 1, _: str = Depends(require_user)):
    """Rebuild the digest and email it to the first `audience` recipients (0 = refresh only)."""
    digest = await get_digest(refresh=True)
    recipients = get_settings().email_recipients[: max(audience, 0)]
    if recipients:
        await send_email(digest.title, digest.html, recipients)
    return {"title": digest.title, "sent_to": len(recipients)}


def main():
    run(app, host="0.0.0.0", port=7999)


def main_dev():
    run("play.main:app", host="0.0.0.0", port=7999, reload=True)
