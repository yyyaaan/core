import asyncio
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from play import main
from play.kindle import ha, render

TZ = ZoneInfo("Europe/Helsinki")
NOW = datetime(2026, 12, 11, 19, 45, tzinfo=TZ)


def _image(data: bytes) -> Image.Image:
    return Image.open(BytesIO(data))


@pytest.mark.parametrize(
    "snap",
    [
        render.sample(),
        render.sample(
            charger_on=True,
            charger_w=2310,
            vallox_profile="fireplace",
            ulko_on=True,
            ulko_w=45,
        ),
        render.Snapshot(date="Friday, 11 December", as_of="19:45"),  # all missing
    ],
)
def test_render_size_and_mode(snap):
    img = _image(render.png(snap))
    assert img.size == (758, 1024)
    assert img.mode == "L"


def test_socket_label():
    assert render.socket_label(None, None) == "–"
    assert render.socket_label(False, 12.0) == "off"
    assert render.socket_label(True, None) == "on"
    assert render.socket_label(True, 45) == "45 W"
    assert render.socket_label(True, 2310) == "2.3 kW"


STATES = {
    "sensor.view_plus_temperature": "19.4",
    "sensor.view_plus_humidity": "41",
    "sensor.view_plus_vocs": "unavailable",
    "sensor.vallox_outdoor_air": "-3.5",
    "sensor.sun_next_rising": "2026-12-12T07:17:30+00:00",
    "sensor.sun_next_setting": "unknown",
    "sensor.electricy_15min_consumption": "48615",
    "sensor.vallox_current_profile": "home",
    "switch.deltacooutdoor_socket_1": "off",
    "switch.smart_socket_ip44_socket_1": "on",
    "sensor.smart_socket_ip44_power": "2310.5",
    "weather.forecast_home": "cloudy",
}

FORECAST = [  # starts with today
    {
        "datetime": "2026-12-11T10:00:00+00:00",
        "condition": "cloudy",
        "temperature": -3.0,
        "templow": -3.4,
    },
    {
        "datetime": "2026-12-12T10:00:00+00:00",
        "condition": "snowy",
        "temperature": -2.9,
        "templow": -3.8,
    },
    {
        "datetime": "2026-12-13T10:00:00+00:00",
        "condition": "snowy",
        "temperature": -3.3,
    },
    {"datetime": "bad"},
    {
        "datetime": "2026-12-14T10:00:00+00:00",
        "condition": "cloudy",
        "temperature": -4.0,
        "templow": -5.0,
    },
    {
        "datetime": "2026-12-15T10:00:00+00:00",
        "condition": "sunny",
        "temperature": 0,
        "templow": -2,
    },
]


def test_build_maps_states():
    s = ha.build(STATES, FORECAST, NOW)
    assert (s.date, s.as_of) == ("Friday, 11 December", "19:45")
    assert (s.inside, s.humidity, s.voc, s.garage) == (19.4, 41.0, None, None)
    assert s.sunrise == "09:17"  # UTC -> Helsinki
    assert s.sunset is None
    assert s.kwh_today == pytest.approx(48.615)
    assert (s.ulko_on, s.ulko_w) == (False, None)
    assert (s.charger_on, s.charger_w) == (True, 2310.5)
    assert s.vallox_profile == "home"
    assert s.now_condition == "cloudy"
    assert [d.label for d in s.forecast] == ["Sat", "Sun", "Mon"]
    assert (s.forecast[1].low, s.forecast[1].high) == (None, -3.3)
    render.png(s)


def test_next_days_after_midnight_skips_today():
    late = datetime(2026, 12, 12, 0, 30, tzinfo=TZ)
    assert [d.label for d in ha.next_days(FORECAST, late.date(), TZ)] == [
        "Sun",
        "Mon",
        "Tue",
    ]


@pytest.fixture
def reported(monkeypatch):
    calls = []

    async def fake_report(pct):
        calls.append(pct)

    monkeypatch.setattr(main, "report_battery", fake_report)
    return calls


@pytest.fixture
def client(monkeypatch, reported):
    async def fake_snapshot(now):
        return render.sample(kindle_batt=None)

    monkeypatch.setattr(main, "fetch_snapshot", fake_snapshot)
    return TestClient(main.app)


def test_kindle_png_reports_battery(client, reported):
    client.get("/kindle.png?batt=84")
    client.get("/kindle.png")
    assert reported == [84]


def test_report_battery_is_soft(monkeypatch):
    monkeypatch.setattr(
        ha,
        "get_settings",
        lambda: main.get_settings().model_copy(update={"ha_token": SecretStr("")}),
    )
    asyncio.run(ha.report_battery(50))  # logs, doesn't raise


def test_kindle_png_direct(client):
    r = client.get("/kindle.png?batt=84")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "no-store"
    assert _image(r.content).size == (758, 1024)


@pytest.mark.parametrize(
    "header", ["X-Forwarded-For", "X-Real-Ip", "Cf-Connecting-Ip", "Cf-Ray"]
)
def test_kindle_png_proxied_needs_auth(client, header):
    assert client.get("/kindle.png", headers={header: "1.2.3.4"}).status_code == 401


def test_kindle_png_rejects_bad_batt(client):
    assert client.get("/kindle.png?batt=101").status_code == 422


def test_kindle_png_without_token(monkeypatch):
    monkeypatch.setattr(
        ha,
        "get_settings",
        lambda: main.get_settings().model_copy(update={"ha_token": SecretStr("")}),
    )
    r = TestClient(main.app).get("/kindle.png")
    assert r.status_code == 503


def test_no_negative_zero():
    assert render.deg(-0.04) == "0.0°"
    assert render.whole(-0.4) == "0"
    assert render.whole(-0.6) == "-1"
