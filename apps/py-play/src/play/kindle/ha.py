"""HA REST: states + daily forecast -> Snapshot, raw states and service calls for the panel.

States failing is fatal (502); the forecast is soft.
"""

import logging
from contextlib import asynccontextmanager
from datetime import date, datetime

import httpx

from play.config import get_settings
from play.httpclient import client
from play.kindle.render import Day, Snapshot

log = logging.getLogger(__name__)

WEATHER = "weather.forecast_home"
NUMBERS = {
    "inside": "sensor.view_plus_temperature",
    "humidity": "sensor.view_plus_humidity",
    "voc": "sensor.view_plus_vocs",
    "pm25": "sensor.view_plus_pm2_5",
    "co2": "sensor.vallox_carbon_dioxide",
    "living": "sensor.smoke_detector_olohuone_temperature",
    "garage": "sensor.smoke_detector_varasto_temperature",  # Varasto = garage
    "out_vallox": "sensor.vallox_outdoor_air",
    "out_heatpump": "sensor.cu401b_s_outside_temperature",  # Viessmann
    "ulko_w": "sensor.deltacooutdoor_power",
    "charger_w": "sensor.smart_socket_ip44_power",
}
SWITCHES = {
    "ulko_on": "switch.deltacooutdoor_socket_1",
    "charger_on": "switch.smart_socket_ip44_socket_1",
}
KWH_TODAY = "sensor.electricy_15min_consumption"  # Wh, resets at midnight
VALLOX_PROFILE = "sensor.vallox_current_profile"
KINDLE_BATTERY = "sensor.kindle_battery"  # written by us, no HA config
SUN = {"sunrise": "sensor.sun_next_rising", "sunset": "sensor.sun_next_setting"}
MISSING = {"unknown", "unavailable", "", None}


class HAConfigError(RuntimeError):
    pass


def _num(states: dict[str, str | None], eid: str) -> float | None:
    try:
        return float(states.get(eid))
    except TypeError, ValueError:
        return None


def _str(states: dict[str, str | None], eid: str) -> str | None:
    v = states.get(eid)
    return None if v in MISSING else v


def _clock(iso: str | None, now: datetime) -> str | None:
    try:
        return datetime.fromisoformat(iso).astimezone(now.tzinfo).strftime("%H:%M")
    except TypeError, ValueError:
        return None


def next_days(forecast: list[dict], today: date, tz, n: int = 3) -> list[Day]:
    # met.no's list starts with today
    days = []
    for f in forecast:
        try:
            when = datetime.fromisoformat(f["datetime"]).astimezone(tz)
        except KeyError, TypeError, ValueError:
            continue
        if when.date() <= today:
            continue
        days.append(
            Day(
                when.strftime("%a"),
                f.get("condition"),
                f.get("templow"),
                f.get("temperature"),
            )
        )
        if len(days) == n:
            break
    return days


def build(
    states: dict[str, str | None], forecast: list[dict], now: datetime
) -> Snapshot:
    s = Snapshot(date=f"{now:%A}, {now.day} {now:%B}", as_of=f"{now:%H:%M}")
    for name, eid in NUMBERS.items():
        setattr(s, name, _num(states, eid))
    for name, eid in SWITCHES.items():
        v = _str(states, eid)
        setattr(s, name, None if v is None else v == "on")
    for name, eid in SUN.items():
        setattr(s, name, _clock(_str(states, eid), now))
    wh = _num(states, KWH_TODAY)
    s.kwh_today = None if wh is None else wh / 1000
    s.vallox_profile = _str(states, VALLOX_PROFILE)
    s.now_condition = _str(states, WEATHER)
    s.forecast = next_days(forecast, now.date(), now.tzinfo)
    return s


@asynccontextmanager
async def ha():
    settings = get_settings()
    token = settings.ha_token.get_secret_value()
    if not token:
        raise HAConfigError("HA_TOKEN is not set")
    async with client(timeout=10) as c:
        c.base_url = settings.ha_url.rstrip("/")
        c.headers["Authorization"] = f"Bearer {token}"
        yield c


async def fetch_states() -> dict[str, dict]:
    async with ha() as c:
        r = await c.get("/api/states")
        r.raise_for_status()
        return {e["entity_id"]: e for e in r.json()}


async def call_service(domain: str, service: str, data: dict) -> None:
    async with ha() as c:
        r = await c.post(f"/api/services/{domain}/{service}", json=data)
        r.raise_for_status()


async def report_battery(pct: int) -> None:
    """Soft: a failure only logs. HA forgets the state on restart until the next report."""
    attributes = {
        "friendly_name": "Kindle battery",
        "unit_of_measurement": "%",
        "device_class": "battery",
        "state_class": "measurement",
    }
    try:
        async with ha() as c:
            r = await c.post(
                f"/api/states/{KINDLE_BATTERY}",
                json={"state": pct, "attributes": attributes},
            )
            r.raise_for_status()
    except (HAConfigError, httpx.HTTPError) as exc:
        log.warning("kindle battery not reported: %r", exc)


async def fetch_snapshot(now: datetime) -> Snapshot:
    async with ha() as c:
        r = await c.get("/api/states")
        r.raise_for_status()
        states = {e["entity_id"]: e.get("state") for e in r.json()}
        try:
            fr = await c.post(
                "/api/services/weather/get_forecasts?return_response",
                json={"entity_id": WEATHER, "type": "daily"},
            )
            fr.raise_for_status()
            forecast = fr.json()["service_response"][WEATHER]["forecast"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            log.warning("forecast unavailable: %r", exc)
            forecast = []
    return build(states, forecast, now)
